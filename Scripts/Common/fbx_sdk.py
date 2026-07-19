"""Locates a Python interpreter that has the Autodesk FBX Python SDK installed
(`import fbx` works) and caches the result in sdk_config.json next to this file.

This module never imports `fbx` itself - it only shells out to candidate
interpreters to test them - so it can run under ANY Python install, even one
that doesn't have the SDK.

Run directly to check/refresh the cache:
    python Scripts\\Common\\fbx_sdk.py [--recheck]
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

CONFIG_PATH = Path(__file__).with_name("sdk_config.json")

_PROBE_CODE = "import fbx; m = fbx.FbxManager.Create(); m.Destroy()"
_PY_LAUNCHER_PATH_RE = re.compile(r"[A-Za-z]:\\.*?python\.exe", re.IGNORECASE)


def _test_python(python_exe: str) -> bool:
    try:
        result = subprocess.run(
            [python_exe, "-c", _PROBE_CODE],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _candidate_pythons():
    seen = set()

    def offer(path):
        if path and path not in seen:
            seen.add(path)
            return True
        return False

    if offer(sys.executable):
        yield sys.executable

    for name in ("python", "python3", "py"):
        found = shutil.which(name)
        if offer(found):
            yield found

    try:
        result = subprocess.run(
            ["py", "-0p"], capture_output=True, text=True, timeout=10
        )
        for line in result.stdout.splitlines():
            match = _PY_LAUNCHER_PATH_RE.search(line)
            if match and offer(match.group(0)):
                yield match.group(0)
    except (OSError, subprocess.SubprocessError):
        pass


def _read_cache() -> dict:
    if not CONFIG_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_PATH.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def _write_cache(python_path: str) -> None:
    CONFIG_PATH.write_text(
        json.dumps(
            {
                "python_path": python_path,
                "note": (
                    "Auto-detected/cached by Scripts/Common/fbx_sdk.py. "
                    "Delete this file (or run with --recheck) to force re-detection."
                ),
            },
            indent=2,
        )
    )


def find_python_with_fbx(force_recheck: bool = False) -> str:
    """Return a path to a python.exe that can `import fbx`, using the cache
    when possible. Raises RuntimeError if none can be found."""
    if not force_recheck:
        cached_path = _read_cache().get("python_path")
        if cached_path and Path(cached_path).exists() and _test_python(cached_path):
            return cached_path

    for candidate in _candidate_pythons():
        if _test_python(candidate):
            _write_cache(candidate)
            return candidate

    raise RuntimeError(
        "Could not find a Python interpreter with the Autodesk FBX Python SDK "
        "installed ('import fbx' failed everywhere tried). Install the SDK's "
        "Python bindings for one of your Python installs, or set 'python_path' "
        f"manually in {CONFIG_PATH}."
    )


if __name__ == "__main__":
    resolved = find_python_with_fbx(force_recheck="--recheck" in sys.argv)
    print(f"FBX SDK available via: {resolved}")
    print(f"Cached at: {CONFIG_PATH}")
