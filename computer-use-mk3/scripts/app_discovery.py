"""Bounded, read-only discovery of local Win32 application launch specifications."""

from __future__ import annotations

import os
import math
import re
import time
import winreg
from dataclasses import dataclass, field
from pathlib import Path

import pywintypes
import win32api
from windows_backend import same_executable


def normalized_path(value: str) -> str:
    return str(Path(os.path.expandvars(value.strip().strip('"'))).resolve())


def _name(value: str) -> str:
    return " ".join(value.casefold().split())


def _app_name(value: str) -> str:
    return value[:-4] if value.casefold().endswith(".exe") else value


def _identity_matches(query: str, executable: str, metadata: dict) -> bool:
    if _name(Path(executable).stem) == _name(_app_name(query)):
        return True
    words = re.findall(r"\w+", _name(_app_name(query)))
    for value in metadata.values():
        product_words = re.findall(r"\w+", _name(value))
        if words and any(product_words[i:i + len(words)] == words
                         for i in range(len(product_words) - len(words) + 1)):
            return True
    return False


def _version_info(executable: str) -> dict:
    result = {}
    try:
        translations = win32api.GetFileVersionInfo(executable, "\\VarFileInfo\\Translation")
    except (pywintypes.error, OSError):
        return result
    if not translations:
        return result
    for language, codepage in translations:
        for key in ("ProductName", "FileDescription"):
            try:
                value = win32api.GetFileVersionInfo(
                    executable, f"\\StringFileInfo\\{language:04x}{codepage:04x}\\{key}")
                if isinstance(value, str) and value:
                    result[key] = value
            except (pywintypes.error, OSError):
                continue
    return result


@dataclass
class AppCandidate:
    display_name: str
    exe_path: str | None
    sources: list[str]
    arguments: str = ""
    working_directory: str | None = None
    environment_path: str = ""
    validation: str = "valid"
    reason: str | None = None
    metadata: dict = field(default_factory=dict)
    exact_name: bool = True

    def public(self) -> dict:
        # Shortcut arguments can contain tokens; keep the launch specification internal.
        return {"display_name": self.display_name, "exe_path": self.exe_path,
                "sources": self.sources, "arguments_present": bool(self.arguments),
                "working_directory": self.working_directory,
                "validation": self.validation, "reason": self.reason,
                "metadata": self.metadata, "exact_name": self.exact_name}


def validate_candidate(query: str, candidate: AppCandidate, *, explicit: bool = False) -> AppCandidate:
    if not candidate.exe_path:
        candidate.validation, candidate.reason = "unsupported", "Shortcut has no filesystem executable target"
        return candidate
    if not isinstance(candidate.exe_path, str) or not isinstance(candidate.arguments, str) or \
            not isinstance(candidate.environment_path, str):
        candidate.validation, candidate.reason = "unsupported", "Launch specification contains invalid value types"
        return candidate
    if candidate.working_directory is not None and not isinstance(candidate.working_directory, str):
        candidate.validation, candidate.reason = "unsupported", "Invalid working directory value"
        return candidate
    raw = os.path.expandvars(candidate.exe_path.strip().strip('"'))
    if not Path(raw).is_absolute() or Path(raw).suffix.casefold() != ".exe":
        candidate.validation, candidate.reason = "unsupported", "Only absolute local Win32 .exe targets are supported"
        return candidate
    if (raw.startswith("\\\\") or raw.startswith("//")) and not re.match(r"^\\\\\?\\[a-zA-Z]:\\", raw):
        candidate.validation, candidate.reason = "unsupported", "Network executables are outside local app discovery"
        return candidate
    try:
        candidate.exe_path = normalized_path(raw)
    except OSError:
        candidate.validation, candidate.reason = "unsupported", "Executable path could not be normalized"
        return candidate
    if not Path(candidate.exe_path).is_file():
        candidate.validation, candidate.reason = "not_found", "Executable does not exist"
        return candidate
    candidate.metadata = _version_info(candidate.exe_path)
    if not explicit and not _identity_matches(query, candidate.exe_path, candidate.metadata):
        candidate.validation, candidate.reason = "identity_mismatch", "Application name conflicts with executable/product metadata"
        return candidate
    if candidate.working_directory:
        candidate.working_directory = normalized_path(candidate.working_directory)
        if not Path(candidate.working_directory).is_dir():
            candidate.validation, candidate.reason = "not_found", "Shortcut working directory does not exist"
            return candidate
    candidate.working_directory = candidate.working_directory or str(Path(candidate.exe_path).parent)
    candidate.validation, candidate.reason = "valid", None
    return candidate


