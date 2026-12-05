"""Observable retry, cancellation and deadline contracts; no desktop input."""

import sys
from itertools import repeat
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import workflow
from workflow import (
    Observation, Outcome, Step, StepFailed, UncertainOutcomeError, WaitTimeout,
    WorkflowCancelled, WorkflowRunner, WorkflowTimeout, wait_until,
)


@pytest.fixture
def clock(monkeypatch):
    state = SimpleNamespace(value=0.0)

    def sleep(duration):
        state.value += duration

    class Event:
        flag = False

        def is_set(self):
            return self.flag

        def set(self):
            self.flag = True

        def wait(self, duration):
            sleep(duration)
            return self.flag

    monkeypatch.setattr(workflow, "time", SimpleNamespace(monotonic=lambda: state.value, sleep=sleep))
    monkeypatch.setattr(workflow, "threading", SimpleNamespace(Event=Event))
    state.event = Event
    return state


def make_step(action, observe, **kwargs):
    return Step("fixture", action, observe, timeout=1.0, interval=0.1, stable_for=0.0, **kwargs)


def test_wait_requires_consecutive_true_samples(clock):
    answers = iter([True, False, True, True, True, True])
    wait_until(lambda: next(answers), timeout=2, interval=0.1, stable_for=0.25)
    assert clock.value == pytest.approx(0.5)


def test_wait_does_not_accept_a_late_success(clock):
    def delayed():
        clock.value = 2
        return True

    with pytest.raises(WaitTimeout):
        wait_until(delayed, timeout=1)


@pytest.mark.parametrize("argument,value", [
    ("timeout", 0), ("timeout", float("nan")), ("timeout", float("inf")),
    ("interval", 0), ("interval", -1), ("stable_for", -1), ("timeout", True),
])
def test_wait_rejects_unbounded_or_invalid_timing(argument, value):
    with pytest.raises(ValueError):
        wait_until(lambda: True, **{argument: value})


def test_cancellation_in_guard_prevents_predicate(clock):
    cancel = clock.event()
    observations = []
    with pytest.raises(WorkflowCancelled):
        wait_until(lambda: observations.append(True), timeout=1, cancel=cancel, on_poll=cancel.set)
    assert observations == []


def test_predicate_errors_propagate_without_polling_again(clock):
    calls = []

    def observe():
        calls.append(1)
        raise OSError("observation unavailable")

    with pytest.raises(OSError, match="observation unavailable"):
        wait_until(observe)
    assert len(calls) == 1


def test_verified_success_and_already_applied_skip(clock):
    state = {"applied": False, "actions": 0}

    def act():
        state.update(applied=True, actions=state["actions"] + 1)

    step = make_step(act, lambda: Observation(Outcome.APPLIED if state["applied"] else Outcome.NOT_APPLIED, True))
    results = WorkflowRunner().run([step, step])
    assert state["actions"] == 1
    assert [result.attempts for result in results] == [1, 0]


def test_partially_delivered_error_is_reconciled_without_replay(clock):
    state = {"applied": False, "actions": 0}

    def act():
        state.update(applied=True, actions=state["actions"] + 1)
        raise OSError("input call failed after delivery")

    step = make_step(act, lambda: Observation(Outcome.APPLIED if state["applied"] else Outcome.NOT_APPLIED, True),
                     max_attempts=3, retry_safe=True)
    result, = WorkflowRunner().run([step])
    assert state["actions"] == 1 and result.attempts == 1
    assert result.action_error_type == "OSError"


@pytest.mark.parametrize("after", [Observation(Outcome.UNKNOWN, True), Observation(Outcome.APPLIED, False)])
def test_unknown_or_applied_but_busy_never_retries(clock, after):
    calls = []
    step = make_step(lambda: calls.append(1),
                     lambda: after if calls else Observation(Outcome.NOT_APPLIED, True),
                     max_attempts=3, retry_safe=True)
    with pytest.raises(UncertainOutcomeError):
        WorkflowRunner().run([step])
    assert len(calls) == 1


def test_retry_requires_positive_not_applied_evidence_and_explicit_declaration(clock):
    calls = []

    def observe():
        return Observation(Outcome.APPLIED if len(calls) == 2 else Outcome.NOT_APPLIED, True)

    result, = WorkflowRunner().run([make_step(lambda: calls.append(1), observe,
                                             max_attempts=2, retry_safe=True)])
    assert len(calls) == result.attempts == 2


def test_not_applied_without_input_readiness_does_not_retry(clock):
    calls = []
    step = make_step(lambda: calls.append(1), lambda: Observation(Outcome.NOT_APPLIED, not calls),
                     max_attempts=3, retry_safe=True)
    with pytest.raises(StepFailed):
        WorkflowRunner().run([step])
    assert len(calls) == 1


