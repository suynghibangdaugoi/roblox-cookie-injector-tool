"""Roblox cookie validation, backup, SharedPreferences injection, and verification."""

import json
import os
import re
import shlex
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from xml.sax.saxutils import escape as xml_escape

from .logger import get_logger
from .shell_utils import am_force_stop, run_cmd

log = get_logger("injector")

COOKIE_MARKER = "_|WARNING:-DO-NOT-SHARE-THIS."


def normalize_and_validate_cookie(raw_cookie: str) -> Tuple[bool, str, str]:
    """
    Validate and normalize a Roblox .ROBLOSECURITY cookie.

    Accepts either raw `_|WARNING:...` or `ROBLOSECURITY=_|WARNING:...` / `.ROBLOSECURITY=...`.
    Returns:
        (is_valid, cleaned_cookie, error_message)
    """
    cookie = raw_cookie.strip().strip('"').strip("'")
    if not cookie:
        return False, "", "Cookie rỗng."

    has_warning = "_|WARNING" in cookie
    has_key_prefix = "ROBLOSECURITY=" in cookie.upper()

    if not has_warning and not has_key_prefix:
        return (
            False,
            "",
            "Định dạng cookie không hợp lệ (phải chứa `_|WARNING` hoặc `ROBLOSECURITY=`).",
        )

    # Strip optional prefix like `.ROBLOSECURITY=` or `ROBLOSECURITY=`
    match = re.match(r"^\.?ROBLOSECURITY\s*=\s*(.+)$", cookie, flags=re.IGNORECASE)
    if match:
        cookie = match.group(1).strip().rstrip(";")

    if len(cookie) < 50:
        return False, "", "Cookie quá ngắn, vui lòng kiểm tra lại."

    return True, cookie, ""


def load_cookie_from_file(file_path: str) -> Tuple[bool, str, str]:
    """Read and validate cookie from a text file."""
    if not os.path.exists(file_path):
        return False, "", f"Không tìm thấy file cookie: {file_path}"
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read().strip()
        return normalize_and_validate_cookie(content)
    except Exception as exc:
        return False, "", f"Không thể đọc file cookie: {exc}"


