"""Cooperative, bounded automation with explicit evidence before any retry."""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import Enum


class WorkflowCancelled(RuntimeError):
    """The owner cancelled the workflow before its next operation."""


class WorkflowTimeout(TimeoutError):
    """The total workflow budget expired."""


class WaitTimeout(TimeoutError):
    """A condition did not remain true within the observation budget."""


class StepFailed(RuntimeError):
    """A step could not establish its prerequisites or verified result."""


class UncertainOutcomeError(StepFailed):
    """An action may have taken effect; replay requires further observation."""


def _duration(name: str, value: float, *, allow_zero: bool = False) -> None:
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value < 0 or (value == 0 and not allow_zero)):
        raise ValueError(f"{name} must be finite and {'nonnegative' if allow_zero else 'positive'}")


def _positive_int(name: str, value: int) -> None:
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")


def wait_until(predicate: Callable[[], bool], *, timeout: float = 10.0,
               interval: float = 0.3, stable_for: float = 0.3,
               cancel: threading.Event | None = None,
               on_poll: Callable[[], None] | None = None) -> None:
    """Wait for consecutive true observations; callbacks must themselves be bounded.

    Stability is sampled, not proof of an unchanged screen between observations.
    Exceptions from callbacks propagate immediately and are never treated as false.
    """
    _duration("timeout", timeout)
    _duration("interval", interval)
    _duration("stable_for", stable_for, allow_zero=True)
    if not callable(predicate) or (on_poll is not None and not callable(on_poll)):
        raise TypeError("predicate and on_poll must be callable")
    deadline = time.monotonic() + timeout
    true_since = None
    while True:
        if cancel is not None and cancel.is_set():
            raise WorkflowCancelled("Workflow cancelled")
        if time.monotonic() >= deadline:
            raise WaitTimeout("Condition did not settle before timeout")
        if on_poll is not None:
            on_poll()
        if cancel is not None and cancel.is_set():
            raise WorkflowCancelled("Workflow cancelled")
        if time.monotonic() >= deadline:
            raise WaitTimeout("Condition did not settle before timeout")
        satisfied = bool(predicate())
        now = time.monotonic()
        if cancel is not None and cancel.is_set():
            raise WorkflowCancelled("Workflow cancelled")
        if now >= deadline:
            raise WaitTimeout("Condition did not settle before timeout")
        if satisfied:
            if true_since is None:
                true_since = now
            if now - true_since >= stable_for:
                return
        else:
            true_since = None
        delay = min(interval, deadline - now)
        if satisfied and stable_for > 0 and now + interval >= deadline:
            remaining_settle = stable_for - (now - true_since)
            if 0 < remaining_settle < deadline - now:
                delay = remaining_settle
        if cancel is None:
            time.sleep(delay)
        elif cancel.wait(delay):
            raise WorkflowCancelled("Workflow cancelled")


class Outcome(Enum):
    NOT_APPLIED = "not_applied"
    APPLIED = "applied"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Observation:
    """Application evidence for this specific action and its input-ready state."""

    outcome: Outcome
    ready: bool

    def __post_init__(self) -> None:
        if not isinstance(self.outcome, Outcome) or type(self.ready) is not bool:
            raise TypeError("Observation requires an Outcome and a boolean ready flag")


@dataclass(frozen=True)
class Step:
    name: str
    action: Callable[[], object]
    observe: Callable[[], Observation]
    timeout: float = 10.0
    max_attempts: int = 1
    retry_safe: bool = False
    interval: float = 0.3
    stable_for: float = 0.3

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Step name must not be empty")
        if not callable(self.action) or not callable(self.observe):
            raise TypeError("action and observe must be callable")
        _duration("timeout", self.timeout)
        _duration("interval", self.interval)
        _duration("stable_for", self.stable_for, allow_zero=True)
        _positive_int("max_attempts", self.max_attempts)
        if type(self.retry_safe) is not bool:
            raise TypeError("retry_safe must be a boolean")
        if self.max_attempts > 1 and not self.retry_safe:
            raise ValueError("Multiple attempts require an explicit retry_safe declaration")
        if self.stable_for >= self.timeout:
            raise ValueError("stable_for must be shorter than timeout")


@dataclass(frozen=True)
class StepResult:
    name: str
    attempts: int
    elapsed: float
    action_error_type: str | None = None