def test_transient_applied_evidence_cannot_be_forgotten_to_allow_retry(clock):
    calls = []
    samples = []

    def observe():
        if not calls:
            return Observation(Outcome.NOT_APPLIED, True)
        samples.append(1)
        return Observation(Outcome.APPLIED if len(samples) == 1 else Outcome.NOT_APPLIED, False)

    with pytest.raises(UncertainOutcomeError):
        WorkflowRunner().run([make_step(lambda: calls.append(1), observe, max_attempts=2, retry_safe=True)])
    assert len(calls) == 1


def test_retry_cannot_use_pre_action_evidence_when_no_post_action_sample_exists(clock):
    calls = []
    checks_after_input = []

    def guard():
        if calls:
            checks_after_input.append(1)
            if len(checks_after_input) == 2:
                clock.value += 1.1

    step = make_step(lambda: calls.append(1), lambda: Observation(Outcome.NOT_APPLIED, True),
                     max_attempts=3, retry_safe=True)
    with pytest.raises(UncertainOutcomeError):
        WorkflowRunner(guard=guard).run([step])
    assert len(calls) == 1


def test_unknown_prerequisites_do_not_issue_input(clock):
    calls = []
    with pytest.raises(StepFailed, match="Prerequisites"):
        WorkflowRunner().run([make_step(lambda: calls.append(1), lambda: Observation(Outcome.UNKNOWN, True))])
    assert calls == []


def test_nested_observer_timeout_is_not_mistaken_for_retry_evidence(clock):
    calls, samples = [], []

    def observe():
        if calls:
            samples.append(1)
            if len(samples) == 2:
                raise WaitTimeout("nested screenshot wait failed")
        return Observation(Outcome.NOT_APPLIED, True)

    with pytest.raises(StepFailed, match="Observer timed out") as error:
        WorkflowRunner().run([make_step(lambda: calls.append(1), observe, max_attempts=3, retry_safe=True)])
    assert len(calls) == 1 and isinstance(error.value.__cause__, WaitTimeout)


def test_guard_failure_before_action_stops_all_following_steps(clock):
    calls = []

    def guard():
        raise RuntimeError("target changed")

    runner = WorkflowRunner(guard=guard)
    step = make_step(lambda: calls.append(1), lambda: Observation(Outcome.NOT_APPLIED, True))
    with pytest.raises(RuntimeError, match="target changed"):
        runner.run([step, step])
    assert calls == [] and runner.results == []


def test_guard_failure_after_partial_action_does_not_retry(clock):
    calls = []

    def guard():
        if calls:
            raise RuntimeError("new modal")

    with pytest.raises(RuntimeError, match="new modal"):
        WorkflowRunner(guard=guard).run([
            make_step(lambda: calls.append(1), lambda: Observation(Outcome.NOT_APPLIED, True),
                      max_attempts=3, retry_safe=True)])
    assert len(calls) == 1


def test_total_deadline_overrides_long_step_budget(clock):
    calls = []
    runner = WorkflowRunner(timeout=0.25)
    with pytest.raises(WorkflowTimeout):
        runner.run([make_step(lambda: calls.append(1), lambda: Observation(Outcome.UNKNOWN, False))])
    assert calls == [] and clock.value < 0.5


def test_step_count_bounds_an_infinite_source(clock):
    step = make_step(lambda: pytest.fail("already applied"), lambda: Observation(Outcome.APPLIED, True))
    runner = WorkflowRunner(max_steps=3)
    with pytest.raises(StepFailed, match="Maximum step"):
        runner.run(repeat(step))
    assert len(runner.results) == 3


def test_cancellation_between_steps_preserves_completed_results(clock):
    cancel = clock.event()

    def source():
        yield make_step(lambda: None, lambda: Observation(Outcome.APPLIED, True))
        cancel.set()
        yield make_step(lambda: pytest.fail("cancelled"), lambda: Observation(Outcome.NOT_APPLIED, True))

    runner = WorkflowRunner(cancel=cancel)
    with pytest.raises(WorkflowCancelled):
        runner.run(source())
    assert len(runner.results) == 1


def test_failure_evidence_errors_do_not_mask_the_primary_error(clock):
    def observe():
        raise LookupError("original failure")

    def evidence(error):
        assert isinstance(error, LookupError)
        raise OSError("evidence disk full")

    with pytest.raises(LookupError, match="original failure") as error:
        WorkflowRunner(on_failure=evidence).run([make_step(lambda: None, observe)])
    assert "OSError" in error.value.__notes__[0]


def test_invalid_observation_cannot_be_treated_as_success(clock):
    with pytest.raises(TypeError, match="return Observation"):
        WorkflowRunner().run([make_step(lambda: None, lambda: True)])


@pytest.mark.parametrize("kwargs", [{"max_attempts": 0}, {"max_attempts": True},
    {"max_attempts": 2}, {"stable_for": 10}, {"timeout": float("inf")}, {"retry_safe": "yes"}])
def test_invalid_step_limits_are_rejected(kwargs):
    with pytest.raises((ValueError, TypeError)):
        Step("fixture", lambda: None, lambda: Observation(Outcome.NOT_APPLIED, True), **kwargs)
