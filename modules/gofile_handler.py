"""Gofile API handler for listing folder contents and resolving direct links."""

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import questionary
import requests
from rich.console import Console
from rich.table import Table

from .logger import get_logger

log = get_logger("gofile")
console = Console()

GOFILE_API_BASE = "https://api.gofile.io"
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36",
    "Accept": "application/json",
}


@dataclass
class GofileFile:
    """Represents a downloadable file entry from Gofile."""

    file_id: str
    name: str
    size: int
    direct_link: str
    md5: str = ""
    mimetype: str = ""


def format_size(num_bytes: int) -> str:
    """Human-readable file size."""
    if num_bytes <= 0:
        return "Unknown"
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0:
            return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{size:.2f} TB"


def extract_content_id(url: str) -> Optional[str]:
    """Extract Gofile contentId from URL like https://gofile.io/d/S1FNjL."""
    match = re.search(r"gofile\.io/d/([A-Za-z0-9_-]+)", url)
    if match:
        return match.group(1)
    return None


def create_guest_token(session: requests.Session) -> Optional[str]:
    """Create a temporary guest account token from Gofile API."""
    try:
        resp = session.post(
            f"{GOFILE_API_BASE}/accounts",
            headers=DEFAULT_HEADERS,
            timeout=20,
        )
        data = resp.json()
        if data.get("status") == "ok":
            token = data.get("data", {}).get("token")
            log.debug("Obtained Gofile guest token.")
            return token
        log.warning(f"Gofile /accounts returned non-ok: {data}")
    except Exception as exc:
        log.error(f"Failed to obtain Gofile guest token: {exc}")
    return None


def fetch_contents(
    url: str,
    wt: str = "4fd6sg89d7s6",
) -> Tuple[List[GofileFile], Dict[str, str]]:
    """
    Fetch file list from a Gofile share link.

    Returns:
        (list_of_GofileFile, extra_headers_for_download)
    """
    content_id = extract_content_id(url)
    if not content_id:
        log.error(f"Không thể tách contentId từ URL Gofile: {url}")
        return [], {}

    session = requests.Session()
    token = create_guest_token(session)
    headers = dict(DEFAULT_HEADERS)
    if token:
        headers["Authorization"] = f"Bearer {token}"

    api_url = f"{GOFILE_API_BASE}/contents/{content_id}"
    params = {"wt": wt} if wt else {}

    try:
        resp = session.get(api_url, headers=headers, params=params, timeout=25)
        data = resp.json()
    except Exception as exc:
        log.error(f"Lỗi kết nối Gofile API: {exc}")
        return [], {}

    if data.get("status") != "ok":
        log.error(f"Gofile API error ({content_id}): {data.get('status')} - {data}")
        return [], {}

    root_data = data.get("data", {})
    files: List[GofileFile] = []

    if root_data.get("type") == "file":
        link = root_data.get("link") or root_data.get("directLink", "")
        if link:
            files.append(
                GofileFile(
                    file_id=root_data.get("id", content_id),
                    name=root_data.get("name", f"{content_id}.apk"),
                    size=int(root_data.get("size", 0) or 0),
                    direct_link=link,
                    md5=root_data.get("md5", ""),
                    mimetype=root_data.get("mimetype", ""),
                )
            )
    else:
        children = root_data.get("children", {})
        if isinstance(children, dict):
            for child_id, item in children.items():
                if item.get("type") == "file":
                    link = item.get("link") or item.get("directLink", "")
                    if not link:
                        continue
                    files.append(
                        GofileFile(
                            file_id=item.get("id", child_id),
                            name=item.get("name", f"{child_id}.bin"),
                            size=int(item.get("size", 0) or 0),
                            direct_link=link,
                            md5=item.get("md5", ""),
                            mimetype=item.get("mimetype", ""),
                        )
                    )

    dl_headers: Dict[str, str] = {"User-Agent": DEFAULT_HEADERS["User-Agent"]}
    if token:
        dl_headers["Cookie"] = f"accountToken={token}"
        dl_headers["Authorization"] = f"Bearer {token}"

    log.info(f"Gofile [{content_id}] tìm thấy {len(files)} file.")
    return files, dl_headers


def prompt_select_files(files: List[GofileFile]) -> List[GofileFile]:
    """Display table of Gofile files and let user select via checkbox."""
    if not files:
        return []
    if len(files) == 1:
        console.print(
            f"[green]Tìm thấy 1 file:[/green] [bold]{files[0].name}[/bold] "
            f"({format_size(files[0].size)})"
        )
        return files

    table = Table(title="Danh sách file trong Gofile Folder", show_lines=True)
    table.add_column("STT", justify="right", style="cyan", no_wrap=True)
    table.add_column("Tên file", style="white")
    table.add_column("Kích thước", justify="right", style="green")
    table.add_column("MD5", style="dim")

    for idx, f in enumerate(files, start=1):
        table.add_row(str(idx), f.name, format_size(f.size), f.md5[:12] if f.md5 else "-")

    console.print(table)

    choices = [
        questionary.Choice(
            title=f"[{idx}] {f.name} ({format_size(f.size)})",
            value=f,
            checked=f.name.lower().endswith((".apk", ".apks", ".xapk")),
        )
        for idx, f in enumerate(files, start=1)
    ]

    selected = questionary.checkbox(
        "Chọn các file muốn tải (Space để chọn, Enter để xác nhận):",
        choices=choices,
    ).ask()

    return selected or []
