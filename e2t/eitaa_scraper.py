# -*- coding: utf-8 -*-
"""اسکرپ کامل کانال ایتا از طریق مرورگر (پیش‌نمایش عمومی eitaa.com) — بدون API.

مرورگرِ کنترل‌شده، صفحهٔ کانال را باز می‌کند؛ صفحات قدیمی‌تر با fetch داخل همان
صفحه (هم‌مبدا، با کوکی‌های مرورگر) خوانده می‌شوند. پارسر با چند استراتژی
انتخابگر کار می‌کند تا با تغییر جزئی ظاهر ایتا هم به‌-roz کار کند.
"""
import html as htmllib
import re
import time
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, NavigableString, Tag

from . import jalali

MSG_ANCHOR_RE = re.compile(r"/s/([A-Za-z0-9_\-\.]+)/(\d+)")
BG_URL_RE = re.compile(r"url\((['\"]?)([^\"')]+)\1\)", re.I)
EXT_RE = re.compile(r"\.(jpe?g|png|gif|webp|mp4|mov|mkv|mp3|ogg|oga|m4a|wav|pdf|zip|rar|apk|docx?|xlsx?|pptx?|txt|opus|webm)(\?|$)", re.I)

# الگوهایی که لوگو/آواتار هستند و نباید به‌عنوان رسانهٔ پست ذخیره شوند
NOISE_PAT = ("/img/", ".svg", "logo", "emoji/", "/static/")

FETCH_JS = (
    "async (u) => { const r = await fetch(u, {credentials: 'include'});"
    " if (!r.ok) throw new Error('HTTP ' + r.status); return await r.text(); }"
)

EXT_BY_CTYPE = {
    "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png",
    "image/webp": ".webp", "image/gif": ".gif",
    "video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov",
    "audio/ogg": ".ogg", "audio/mpeg": ".mp3", "audio/mp4": ".m4a",
    "audio/wav": ".wav", "audio/x-wav": ".wav",
    "application/pdf": ".pdf", "application/zip": ".zip",
    "application/x-rar-compressed": ".rar",
    "application/vnd.android.package-archive": ".apk",
    "application/octet-stream": "",
    "text/plain": ".txt",
}

EXT_BY_KIND = {"photo": ".jpg", "gif": ".gif", "video": ".mp4", "voice": ".ogg",
               "audio": ".mp3", "file": ".dat"}


def _kind_from_classes(classes: str, base: str) -> str:
    """دقیق‌تر کردن نوع رسانه با تلماح کلاس‌ها (وویس/ویدیو گرد/گیف/…)."""
    c = (classes or "").lower()
    if "voice" in c or "audio" in c:
        return "voice"
    if "gif" in c:
        return "gif"
    if "round" in c or "videonote" in c or "video_note" in c:
        return "video"
    if "video" in c or "clip" in c:
        return "video"
    return base


def resolve_post_years(posts, today=None):
    """استنتاج سالِ تاریخِ «روز+ماه» ایتا از ترتیب پست‌ها (جدید → قدیم).

    شروع با سالِ امروز؛ اگر ماه/روزِ جدیدترین پست جلوتر از امروز بود یعنی
    سال قبل است. هر جا ماه/روز در مسیرِ رفتن به عقب «جلو» پرید، یک سال کم می‌شود.
    (اگر کانال بیش از یک سال وقفه داشته باشد ممکن است سالِ بخش قدیمی یک سال
    خطا داشته باشد — وبِ ایتا سال را نمایش نمی‌دهد.)
    """
    today = today or jalali.today_j()
    tmd = (today.month, today.day)
    year = None
    prev = None
    for p in posts:  # newest → oldest
        jm, jd = p.get("jm"), p.get("jd")
        if not jm:
            p["jy"] = None
            continue
        if year is None:
            year = today.year if (jm, jd) <= tmd else today.year - 1
        elif (jm, jd) > prev:
            year -= 1
        p["jy"] = year
        prev = (jm, jd)
    return posts

SEL_MESSAGE = [
    "div.tgme_widget_message",
    "div[class*='message']",
    "article[class*='message']",
    "article",
    "div[class*='post']",
    "li[class*='message']",
]


def normalize_channel(v: str) -> str:
    """از هر ورودی (نام، @name، لینک کامل، لینک permalink) نام کانال را درمی‌آورد."""
    v = (v or "").strip()
    if not v:
        return ""
    m = re.search(r"eitaa\.com/(?:s/)?@?([A-Za-z0-9_\-\.]+)", v)
    if m:
        return m.group(1)
    return v.lstrip("@").strip("/ ")