def _shortcut(path: Path) -> AppCandidate:
    import pythoncom
    from win32com.shell import shell
    pythoncom.CoInitialize()
    try:
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                         shell.IID_IShellLink)
        link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
        # Read the stored target only; Resolve can trigger UI, mutation or volume-wide searches.
        return AppCandidate(path.stem, link.GetPath(shell.SLGP_RAWPATH)[0] or None, [str(path)],
                            arguments=link.GetArguments(), working_directory=link.GetWorkingDirectory() or None)
    finally:
        pythoncom.CoUninitialize()


class DiscoveryLimit(RuntimeError):
    pass


@dataclass
class _Budget:
    deadline: float
    limit: int = 5000
    scanned: int = 0

    def check(self) -> None:
        self.scanned += 1
        if self.scanned > self.limit or time.monotonic() >= self.deadline:
            raise DiscoveryLimit("Discovery time/item limit reached; results are incomplete")


def _shortcut_roots(diagnostics: list[str]) -> list[tuple[Path, bool]]:
    from win32com.shell import shell
    roots = []
    for label in ("FOLDERID_Programs", "FOLDERID_CommonPrograms", "FOLDERID_Desktop", "FOLDERID_PublicDesktop"):
        try:
            root = Path(shell.SHGetKnownFolderPath(getattr(shell, label), 0, None))
            recursive = "Programs" in label
            if root.is_dir() and (root, recursive) not in roots:
                roots.append((root, recursive))
        except (pywintypes.error, OSError) as exc:
            diagnostics.append(f"Cannot read {label}: {exc}")
    return roots


def _shortcuts(query: str, budget: _Budget, diagnostics: list[str]):
    def onerror(error):
        diagnostics.append(f"Shortcut enumeration incomplete: {error}")

    for root, recursive in _shortcut_roots(diagnostics):
        for folder, directories, files in os.walk(root, followlinks=False, onerror=onerror):
            budget.check()
            # Do not traverse junctions/symlinks outside the explicitly selected roots.
            directories[:] = sorted(name for name in directories
                                    if recursive and not Path(folder, name).is_symlink()
                                    and not Path(folder, name).is_junction())
            for filename in sorted(files):
                budget.check()
                path = Path(folder, filename)
                if path.suffix.casefold() != ".lnk" or _name(_app_name(query)) not in _name(path.stem):
                    continue
                try:
                    candidate = _shortcut(path)
                    candidate.exact_name = _name(path.stem) == _name(_app_name(query))
                    yield candidate
                except (pywintypes.error, OSError) as exc:
                    diagnostics.append(f"Cannot read matching shortcut {path}: {type(exc).__name__}")
                    yield AppCandidate(path.stem, None, [str(path)], validation="unreadable", reason=str(exc),
                                       exact_name=_name(path.stem) == _name(_app_name(query)))


def _registry(query: str, budget: _Budget, diagnostics: list[str]):
    base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
    for hive_name, hive in (("HKCU", winreg.HKEY_CURRENT_USER), ("HKLM", winreg.HKEY_LOCAL_MACHINE)):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, base, 0, winreg.KEY_READ | view) as parent:
                    count = winreg.QueryInfoKey(parent)[0]
                    for index in range(count):
                        budget.check()
                        key_name = winreg.EnumKey(parent, index)
                        if _name(Path(key_name).stem) != _name(_app_name(query)):
                            continue
                        try:
                            with winreg.OpenKey(parent, key_name) as key:
                                target = winreg.QueryValueEx(key, "")[0]
                                try:
                                    environment_path = winreg.QueryValueEx(key, "Path")[0]
                                except FileNotFoundError:
                                    environment_path = ""
                        except FileNotFoundError:
                            continue
                        except OSError as exc:
                            diagnostics.append(
                                f"App Paths key unreadable ({hive_name}\\{base}\\{key_name}, view {view}): {exc}"
                            )
                            continue
                        yield AppCandidate(Path(key_name).stem, target,
                                           [f"{hive_name}\\{base}\\{key_name} (view {view})"],
                                           environment_path=environment_path)
            except FileNotFoundError:
                continue
            except OSError as exc:
                diagnostics.append(f"App Paths enumeration incomplete ({hive_name}, view {view}): {exc}")


