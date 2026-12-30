"""Multi-threaded downloader with resume support, progress bar, and checksum verification."""

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Optional, Tuple

import requests
from tqdm import tqdm

from .gofile_handler import fetch_contents, prompt_select_files
from .logger import get_logger
from .mediafire_handler import resolve_direct_link

log = get_logger("downloader")


def compute_md5(file_path: str) -> str:
    """Compute MD5 hex digest of a file."""
    hasher = hashlib.md5()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify_checksum(file_path: str, expected_md5: str) -> bool:
    """Verify file MD5 checksum if expected_md5 is provided."""
    if not expected_md5:
        return True
    actual = compute_md5(file_path)
    if actual.lower() == expected_md5.lower():
        log.info(f"Checksum MD5 hợp lệ: {os.path.basename(file_path)} ({actual})")
        return True
    log.error(
        f"Checksum MD5 KHÔNG khớp cho {os.path.basename(file_path)}: "
        f"expected={expected_md5}, actual={actual}"
    )
    return False


def download_file(
    url: str,
    dest_dir: str,
    filename: Optional[str] = None,
    headers: Optional[Dict[str, str]] = None,
    expected_md5: str = "",
    chunk_size: int = 1024 * 1024,
    position: int = 0,
) -> Optional[str]:
    """
    Download a single file with HTTP Range resume support and tqdm progress bar.

    Returns:
        Path to the downloaded file, or None on failure.
    """
    os.makedirs(dest_dir, exist_ok=True)
    req_headers = dict(headers or {})
    if "User-Agent" not in req_headers:
        req_headers["User-Agent"] = (
            "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36"
        )

    safe_name = os.path.basename(filename or url.split("?")[0].rstrip("/") or "download.apk")
    final_path = os.path.join(dest_dir, safe_name)
    part_path = f"{final_path}.part"

    # Check if already downloaded and valid
    if os.path.exists(final_path) and expected_md5:
        if verify_checksum(final_path, expected_md5):
            log.info(f"File đã tồn tại & khớp MD5, bỏ qua tải lại: {safe_name}")
            return final_path

    existing_size = os.path.getsize(part_path) if os.path.exists(part_path) else 0
    if existing_size > 0:
        req_headers["Range"] = f"bytes={existing_size}-"
        log.info(f"Resume tải {safe_name} từ byte {existing_size}")

    try:
        with requests.get(
            url, headers=req_headers, stream=True, timeout=30, allow_redirects=True
        ) as resp:
            if resp.status_code == 416:
                # Range not satisfiable - maybe already complete
                if os.path.exists(part_path):
                    os.replace(part_path, final_path)
                    return final_path

            resp.raise_for_status()

            is_resumed = resp.status_code == 206 and existing_size > 0
            mode = "ab" if is_resumed else "wb"
            if not is_resumed:
                existing_size = 0

            content_length = int(resp.headers.get("Content-Length", 0) or 0)
            total_size = existing_size + content_length if content_length else 0

            with open(part_path, mode) as f, tqdm(
                total=total_size if total_size > 0 else None,
                initial=existing_size,
                unit="B",
                unit_scale=True,
                unit_divisor=1024,
                desc=safe_name[:28],
                position=position,
                leave=True,
            ) as pbar:
                for chunk in resp.iter_content(chunk_size=chunk_size):
                    if chunk:
                        f.write(chunk)
                        pbar.update(len(chunk))

        os.replace(part_path, final_path)

        if expected_md5 and not verify_checksum(final_path, expected_md5):
            return None

        log.info(f"Tải xong: {final_path}")
        return final_path
    except Exception as exc:
        log.error(f"Lỗi khi tải {safe_name}: {exc}")
        return None


def download_from_entry(
    entry: Dict,
    dest_dir: str,
    gofile_wt: str = "4fd6sg89d7s6",
    max_workers: int = 4,
    chunk_size: int = 1024 * 1024,
) -> List[str]:
    """
    Resolve and download APK(s) from a predefined_links.json entry.

    Supports Gofile folders (multi-select + parallel download) and MediaFire links.
    """
    url = (entry.get("url") or "").strip()
    link_type = (entry.get("type") or "").lower().strip()
    name = entry.get("name", "Unknown")

    if not url:
        log.warning(f"Mục '{name}' chưa có URL (placeholder). Bỏ qua.")
        return []

    if link_type == "gofile" or "gofile.io" in url:
        files, dl_headers = fetch_contents(url, wt=gofile_wt)
        if not files:
            return []
        selected = prompt_select_files(files)
        if not selected:
            log.info("Không có file nào được chọn.")
            return []

        downloaded: List[str] = []
        workers = min(max_workers, max(1, len(selected)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(
                    download_file,
                    f.direct_link,
                    dest_dir,
                    f.name,
                    dl_headers,
                    f.md5,
                    chunk_size,
                    idx,
                ): f
                for idx, f in enumerate(selected)
            }
            for future in as_completed(futures):
                path = future.result()
                if path:
                    downloaded.append(path)
        return downloaded

    if link_type == "mediafire" or "mediafire.com" in url:
        mf_file = resolve_direct_link(url)
        if not mf_file:
            return []
        path = download_file(
            mf_file.direct_link,
            dest_dir,
            filename=mf_file.name,
            chunk_size=chunk_size,
        )
        return [path] if path else []

    # Direct URL fallback
    path = download_file(url, dest_dir, chunk_size=chunk_size)
    return [path] if path else []