class ScrapeError(Exception):
    pass


# ---------------------------------------------------------------- text helpers
def html_to_text(el) -> str:
    """تبدیل HTML پست به متن ساده با حفظ خطوط و لینک‌ها."""
    if el is None:
        return ""
    parts = []

    def append_text(s: str):
        parts.append(s)

    def walk(node):
        if isinstance(node, NavigableString):
            append_text(str(node))
            return
        if not isinstance(node, Tag):
            return
        name = (node.name or "").lower()
        if name == "br":
            append_text("\n")
            return
        if name in ("script", "style", "template"):
            return
        href = node.get("href") if isinstance(node, Tag) else None
        if name in ("p", "div", "blockquote", "li", "tr", "video", "table", "ul", "ol", "figure", "pre"):
            if parts and not parts[-1].endswith("\n"):
                append_text("\n")
        for ch in node.children:
            walk(ch)
        if href:
            t = node.get_text(" ", strip=True)
            if (href.startswith("http") or href.startswith("tg://")) and href not in t:
                append_text(f" ({href})")
        if name in ("p", "div", "blockquote", "li", "tr", "video", "table", "ul", "ol", "figure", "pre", "h1", "h2", "h3", "h4", "h5", "h6"):
            if parts and not parts[-1].endswith("\n"):
                append_text("\n")

    walk(el)
    text = "".join(parts)
    text = htmllib.unescape(text)
    lines = [ln.rstrip() for ln in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def _classes_of(*els) -> str:
    out = []
    for e in els:
        if isinstance(e, Tag):
            out.extend(e.get("class") or [])
    return " ".join(out).lower()


def _is_noise(url: str, el=None, parent=None) -> bool:
    u = (url or "").lower()
    if not u or u.startswith("data:") or u.startswith("blob:"):
        return True
    if any(p in u for p in NOISE_PAT):
        return True
    cls = _classes_of(el, parent)
    if "avatar" in cls or "user-photo" in cls:
        return True
    return False


def _best_blocks(soup: BeautifulSoup):
    """مثلثاتی: بهترین کانتینرِ پست‌ها را پیدا می‌کند (منطقی‌ترین تعداد بلاک)."""
    best = []
    for sel in SEL_MESSAGE:
        try:
            blocks = [b for b in soup.select(sel) if b.find("a", href=MSG_ANCHOR_RE)]
        except Exception:
            continue
        if len(blocks) > len(best):
            best = blocks
            if sel == SEL_MESSAGE[0]:
                break
    # حذف کانتینرهای تو در تو — فقط داخلی‌ترین‌ها
    inner = []
    for b in best:
        if not any(o is not b and o in b.descendants for o in best):
            inner.append(b)
    return inner


# ---------------------------------------------------------------- scraper
class EitaaScraper:
    def __init__(self, session, channel: str, base_url: str, store, log=print,
                 page_delay: float = 0.6, debug: bool = False, progress=None,
                 date_from: str = "", date_to: str = ""):
        self.session = session
        self.channel = channel
        self.base = base_url.rstrip("/")
        self.store = store
        self.log = log
        self.page_delay = page_delay
        self.debug = debug
        self.progress = progress or (lambda p: None)
        self.date_from, self.date_to = date_from or "", date_to or ""
        self._page = None
        self._dump_count = 0
        f_iso, t_iso, f_lbl, t_lbl = jalali.range_to_iso(self.date_from, self.date_to)
        self._from_iso, self._to_iso = f_iso, t_iso
        self._range_label = (f_lbl or "ابتدا", t_lbl or "انتها")

    # ---------- urls ----------
    def channel_url(self, before=None) -> str:
        u = f"{self.base}/{self.channel}"
        if before is not None:
            u += f"?before={before}&q="
        return u

    # ---------- page / fetch ----------
    def _ensure_page(self):
        p = self._page
        if p is not None and not p.is_closed():
            try:
                netloc = urlparse(p.url).netloc
                if netloc == urlparse(self.base).netloc:
                    return p
            except Exception:
                pass
        p = self.session.find_page(self.base)
        if p is None:
            p = self.session.context.new_page()
            p.goto(self.channel_url(), wait_until="domcontentloaded", timeout=60000)
        self._page = p
        return p

    def _fetch_html(self, before=None) -> str:
        page = self._ensure_page()
        url = self.channel_url(before)
        try:
            return page.evaluate(FETCH_JS, url)
        except Exception:
            # شاید صفحه بسته شده؛ دوباره باز کن
            try:
                self._page = None
                page = self._ensure_page()
                return page.evaluate(FETCH_JS, url)
            except Exception as e:
                raise ScrapeError(f"خواندن صفحهٔ {url} ممکن نشد: {e}")

    def _dump_debug(self, html: str, tag: str):
        from .config import DEBUG_DIR
        DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        self._dump_count += 1
        path = DEBUG_DIR / f"{self.channel}_{tag}_{self._dump_count}.html"
        path.write_text(html, encoding="utf-8", errors="ignore")
        self.log(f"  ⚠️ نسخهٔ کامل صفحه برای دیباگ ذخیره شد: {path}")
        return path

    # ---------- parsing ----------
    def parse_posts(self, html: str):
        soup = BeautifulSoup(html, "html.parser")
        blocks = _best_blocks(soup)
        posts = []
        for b in blocks:
            anch = b.find("a", href=MSG_ANCHOR_RE)
            if anch is None:
                continue
            m = MSG_ANCHOR_RE.search(anch.get("href", ""))
            if not m:
                continue
            mid = int(m.group(2))

            text_el = b.select_one(".tgme_widget_message_text")
            if text_el is None:
                cands = [t for t in b.select("[class*='text']") if t.get_text(strip=True)]
                text_el = max(cands, key=lambda t: len(t.get_text(strip=True)), default=None)
            if text_el is not None:
                text = html_to_text(text_el)
                html_snip = str(text_el)
            else:
                text = self._fallback_text(b)
                html_snip = ""

            media = self._collect_media(b)
            full_text = b.get_text(" ", strip=True)

            views = ""
            mv = re.search(r"([0-9۰-۹.,،\u0660-\u0669]+)\s*مشاهده", full_text)
            if mv:
                views = mv.group(1)

            forwarded = ""
            fwd_el = b.select_one("[class*='forwarded']")
            if fwd_el:
                forwarded = fwd_el.get_text(" ", strip=True)
            else:
                fm = re.search(r"هدایت شده از\s+([^\n]+)", b.get_text("\n", strip=True))
                if fm:
                    forwarded = fm.group(1).strip()

            time_txt = ""
            t_el = b.select_one("[class*='time']") or anch
            if t_el is not None:
                time_txt = t_el.get_text(strip=True)

            # تاریخ «روز + ماه» (سال در وب ایتا نمایش داده نمی‌شود؛ بعداً استنتاج می‌شود)
            date_txt = ""
            d_el = b.select_one("[class*='date']")
            if d_el is not None:
                date_txt = d_el.get_text(" ", strip=True)
            md = jalali.parse_post_date(date_txt) if date_txt else None
            if md is None:
                # fallback: آخرین «روز + نام ماه» داخل متن بلاک (فوتر آخر است)
                for m3 in jalali.POST_DATE_RE.finditer(jalali.norm_digits(full_text)):
                    md = (jalali.MONTHS[m3.group(2)], int(m3.group(1)))
                    date_txt = f"{m3.group(1)} {m3.group(2)}"

            posts.append({
                "id": mid,
                "text": text,
                "html": html_snip,
                "media": media,
                "views": views,
                "time": time_txt,
                "date": date_txt,
                "jm": md[0] if md else None,
                "jd": md[1] if md else None,
                "forwarded": forwarded,
            })
        return posts

    def _fallback_text(self, block) -> str:
        import copy
        c = copy.copy(block)
        for sel in ("[class*='time']", "[class*='views']", "[class*='photo']",
                    "[class*='video']", "[class*='file']", "[class*='avatar']",
                    "[class*='date']", "video", "audio", "img"):
            try:
                for el in c.select(sel):
                    el.decompose()
            except Exception:
                pass
        return c.get_text("\n", strip=True)

    def _collect_media(self, block):
        media, seen = [], set()

        def add(url, kind, el=None, parent=None):
            if not url:
                return
            url = urljoin(self.base + "/", url)
            if _is_noise(url, el, parent):
                return
            if url in seen:
                return
            seen.add(url)
            kind = _kind_from_classes(_classes_of(el, parent), kind)
            media.append({"url": url, "kind": kind})

        for el in block.descendants:
            if not isinstance(el, Tag):
                continue
            name = el.name
            parent = el.parent
            if name == "img":
                add(el.get("src") or el.get("data-src"), "photo", el, parent)
            elif name == "video":
                src = el.get("src") or ""
                if not src:
                    s = el.find("source")
                    src = s.get("src") if s is not None and isinstance(s, Tag) else ""
                add(src, "video", el, parent)
            elif name == "audio":
                src = el.get("src") or ""
                if not src:
                    s = el.find("source")
                    src = s.get("src") if s is not None and isinstance(s, Tag) else ""
                add(src, "voice", el, parent)
            elif name == "source":
                pk = _classes_of(el.parent)
                kind = "video" if "video" in pk else ("voice" if "audio" in pk or "voice" in pk else "photo")
                add(el.get("src"), kind, el, parent)
            elif name == "a":
                href = el.get("href") or ""
                if href and (EXT_RE.search(href) or "/download" in href):
                    em = EXT_RE.search(href)
                    ext = (em.group(1).lower() if em else "")
                    kind = "file"
                    if ext in ("jpg", "jpeg", "png", "gif", "webp"):
                        kind = "photo"
                    elif ext in ("mp4", "mov", "mkv", "webm"):
                        kind = "video"
                    elif ext in ("mp3", "ogg", "oga", "m4a", "wav", "opus"):
                        kind = "voice"
                    cls = _classes_of(el)
                    if "photo" in cls:
                        kind = "photo"
                    add(href, kind, el, parent)
            style = el.get("style") or ""
            if style and "url(" in style.lower():
                for m in BG_URL_RE.finditer(style):
                    cls = _classes_of(el)
                    kind = "photo"
                    if "video" in cls:
                        kind = "video"
                    add(m.group(2), kind, el, parent.parent)
        return media

    # ---------- downloading ----------
    def _req_get(self, url, attempts=3):
        last = None
        for i in range(attempts):
            try:
                resp = self.session.request.get(url, timeout=120000)
                if resp.status == 200:
                    return resp.body(), resp.headers.get("content-type", "")
                last = Exception(f"HTTP {resp.status}")
            except Exception as e:
                last = e
            time.sleep(1.5 * (i + 1))
        raise last if last else Exception("download failed")

    def _download_media_for(self, post):
        media = post.get("media") or []
        files = []
        for i, m in enumerate(media):
            existing = self.store.media_find(post["id"], i)
            if existing:
                files.append(existing)
                continue
            url, kind = m["url"], m["kind"]
            try:
                data, ctype = self._req_get(url)
            except Exception as e:
                self.log(f"    ✖ دانلود نشد ({i}): {url[:80]}… : {e}")
                continue
            em = EXT_RE.search(urlparse(url).path or "")
            ext = ("." + em.group(1).lower()) if em else EXT_BY_CTYPE.get((ctype or "").split(";")[0].strip().lower(), "")
            ext = ext or EXT_BY_KIND.get(kind, ".dat")
            rel = self.store.save_media_bytes(post["id"], i, data, ext)
            files.append(rel)
            mb = len(data) / (1024 * 1024)
            if mb >= 1:
                self.log(f"    ⬇ {rel} ({mb:.1f} MB)")
        if not media or len(files) == len(media):
            # همهٔ رسانه‌ها آماده‌اند (یا این پست اصلاً رسانه ندارد)
            post["files"] = files
            self.store.set_files(post["id"], files)
            self.store.set_status(post["id"], "downloaded")
        else:
            self.store.data["messages"][str(post["id"])]["files"] = files
            self.log("    ⚠ رسانهٔ این پست کامل نشد — در اجرای بعدی دوباره تلاش می‌شود.")

    # ---------- main loop ----------
    def _attach_dates(self, posts):
        """استنتاج سال + ساخت date_iso/date_jalali برای هر پست."""
        resolve_post_years(posts)
        for p in posts:
            if p.get("jm"):
                try:
                    p["date_iso"] = jalali.j2iso(p["jy"], p["jm"], p["jd"])
                    p["date_jalali"] = f"{p['jy']}/{p['jm']:02d}/{p['jd']:02d}"
                except Exception:
                    p["date_iso"] = None
                    p["date_jalali"] = ""
            else:
                p["date_iso"] = None
                p["date_jalali"] = ""

    def _in_range(self, p) -> bool:
        return jalali.in_range(p.get("date_iso"), self._from_iso, self._to_iso)

    def collect_all(self, stop_check=None):
        """کل تاریخچهٔ داخل بازهٔ تاریخ را می‌کاود. خروجی: تعداد پست‌های افزوده‌شده.

        resume هوشمند: در اجرای بعدی اول تازه‌ترین‌ها چک می‌شوند و بعد ادامهٔ
        تاریخچه. با فعال‌بودن بازهٔ تاریخ، پست‌های خارج از بازه ذخیره نمی‌شوند
        و وقتی به ابتدای بازه رسید، زودهنگام متوقف می‌شود.
        """
        ids = self.store.ids_sorted()
        known_min = min(int(i) for i in ids) if ids else None
        before = None

        if self._from_iso or self._to_iso:
            self.log(f"🗓 فیلتر تاریخ شمسی: از {self._range_label[0]} تا {self._range_label[1]}")

        self._ensure_page()

        pages = 0
        total_added = 0
        first = True
        jumped = False
        try:
            from .config import load as cfg_load
            max_pages = int(cfg_load().get("max_pages", 0) or 0)
        except Exception:
            max_pages = 0

        while True:
            html = self._fetch_html(before)
            posts = self.parse_posts(html)
            self._attach_dates(posts)

            if not posts:
                if first and not ids:
                    self._dump_debug(html, "empty")
                    raise ScrapeError(
                        "هیچ پستی از صفحه استخراج نشد!\n"
                        "  کانال خصوصی است یا ساختار صفحه تغییر کرده.\n"
                        "  فایل دیباگِ ذخیره‌شده در data/debug را بررسی کنید."
                    )
                break

            # تکمیل تاریخ پست‌های از قبل ذخیره‌شده (نسخه‌های قدیمی برنامه)
            for p in posts:
                if self.store.has(p["id"]):
                    m = self.store.get(p["id"])
                    if m and not m.get("date_iso") and p.get("date_iso"):
                        self.store.update_dates(p["id"], p["date_iso"], p["date_jalali"])

            seen_new = [p for p in posts if not self.store.has(p["id"])]
            added = 0
            for p in seen_new:
                if self._in_range(p):
                    self.store.add(p)
                    self._download_media_for(p)
                    added += 1
            if added:
                self.store.save()

            if seen_new:
                pages += 1
                total_added += added
                extra = f"، در بازه: {added}" if (self._from_iso or self._to_iso) else ""
                self.log(f"  • صفحهٔ {pages}: {len(seen_new)} پست جدید{extra} (مجموع: {len(self.store.ids_sorted())})")
                self.progress({"pages": pages, "total": len(self.store.ids_sorted()),
                               "added": added})
                before = min(int(p["id"]) for p in posts)
            else:
                # تازه‌ترین‌ها چیز جدید ندارند؛ اگر گپ/ادامهٔ تاریخچه داریم، مستقیم
                # به قدیمی‌ترین پستِ ذخیره‌شده برو (resume وسطِ راه یا پُر کردن گپ)
                if not jumped and known_min is not None and (before is None or before > known_min):
                    before = known_min
                    jumped = True
                    first = False
                    continue
                break

            first = False
            if self._from_iso and posts[0].get("date_iso") and posts[0]["date_iso"] < self._from_iso:
                self.log("  🗓 به ابتدای بازهٔ تاریخ رسیدیم — توقف زودهنگام.")
                break
            if max_pages and pages >= max_pages:
                self.log(f"  (به سقف {max_pages} صفحه رسیدیم — بقیه با «ادامهٔ دانلود»)")
                break
            if stop_check and stop_check():
                self.log("  ⏸ توقف خواسته شد — وضعیت ذخیره شد؛ بعداً ادامه دهید.")
                break
            time.sleep(self.page_delay)

        self.store.save()
        return total_added

    def retag_dates(self, stop_check=None):
        """تکمیل تاریخ پست‌های ذخیره‌شدهٔ قدیمی با یک گذر کامل روی صفحات کانال."""
        ids = self.store.ids_sorted()
        if not ids:
            return 0
        min_stored = min(int(i) for i in ids)
        self._ensure_page()
        before = None
        updated = 0
        guard = 0
        while True:
            guard += 1
            if guard > 20000:
                break
            html = self._fetch_html(before)
            posts = self.parse_posts(html)
            self._attach_dates(posts)
            if not posts:
                break
            for p in posts:
                if self.store.has(p["id"]):
                    m = self.store.get(p["id"])
                    if m and not m.get("date_iso") and p.get("date_iso"):
                        self.store.update_dates(p["id"], p["date_iso"], p["date_jalali"])
                        updated += 1
            low = min(int(p["id"]) for p in posts)
            self.store.save()
            if low <= 1 or low < min_stored:
                break
            if stop_check and stop_check():
                break
            before = low
            time.sleep(self.page_delay)
        self.store.save()
        return updated
