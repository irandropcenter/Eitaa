# -*- coding: utf-8 -*-
"""ذخیره‌سازی وضعیت: برای هر کانال یک پوشه + manifest.json (resume-safe)."""
import json
import shutil
import time
from pathlib import Path

from .config import DATA_DIR


class Store:
    def __init__(self, channel: str, base_dir: Path = None):
        self.channel = channel
        root = Path(base_dir) if base_dir else DATA_DIR
        self.dir = root / f"eitaa_{channel}"
        self.media_dir = self.dir / "media"
        self.path = self.dir / "manifest.json"
        self.data = {"channel": channel, "source_url": "", "messages": {}}
        self._load()

    # ---------- load / save ----------
    def _load(self):
        if self.path.exists():
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(d, dict) and isinstance(d.get("messages"), dict):
                    # فقط کلیدهای عددیِ معتبر (شناسه پیام) — کلید خراب نباید
                    # جاهای دیگر (min/int روی شناسه‌ها) کرش کند
                    d["messages"] = {k: v for k, v in d["messages"].items()
                                     if str(k).isdigit() and isinstance(v, dict)}
                    self.data = d
            except Exception:
                pass

    def save(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        self.media_dir.mkdir(parents=True, exist_ok=True)
        self.data["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            tmp.replace(self.path)
        except Exception:
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")

    # ---------- messages ----------
    def has(self, mid) -> bool:
        return str(mid) in self.data["messages"]

    def add(self, post: dict):
        mid = str(post["id"])
        entry = {
            "id": post.get("id"),
            "text": post.get("text", ""),
            "html": post.get("html", ""),
            "media": post.get("media", []),
            "files": post.get("files", []),
            "views": post.get("views", ""),
            "time": post.get("time", ""),
            "date": post.get("date", ""),
            "date_iso": post.get("date_iso"),
            "date_jalali": post.get("date_jalali", ""),
            "forwarded": post.get("forwarded", ""),
            "status": post.get("status", "new"),
        }
        self.data["messages"][mid] = entry

    def update_dates(self, mid, date_iso, date_jalali="") -> bool:
        """تکمیل تاریخ پست‌های ذخیره‌شدهٔ قدیمی (اگر نداشته باشند)."""
        m = self.data["messages"].get(str(mid))
        if m and not m.get("date_iso") and date_iso:
            m["date_iso"] = date_iso
            m["date_jalali"] = date_jalali or ""
            return True
        return False

    def get(self, mid) -> dict:
        return self.data["messages"].get(str(mid))

    def set_status(self, mid, status: str):
        m = self.data["messages"].get(str(mid))
        if m:
            m["status"] = status

    def set_files(self, mid, files):
        m = self.data["messages"].get(str(mid))
        if m:
            m["files"] = files
            m["status"] = "downloaded"

    def ids_sorted(self):
        # فقط شناسه‌های عددی؛ کلید خراب در manifest نباید جایی (min/int روی
        # شناسه‌ها، CSV، فیلتر تاریخ) کرش کند
        return sorted((k for k in self.data["messages"] if str(k).isdigit()),
                      key=int)

    def set_selected(self, mid, selected: bool):
        """انتخاب دستی پست برای ارسال/ارسال‌نشدن (پنجرهٔ «📋 انتخاب پست‌ها»)."""
        m = self.data["messages"].get(str(mid))
        if m is not None:
            m["selected"] = bool(selected)
            self.save()

    def sent_today(self) -> int:
        """تعداد ارسالِ همین روز (سقف روزانه)."""
        from datetime import date as _date
        meta = self.data.setdefault("meta", {})
        if meta.get("sent_date") != _date.today().isoformat():
            return 0
        return int(meta.get("sent_count", 0) or 0)

    def bump_sent(self, n: int = 1):
        from datetime import date as _date
        meta = self.data.setdefault("meta", {})
        if meta.get("sent_date") != _date.today().isoformat():
            meta["sent_date"] = _date.today().isoformat()
            meta["sent_count"] = 0
        meta["sent_count"] = int(meta.get("sent_count", 0) or 0) + n
        self.save()

    def pending_posts(self, date_from=None, date_to=None, include_deselected=False):
        """پست‌هایی که باید آپلود شوند، از قدیمی به جدید.

        date_from/date_to رشتهٔ ISO هستند؛ پستِ بدون تاریخ، داخل بازه فرض می‌شود.
        پست‌های با selected=False رد می‌شوند مگر include_deselected.
        """
        out = []
        for mid in self.ids_sorted():
            m = self.data["messages"][mid]
            if m.get("status") not in ("new", "downloaded", "error"):
                continue
            if not include_deselected and m.get("selected") is False:
                continue
            d = m.get("date_iso")
            if date_from and d and d < date_from:
                continue
            if date_to and d and d > date_to:
                continue
            out.append(m)
        return out

    def stats(self) -> dict:
        s = {"total": len(self.data["messages"]), "new": 0, "downloaded": 0,
             "posted": 0, "error": 0, "media_bytes": 0}
        for m in self.data["messages"].values():
            st = m.get("status", "new")
            s[st if st in ("new", "downloaded", "posted", "error") else "error"] += 1
        if self.media_dir.exists():
            for f in self.media_dir.iterdir():
                try:
                    s["media_bytes"] += f.stat().st_size
                except Exception:
                    pass
        return s

    # ---------- media ----------
    def media_find(self, mid, idx):
        """مسیر نسبی فایل رسانهٔ موجود (با هر پسوندی) یا None."""
        stem = f"{mid}_{idx}"
        if self.media_dir.exists():
            for f in self.media_dir.glob(f"{stem}.*"):
                return f"media/{f.name}"
        return None

    def media_exists(self, mid, idx) -> bool:
        return self.media_find(mid, idx) is not None

    def media_abs_path(self, mid, idx):
        rel = self.media_find(mid, idx)
        return self.dir / rel if rel else self.dir / f"media/{mid}_{idx}"

    def save_media_bytes(self, mid, idx, data: bytes, ext: str) -> str:
        self.media_dir.mkdir(parents=True, exist_ok=True)
        rel = f"media/{mid}_{idx}{ext or ''}"
        (self.dir / rel).write_bytes(data)
        return rel

    def media_file_count(self) -> int:
        if not self.media_dir.exists():
            return 0
        return sum(1 for _ in self.media_dir.iterdir())


def reset_channel_memory(channel: str, base_dir=None) -> bool:
    """پاک‌کردن کامل حافظهٔ ذخیرهٔ یک کانال (پست‌ها، رسانه‌ها، وضعیت‌ها).

    برای وقتی که کانال/بازه/تنظیمات را اشتباه انتخاب کرده‌ای و می‌خواهی
    از صفر شروع کنی. خودِ تنظیمات (config.json) دست‌نخورده می‌ماند.
    خروجی: True اگر واقعاً چیزی پاک شد.
    """
    if not channel:
        return False
    root = Path(base_dir) if base_dir else DATA_DIR
    d = root / f"eitaa_{channel}"
    if not d.exists():
        return False
    shutil.rmtree(d, ignore_errors=True)
    return not d.exists()
