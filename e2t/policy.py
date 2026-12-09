# -*- coding: utf-8 -*-
"""سیاست‌های متنی و کنترل ارسال: کلمات کلیدی، امضا، الگوها، ضدفلود، سقف‌ها، فشرده‌سازی."""
import os
import re
import shutil
import subprocess
from pathlib import Path

# ---------------- keywords ----------------

def parse_keywords(s: str):
    """«کلمات» با ویرگول/خط جدید/نقطه‌ویرگول جدا می‌شوند."""
    if not s:
        return []
    return [k.strip() for k in re.split(r"[,;\n]+", s) if k.strip()]


def parse_patterns(s: str):
    """الگوهای regex (با «;;» یا خط جدید جدا — همان فرمت راهنما).

    جداکردن با ویرگول انجام نمی‌شود چون خودِ regexها ممکن است ویرگول
    داشته باشند (مثل `\\d{2,3}`). نامعتبر نادیده گرفته می‌شود.
    """
    if not s:
        return []
    out = []
    for p in re.split(r";;|\n", str(s)):
        p = p.strip()
        if not p:
            continue
        try:
            out.append(re.compile(p, re.IGNORECASE))
        except re.error:
            continue
    return out


def filter_text(text: str, include, exclude, mode="simple"):
    """(اجازه_ارسال, دلیل). include: اگر خالی نباشد باید دست‌کم یکی پیدا شود
    (OR). exclude: اگر هر کدام پیدا شود رد می‌شود — برنده است."""
    text = text or ""
    mode = mode or "simple"

    def hit(kw):
        if mode == "regex":
            try:
                return re.search(kw, text, re.IGNORECASE) is not None
            except re.error:
                return False
        return kw.lower() in text.lower()

    if exclude and any(hit(k) for k in exclude):
        return False, "کلمهٔ مستثنی"
    if include and not any(hit(k) for k in include):
        return False, "کلمهٔ شامل پیدا نشد"
    return True, ""


# ---------------- strip + watermark ----------------

