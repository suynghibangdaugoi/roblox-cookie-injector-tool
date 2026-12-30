"""Shell and root execution wrappers for Termux / Android."""

import os
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .logger import get_logger

log = get_logger("shell")


@dataclass
class CmdResult:
    """Result of a shell command execution."""

    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def is_uid_zero() -> bool:
    """Check if current process is running as UID 0 (root)."""
    geteuid = getattr(os, "geteuid", None)
    if geteuid is None:
        return False
    return geteuid() == 0


def has_su_binary() -> bool:
    """Check if `su` binary exists in PATH or common Android locations."""
    if shutil.which("su"):
        return True
    common_paths = [
        "/system/bin/su",
        "/system/xbin/su",
        "/sbin/su",
        "/su/bin/su",
        "/data/adb/magisk/magisk",
    ]
    return any(os.path.exists(p) for p in common_paths)


def check_root(verify_su: bool = True) -> Tuple[bool, str]:
    """
    Verify root availability on Termux/Android.

    Returns:
        (is_root_available, message)
    """
    if is_uid_zero():
        return True, "Running directly as root (UID 0)."

    if not has_su_binary():
        return False, "Không tìm thấy binary `su` (thiết bị chưa root hoặc thiếu su trong PATH)."

    if not verify_su:
        return True, "Tìm thấy `su` binary."

    res = run_cmd("id", as_root=True, timeout=10)
    if res.ok and "uid=0" in res.stdout:
        return True, "Root khả dụng qua `su -c`."

    err = res.stderr.strip() or res.stdout.strip() or "Từ chối quyền root."
    return False, f"`su -c id` thất bại: {err}"


def run_cmd(
    cmd: str,
    as_root: bool = False,
    timeout: int = 120,
) -> CmdResult:
    """
    Execute a shell command, optionally via `su -c`.

    Args:
        cmd: Shell command string.
        as_root: Whether to execute with root privileges.
        timeout: Timeout in seconds.
    """
    if as_root and not is_uid_zero():
        exec_args = ["su", "-c", cmd]
        use_shell = False
    else:
        exec_args = cmd
        use_shell = True

    log.debug(f"EXEC (root={as_root}): {cmd}")
    try:
        proc = subprocess.run(
            exec_args,
            shell=use_shell,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            log.debug(
                f"CMD exit={proc.returncode} stderr={proc.stderr.strip()[:300]}"
            )
        return CmdResult(proc.returncode, proc.stdout, proc.stderr)
    except subprocess.TimeoutExpired:
        log.error(f"Command timeout after {timeout}s: {cmd}")
        return CmdResult(124, "", f"Timeout after {timeout}s")
    except FileNotFoundError as exc:
        log.error(f"Executable not found: {exc}")
        return CmdResult(127, "", str(exc))
    except Exception as exc:
        log.error(f"Unexpected shell error: {exc}")
        return CmdResult(1, "", str(exc))


def pm_list_packages(third_party_only: bool = True) -> List[str]:
    """List installed Android packages via `pm list packages`."""
    flag = "-3" if third_party_only else ""
    res = run_cmd(f"pm list packages {flag}".strip(), as_root=True, timeout=30)
    if not res.ok:
        log.error(f"pm list packages failed: {res.stderr.strip()}")
        return []
    packages: List[str] = []
    for line in res.stdout.splitlines():
        line = line.strip()
        if line.startswith("package:"):
            packages.append(line[len("package:"):].strip())
    return sorted(packages)


def get_resumed_activity() -> str:
    """Return raw output of resumed/top activity from dumpsys."""
    res = run_cmd(
        "dumpsys activity activities | grep -E 'mResumedActivity|topResumedActivity'",
        as_root=True,
        timeout=15,
    )
    if res.ok and res.stdout.strip():
        return res.stdout.strip()
    return ""


def am_force_stop(package_name: str) -> bool:
    """Force stop an Android package."""
    res = run_cmd(f"am force-stop {shlex.quote(package_name)}", as_root=True, timeout=15)
    return res.ok


def am_start_uri(uri: str, package_name: Optional[str] = None) -> CmdResult:
    """Launch an Android VIEW intent with a deep link URI."""
    pkg_arg = f" -p {shlex.quote(package_name)}" if package_name else ""
    cmd = (
        f"am start -a android.intent.action.VIEW "
        f"-d {shlex.quote(uri)}{pkg_arg}"
    )
    return run_cmd(cmd, as_root=True, timeout=20)


def am_start_package(package_name: str, activity: Optional[str] = None) -> CmdResult:
    """Launch an app either by explicit component or monkey launcher."""
    if activity:
        component = f"{package_name}/{activity}"
        cmd = f"am start -n {shlex.quote(component)}"
    else:
        cmd = f"monkey -p {shlex.quote(package_name)} -c android.intent.category.LAUNCHER 1"
    return run_cmd(cmd, as_root=True, timeout=20)
