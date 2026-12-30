#!/usr/bin/env python3
"""Entry point for roblox-cookie-injector-tool CLI."""

import json
import os
import sys

import questionary
from rich.console import Console
from rich.panel import Panel

from modules.logger import get_logger, setup_logging
from modules.menu import run_main_menu
from modules.shell_utils import check_root

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
console = Console()


def load_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def print_banner() -> None:
    banner = (
        "[bold cyan]Roblox Cookie Injector Tool[/bold cyan]\n"
        "[dim]Termux Root CLI • APK Downloader & Installer • Batch Cookie Injector • Watchdog[/dim]"
    )
    console.print(Panel(banner, border_style="bright_blue"))


def main() -> None:
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    config = load_config(CONFIG_PATH)

    log_dir = config.get("paths", {}).get("logs_dir", "logs")
    log_level = config.get("log_level", "INFO")
    setup_logging(log_dir=log_dir, level=log_level)
    log = get_logger("main")

    print_banner()

    is_root, root_msg = check_root(verify_su=True)
    non_root_mode = False

    if not is_root:
        log.error(f"Kiểm tra root thất bại: {root_msg}")
        console.print(f"[bold red]Cảnh báo Root:[/bold red] {root_msg}")
        continue_non_root = questionary.confirm(
            "Không có quyền root. Bạn có muốn tiếp tục ở chế độ Non-Root (chỉ tải APK)?",
            default=False,
        ).ask()
        if not continue_non_root:
            console.print("[yellow]Thoát chương trình. Vui lòng chạy trên Termux đã root (su / tsu).[/yellow]")
            sys.exit(1)
        non_root_mode = True
        log.warning("Khởi chạy ở chế độ Non-Root (chỉ tải file).")
    else:
        log.info(root_msg)

    run_main_menu(config, CONFIG_PATH, non_root_mode=non_root_mode)


if __name__ == "__main__":
    main()
