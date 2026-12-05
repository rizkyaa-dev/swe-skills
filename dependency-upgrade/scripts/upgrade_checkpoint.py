"""Durable receipts for dependency work; never runs commands or restores files."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import uuid


class GuardError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise GuardError(message)


def digest_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def evidence(path):
    path = Path(path).resolve(strict=True)
    require(path.is_file() and path.stat().st_size > 0, "Evidence must be a nonempty file.")
    return {"path": str(path), "sha256": digest_file(path)}


def watched_path(root, relative):
    candidate = Path(relative)
    require(not candidate.is_absolute() and not candidate.drive and ".." not in candidate.parts,
            "Watched paths must be relative and stay inside the target root.")
    require(bool(candidate.parts), "An explicit file path is required.")
    current = root
    for part in candidate.parts:
        current = current / part
        require(not current.is_symlink() and not current.is_junction(),
                "Symlinks and junctions cannot be checkpointed.")
    require(current.resolve().is_relative_to(root), "Watched path escapes the root.")
    require(not current.exists() or current.is_file(), "Watch explicit files, not directories.")
    require(not candidate.name.lower().startswith(".env")
            and candidate.suffix.lower() not in {".pem", ".key", ".p12", ".pfx"}
            and candidate.name.lower() not in {"id_rsa", "id_ed25519"},
            "Do not checkpoint credential files.")
    return current


def subject(state):
    root = Path(state["root"])
    require(root.is_dir() and str(root.resolve()) == state["root"], "Target root identity changed.")
    files = {}
    for relative in state["watch"]:
        path = watched_path(root, relative)
        files[relative] = digest_file(path) if path.exists() else None
    context = evidence(state["context"])
    payload = {"root": state["root"], "files": files, "context": context}
    payload["digest"] = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return payload


def record(state, action, **fields):
    state["history"].append({"at": datetime.now(timezone.utc).isoformat(),
                             "action": action, **fields})


@contextmanager
def locked(directory):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise GuardError("Another checkpoint writer is active; do not duplicate the operation.") from error
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def save(path, state):
    fd, temporary = tempfile.mkstemp(prefix=".checkpoint-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def token(value):
    require(bool(re.fullmatch(r"[a-zA-Z0-9_.:-]{1,100}", value)),
            "Use a short operation/check key, never a command, token, or secret.")
    return value


def current_checks(state, current):
    for key in state["required"]:
        check = state["checks"].get(key)
        if not check or check["subject"] != current["digest"]:
            return False
        if evidence(check["evidence"]["path"]) != check["evidence"]:
            return False
    return True


def initialize(args, directory):
    root = Path(args.root).resolve(strict=True)
    require(root.is_dir(), "Target root must be a directory.")
    require(not directory.is_relative_to(root), "Keep checkpoints outside the target repository.")
    watch = sorted(set(args.watch))
    require(bool(watch), "Track affected manifests, lockfiles, and source files explicitly.")
    require(bool(args.require), "Define at least one meaningful required check before mutation.")
    state = {"schema": 1, "root": str(root), "watch": watch,
             "context": evidence(args.context)["path"], "recovery": evidence(args.recovery),
             "required": sorted({token(key) for key in args.require}), "active": None,
             "needs_reconcile": False, "checks": {}, "failures": {}, "history": [],
             "closed": False}
    state["head"] = subject(state)
    record(state, "prepared", recovery=state["recovery"], subject=state["head"])
    return state


def perform(state, args):
    command = args.command
    current = subject(state)
    changed = current["digest"] != state["head"]["digest"]
    if command == "status":
        return {"root": state["root"], "active": state["active"],
                "needs_reconcile": state["needs_reconcile"] or changed,
                "subject_changed": changed, "required": state["required"],
                "checks": state["checks"], "failures": state["failures"],
                "verified": (state["closed"] and not changed and not state["active"]
                             and current_checks(state, current)),
                "head": state["head"], "current": current}, False
    if command == "reconcile":
        receipt = evidence(args.evidence)
        if state["active"]:
            require(args.operation_id == state["active"]["id"],
                    "Identify the pending operation before reconciling it.")
            pending = state["active"]
            if pending["kind"] == "mutation" and "terminal" not in pending:
                state["failures"][pending["key"]] = state["failures"].get(pending["key"], 0) + 1
        if args.recovery:
            state["recovery"] = evidence(args.recovery)
        record(state, "reconciled", pending=state["active"], evidence=receipt,
               before=state["head"], after=current)
        state["active"] = None
        state["needs_reconcile"] = False
        state["head"] = current
        state["checks"] = {}
        state["closed"] = False
        return {"reconciled": True, "subject": current["digest"]}, True
    if command == "attach":
        require(state["active"] and state["active"]["id"] == args.operation_id,
                "No matching pending operation.")
        state["active"]["session"] = token(args.session)
        record(state, "session_attached", operation_id=args.operation_id, session=args.session)
        return {"attached": True}, True
    if command == "finish":
        active = state["active"]
        require(active and active["id"] == args.operation_id, "No matching pending operation.")
        require("terminal" not in active, "Operation already reported; reconcile before continuing.")
        receipt = evidence(args.evidence)
        success = args.exit_code == 0
        stable = current["digest"] == active["subject"]
        record(state, "finished", operation=active.copy(), exit_code=args.exit_code,
               evidence=receipt, after=current)
        state["head"] = current
        if active["kind"] == "mutation":
            state["checks"] = {}
            if not success:
                state["failures"][active["key"]] = state["failures"].get(active["key"], 0) + 1
        elif success and stable:
            state["checks"][active["key"]] = {"subject": current["digest"], "evidence": receipt}
        if not success or (active["kind"] == "check" and not stable):
            active["terminal"] = args.exit_code
            state["needs_reconcile"] = True
            return {"accepted": False, "needs_reconcile": True,
                    "reason": "Command failed or the checked subject changed; inspect before continuing."}, True
        state["active"] = None
        return {"accepted": True, "subject": current["digest"]}, True
    require(not state["active"], "A pending operation exists; inspect its session/result, never replay it.")
    require(not state["needs_reconcile"] and not changed,
            "Workspace or prior outcome requires reconciliation before more work.")
    if command == "extend":
        require(args.watch or args.require, "Supply new watched files or required checks.")
        receipt = evidence(args.evidence)
        state["watch"] = sorted(set(state["watch"] + (args.watch or [])))
        state["required"] = sorted(set(state["required"] + [token(key) for key in (args.require or [])]))
        state["recovery"] = evidence(args.recovery)
        state["head"] = subject(state)
        state["checks"] = {}
        state["closed"] = False
        record(state, "extended", evidence=receipt, recovery=state["recovery"], subject=state["head"])
        return {"extended": True, "subject": state["head"]["digest"]}, True
    if command == "start":
        key = token(args.key)
        if args.kind == "mutation":
            require(evidence(state["recovery"]["path"]) == state["recovery"],
                    "The recovery record changed or disappeared; reconcile recovery readiness first.")
            require(state["failures"].get(key, 0) < 3,
                    "Three failures for this mutation path. Choose an evidence-supported alternative or report its blocker.")
            if state["failures"].get(key, 0):
                require(args.evidence, "A retry needs fresh evidence explaining the changed precondition.")
            state["checks"] = {}
        else:
            require(key in state["required"], "Check key is not in the required verification contract.")
            state["checks"].pop(key, None)
        state["closed"] = False
        operation = {"id": uuid.uuid4().hex, "kind": args.kind, "key": key,
                     "subject": current["digest"],
                     "evidence": evidence(args.evidence) if args.evidence else None}
        state["active"] = operation
        record(state, "started", operation=operation.copy())
        return operation, True
    if command == "close":
        missing = [key for key in state["required"]
                   if state["checks"].get(key, {}).get("subject") != current["digest"]]
        require(not missing, "Required checks lack current evidence: " + ", ".join(missing))
        require(current_checks(state, current), "Verification receipts changed; obtain current evidence.")
        receipt = evidence(args.evidence)
        state["closed"] = True
        record(state, "closed", subject=current["digest"], evidence=receipt)
        return {"checkpoint_verified": True, "subject": current["digest"],
                "scope": "Explicit watched files, supplied environment facts, and required check receipts only."}, True
    raise GuardError("Unknown checkpoint operation.")


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--root", required=True)
    init.add_argument("--watch", action="append", required=True)
    init.add_argument("--require", action="append", required=True)
    init.add_argument("--context", required=True)
    init.add_argument("--recovery", required=True)
    for name in ("status", "start", "attach", "finish", "reconcile", "extend", "close"):
        commands.add_parser(name)
    for sub in commands.choices.values():
        sub.add_argument("--state", required=True, help="Dedicated state directory outside the target repo.")
    start = commands.choices["start"]
    start.add_argument("--kind", choices=("mutation", "check"), required=True)
    start.add_argument("--key", required=True)
    start.add_argument("--evidence")
    for name in ("attach", "finish"):
        commands.choices[name].add_argument("--operation-id", required=True)
    commands.choices["attach"].add_argument("--session", required=True)
    commands.choices["finish"].add_argument("--exit-code", required=True, type=int)
    commands.choices["reconcile"].add_argument("--operation-id")
    commands.choices["reconcile"].add_argument("--recovery")
    commands.choices["extend"].add_argument("--watch", action="append")
    commands.choices["extend"].add_argument("--require", action="append")
    commands.choices["extend"].add_argument("--recovery", required=True)
    for name in ("finish", "reconcile", "extend", "close"):
        commands.choices[name].add_argument("--evidence", required=True)
    return cli


def main():
    args = parser().parse_args()
    directory = Path(args.state).resolve()
    try:
        if args.command == "init":
            root = Path(args.root).resolve(strict=True)
            require(not directory.is_relative_to(root), "Keep checkpoints outside the target repository.")
        with locked(directory):
            path = directory / "state.json"
            if args.command == "init":
                require(not path.exists(), "Checkpoint already exists; inspect and resume it instead of reinitializing.")
                state = initialize(args, directory)
                save(path, state)
                result = {"prepared": True, "state": str(path), "subject": state["head"]["digest"]}
            else:
                require(path.is_file(), "Checkpoint missing; do not assume a previous operation completed.")
                state = json.loads(path.read_text(encoding="utf-8"))
                require(state.get("schema") == 1, "Unsupported checkpoint schema.")
                result, modified = perform(state, args)
                if modified:
                    save(path, state)
        print(json.dumps(result))
        return 0 if result.get("accepted", True) else 1
    except (GuardError, OSError, ValueError, KeyError) as error:
        # Error messages contain metadata only; never dump evidence or watched file contents.
        print(json.dumps({"blocked": True, "reason": str(error)}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
