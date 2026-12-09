# -*- coding: utf-8 -*-
"""زمان‌بندی خودکار: پارس ساعت و محاسبهٔ اجرای بعدی."""
import re
from datetime import datetime, timedelta


def parse_hhmm(s: str):
    """«۰۲:۳۰» یا «2:30» → (h, m) یا None."""
    if not s:
        return None
    s = str(s).strip()
    s = s.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", s)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return (h, mi)


def next_run(now: datetime, hhmm: str) -> datetime:
    """نخستین لحظهٔ بعد از now که ساعت hhmm رسیده باشد (امروز یا فردا)."""
    p = parse_hhmm(hhmm)
    if not p:
        raise ValueError(f"ساعت نامعتبر: {hhmm}")
    cand = now.replace(hour=p[0], minute=p[1], second=0, microsecond=0)
    if cand <= now:
        cand += timedelta(days=1)
    return cand


def minutes_until(now: datetime, hhmm: str) -> float:
    return max(0.0, (next_run(now, hhmm) - now).total_seconds() / 60.0)