def apply_strip(text: str, patterns) -> str:
    """حذف الگوها (مثلاً امضاهای تکراری انتهای پست) + جمع‌کردن فاصله‌های اضافی."""
    if not patterns or not text:
        return text or ""
    for pat in patterns:
        text = pat.sub("", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


class _SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def apply_watermark(text: str, template: str, variables: dict) -> str:
    """افزودن امضا/واترمارک با متغیرها: {channel} {date} {time} {views} {id} {url}."""
    if not template or not template.strip():
        return text or ""
    try:
        tail = template.format_map(_SafeDict(variables))
    except Exception:
        tail = template
    text = (text or "").strip()
    return (text + "\n\n" + tail) if text else tail


def watermark_vars(post: dict, channel: str) -> dict:
    ch = channel or ""
    pid = post.get("id", "")
    return {
        "channel": ch,
        "date": post.get("date_jalali") or post.get("date") or "",
        "time": post.get("time") or "",
        "views": post.get("views") or "",
        "id": pid,
        "url": f"https://eitaa.com/{ch}/{pid}" if ch else "",
    }


# ---------------- flood guard ----------------

class FloodGuard:
    """تشخیص پیام فلود/محدودیت ارسال و افزایش مکث برای تلاش بعدی."""
    FLOOD_RE = re.compile(r"Too Many Requests|Flood|429|Too many|slow down", re.IGNORECASE)

    def __init__(self, base_delay: float, mult_max: float = 16.0):
        self.base = float(base_delay)
        self.mult = 1.0
        self.mult_max = mult_max

    @classmethod
    def is_flood(cls, err) -> bool:
        return bool(cls.FLOOD_RE.search(str(err) or ""))

    def on_error(self) -> float:
        """مکثِ لازم قبل از تلاش بعدی (برحسبه ۲ برابر)."""
        self.mult = min(self.mult_max, self.mult * 2)
        return self.base * self.mult

    def on_ok(self):
        self.mult = max(1.0, self.mult / 2)


# ---------------- size caps ----------------

def file_mb(path) -> float:
    try:
        return Path(path).stat().st_size / (1024 * 1024)
    except OSError:
        return 0.0


class SizeCap:
    """سقف حجم: هر فایل و مجموع ارسال‌های همین اجرا."""
    def __init__(self, max_media_mb: float = 0, max_total_mb: float = 0):
        self.max_media = float(max_media_mb or 0)
        self.max_total = float(max_total_mb or 0)
        self.used = 0.0

    def file_too_big(self, path) -> bool:
        return self.max_media > 0 and file_mb(path) > self.max_media

    def would_exceed(self, paths) -> bool:
        if self.max_total <= 0:
            return False
        add = sum(file_mb(p) for p in paths)
        return self.used + add > self.max_total

    def charge(self, paths):
        self.used += sum(file_mb(p) for p in paths)


# ---------------- media compression ----------------

def find_ffmpeg():
    """ffmpeg سیستم، وگرنه نسخهٔ همراه Playwright."""
    p = shutil.which("ffmpeg")
    if p:
        return p
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright"
    else:
        base = Path.home() / ".cache" / "ms-playwright"
    try:
        for h in sorted(base.glob("ffmpeg-*")):
            for name in ("ffmpeg-win.exe", "ffmpeg-linux", "ffmpeg-mac", "ffmpeg"):
                c = h / name
                if c.exists():
                    return str(c)
    except OSError:
        pass
    return None


def maybe_compress(src, max_mb: float, log=print):
    """اگر فایل بزرگ‌تر از max_mb باشد فشرده کند. خروجی: مسیر فایل جدید یا None
    (یعنی بدون تغییر). هر شکستی بی‌صدا به حالت اصلی برمی‌گردد."""
    src = Path(src)
    if max_mb is None or float(max_mb) <= 0:
        return None
    if file_mb(src) <= float(max_mb):
        return None
    ff = find_ffmpeg()
    if not ff:
        log("    ⚠ ffmpeg پیدا نشد — فشرده‌سازی انجام نشد.")
        return None
    dst = src.with_name(src.stem + "_min" + src.suffix)
    try:
        subprocess.run(
            [ff, "-y", "-i", str(src),
             "-vf", "scale='min(1280,iw)':-2",
             "-b:v", "1500k", "-b:a", "96k",
             str(dst)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300,
        )
    except Exception as e:
        log(f"    ⚠ فشرده‌سازی شکست خورد ({e}) — همان فایل اصلی ارسال می‌شود.")
        try:
            dst.unlink(missing_ok=True)
        except OSError:
            pass
        return None
    if dst.exists() and 0 < dst.stat().st_size < src.stat().st_size:
        log(f"    🗜 {src.name}: {file_mb(src):.1f}MB → {file_mb(dst):.1f}MB")
        return dst
    try:
        dst.unlink(missing_ok=True)
    except OSError:
        pass
    return None


# ---------------- rich text (HTML subset) ----------------

RICH_TAGS = {"b", "strong", "i", "em", "u", "s", "a", "code", "pre", "br"}


def html_subset(html: str) -> str:
    """نگه‌داشتن فقط تگ‌های فرمت‌بندی مجاز؛ بقیه تگ‌ها حذف (متن می‌ماند)."""
    if not html:
        return ""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        for el in list(soup.find_all(True)):
            if el.name not in RICH_TAGS:
                el.unwrap()
            elif el.name == "a":
                href = el.get("href")
                el.attrs = {"href": href} if href else {}
            else:
                el.attrs = {}
        return str(soup)
    except Exception:
        return ""


def has_formatting(html: str) -> bool:
    if not html:
        return False
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        return any(el.name in RICH_TAGS - {"br"} for el in soup.find_all(True))
    except Exception:
        return False
