"""MediaFire scraper to resolve direct download URLs."""

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import unquote

import requests
from bs4 import BeautifulSoup

from .logger import get_logger

log = get_logger("mediafire")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Linux; Android 13; Pixel 7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Mobile Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


@dataclass
class MediaFireFile:
    """Resolved MediaFire file metadata."""

    name: str
    direct_link: str
    size_text: str = ""


def resolve_direct_link(url: str) -> Optional[MediaFireFile]:
    """
    Scrape a MediaFire /file/... page to extract the direct download link.
    """
    log.info(f"Đang phân tích link MediaFire: {url}")
    try:
        resp = requests.get(url, headers=HEADERS, timeout=25)
        resp.raise_for_status()
    except Exception as exc:
        log.error(f"Không thể truy cập MediaFire: {exc}")
        return None

    soup = BeautifulSoup(resp.text, "html.parser")

    # 1. Primary selector: #downloadButton
    btn = soup.find("a", id="downloadButton")
    direct_url = btn.get("href") if btn else None

    # 2. Fallback: a.popsok with download.mediafire.com
    if not direct_url or not str(direct_url).startswith("http"):
        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"]
            if "download" in href and "mediafire.com" in href:
                direct_url = href
                break

    # 3. Regex fallback inside raw HTML
    if not direct_url:
        match = re.search(
            r'https?://download\d*\.mediafire\.com/[^"\'\s<>]+', resp.text
        )
        if match:
            direct_url = match.group(0)

    if not direct_url:
        log.error("Không tìm thấy link tải trực tiếp trên trang MediaFire.")
        return None

    # Extract filename
    filename = ""
    title_el = soup.select_one(".dl-btn-label")
    if title_el and title_el.get("title"):
        filename = title_el.get("title", "").strip()
    if not filename:
        filename = unquote(str(direct_url).rstrip("/").split("/")[-1].split("?")[0])
    if not filename:
        filename = "mediafire_download.apk"

    size_text = ""
    if btn:
        size_match = re.search(r"\(([^)]+)\)", btn.get_text(" ", strip=True))
        if size_match:
            size_text = size_match.group(1)

    log.info(f"Đã resolve MediaFire: {filename} ({size_text or 'unknown size'})")
    return MediaFireFile(
        name=filename,
        direct_link=str(direct_url),
        size_text=size_text,
    )
