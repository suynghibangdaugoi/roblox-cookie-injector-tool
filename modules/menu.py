"""Interactive CLI menu using Rich and Questionary."""

import json
import os
from typing import Any, Dict, List

import questionary
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .apk_installer import install_apk
from .auto_launcher import run_watchdog
from .cookie_injector import (
    inject_cookie_batch,
    load_cookie_from_file,
    load_cookie_targets,
    normalize_and_validate_cookie,
)
from .downloader import download_from_entry
from .logger import get_logger, set_log_level
from .package_scanner import (
    display_packages_table,
    scan_roblox_packages,
    select_packages,
)

log = get_logger("menu")
console = Console()


def save_json(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def load_json(path: str, default: Any) -> Any:
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        log.error(f"Không thể đọc JSON {path}: {exc}")
        return default


def _require_root_guard(non_root_mode: bool) -> bool:
    if non_root_mode:
        console.print(
            "[bold red]Chức năng này yêu cầu quyền Root (đang ở chế độ Non-Root chỉ tải file).[/bold red]"
        )
        return False
    return True


def _handle_download_and_install(config: Dict, non_root_mode: bool) -> None:
    links_file = config["paths"]["links_file"]
    links: List[Dict] = load_json(links_file, [])
    if not links:
        console.print("[yellow]Danh sách link trống. Hãy thêm link ở mục [5].[/yellow]")
        return

    choices = []
    for item in links:
        url = (item.get("url") or "").strip()
        status_tag = "[link]" if url else "[chưa có link]"
        choices.append(
            questionary.Choice(
                title=f"[{item.get('id')}] {item.get('name')} ({item.get('type')}) {status_tag}",
                value=item,
            )
        )
    choices.append(questionary.Choice(title="<< Quay lại", value=None))

    selected = questionary.select("Chọn APK muốn tải:", choices=choices).ask()
    if not selected:
        return

    downloaded_files = download_from_entry(
        selected,
        dest_dir=config["paths"]["downloads_dir"],
        gofile_wt=config.get("gofile_wt", "4fd6sg89d7s6"),
        max_workers=int(config.get("download_threads", 4)),
        chunk_size=int(config.get("chunk_size_bytes", 1048576)),
    )

    if not downloaded_files:
        console.print("[yellow]Không có file nào được tải về.[/yellow]")
        return

    console.print(f"[green]Đã tải xong {len(downloaded_files)} file:[/green]")
    for p in downloaded_files:
        console.print(f"  • {p}")

    if non_root_mode:
        console.print("[dim]Chế độ Non-Root: bỏ qua bước cài đặt APK tự động.[/dim]")
        return

    if questionary.confirm("Bạn có muốn cài đặt các file APK vừa tải không?", default=True).ask():
        for apk_path in downloaded_files:
            if not apk_path.lower().endswith((".apk", ".apks", ".xapk")):
                console.print(f"[yellow]Bỏ qua file không phải APK: {apk_path}[/yellow]")
                continue
            ok, pkg_name, msg = install_apk(apk_path)
            if ok:
                console.print(
                    f"[bold green]✔ {msg}[/bold green] Package: [cyan]{pkg_name or 'Unknown'}[/cyan]"
                )
            else:
                console.print(f"[bold red]✘ {msg}[/bold red]")


def _handle_scan_packages(config: Dict, non_root_mode: bool) -> None:
    if not _require_root_guard(non_root_mode):
        return

    include_all = questionary.confirm(
        "Chỉ lọc các app Roblox/Clone? (Chọn No để hiện tất cả app bên thứ 3)",
        default=True,
    ).ask()
    # confirm=True means filter by keywords (include_all=False)
    pkgs = scan_roblox_packages(
        keywords=config.get("scan_keywords"),
        include_all=not include_all,
    )
    if not pkgs:
        console.print("[yellow]Không tìm thấy package nào phù hợp.[/yellow]")
        return
    display_packages_table(pkgs)


def _prompt_cookie(config: Dict) -> str:
    cookies_dir = config["paths"]["cookies_dir"]
    os.makedirs(cookies_dir, exist_ok=True)

    txt_files = [f for f in sorted(os.listdir(cookies_dir)) if f.endswith(".txt")]
    source_choices = [
        questionary.Choice("Dán cookie trực tiếp", value="paste"),
    ]
    if txt_files:
        source_choices.append(
            questionary.Choice("Chọn từ thư mục cookies/*.txt", value="file")
        )
    default_cf = config.get("default_cookie_file", "")
    if default_cf and os.path.exists(default_cf):
        source_choices.append(
            questionary.Choice(f"Dùng cookie mặc định ({default_cf})", value="default")
        )

    mode = questionary.select("Chọn nguồn cookie:", choices=source_choices).ask()
    if not mode:
        return ""

    raw_cookie = ""
    if mode == "default":
        ok, clean, err = load_cookie_from_file(default_cf)
        if not ok:
            console.print(f"[red]{err}[/red]")
            return ""
        return clean

    if mode == "file":
        fname = questionary.select("Chọn file cookie:", choices=txt_files).ask()
        if not fname:
            return ""
        ok, clean, err = load_cookie_from_file(os.path.join(cookies_dir, fname))
        if not ok:
            console.print(f"[red]{err}[/red]")
            return ""
        return clean

    raw_cookie = questionary.text("Dán cookie Roblox (_|WARNING...):").ask() or ""
    ok, clean, err = normalize_and_validate_cookie(raw_cookie)
    if not ok:
        console.print(f"[red]{err}[/red]")
        return ""

    if questionary.confirm("Lưu cookie này vào thư mục cookies/ để dùng lại?", default=False).ask():
        name = questionary.text("Nhập tên file (không cần .txt):", default="acc1").ask() or "acc1"
        save_path = os.path.join(cookies_dir, f"{name}.txt")
        with open(save_path, "w", encoding="utf-8") as wf:
            wf.write(clean)
        console.print(f"[green]Đã lưu cookie vào {save_path}[/green]")

    return clean


def _handle_inject_cookie(config: Dict, non_root_mode: bool) -> None:
    if not _require_root_guard(non_root_mode):
        return

    pkgs = scan_roblox_packages(keywords=config.get("scan_keywords"))
    selected = select_packages(
        pkgs,
        prompt_text="Chọn 1 hoặc nhiều package để tiêm cookie (Space để chọn, Enter xác nhận):",
    )
    if not selected:
        return

    cookie = _prompt_cookie(config)
    if not cookie:
        return

    targets_cfg = load_cookie_targets(config["paths"]["cookie_targets_file"])
    pkg_names = [p.package_name for p in selected]

    console.print(f"[cyan]Đang tiêm cookie cho {len(pkg_names)} package...[/cyan]")
    results = inject_cookie_batch(
        pkg_names,
        cookie,
        targets_cfg,
        backups_dir=config["paths"]["backups_dir"],
    )

    table = Table(title="Kết quả Tiêm Cookie", show_lines=True)
    table.add_column("Package", style="cyan")
    table.add_column("Trạng thái", justify="center")
    table.add_column("Chi tiết", style="white")
    for pkg, (ok, msg) in results.items():
        status = "[green]THÀNH CÔNG[/green]" if ok else "[red]THẤT BẠI[/red]"
        table.add_row(pkg, status, msg)
    console.print(table)


def _handle_auto_launch(config: Dict, non_root_mode: bool) -> None:
    if not _require_root_guard(non_root_mode):
        return

    pkgs = scan_roblox_packages(keywords=config.get("scan_keywords"))
    selected = select_packages(
        pkgs,
        prompt_text="Chọn các package muốn Auto-Launch + Watchdog:",
    )
    if not selected:
        return

    default_place = str(config.get("default_place_id", "2753915549"))
    default_game = config.get("default_game_name", "Blox Fruits")
    place_choice = questionary.select(
        "Chọn game muốn vào:",
        choices=[
            questionary.Choice(f"{default_game} (Place ID: {default_place})", value=default_place),
            questionary.Choice("Nhập Place ID tùy chỉnh", value="custom"),
        ],
    ).ask()
    if not place_choice:
        return

    if place_choice == "custom":
        place_id = questionary.text("Nhập Place ID:").ask() or default_place
    else:
        place_id = place_choice

    poll_sec = float(config.get("watchdog_interval_seconds", 2))
    cooldown_sec = float(config.get("relaunch_cooldown_seconds", 10))
    run_watchdog(
        packages=[p.package_name for p in selected],
        place_id=place_id.strip(),
        poll_interval=poll_sec,
        relaunch_cooldown=cooldown_sec,
    )


def _handle_manage_links(config: Dict) -> None:
    links_file = config["paths"]["links_file"]
    while True:
        links: List[Dict] = load_json(links_file, [])
        table = Table(title="Quản lý Danh sách Link APK", show_lines=True)
        table.add_column("ID", justify="right", style="cyan")
        table.add_column("Tên", style="white")
        table.add_column("Loại", style="magenta")
        table.add_column("URL", style="green")
        for item in links:
            table.add_row(
                str(item.get("id", "")),
                item.get("name", ""),
                item.get("type", ""),
                item.get("url") or "[chưa có link]",
            )
        console.print(table)

        action = questionary.select(
            "Chọn thao tác:",
            choices=[
                questionary.Choice("Thêm link mới", value="add"),
                questionary.Choice("Sửa link hiện có", value="edit"),
                questionary.Choice("Xóa link", value="delete"),
                questionary.Choice("<< Quay lại", value="back"),
            ],
        ).ask()

        if not action or action == "back":
            break

        if action == "add":
            next_id = max((int(x.get("id", 0)) for x in links), default=0) + 1
            name = questionary.text("Tên APK:").ask()
            if not name:
                continue
            url = questionary.text("URL (Gofile / MediaFire / Direct):").ask() or ""
            ltype = questionary.select(
                "Loại link:",
                choices=["gofile", "mediafire", "direct"],
            ).ask()
            desc = questionary.text("Mô tả:", default="").ask() or ""
            links.append(
                {
                    "id": next_id,
                    "name": name.strip(),
                    "url": url.strip(),
                    "type": ltype,
                    "description": desc.strip(),
                }
            )
            save_json(links_file, links)
            console.print("[green]Đã thêm link mới![/green]")

        elif action == "edit" and links:
            target = questionary.select(
                "Chọn mục cần sửa:",
                choices=[
                    questionary.Choice(f"[{x['id']}] {x['name']}", value=x) for x in links
                ],
            ).ask()
            if not target:
                continue
            target["name"] = questionary.text("Tên:", default=target.get("name", "")).ask() or target["name"]
            target["url"] = questionary.text("URL:", default=target.get("url", "")).ask() or ""
            target["type"] = questionary.select(
                "Loại:",
                choices=["gofile", "mediafire", "direct"],
                default=target.get("type", "gofile"),
            ).ask()
            target["description"] = questionary.text(
                "Mô tả:", default=target.get("description", "")
            ).ask() or ""
            save_json(links_file, links)
            console.print("[green]Đã cập nhật link![/green]")

        elif action == "delete" and links:
            target = questionary.select(
                "Chọn mục cần xóa:",
                choices=[
                    questionary.Choice(f"[{x['id']}] {x['name']}", value=x) for x in links
                ],
            ).ask()
            if target and questionary.confirm(f"Xác nhận xóa '{target['name']}'?", default=False).ask():
                links = [x for x in links if x.get("id") != target.get("id")]
                save_json(links_file, links)
                console.print("[yellow]Đã xóa link.[/yellow]")


def _handle_settings(config: Dict, config_path: str) -> None:
    while True:
        action = questionary.select(
            "Cài đặt hệ thống:",
            choices=[
                questionary.Choice(
                    f"File cookie mặc định ({config.get('default_cookie_file')})",
                    value="cookie",
                ),
                questionary.Choice(
                    f"Place ID mặc định ({config.get('default_place_id')} - {config.get('default_game_name')})",
                    value="place",
                ),
                questionary.Choice(
                    f"Thời gian Watchdog polling ({config.get('watchdog_interval_seconds')}s)",
                    value="watchdog",
                ),
                questionary.Choice(
                    f"Log level ({config.get('log_level', 'INFO')})",
                    value="loglevel",
                ),
                questionary.Choice("<< Quay lại", value="back"),
            ],
        ).ask()

        if not action or action == "back":
            break

        if action == "cookie":
            val = questionary.text(
                "Đường dẫn file cookie mặc định:",
                default=str(config.get("default_cookie_file", "cookies/default.txt")),
            ).ask()
            if val:
                config["default_cookie_file"] = val.strip()
        elif action == "place":
            pid = questionary.text(
                "Place ID mặc định:",
                default=str(config.get("default_place_id", "2753915549")),
            ).ask()
            gname = questionary.text(
                "Tên game mặc định:",
                default=str(config.get("default_game_name", "Blox Fruits")),
            ).ask()
            if pid:
                config["default_place_id"] = pid.strip()
            if gname:
                config["default_game_name"] = gname.strip()
        elif action == "watchdog":
            sec = questionary.text(
                "Polling interval (giây):",
                default=str(config.get("watchdog_interval_seconds", 2)),
            ).ask()
            try:
                config["watchdog_interval_seconds"] = max(1, float(sec))
            except (TypeError, ValueError):
                console.print("[red]Giá trị không hợp lệ.[/red]")
                continue
        elif action == "loglevel":
            lvl = questionary.select(
                "Chọn Log Level:",
                choices=["DEBUG", "INFO", "WARN", "ERROR"],
                default=config.get("log_level", "INFO"),
            ).ask()
            if lvl:
                config["log_level"] = lvl
                set_log_level(lvl)

        save_json(config_path, config)
        console.print("[green]Đã lưu cấu hình vào config.json![/green]")


def run_main_menu(config: Dict, config_path: str, non_root_mode: bool = False) -> None:
    """Main interactive CLI loop."""
    while True:
        mode_badge = (
            "[yellow]NON-ROOT (Chỉ tải file)[/yellow]"
            if non_root_mode
            else "[green]ROOT READY[/green]"
        )
        console.print(
            Panel.fit(
                f"[bold cyan]ROBLOX COOKIE INJECTOR TOOL[/bold cyan]  |  Trạng thái: {mode_badge}",
                border_style="cyan",
            )
        )

        choice = questionary.select(
            "Chọn chức năng:",
            choices=[
                questionary.Choice("[1] Tải & cài đặt APK từ danh sách có sẵn", value="1"),
                questionary.Choice("[2] Quét & liệt kê package Roblox đã cài", value="2"),
                questionary.Choice("[3] Tiêm cookie (1 package / hàng loạt)", value="3"),
                questionary.Choice("[4] Auto-launch + Auto-enter game (Blox Fruits / custom Place ID)", value="4"),
                questionary.Choice("[5] Quản lý danh sách link (thêm/xóa/sửa)", value="5"),
                questionary.Choice("[6] Cài đặt (cookie mặc định, game ID mặc định, watchdog...)", value="6"),
                questionary.Choice("[7] Thoát", value="7"),
            ],
        ).ask()

        if choice is None or choice == "7":
            console.print("[cyan]Tạm biệt![/cyan]")
            break
        elif choice == "1":
            _handle_download_and_install(config, non_root_mode)
        elif choice == "2":
            _handle_scan_packages(config, non_root_mode)
        elif choice == "3":
            _handle_inject_cookie(config, non_root_mode)
        elif choice == "4":
            _handle_auto_launch(config, non_root_mode)
        elif choice == "5":
            _handle_manage_links(config)
        elif choice == "6":
            _handle_settings(config, config_path)
