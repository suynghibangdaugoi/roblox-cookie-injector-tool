# roblox-cookie-injector-tool

CLI tool viết bằng Python chạy trên **Termux (Android đã root)** hỗ trợ tải & cài đặt APK Roblox clone, quét package, tiêm cookie `.ROBLOSECURITY` hàng loạt và tự động mở app / vào lại game khi bị văng (Watchdog).

## Tính năng chính

1. **Tải & cài đặt APK từ danh sách có sẵn (`links/predefined_links.json`)**
   - Hỗ trợ **Gofile API** (hiển thị danh sách file trong folder bằng bảng, cho phép multi-select bằng checkbox, tải song song đa luồng).
   - Hỗ trợ **MediaFire** (tự động scrape link tải trực tiếp).
   - Hỗ trợ HTTP Resume (`Range` header), thanh tiến trình `tqdm`, kiểm tra checksum MD5.
   - Cài đặt `.apk` qua `su -c pm install -r -d -g` và hỗ trợ Split APK (`.apks` / `.xapk`) qua `pm install-create` / `pm install-write` / `pm install-commit`.
2. **Quét & liệt kê package Roblox / Clone (`pm list packages -3`)**
   - Lọc theo từ khóa (`roblox`, `clone`, `arceus`, `codex`, `detal`, `delta`, `qute`, `vng`), hiển thị tên package và App Label.
3. **Tiêm cookie (1 package hoặc hàng loạt)**
   - Nhận cookie từ prompt hoặc từ file `cookies/*.txt`, kiểm tra định dạng (`_|WARNING` / `ROBLOSECURITY=`).
   - Tự động **backup** `shared_prefs` vào `backups/<package>/<timestamp>/` trước khi ghi.
   - Áp dụng cấu hình linh hoạt theo từng package trong `cookie_targets.json`.
   - Đọc lại file XML sau khi ghi để **verify**.
4. **Auto-Launch + Watchdog**
   - Mở app và gửi deep link `roblox://placeId=<ID>&gameInstanceId=<UUID>` để vào **Blox Fruits** (`2753915549`) hoặc Place ID tùy chỉnh.
   - Theo dõi tiến trình mỗi `2s` (`dumpsys activity activities` & `pidof`), tự động relaunch và vào lại game nếu app bị crash/văng.
5. **Quản lý danh sách link & Cài đặt**
   - Thêm/sửa/xóa link trực tiếp trong CLI, lưu vào `links/predefined_links.json` và `config.json`.

---

## Yêu cầu hệ thống

- Android đã **Root** (Magisk / KernelSU / APatch) và cấp quyền root cho Termux.
- **Termux** (khuyên dùng bản từ F-Droid / GitHub).
- Python 3.9+

---

## Hướng dẫn cài đặt trên Termux

```bash
# 1. Cập nhật gói và cài đặt công cụ cần thiết
pkg update && pkg upgrade -y
pkg install -y python git tsu aapt

# 2. Clone repository
git clone https://github.com/<your-username>/roblox-cookie-injector-tool.git
cd roblox-cookie-injector-tool

# 3. Cài đặt thư viện Python
pip install -r requirements.txt

# 4. Chạy tool (cấp quyền root khi Magisk/KernelSU hỏi)
python main.py
```

> **Lưu ý**: Nếu thiết bị chưa root, bạn vẫn có thể chọn chạy ở chế độ **Non-Root** khi khởi động để sử dụng tính năng tải APK và quản lý link.

---

## Tùy chỉnh `cookie_targets.json`

Mỗi bản Roblox clone có thể lưu cookie ở tên file `SharedPreferences` hoặc key khác nhau. Bạn có thể thêm/sửa mapping trong `cookie_targets.json`:

```json
{
  "packages": {
    "com.roblox.clu.deltavng": {
      "pref_file": "com.roblox.clu.deltavng_preferences.xml",
      "key": "ROBLOSECURITY"
    }
  }
}
```

---

## Cấu trúc thư mục

```text
roblox-cookie-injector-tool/
├── README.md
├── requirements.txt
├── main.py
├── config.json
├── cookie_targets.json
├── .gitignore
├── modules/
│   ├── __init__.py
│   ├── logger.py
│   ├── shell_utils.py
│   ├── downloader.py
│   ├── gofile_handler.py
│   ├── mediafire_handler.py
│   ├── apk_installer.py
│   ├── package_scanner.py
│   ├── cookie_injector.py
│   ├── auto_launcher.py
│   └── menu.py
├── links/
│   └── predefined_links.json
├── cookies/
├── downloads/
├── backups/
└── logs/
```