def load_cookie_targets(targets_path: str = "cookie_targets.json") -> Dict:
    """Load per-package SharedPreferences mapping from cookie_targets.json."""
    if not os.path.exists(targets_path):
        log.warning(f"Không tìm thấy {targets_path}, dùng pattern mặc định.")
        return {"default_patterns": [], "packages": {}}
    try:
        with open(targets_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        log.error(f"Lỗi đọc {targets_path}: {exc}")
        return {"default_patterns": [], "packages": {}}


def _list_remote_prefs(package_name: str) -> List[str]:
    """List XML files inside /data/data/<package>/shared_prefs/ using root."""
    prefs_dir = f"/data/data/{package_name}/shared_prefs"
    res = run_cmd(f"ls -1 {shlex.quote(prefs_dir)} 2>/dev/null", as_root=True, timeout=10)
    if not res.ok or not res.stdout.strip():
        return []
    return [line.strip() for line in res.stdout.splitlines() if line.strip().endswith(".xml")]


def resolve_target_pref(
    package_name: str,
    targets_cfg: Dict,
) -> Tuple[str, str]:
    """
    Determine (pref_file_name, pref_key) for a given package.

    Checks:
    1. Exact match in cookie_targets.json -> packages[package_name]
    2. Existing files in /data/data/<pkg>/shared_prefs/ matching default_patterns
    3. Fallback to `com.roblox.client.v2.playerprefs.xml` & `ROBLOSECURITY`
    """
    pkg_map = targets_cfg.get("packages", {})
    if package_name in pkg_map:
        entry = pkg_map[package_name]
        return entry.get("pref_file", f"{package_name}_preferences.xml"), entry.get(
            "key", "ROBLOSECURITY"
        )

    existing_files = _list_remote_prefs(package_name)
    for pattern in targets_cfg.get("default_patterns", []):
        pfile = pattern.get("pref_file", "")
        keys = pattern.get("keys", ["ROBLOSECURITY"])
        if pfile in existing_files:
            return pfile, keys[0]

    # Check common clone naming: <package>_preferences.xml
    pkg_pref = f"{package_name}_preferences.xml"
    if pkg_pref in existing_files:
        return pkg_pref, "ROBLOSECURITY"

    if "com.roblox.client.v2.playerprefs.xml" in existing_files:
        return "com.roblox.client.v2.playerprefs.xml", "ROBLOSECURITY"

    if "RobloxPlayer.xml" in existing_files:
        return "RobloxPlayer.xml", "ROBLOSECURITY"

    # Default creation target
    return "com.roblox.client.v2.playerprefs.xml", "ROBLOSECURITY"


def backup_package_prefs(
    package_name: str,
    backups_dir: str = "backups",
) -> Optional[str]:
    """
    Backup /data/data/<package>/shared_prefs/ to backups/<package>/<timestamp>/.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    local_backup_dir = os.path.join(backups_dir, package_name, timestamp)
    os.makedirs(local_backup_dir, exist_ok=True)

    remote_prefs = f"/data/data/{package_name}/shared_prefs"
    res = run_cmd(
        f"ls -A {shlex.quote(remote_prefs)} 2>/dev/null",
        as_root=True,
        timeout=10,
    )
    if not res.ok or not res.stdout.strip():
        log.warning(f"Chưa có shared_prefs để backup cho {package_name} (app có thể chưa mở lần nào).")
        return None

    tar_tmp = f"/data/local/tmp/rci_bak_{package_name}_{timestamp}.tar"
    pack_res = run_cmd(
        f"tar -cf {shlex.quote(tar_tmp)} -C {shlex.quote(remote_prefs)} .",
        as_root=True,
        timeout=30,
    )
    if pack_res.ok:
        local_tar = os.path.join(local_backup_dir, "shared_prefs.tar")
        cp_res = run_cmd(
            f"cp {shlex.quote(tar_tmp)} {shlex.quote(local_tar)} && rm -f {shlex.quote(tar_tmp)}",
            as_root=True,
            timeout=20,
        )
        if cp_res.ok:
            log.info(f"Đã backup shared_prefs của {package_name} -> {local_tar}")
            return local_tar

    # Fallback: copy individual xml files
    files = _list_remote_prefs(package_name)
    for fname in files:
        remote_f = f"{remote_prefs}/{fname}"
        local_f = os.path.join(local_backup_dir, fname)
        cat_res = run_cmd(f"cat {shlex.quote(remote_f)}", as_root=True, timeout=15)
        if cat_res.ok:
            with open(local_f, "w", encoding="utf-8") as wf:
                wf.write(cat_res.stdout)

    log.info(f"Đã backup {len(files)} file XML của {package_name} -> {local_backup_dir}")
    return local_backup_dir


def _build_or_update_prefs_xml(existing_xml: str, key: str, value: str) -> str:
    """Insert or update `<string name="key">value</string>` inside Android SharedPreferences XML."""
    if not existing_xml.strip():
        escaped_val = xml_escape(value)
        return (
            "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n"
            "<map>\n"
            f'    <string name="{xml_escape(key)}">{escaped_val}</string>\n'
            "</map>\n"
        )

    try:
        root = ET.fromstring(existing_xml)
        updated = False
        for child in root.findall("string"):
            if child.get("name") == key:
                child.text = value
                updated = True
                break
        if not updated:
            elem = ET.SubElement(root, "string", {"name": key})
            elem.text = value
        xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        return xml_bytes.decode("utf-8") + "\n"
    except ET.ParseError:
        log.warning("XML cũ bị lỗi parse, tạo mới file SharedPreferences.")
        escaped_val = xml_escape(value)
        return (
            "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n"
            "<map>\n"
            f'    <string name="{xml_escape(key)}">{escaped_val}</string>\n'
            "</map>\n"
        )


def _verify_injected_xml(remote_xml_path: str, key: str, expected_cookie: str) -> bool:
    """Read back remote SharedPreferences XML and verify the injected cookie."""
    res = run_cmd(f"cat {shlex.quote(remote_xml_path)}", as_root=True, timeout=15)
    if not res.ok:
        return False
    try:
        root = ET.fromstring(res.stdout)
        for child in root.findall("string"):
            if child.get("name") == key and (child.text or "") == expected_cookie:
                return True
    except ET.ParseError:
        return expected_cookie in res.stdout
    return False


def inject_cookie_to_package(
    package_name: str,
    cookie: str,
    targets_cfg: Dict,
    backups_dir: str = "backups",
) -> Tuple[bool, str]:
    """
    Inject Roblox cookie into a single package's SharedPreferences with backup & verify.
    """
    is_valid, clean_cookie, err = normalize_and_validate_cookie(cookie)
    if not is_valid:
        return False, err

    # Stop app before modifying SharedPreferences
    am_force_stop(package_name)

    # Backup first
    backup_package_prefs(package_name, backups_dir=backups_dir)

    pref_file, pref_key = resolve_target_pref(package_name, targets_cfg)
    data_dir = f"/data/data/{package_name}"
    prefs_dir = f"{data_dir}/shared_prefs"
    remote_xml_path = f"{prefs_dir}/{pref_file}"

    # Detect package UID:GID from /data/data/<pkg>
    stat_res = run_cmd(
        f"stat -c '%u:%g' {shlex.quote(data_dir)} 2>/dev/null",
        as_root=True,
        timeout=10,
    )
    uid_gid = stat_res.stdout.strip() if stat_res.ok and ":" in stat_res.stdout else ""

    # Ensure shared_prefs directory exists
    run_cmd(f"mkdir -p {shlex.quote(prefs_dir)}", as_root=True, timeout=10)
    if uid_gid:
        run_cmd(f"chown {uid_gid} {shlex.quote(prefs_dir)}", as_root=True, timeout=10)
    run_cmd(f"chmod 771 {shlex.quote(prefs_dir)}", as_root=True, timeout=10)

    # Read existing XML if any
    cat_res = run_cmd(f"cat {shlex.quote(remote_xml_path)} 2>/dev/null", as_root=True, timeout=15)
    existing_xml = cat_res.stdout if cat_res.ok else ""

    new_xml = _build_or_update_prefs_xml(existing_xml, pref_key, clean_cookie)

    # Write via temp file and copy with root
    tmp_fd, tmp_local = tempfile.mkstemp(prefix="rci_pref_", suffix=".xml")
    os.close(tmp_fd)
    try:
        with open(tmp_local, "w", encoding="utf-8") as wf:
            wf.write(new_xml)

        cp_cmd = f"cp {shlex.quote(tmp_local)} {shlex.quote(remote_xml_path)}"
        cp_res = run_cmd(cp_cmd, as_root=True, timeout=15)
        if not cp_res.ok:
            return False, f"Không thể ghi file {remote_xml_path}: {cp_res.stderr.strip()}"

        if uid_gid:
            run_cmd(f"chown {uid_gid} {shlex.quote(remote_xml_path)}", as_root=True, timeout=10)
        run_cmd(f"chmod 660 {shlex.quote(remote_xml_path)}", as_root=True, timeout=10)
    finally:
        if os.path.exists(tmp_local):
            os.remove(tmp_local)

    # Verify
    if _verify_injected_xml(remote_xml_path, pref_key, clean_cookie):
        msg = f"[{package_name}] Inject + Verify thành công ({pref_file} -> {pref_key})"
        log.info(msg)
        return True, msg

    msg = f"[{package_name}] Đã ghi nhưng Verify thất bại tại {remote_xml_path}"
    log.error(msg)
    return False, msg


def inject_cookie_batch(
    packages: List[str],
    cookie: str,
    targets_cfg: Dict,
    backups_dir: str = "backups",
) -> Dict[str, Tuple[bool, str]]:
    """Inject cookie into multiple packages sequentially."""
    results: Dict[str, Tuple[bool, str]] = {}
    for pkg in packages:
        ok, msg = inject_cookie_to_package(pkg, cookie, targets_cfg, backups_dir=backups_dir)
        results[pkg] = (ok, msg)
    return results
