import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional


def get_adb_path() -> str:
    """Resolve bundled adb.exe in PyInstaller builds, falling back to PATH."""
    candidates: list[Path] = []

    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        candidates.extend([
            base / "platform-tools" / "adb.exe",
            base / "adb.exe",
            Path(sys.executable).parent / "platform-tools" / "adb.exe",
        ])

    repo_root = Path(__file__).resolve().parents[2]
    candidates.extend([
        repo_root / "build_assets" / "platform-tools" / "adb.exe",
        repo_root / "assets" / "platform-tools" / "adb.exe",
        repo_root / "platform-tools" / "adb.exe",
    ])

    for path in candidates:
        if path.exists():
            return str(path)

    found = shutil.which("adb")
    return found if found else "adb"


def _creation_flags() -> int:
    if os.name == "nt":
        return subprocess.CREATE_NO_WINDOW
    return 0


def run_adb_text(args: list[str], timeout: int = 10) -> str:
    adb = get_adb_path()
    proc = subprocess.run(
        [adb, *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=True,
        creationflags=_creation_flags(),
    )
    return proc.stdout.strip()


def run_adb_bytes(args: list[str], timeout: int = 15) -> bytes:
    adb = get_adb_path()
    proc = subprocess.run(
        [adb, *args],
        capture_output=True,
        timeout=timeout,
        check=True,
        creationflags=_creation_flags(),
    )
    return proc.stdout


def list_devices() -> list[tuple[str, str]]:
    """Return list of (serial, state) pairs."""
    out = run_adb_text(["devices"])
    devices: list[tuple[str, str]] = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            devices.append((parts[0], parts[1]))
    return devices


def get_screen_size(serial: str) -> tuple[int, int]:
    """Parse 'Physical size: 1080x2400' from wm size."""
    out = run_adb_text(["-s", serial, "shell", "wm", "size"])
    for line in out.splitlines():
        if "Physical size:" in line or "Override size:" in line:
            dims = line.split(":", 1)[1].strip().split("x")
            if len(dims) == 2:
                return int(dims[0]), int(dims[1])
    return 1080, 1920


def capture_png(serial: str) -> bytes:
    """Capture current phone screen as PNG bytes."""
    return run_adb_bytes(["-s", serial, "exec-out", "screencap", "-p"])


def tap(serial: str, x: int, y: int) -> None:
    run_adb_text(["-s", serial, "shell", "input", "tap", str(x), str(y)])


def swipe(serial: str, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 250) -> None:
    run_adb_text([
        "-s", serial, "shell", "input", "swipe",
        str(x1), str(y1), str(x2), str(y2), str(duration_ms),
    ])


def keyevent(serial: str, keycode: int) -> None:
    run_adb_text(["-s", serial, "shell", "input", "keyevent", str(keycode)])


def send_text(serial: str, text: str) -> None:
    """Send ASCII text via ADB input text (spaces encoded as %s)."""
    escaped = text.replace("\\", "\\\\").replace(" ", "%s").replace('"', '\\"')
    run_adb_text(["-s", serial, "shell", "input", "text", escaped])


def start_server_async(serial: Optional[str] = None) -> None:
    adb = get_adb_path()
    args = [adb]
    if serial:
        args.extend(["-s", serial])
    args.append("start-server")
    subprocess.Popen(
        args,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=_creation_flags(),
    )