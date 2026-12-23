"""Compare the active toolchain with the versions used by CI and Docker."""

import re
import subprocess
import sys
import sysconfig
import tomllib
from pathlib import Path


def main() -> None:
    """Report all mismatches so they can be corrected together."""
    pins = dict(line.split() for line in Path(".tool-versions").read_text().splitlines())
    python = Path(".python-version").read_text().strip()
    project = tomllib.loads(Path("pyproject.toml").read_text())["project"]
    docker = Path("Dockerfile").read_text().splitlines()
    checks = [
        ("Python", ".".join(map(str, sys.version_info[:2])), python),
        ("requires-python", project["requires-python"], f"=={python}.*"),
        ("implementation", sys.implementation.name, "cpython"),
        ("release", sys.version_info.releaselevel, "final"),
        ("free-threaded", bool(sysconfig.get_config_var("Py_GIL_DISABLED")), False),
        ("Docker Python", f"FROM python:{python}-slim AS base" in docker, True),
        ("Docker uv", f"FROM ghcr.io/astral-sh/uv:{pins['uv']} AS uv" in docker, True),
    ]
    for tool in ("uv", "task"):
        output = subprocess.check_output([tool, "--version"], text=True)
        version = re.search(r"\d+\.\d+\.\d+", output)
        checks.append((tool, version[0] if version else output.strip(), pins[tool]))

    errors = [
        f"{name}: expected {expected}, found {actual}"
        for name, actual, expected in checks
        if actual != expected
    ]
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    main()
