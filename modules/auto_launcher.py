"""Auto-launcher and crash watchdog for Roblox & clone packages."""

import shlex
import time
import uuid
from typing import Dict, List, Optional

from rich.console import Console

from .logger import get_logger
from .shell_utils import (
    am_start_package,
    am_start_uri,
    get_resumed_activity,
    run_cmd,
)

log = get_logger("launcher")
console = Console()


def build_roblox_deeplink(place_id: str, game_instance_id: Optional[str] = None) -> str:
    """
    Build Roblox deep link URI for joining a Place ID (e.g. Blox Fruits: 2753915549).
    """
    instance_uuid = game_instance_id or str(uuid.uuid4())
    return f"roblox://placeId={place_id}&gameInstanceId={instance_uuid}"


def launch_and_enter_game(
    package_name: str,
    place_id: str,
    game_instance_id: Optional[str] = None,
    wait_after_launch: float = 4.0,
) -> bool:
    """
    Launch target Roblox package and fire deep link intent to join the specified Place ID.
    """
    log.info(f"Đang mở app: {package_name} ...")
    res_app = am_start_package(package_name)
    if not res_app.ok:
        log.warning(f"Mở app qua launcher gặp cảnh báo: {res_app.stderr.strip()}")

    time.sleep(wait_after_launch)

    deeplink = build_roblox_deeplink(place_id, game_instance_id)
    log.info(f"Gửi deep link vào game PlaceID={place_id} cho {package_name}: {deeplink}")
    res_uri = am_start_uri(deeplink, package_name=package_name)
    if not res_uri.ok:
        log.error(f"Gửi deep link thất bại cho {package_name}: {res_uri.stderr.strip()}")
        return False

    return True


def is_package_running(package_name: str) -> bool:
    """Check if package process is alive via `pidof`."""
    res = run_cmd(f"pidof {shlex.quote(package_name)}", as_root=True, timeout=5)
    return res.ok and bool(res.stdout.strip())


def run_watchdog(
    packages: List[str],
    place_id: str,
    poll_interval: float = 2.0,
    relaunch_cooldown: float = 10.0,
) -> None:
    """
    Launch all selected packages and monitor them continuously.

    Uses `dumpsys activity activities | grep -E 'mResumedActivity|topResumedActivity'`
    every `poll_interval` seconds (plus `pidof` for multi-instance checks).
    Relaunches and re-enters game automatically if an app crashes/closes.
    """
    if not packages:
        log.warning("Không có package nào để auto-launch.")
        return

    console.print(
        f"[bold cyan]Bắt đầu Auto-Launch + Watchdog[/bold cyan] "
        f"(Place ID: [green]{place_id}[/green], Poll: {poll_interval}s). "
        f"Nhấn [bold yellow]Ctrl+C[/bold yellow] để dừng."
    )

    last_launch: Dict[str, float] = {}
    for pkg in packages:
        launch_and_enter_game(pkg, place_id)
        last_launch[pkg] = time.time()

    single_mode = len(packages) == 1

    try:
        while True:
            time.sleep(poll_interval)
            now = time.time()
            resumed_out = get_resumed_activity()

            for pkg in packages:
                if single_mode:
                    # Single app: check foreground resumed activity
                    is_alive = pkg in resumed_out
                else:
                    # Multi-app: check process alive (and foreground if available)
                    is_alive = is_package_running(pkg) or (pkg in resumed_out)

                if not is_alive:
                    elapsed = now - last_launch.get(pkg, 0.0)
                    if elapsed < relaunch_cooldown:
                        continue

                    log.warning(
                        f"Phát hiện {pkg} bị văng/crash (không thấy trong resumed/pidof). "
                        f"Đang relaunch & vào lại game..."
                    )
                    launch_and_enter_game(pkg, place_id)
                    last_launch[pkg] = time.time()
    except KeyboardInterrupt:
        console.print("\n[yellow]Đã dừng Watchdog theo yêu cầu người dùng.[/yellow]")
        log.info("Watchdog stopped by user (Ctrl+C).")
