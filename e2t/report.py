# -*- coding: utf-8 -*-
"""خروجی گزارش CSV (با BOM — مستقیم در Excel باز می‌شود)."""
import csv
from pathlib import Path

HEADERS = ["شناسه", "تاریخ شمسی", "تاریخ میلادی", "وضعیت", "نوع", "بازدید",
           "تعداد رسانه", "پیش‌نامهٔ متن", "برچسب فوروارد", "فایل‌ها", "انتخاب"]

STATUS_FA = {
    "new": "جدید",
    "downloaded": "دانلودشده/در صف",
    "posted": "ارسال‌شده",
    "error": "خطا (تلاش دوباره)",
}


def infer_type(post: dict) -> str:
    media = post.get("media") or []
    if not media:
        return "متن"
    kinds = {m.get("kind") for m in media}
    if len(media) > 1:
        return "چندرسانه‌ای"
    k = next(iter(kinds))
    return {"photo": "عکس", "video": "ویدیو", "voice": "وویس",
            "audio": "صوت", "gif": "گیف", "file": "فایل"}.get(k, k or "رسانه")


def export_csv(store, path) -> int:
    """خروجی وضعیت همهٔ پست‌ها؛ خروجی: تعداد ردیف‌ها."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(HEADERS)
        for mid in store.ids_sorted():
            m = store.get(mid) or {}
            files = m.get("files") or []
            text = (m.get("text") or "").replace("\n", " ").strip()
            w.writerow([
                mid,
                m.get("date_jalali") or "",
                m.get("date_iso") or "",
                STATUS_FA.get(m.get("status", ""), m.get("status", "")),
                infer_type(m),
                m.get("views") or "",
                len(files),
                text[:80] + ("…" if len(text) > 80 else ""),
                m.get("forwarded") or "",
                "؛".join(Path(x).name for x in files),
                "بله" if m.get("selected", True) else "خیر",
            ])
            n += 1
    return n