def _path_candidates(query: str, budget: _Budget):
    filename = query if query.casefold().endswith(".exe") else f"{query}.exe"
    for folder in os.get_exec_path():
        budget.check()
        if folder and Path(folder).is_absolute():
            target = Path(folder, filename)
            if target.is_file():
                yield AppCandidate(query, str(target), ["PATH"])
    # Bounded portable/install hints. A hint is validated, never assumed to be an installation.
    stem = _app_name(query)
    roots = [Path(os.environ.get("SystemDrive", "C:")) / "\\"]
    roots.extend(Path(value) for key in ("ProgramFiles", "ProgramFiles(x86)")
                 if (value := os.environ.get(key)))
    if value := os.environ.get("LOCALAPPDATA"):
        roots.append(Path(value, "Programs"))
    for root in roots:
        budget.check()
        target = root / stem / filename
        if target.is_file():
            yield AppCandidate(query, str(target), ["bounded install-path hint"])


def _deduplicate(candidates: list[AppCandidate]) -> list[AppCandidate]:
    result = {}
    for candidate in candidates:
        path_key = os.path.normcase(candidate.exe_path or "")
        if candidate.exe_path and Path(candidate.exe_path).is_file():
            try:
                stat = os.stat(candidate.exe_path)
                path_key = (stat.st_dev, stat.st_ino) if stat.st_ino else path_key
            except OSError:
                candidate.validation, candidate.reason = "not_found", "Executable changed/disappeared during discovery"
        key = (path_key, candidate.arguments, os.path.normcase(candidate.working_directory or ""),
               candidate.environment_path, candidate.validation, candidate.exact_name)
        # Keep broken shortcuts separate so diagnostics retain their individual identity.
        if not candidate.exe_path:
            key += (tuple(candidate.sources),)
        if key in result:
            result[key].sources.extend(source for source in candidate.sources if source not in result[key].sources)
        else:
            result[key] = candidate
    return list(result.values())


def find_apps(name: str, *, timeout: float = 5.0) -> dict:
    query = name.strip()
    if not query or any(char in query for char in '\\/:\x00<>"|?*') or query in (".", ".."):
        raise ValueError("Supply an application name; use launch --exe for an explicit path")
    if not math.isfinite(timeout) or not 0 < timeout <= 30:
        raise ValueError("Discovery timeout must be finite and between zero and 30 seconds")
    diagnostics, candidates = [], []
    budget = _Budget(time.monotonic() + timeout)
    try:
        for provider in (_shortcuts, _registry):
            for candidate in provider(query, budget, diagnostics):
                if candidate.validation != "unreadable":
                    validate_candidate(query, candidate)
                candidates.append(candidate)
        for candidate in _path_candidates(query, budget):
            candidates.append(validate_candidate(query, candidate))
    except DiscoveryLimit as exc:
        diagnostics.append(str(exc))
    candidates = _deduplicate(candidates)
    valid = [candidate for candidate in candidates if candidate.validation == "valid" and candidate.exact_name]
    status = "incomplete" if diagnostics else "ambiguous" if len(valid) > 1 else "found" if valid else "not_found"
    return {"status": status, "query": query, "candidates": candidates,
            "coverage_complete": not diagnostics, "diagnostics": diagnostics, "scanned": budget.scanned}


def public_discovery(result: dict) -> dict:
    return {**result, "candidates": [candidate.public() for candidate in result["candidates"]]}