class WorkflowRunner:
    """Run a finite sequence, stopping on uncertainty, cancellation or guard failure.

    Guards and observers must be read-only. This runner never activates, resets or
    recalibrates an application. Input and observation callbacks run synchronously;
    deadlines cannot preempt a blocked callback or retract already delivered input.
    """

    def __init__(self, *, timeout: float = 60.0, max_steps: int = 100,
                 cancel: threading.Event | None = None,
                 guard: Callable[[], None] | None = None,
                 on_failure: Callable[[BaseException], object] | None = None) -> None:
        _duration("timeout", timeout)
        _positive_int("max_steps", max_steps)
        if any(callback is not None and not callable(callback) for callback in (guard, on_failure)):
            raise TypeError("guard and on_failure must be callable")
        self.timeout = timeout
        self.max_steps = max_steps
        self.cancel = cancel if cancel is not None else threading.Event()
        self.guard = guard
        self.on_failure = on_failure
        self.results: list[StepResult] = []

    def _check(self, deadline: float) -> None:
        if self.cancel.is_set():
            raise WorkflowCancelled("Workflow cancelled")
        if time.monotonic() >= deadline:
            raise WorkflowTimeout("Total workflow timeout expired")
        if self.guard is not None:
            try:
                self.guard()
            except WaitTimeout as exc:
                raise StepFailed("Target guard timed out; workflow stopped") from exc
        if self.cancel.is_set():
            raise WorkflowCancelled("Workflow cancelled")
        if time.monotonic() >= deadline:
            raise WorkflowTimeout("Total workflow timeout expired")

    def _run_step(self, step: Step, deadline: float) -> StepResult:
        started = time.monotonic()
        last = Observation(Outcome.UNKNOWN, False)
        seen_applied = False
        action_error = None

        def observe() -> Observation:
            nonlocal last, seen_applied
            self._check(deadline)
            try:
                observation = step.observe()
            except WaitTimeout as exc:
                raise StepFailed(f"Observer timed out for {step.name!r}; outcome is unresolved") from exc
            if not isinstance(observation, Observation):
                raise TypeError("Step observer must return Observation")
            self._check(deadline)
            last = observation
            seen_applied |= last.outcome is Outcome.APPLIED
            return last

        def wait_for(condition: Callable[[Observation], bool]) -> None:
            wait_until(lambda: condition(observe()), timeout=step.timeout,
                       interval=step.interval, stable_for=step.stable_for,
                       cancel=self.cancel, on_poll=lambda: self._check(deadline))

        for attempt in range(1, step.max_attempts + 1):
            try:
                wait_for(lambda state: state.ready and state.outcome is not Outcome.UNKNOWN)
            except WaitTimeout as exc:
                raise StepFailed(f"Prerequisites did not settle for {step.name!r}") from exc
            if last.outcome is Outcome.APPLIED:
                return StepResult(step.name, attempt - 1, time.monotonic() - started,
                                  type(action_error).__name__ if action_error else None)
            if seen_applied:
                raise UncertainOutcomeError(f"Conflicting outcome evidence for {step.name!r}; stopped")
            self._check(deadline)
            # Pre-action evidence cannot establish that input was not delivered.
            last = Observation(Outcome.UNKNOWN, False)
            try:
                step.action()
            except Exception as exc:
                # Input may have been partly delivered; reconcile before replaying.
                action_error = exc
            self._check(deadline)
            try:
                wait_for(lambda state: state.outcome is Outcome.APPLIED and state.ready)
                return StepResult(step.name, attempt, time.monotonic() - started,
                                  type(action_error).__name__ if action_error else None)
            except WaitTimeout:
                may_retry = (step.retry_safe and attempt < step.max_attempts
                             and not seen_applied and last.outcome is Outcome.NOT_APPLIED and last.ready)
                if may_retry:
                    continue
                uncertain = seen_applied or last.outcome is Outcome.UNKNOWN
                error_type = UncertainOutcomeError if uncertain else StepFailed
                raise error_type(f"Result did not settle for {step.name!r}; no further input sent") from action_error
        raise AssertionError("Validated attempt limit must allow at least one attempt")

    def run(self, steps: Iterable[Step]) -> list[StepResult]:
        deadline = time.monotonic() + self.timeout
        self.results = []
        try:
            for index, step in enumerate(steps):
                self._check(deadline)
                if index >= self.max_steps:
                    raise StepFailed("Maximum step count reached; remaining steps were not executed")
                if not isinstance(step, Step):
                    raise TypeError("Workflow entries must be Step instances")
                self.results.append(self._run_step(step, deadline))
            self._check(deadline)
            return list(self.results)
        except (Exception, KeyboardInterrupt) as exc:
            if self.on_failure is not None:
                try:
                    self.on_failure(exc)
                except Exception as evidence_error:
                    exc.add_note(f"Failure evidence could not be saved ({type(evidence_error).__name__})")
            raise
