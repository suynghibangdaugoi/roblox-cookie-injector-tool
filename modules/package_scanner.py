"""Scan and list installed Roblox & clone packages on Android."""

import re
import shlex
import shutil
from dataclasses import dataclass
from typing import List, Optional

import questionary
from rich.console import Console
from rich.table import Table

from .logger import get_logger
from .shell_utils import pm_list_packages, run_cmd

log = get_logger("scanner")
console = Console()

DEFAULT_KEYWORDS = [
    "roblox",
    "clone",
    "arceus",
    "codex",
    "detal",
    "delta",
    "qute",
    "vng",
]


@dataclass
class InstalledPackage:
    """Represents an installed Android package with optional display label."""

    package_name: str
    app_label: str = "Unknown"


def get_app_label(package_name: str) -> str:
    """
    Resolve human-readable app label using `aapt dump badging` (via `pm path`)
    or fallback to `dumpsys package`.
    """
    if shutil.which("aapt"):
        path_res = run_cmd(f"pm path {shlex.quote(package_name)}", as_root=True, timeout=10)
        if path_res.ok:
            for line in path_res.stdout.splitlines():
                if line.startswith("package:"):
                    apk_path = line[len("package:"):].strip()
                    aapt_res = run_cmd(
                        f"aapt dump badging {shlex.quote(apk_path)} | grep -E 'application-label'",
                        as_root=True,
                        timeout=15,
                    )
                    if aapt_res.ok:
                        match = re.search(r"application-label:'([^']+)'", aapt_res.stdout)
                        if match:
                            return match.group(1)
                    break

    # Fallback: dumpsys package
    dump_res = run_cmd(
        f"dumpsys package {shlex.quote(package_name)} | grep -iE 'applicationInfo|labelRes|nonLocalizedLabel' | head -n 5",
        as_root=True,
        timeout=15,
    )
    if dump_res.ok:
        match = re.search(r"nonLocalizedLabel=([^\s\n]+)", dump_res.stdout)
        if match and match.group(1) != "null":
            return match.group(1)

    return package_name.split(".")[-1].capitalize()


def scan_roblox_packages(
    keywords: Optional[List[str]] = None,
    include_all: bool = False,
) -> List[InstalledPackage]:
    """
    List installed 3rd-party packages and filter by Roblox/clone keywords.
    """
    kw_list = [k.lower() for k in (keywords or DEFAULT_KEYWORDS)]
    all_pkgs = pm_list_packages(third_party_only=True)
    if not all_pkgs:
        return []

    matched: List[InstalledPackage] = []
    for pkg in all_pkgs:
        pkg_lower = pkg.lower()
        if include_all or any(kw in pkg_lower for kw in kw_list):
            label = get_app_label(pkg)
            matched.append(InstalledPackage(package_name=pkg, app_label=label))

    log.info(f"Quét thấy {len(matched)}/{len(all_pkgs)} package khớp từ khóa.")
    return matched


def display_packages_table(packages: List[InstalledPackage]) -> None:
    """Render a Rich table of scanned packages."""
    table = Table(title="Danh sách Package Roblox / Clone đã cài", show_lines=True)
    table.add_column("STT", justify="right", style="cyan", no_wrap=True)
    table.add_column("Package Name", style="green")
    table.add_column("App Label", style="white")

    for idx, pkg in enumerate(packages, start=1):
        table.add_row(str(idx), pkg.package_name, pkg.app_label)

    console.print(table)


def select_packages(
    packages: List[InstalledPackage],
    prompt_text: str = "Chọn các package (Space để chọn, Enter để xác nhận):",
) -> List[InstalledPackage]:
    """Interactive multi-select checkbox for packages."""
    if not packages:
        console.print("[yellow]Không tìm thấy package nào phù hợp.[/yellow]")
        return []

    display_packages_table(packages)

    choices = [
        questionary.Choice(
            title=f"[{idx}] {pkg.package_name} ({pkg.app_label})",
            value=pkg,
        )
        for idx, pkg in enumerate(packages, start=1)
    ]

    selected = questionary.checkbox(prompt_text, choices=choices).ask()
    return selected or []
