"""Shared release-style version helpers for Bamfly CLI tools."""

from __future__ import annotations

import datetime as dt
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

FALLBACK_VERSION = "0.0.1"
UNKNOWN_VERSION_PART = "unknown"


@dataclass(frozen=True)
class VersionConfig:
    """Version source locations for one CLI application."""

    repo_root: Path
    base_version_file: Path | None = None
    fallback_version: str = FALLBACK_VERSION

    @property
    def resolved_base_version_file(self) -> Path:
        return self.base_version_file or self.repo_root / "deploy" / "version"


def is_bundle() -> bool:
    """Return True when running inside a PyInstaller frozen binary."""

    return bool(getattr(sys, "frozen", False))


def current_version(
    config: VersionConfig,
    *,
    strict: bool = False,
    package_root: Path | None = None,
    executable: Path | None = None,
) -> str:
    """Return the packaged VERSION value in bundle mode, otherwise source version."""

    if is_bundle():
        bundled = read_packaged_version(package_root=package_root, executable=executable)
        if bundled:
            return bundled
        if strict:
            raise RuntimeError("packaged VERSION file is missing")
    return source_version(config, strict=strict)


def source_version(config: VersionConfig, *, strict: bool = False) -> str:
    """Build ``<deploy/version>-<YYYYMMDD>-<branch>-<short-commit>`` from the repo."""

    base_version = read_base_version(path=config.resolved_base_version_file, fallback_version=config.fallback_version, strict=strict)
    branch = git_output(["rev-parse", "--abbrev-ref", "HEAD"], repo_root=config.repo_root, strict=strict)
    commit = git_output(["rev-parse", "--short=9", "HEAD"], repo_root=config.repo_root, strict=strict)
    return format_version(
        base_version=base_version,
        date_suffix=date_suffix(),
        branch=sanitize_version_part(branch or UNKNOWN_VERSION_PART),
        commit=sanitize_version_part(commit or UNKNOWN_VERSION_PART),
    )


def read_base_version(*, path: Path, fallback_version: str = FALLBACK_VERSION, strict: bool = True) -> str:
    if not path.exists():
        if strict:
            raise RuntimeError(f"{path} is missing")
        return fallback_version
    base_version = path.read_text(encoding="utf-8").strip()
    if not base_version:
        if strict:
            raise RuntimeError(f"{path} is empty")
        return fallback_version
    return base_version


def read_packaged_version(*, package_root: Path | None = None, executable: Path | None = None) -> str | None:
    executable_path = executable or Path(sys.executable)
    candidates = [
        executable_path.resolve().parent / "VERSION",
    ]
    if package_root is not None:
        candidates.append(package_root / "VERSION")

    for candidate in candidates:
        if candidate.exists():
            version = candidate.read_text(encoding="utf-8").splitlines()[0].strip()
            if version:
                return version
    return None


def format_version(*, base_version: str, date_suffix: str, branch: str, commit: str) -> str:
    return f"{base_version}-{date_suffix}-{branch}-{commit}"


def date_suffix() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y%m%d")


def sanitize_version_part(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip())
    cleaned = cleaned.strip("-")
    return cleaned or UNKNOWN_VERSION_PART


def git_output(args: list[str], *, repo_root: Path, strict: bool) -> str:
    try:
        return subprocess.check_output(["git", *args], cwd=repo_root, text=True, stderr=subprocess.DEVNULL).strip()
    except (subprocess.CalledProcessError, OSError) as ex:
        if strict:
            raise RuntimeError(f"git {' '.join(args)} failed") from ex
        return UNKNOWN_VERSION_PART
