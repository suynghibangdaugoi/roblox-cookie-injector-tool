"""APK and Split-APK (.apks/.xapk) installer using root `pm install`."""

import os
import re
import shlex
import shutil
import tempfile
import zipfile
from typing import List, Optional, Tuple

from .logger import get_logger
from .shell_utils import pm_list_packages, run_cmd

log = get_logger("installer")


def extract_package_name_from_apk(apk_path: str) -> Optional[str]:
    """Try to extract package name from an APK using `aapt` or `aapt2` if available."""
    for tool in ("aapt2", "aapt"):
        if shutil.which(tool):
            cmd = (
                f"{tool} dump badging {shlex.quote(apk_path)}"
                if tool == "aapt"
                else f"{tool} dump badging {shlex.quote(apk_path)}"
            )
            res = run_cmd(cmd, as_root=False, timeout=20)
            if res.ok:
                match = re.search(r"package:\s+name='([^']+)'", res.stdout)
                if match:
                    return match.group(1)
    return None


def _stage_to_local_tmp(file_path: str, tmp_dir: str = "/data/local/tmp/rci_tool") -> str:
    """
    Copy APK to /data/local/tmp so system `pm` daemon (system_server) can read it
    without Termux SELinux / scoped-storage permission errors.
    """
    run_cmd(f"mkdir -p {shlex.quote(tmp_dir)}", as_root=True, timeout=10)
    dest = os.path.join(tmp_dir, os.path.basename(file_path)).replace("\\", "/")
    res = run_cmd(
        f"cp {shlex.quote(file_path)} {shlex.quote(dest)} && chmod 644 {shlex.quote(dest)}",
        as_root=True,
        timeout=60,
    )
    if res.ok:
        return dest
    return file_path


def _cleanup_local_tmp(staged_path: str) -> None:
    if staged_path.startswith("/data/local/tmp/"):
        run_cmd(f"rm -f {shlex.quote(staged_path)}", as_root=True, timeout=10)


def install_single_apk(apk_path: str) -> Tuple[bool, Optional[str], str]:
    """
    Install a single .apk file via `pm install -r -d -g`.

    Returns:
        (success, installed_package_name, message)
    """
    if not os.path.exists(apk_path):
        return False, None, f"Không tìm thấy file APK: {apk_path}"

    before_pkgs = set(pm_list_packages(third_party_only=True))
    guessed_pkg = extract_package_name_from_apk(apk_path)

    staged = _stage_to_local_tmp(apk_path)
    try:
        log.info(f"Đang cài đặt APK: {os.path.basename(apk_path)} ...")
        res = run_cmd(
            f"pm install -r -d -g {shlex.quote(staged)}",
            as_root=True,
            timeout=180,
        )
        if not res.ok and "-g" in res.stderr:
            # Older Android versions may not support -g
            res = run_cmd(
                f"pm install -r -d {shlex.quote(staged)}",
                as_root=True,
                timeout=180,
            )

        output = (res.stdout + "\n" + res.stderr).strip()
        if not res.ok or "Success" not in output:
            # Fallback to adb install if available
            if shutil.which("adb"):
                log.warning("pm install thất bại, thử fallback sang `adb install`...")
                adb_res = run_cmd(
                    f"adb install -r -d {shlex.quote(apk_path)}",
                    as_root=False,
                    timeout=180,
                )
                if adb_res.ok and "Success" in adb_res.stdout:
                    output = adb_res.stdout.strip()
                else:
                    return False, guessed_pkg, f"Cài đặt thất bại: {output}"
            else:
                return False, guessed_pkg, f"Cài đặt thất bại: {output}"
    finally:
        _cleanup_local_tmp(staged)

    after_pkgs = set(pm_list_packages(third_party_only=True))
    new_pkgs = sorted(after_pkgs - before_pkgs)
    installed_pkg = guessed_pkg or (new_pkgs[0] if new_pkgs else None)

    if installed_pkg and installed_pkg in after_pkgs:
        log.info(f"Verify thành công package đã cài: {installed_pkg}")
    elif installed_pkg:
        log.warning(f"Không thấy {installed_pkg} trong `pm list packages -3`, vui lòng kiểm tra lại.")

    return True, installed_pkg, "Cài đặt thành công!"


def install_split_apk(bundle_path: str) -> Tuple[bool, Optional[str], str]:
    """
    Install split APK (.apks / .xapk) using `pm install-create`, `pm install-write`, `pm install-commit`.
    """
    if not os.path.exists(bundle_path):
        return False, None, f"Không tìm thấy file: {bundle_path}"

    before_pkgs = set(pm_list_packages(third_party_only=True))
    extract_dir = tempfile.mkdtemp(prefix="rci_split_")
    staged_files: List[str] = []

    try:
        with zipfile.ZipFile(bundle_path, "r") as zf:
            zf.extractall(extract_dir)

        apk_files: List[str] = []
        for root_dir, _, filenames in os.walk(extract_dir):
            for fname in sorted(filenames):
                if fname.lower().endswith(".apk"):
                    apk_files.append(os.path.join(root_dir, fname))

        if not apk_files:
            return False, None, "Không tìm thấy file .apk nào bên trong gói split APK."

        total_size = sum(os.path.getsize(p) for p in apk_files)
        create_res = run_cmd(
            f"pm install-create -r -d -g -S {total_size}",
            as_root=True,
            timeout=30,
        )
        session_match = re.search(r"\[(\d+)\]", create_res.stdout)
        if not create_res.ok or not session_match:
            return False, None, f"pm install-create thất bại: {create_res.stdout} {create_res.stderr}"

        session_id = session_match.group(1)
        log.info(f"Đã tạo install session [{session_id}] cho {len(apk_files)} split APKs.")

        for idx, apk in enumerate(apk_files):
            size = os.path.getsize(apk)
            staged = _stage_to_local_tmp(apk)
            staged_files.append(staged)
            split_name = f"{idx}_{os.path.basename(apk)}"
            write_res = run_cmd(
                f"pm install-write -S {size} {session_id} {shlex.quote(split_name)} {shlex.quote(staged)}",
                as_root=True,
                timeout=120,
            )
            if not write_res.ok:
                run_cmd(f"pm install-abandon {session_id}", as_root=True, timeout=15)
                return False, None, f"pm install-write thất bại ({split_name}): {write_res.stderr}"

        commit_res = run_cmd(f"pm install-commit {session_id}", as_root=True, timeout=120)
        output = (commit_res.stdout + "\n" + commit_res.stderr).strip()
        if not commit_res.ok or "Success" not in output:
            return False, None, f"pm install-commit thất bại: {output}"

        after_pkgs = set(pm_list_packages(third_party_only=True))
        new_pkgs = sorted(after_pkgs - before_pkgs)
        installed_pkg = new_pkgs[0] if new_pkgs else None
        log.info(f"Cài đặt split APK thành công! Package: {installed_pkg or 'Unknown'}")
        return True, installed_pkg, "Cài đặt split APK thành công!"
    except zipfile.BadZipFile:
        return False, None, "File .apks/.xapk không hợp lệ (lỗi giải nén ZIP)."
    finally:
        for sf in staged_files:
            _cleanup_local_tmp(sf)
        shutil.rmtree(extract_dir, ignore_errors=True)


def install_apk(file_path: str) -> Tuple[bool, Optional[str], str]:
    """Auto-detect .apk vs .apks/.xapk and install accordingly."""
    lower = file_path.lower()
    if lower.endswith((".apks", ".xapk")):
        return install_split_apk(file_path)
    return install_single_apk(file_path)
