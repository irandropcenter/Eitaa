# -*- coding: utf-8 -*-
"""رانندهٔ ارسال به نسخه‌های وب پیام‌رسان‌ها — بدون API، فقط کنترل مرورگر.

استراتژی ضد-شکنندگی (برای تلگرام/بله/روبیکا):
  • پیدا کردن فایل-اینپوت‌های مخفی صفحه و ست مستقیم فایل‌ها
  • پیدا کردن contenteditable/textarea قابل‌دیدن پایین صفحه به‌عنوان ویرایشگر
  • دکمهٔ ارسال با چند انتخابگر (انگلیسی/فارسی) + fallback کلید Enter
  • در صورت شکست هر مرحله → «کمک اپراتور»: پیام/دیالوگ به اپراتور و ادامهٔ کار
"""
import re
import time

from . import policy

CAPTION_LIMIT = 1024

class StopRequested(Exception):
    """کاربر وسط آپلود توقف زده — بدون تغییر وضعیت پست، صف باید بایستد."""


JS_COMPOSER_STATE = """() => {
  const eds = [...document.querySelectorAll('[contenteditable="true"],[contenteditable=""]')]
    .filter(e => e.offsetParent !== null);
  const ed = eds.length ? eds[eds.length - 1] : null;   // پایین‌ترین = ویرایشگر پیام
  const text = ed ? (ed.innerText || '').trim() : '';
  let files = 0;
  document.querySelectorAll('input[type=file]').forEach(i => {
    try { files += i.files ? i.files.length : 0; } catch (e) {}
  });
  const uploading = !!document.querySelector(
    '[class*="progress"]:not([style*="display: none"]):not([style*="display:none"]),' +
    '[class*="uploading"],[class*="is-loading"],[class*="spinner"][class*="active"]');
  const msgCount = document.querySelectorAll('[class*="message"]').length;
  // وضعیت آخرین پیام ارسالی: ساعت(در صف) / تیک(ارسال‌شده) / چشم(دیده‌شده)
  const msgs = [...document.querySelectorAll('[class*="message"]:not([class*="placeholder"])')];
  const last = msgs[msgs.length - 1];
  let msgStatus = {found: false, pending: false, sent: false, eye: false};
  if (last) {
    const stEls = [...last.querySelectorAll(
      '[class*="status"],[class*="tick"],[class*="check"],[class*="state"]')];
    const stCls = stEls.map(e => (e.className && e.className.baseVal !== undefined
      ? e.className.baseVal : (e.className || ''))).join(' ').toLowerCase();
    const stTxt = stEls.map(e => e.textContent || '').join('');
    msgStatus = {
      found: true,
      pending: /sending|upload|clock|pending|spinner|progress/.test(stCls)
               || /🕐|🕓|⏳/.test(stTxt),
      sent: /tick|check|sent|double|read|delivered|ok/.test(stCls) || /✓|✔/.test(stTxt),
      eye: /eye|seen|read/.test(stCls),
    };
  }
  return {text, files, uploading, msgCount, msgStatus};
}"""
TEXT_LIMIT = 4096

SEND_RE = r"send|ارسال"

JS_FILE_INPUTS = """() => {
  const out = [];
  document.querySelectorAll('input[type=file]').forEach((el, i) => {
    out.push({
      i,
      accept: el.getAttribute('accept') || '',
      multiple: !!el.multiple,
      avatar: !!el.closest('[class*=avatar], [class*=profile], [class*=edit-]'),
    });
  });
  return out;
}"""

JS_VISIBLE = """(sel) => {
  const vis = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 10 && r.height > 10 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  return Array.from(document.querySelectorAll(sel)).filter(vis).length;
}"""

JS_EDITABLE_COUNT = """() => {
  const vis = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 10 && r.height > 10 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  return Array.from(document.querySelectorAll('div[contenteditable="true"], textarea')).filter(vis).length;
}"""

JS_LOGIN_MARKERS = """() => {
  const sels = ['input[type=tel]', '.qr-login', '.auth-form',
                'input[placeholder*="شماره"]', 'input[name*=phone i]'];
  for (const s of sels) { try { if (document.querySelector(s)) return true; } catch (e) {} }
  const t = (document.body && document.body.innerText) || '';
  return /ورود|کد تایید|کد تأیید|Enter your number|phone number|LOG ?IN/i.test(t.slice(0, 4000));
}"""

JS_SET_TEXT = """(args) => {
  const vis = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 10 && r.height > 10 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const els = Array.from(document.querySelectorAll('div[contenteditable="true"], textarea')).filter(vis);
  const el = els.length ? els[els.length - 1] : null;   // پایین‌ترین = ویرایشگر پیام
  if (!el) return false;
  el.focus();
  if (el.tagName === 'TEXTAREA' || el.tagName === 'INPUT') {
    el.value = args.text;
    el.dispatchEvent(new Event('input', {bubbles: true}));
  } else {
    document.execCommand('selectAll', false, null);
    document.execCommand('insertText', false, args.text);
    const cur = (el.innerText || el.textContent || '').trim();
    if (cur !== args.text.trim()) {
      el.textContent = args.text;
      el.dispatchEvent(new Event('input', {bubbles: true}));
    }
  }
  return true;
}"""

JS_CLICK_SEND = """() => {
  const vis = el => el && el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0;
  const cands = Array.from(document.querySelectorAll('button, [role=button], a, .btn-send'));
  for (const el of cands) {
    if (!vis(el)) continue;
    const cls = (el.className && el.className.baseVal !== undefined) ? String(el.className.baseVal) : String(el.className || '');
    const lbl = ((el.getAttribute('aria-label') || '') + ' ' + (el.title || '')).toLowerCase();
    if (new RegExp('%SEND%', 'i').test(cls) || new RegExp('%SEND%', 'i').test(lbl)) {
      el.click(); return 'clicked';
    }
  }
  return 'none';
}""".replace("%SEND%", SEND_RE)

JS_PEER_TITLES = """() => {
  const out = [];
  document.querySelectorAll('.peer-title, [class*=peer-title], [class*=chat-title]').forEach(e => {
    const t = (e.textContent || '').trim();
    if (t) out.push(t);
  });
  return out.slice(0, 8);
}"""


def split_text(text: str, limit: int = 4000):
    """شکستن متن بلند به تکه‌های مجاز، ترجیحاً روی سطر جدید."""
    parts = []
    rest = text
    while len(rest) > limit:
        cut = rest.rfind("\n", 0, limit)
        if cut < int(limit * 0.5):
            cut = limit
        parts.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip("\n")
    if rest:
        parts.append(rest)
    return parts


def build_rules(cfg, platform: str):
    """قوانین تبدیل لینک/آیدی برای یک مقصد — طولانی‌ترین اول."""
    rules = []
    for r in (cfg.get("replacements") or []):
        find = (r.get("find") or "").strip()
        to = (r.get("to") or {})
        repl = (to.get(platform) or "").strip()
        if find and repl:
            rules.append((find, repl))
    rules.sort(key=lambda x: len(x[0]), reverse=True)
    return rules


def apply_replacements(text: str, rules):
    """اعمال قوانین (بدون حساسیت به بزرگی/کوچکی حروف لاتین).

    جایگزینی با lambda انجام می‌شود تا بک‌اسلش‌های خودِ جایگزین
    (مثل `C:\\new`) به‌عنوان گروه/کنترل regex تفسیر نشوند.
    """
    for find, repl in rules:
        try:
            text = re.compile(re.escape(find), re.IGNORECASE).sub(lambda _m, r=repl: r, text)
        except Exception:
            text = text.replace(find, repl)
    return text


class WebComposer:
    """رانندهٔ عمومی برای یک پیام‌رسانِ مقصد (نسخهٔ وب)."""
    key = "base"

    def __init__(self, session, cfg, log=print, prompt=None):
        self.session = session
        self.cfg = cfg
        self.log = log
        # prompt(spec) -> bool : از اپراتور کمک می‌گیرد (True = ادامه/انجام شد)
        self.prompt = prompt or (lambda spec: True)
        self.page = None
        from .platforms import PLATFORMS
        self.info = PLATFORMS.get(self.key, {"label": self.key, "base": "about:blank"})

    # ---------- basics ----------
    @property
    def label(self):
        return self.info["label"]

    def _base(self):
        # اجازهٔ بازنویسی آدرس پایه (برای تست یا آدرس‌های جایگزین)
        override = (self.cfg or {}).get(f"{self.key}_base")
        return str(override or self.info["base"]).rstrip("/")

    def open(self):
        """باز کردن/یافتن تب پیام‌رسان؛ از بین صفحاتِ هم‌مبنا، صفحه‌ای که
        واقعاً ویرایشگر پیام یا فرم ورود دارد انتخاب می‌شود."""
        url = self._base() + "/"
        cands = self.session.find_pages(self._base())
        chosen = None
        for p in cands:
            try:
                self.page = p
                if self._composer_visible() or self._login_marker():
                    chosen = p
                    break
            except Exception:
                continue
        if chosen is None and cands:
            chosen = cands[0]  # شاید هنوز در حال بارگذاری است
        if chosen is None or chosen.is_closed():
            chosen = self.session.context.new_page()
            chosen.goto(url, wait_until="domcontentloaded", timeout=60000)
        self.page = chosen
        return self.page

    def _composer_visible(self) -> bool:
        try:
            return bool(self.page.evaluate(JS_EDITABLE_COUNT))
        except Exception:
            return False

    def _login_marker(self) -> bool:
        try:
            return bool(self.page.evaluate(JS_LOGIN_MARKERS))
        except Exception:
            return False

    # ---------- login ----------
    def wait_ready(self, stop_check=None):
        """صبر برای آماده‌شدن پیام‌رسان (لاگین‌بودن). اگر خودکار نشد → کمک اپراتور."""
        if self._composer_visible():
            self.log(f"✓ {self.label} آماده است.")
            return True
        self.log(f"⏳ در حال بررسی وضعیت ورود به {self.label} …")
        end = time.time() + 15
        while time.time() < end:
            if stop_check and stop_check():
                return False
            if self._composer_visible():
                self.log(f"✓ {self.label} آماده است.")
                return True
            time.sleep(0.5)
        tries = 0
        while tries < 5:
            tries += 1
            if stop_check and stop_check():
                return False
            if self._composer_visible():
                self.log(f"✓ {self.label} آماده شد.")
                return True
            again = self.prompt({
                "kind": "login",
                "platform": self.label,
                "text": (f"در پنجرهٔ مرورگر، وارد {self.label} شو (لاگین بار اول است).\n"
                         f"وقتی وارد شدی و لیست گفتگوها را می‌بینی، «ادامه» را بزن."),
            })
            if not again:
                return False
        self.log(f"✖ {self.label}: ویرایشگر پیام پیدا نشد.")
        return False

    # ---------- chat ----------
    def chat_urls(self, target: str):
        return []

    def _verify_chat(self) -> bool:
        return self._composer_visible()

    def open_chat(self, target: str):
        self.log(f"🎯 باز کردن مقصد {self.label}: {target or 'انتخاب دستی'}")
        if target and target.lower() != "manual":
            for url in self.chat_urls(target):
                try:
                    self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
                except Exception:
                    pass
                time.sleep(3)
                if self._verify_chat():
                    self.log(f"✓ چت مقصد باز شد ({self.label}).")
                    return True
        ok = self.prompt({
            "kind": "open_chat",
            "platform": self.label,
            "text": (f"در مرورگر، داخل {self.label} گفتگوی مقصد (کانال خودت) را باز کن.\n"
                     f"وقتی پنجرهٔ نوشتن پیام پایین صفحه دیده شد، «ادامه» را بزن."),
        })
        if not ok:
            return False
        end = time.time() + 10
        while time.time() < end:
            if self._verify_chat():
                self.log(f"✓ چت مقصد باز شد ({self.label}).")
                return True
            time.sleep(0.5)
        self.log(f"⚠ پنجرهٔ نوشتن پیام در {self.label} دیده نشد — ادامه می‌دهم، در صورت خطا از تو کمک می‌گیرم.")
        return True

    # ---------- composer helpers ----------
    def _fill_editable(self, text: str):
        try:
            ok = self.page.evaluate(JS_SET_TEXT, {"text": text})
        except Exception:
            ok = False
        if not ok:
            raise RuntimeError("ویرایشگر پیام پیدا نشد.")

    def _set_files(self, files) -> bool:
        inputs = self.page.evaluate(JS_FILE_INPUTS)
        many = len(files) > 1

        def score(inp):
            s = 0
            acc = (inp.get("accept") or "").lower()
            if inp.get("avatar"):
                s -= 50
            if "image" in acc:
                s += 10
            if many and inp.get("multiple"):
                s += 6
            if "video" in acc:
                s += 3
            if not acc or acc in ("*", "*/*"):
                s += 2
            return s

        ordered = sorted(inputs, key=score, reverse=True)
        loc = self.page.locator("input[type=file]")
        for inp in ordered:
            try:
                loc.nth(inp["i"]).set_input_files([str(f) for f in files], timeout=8000)
                return True
            except Exception:
                continue
        return False

    def _click_send(self) -> bool:
        try:
            if self.page.evaluate(JS_CLICK_SEND) == "clicked":
                return True
        except Exception:
            pass
        try:
            self.page.keyboard.press("Enter")
            return True
        except Exception:
            return False

    def _manual_rescue(self, ptext: str, files) -> bool:
        """حالت نجات: اپراتور خودش پیام را می‌فرستد؛ برنامه ادامه می‌دهد."""
        spec = {
            "kind": "rescue",
            "platform": self.label,
            "text": (f"ارسال خودکار این پست در {self.label} ممکن نشد.\n"
                     f"می‌توانی دستی بفرستی (فایل‌ها و کپشن در ادامه آمده) و «انجام شد» بزنی، یا این پست را رد کنی."),
            "files": [str(f) for f in (files or [])],
            "caption": ptext or "",
        }
        return bool(self.prompt(spec))

    def _fill_rich(self, html: str) -> bool:
        """درج HTML غنی (بولد/لینک/…) در ویرایشگر با insertHTML. شکست → False."""
        if not html:
            return False
        try:
            ok = self.page.evaluate(
                """(h) => {
                    const eds = [...document.querySelectorAll('[contenteditable="true"],[contenteditable=""]')]
                        .filter(e => e.offsetParent !== null);
                    if (!eds.length) return false;
                    const ed = eds[eds.length - 1];   // پایین‌ترین = ویرایشگر پیام (همان JS_SET_TEXT)
                    ed.focus();
                    ed.innerHTML = '';
                    let done = false;
                    try { done = document.execCommand('insertHTML', false, h); } catch (e) { return false; }
                    return done && (ed.innerText || '').trim().length > 0;
                }""", html)
            return bool(ok)
        except Exception:
            return False

    def _wait_attached(self, stop_check=None) -> bool:
        """بعد از چسباندن فایل: صبر تا آپلودِ پیوست تمام شود (نشانگر پیشرفت برود)."""
        deadline = time.time() + float((self.cfg or {}).get("upload_timeout", 600) or 600)
        stable = 0
        while time.time() < deadline:
            if stop_check and stop_check():
                raise StopRequested()
            try:
                st = self.page.evaluate(JS_COMPOSER_STATE)
            except Exception:
                st = {"uploading": False}
            if not st.get("uploading"):
                stable += 1
                if stable >= 2:  # دو بررسی پیاپی پایدار
                    return True
            else:
                stable = 0
            time.sleep(0.6)
        return False

    def _msg_count(self):
        """تعداد پیام‌های چت قبل از ارسال؛ اگر خواندن ممکن نشد None (یعنی فقط
        سیگنال‌های ویرایشگر معتبرند، نه شمارندهٔ پیام)."""
        try:
            return int(self.page.evaluate(JS_COMPOSER_STATE).get("msgCount", 0) or 0)
        except Exception:
            return None

    def _wait_sent(self, msg_before, stop_check=None) -> bool:
        """تا از اتمام واقعی ارسال مطمئن نشویم، پست بعدی شروع نمی‌شود.

        سیگنال‌ها:
          • وضعیت آخرین پیام: ساعت/در-حال-ارسال → صبر؛ تیک ✓ یا چشم 👁 → موفقیت
          • پیامِ همین ارسال در چت ظاهر شده (بدون نشانگر ارسالِ معلق)
          • ویرایشگر خالی و فایل‌ها رفته و نشانگر آپلود برداشته شده
            (دو بررسی پیاپی پایدار — برای پلتفرم‌هایی که شمارندهٔ پیام ندارند)

        نکتهٔ ایمنی: تیکِ پیامِ «قبلی»ِ چت هرگز به‌عنوان تأیید شمرده نمی‌شود؛
        تأیید فقط وقتی معتبر است که پیامِ همین ارسال ظاهر شده باشد.
        خواندن ناموفق وضعیت هم تأیید محسوب نمی‌شود (در صورت تداوم، timeout
        می‌زند و اپراتور کمک می‌گیرد) — یعنی پستِ ارسال‌نشده هرگز «ارسال‌شده»
        علامت نمی‌خورد.
        """
        timeout = float((self.cfg or {}).get("upload_timeout", 600) or 600)
        deadline = time.time() + timeout
        stable = 0
        while True:
            if stop_check and stop_check():
                raise StopRequested()
            try:
                st = self.page.evaluate(JS_COMPOSER_STATE)
                readable = True
            except Exception as e:
                self.log(f"  (خواندن وضعیت ویرایشگر شکست خورد: {e})")
                st, readable = {}, False
            status = st.get("msgStatus") or {}
            pending = bool(st.get("uploading")) or bool(status.get("pending"))
            if readable and not pending:
                cleared = (not st.get("text")) and int(st.get("files", 0) or 0) == 0
                appeared = (msg_before is not None
                            and int(st.get("msgCount") or 0) > int(msg_before))
                confirmed = appeared and (bool(status.get("sent")) or bool(status.get("eye")))
                if confirmed or appeared:
                    return True
                if cleared:
                    stable += 1
                    if stable >= 2:  # دو بررسی پیاپی پایدار
                        return True
                else:
                    stable = 0
            if time.time() >= deadline:
                self.log(f"⏰ بعد از {int(timeout)}s هنوز ارسال تأیید نشد (تیک/پیام جدید نیامد) — صف می‌ایستد.")
                return False
            time.sleep(0.3)

    def post(self, text: str, files=None, html=None, stop_check=None) -> bool:
        files = [str(f) for f in (files or [])]
        try:
            if files:
                if not self._set_files(files):
                    return self._manual_rescue(text, files)
                if not self._wait_attached(stop_check):
                    self.log("  ⏰ آپلودِ پیوست تمام نشد — برای اطمینان از اپراتور کمک گرفته می‌شود.")
                    return self._manual_rescue(text, files)
                if text or html:
                    try:
                        if not (html and self._fill_rich(html)):
                            self._fill_editable(text)
                    except Exception:
                        try:
                            self._fill_editable(text)
                        except Exception:
                            pass
                # شمارش پیام‌ها «همین‌قبل از ارسال» تا پیش‌نمایش پیوست
                # (که بعد از چسباندن ظاهر می‌شود) در شمارش لحاظ نشود
                msg_before = self._msg_count()
                if not self._click_send():
                    return self._manual_rescue(text, files)
            else:
                filled = False
                if html:
                    try:
                        filled = self._fill_rich(html)
                    except Exception:
                        filled = False
                if not filled:
                    try:
                        self._fill_editable(text)
                    except Exception:
                        return self._manual_rescue(text, files)
                msg_before = self._msg_count()
                if not self._click_send():
                    return self._manual_rescue(text, files)

            # ★ تأیید اتمام ارسال — تا مطمئن نشده، سراغ پست بعدی نمی‌رویم
            if not self._wait_sent(msg_before, stop_check=stop_check):
                return self._manual_rescue(text, files)
            return True
        except StopRequested:
            raise
        except Exception as e:
            if isinstance(e, StopRequested):
                raise
            if policy.FloodGuard.is_flood(e):
                raise  # به حلقهٔ ضدفلود بده تا با مکث بیشتر دوباره تلاش شود
            self.log(f"  ✖ خطای آپلود در {self.label}: {e}")
            return self._manual_rescue(text, files)

    # ---------- main loop ----------
    def run_all(self, store, progress=None, stop_check=None, date_from=None,
                date_to=None, pause_check=None):
        cfg = self.cfg
        delay = float(cfg.get("delay_seconds", 12))
        fwd_labels = bool(cfg.get("copy_forward_labels", True))
        rules = build_rules(cfg, self.key)
        dry = bool(cfg.get("dry_run", False))
        water = (cfg.get("watermark") or "").strip()
        strips = policy.parse_patterns(cfg.get("strip_patterns", ""))
        inc = policy.parse_keywords(cfg.get("keywords_include"))
        exc = policy.parse_keywords(cfg.get("keywords_exclude"))
        kmode = cfg.get("keyword_mode", "simple")
        cap_day = int(cfg.get("daily_cap", 0) or 0)
        scap = policy.SizeCap(cfg.get("max_media_mb", 0), cfg.get("max_total_mb", 0))
        rich_on = bool(cfg.get("rich_paste", True))
        flood = policy.FloodGuard(delay)
        channel = cfg.get("source_channel") or store.channel or ""

        if rules:
            self.log(f"🔁 {len(rules)} قانون تبدیل لینک/آیدی برای {self.label} فعال است.")
        if dry:
            self.log("🧪 حالت شبیه‌سازی (dry-run): هیچ پستی واقعاً ارسال نمی‌شود.")

        pend = store.pending_posts(date_from, date_to, include_deselected=True)
        if date_from or date_to:
            nod = sum(1 for p in pend if not p.get("date_iso"))
            if nod:
                self.log(f"⚠ {nod} پست تاریخ شناخته‌شده ندارد و داخل بازه فرض شد.")

        deselected = sum(1 for p in pend if p.get("selected") is False)
        pend = [p for p in pend if p.get("selected") is not False]
        if deselected:
            self.log(f"📋 {deselected} پست با انتخاب دستی کنار رفت (فقط تیک‌خورده‌ها ارسال می‌شود).")

        kept, filtered = [], 0
        for p in pend:
            okf, _why = policy.filter_text(p.get("text") or "", inc, exc, kmode)
            if okf:
                kept.append(p)
            else:
                filtered += 1
        if filtered:
            self.log(f"🔎 {filtered} پست با فیلتر کلمات کنار رفت.")

        capped = False
        if cap_day:
            st = store.sent_today()
            if st >= cap_day:
                capped = True
                self.log(f"🛑 سقف روزانه ({cap_day}) پر است — امروز {st} پست ارسال شده.")
                return {"sent": 0, "skipped": 0, "filtered": filtered, "dry": 0,
                        "capped": True, "deselected": 0}
            if len(kept) > cap_day - st:
                capped = True  # در همین اجرا به سقف می‌رسیم
            kept = kept[:cap_day - st]

        total = len(kept)
        if progress:
            progress({"phase": "upload", "platform": self.label, "done": 0,
                      "total": total, "last_dur": None})
        rng_txt = f" | بازهٔ {date_from or '…'} تا {date_to or '…'}" if (date_from or date_to) else ""
        self.log(f"📦 آپلود {total} پست به {self.label} (قدیمی → جدید){rng_txt}.")

        sent = skipped = would = 0
        for n, p in enumerate(kept, 1):
            t0 = time.time()
            while pause_check and pause_check():
                if stop_check and stop_check():
                    break
                time.sleep(0.3)
            if stop_check and stop_check():
                self.log(f"⏸ توقف — آپلود {self.label} متوقف شد (وضعیت ذخیره است).")
                break
            if cap_day and store.sent_today() >= cap_day:
                capped = True
                self.log(f"🛑 سقف روزانه ({cap_day}) پر شد — بقیه در اجرای بعدی.")
                break

            mid = p["id"]
            text = (p.get("text") or "").strip()
            if fwd_labels and p.get("forwarded"):
                text = f"↪️ {p['forwarded']}:\n\n{text}" if text else f"↪️ {p['forwarded']}"
            if rules:
                text = apply_replacements(text, rules)
            if strips:
                text = policy.apply_strip(text, strips)
            if water:
                text = policy.apply_watermark(text, water, policy.watermark_vars(p, channel))

            files = [str(store.dir / f) for f in (p.get("files") or [])
                     if (store.dir / f).exists()]

            if cfg.get("compress_media") and files:
                cmax = float(cfg.get("compress_max_mb", 20) or 0)
                if cmax > 0:
                    new_files = []
                    for fp in files:
                        if policy.file_mb(fp) > cmax:
                            c = policy.maybe_compress(fp, cmax, self.log)
                            new_files.append(c or fp)
                        else:
                            new_files.append(fp)
                    files = new_files

            if scap.max_media and any(scap.file_too_big(f) for f in files):
                skipped += 1
                self.log(f"  [{n}/{total}] پست #{mid} رد شد — فایل بزرگ‌تر از {scap.max_media:.0f}MB")
                continue
            if scap.would_exceed(files):
                skipped += 1
                self.log(f"  [{n}/{total}] پست #{mid} رد شد — سقف حجم کل ({scap.max_total:.0f}MB) پر می‌شود")
                continue

            dj = p.get("date_jalali") or ""
            self.log(f"  [{n}/{total}] پست #{mid}" + (f" ({dj})" if dj else "") +
                     f" — متن {len(text)} کاراکتر، {len(files)} فایل")

            # کاسهٔ ایمنی حافظهٔ قدیمی: متنِ نویزی/CTA (مثل «مشاهده») ارسال نشود
            from .eitaa_scraper import is_noise_text
            if is_noise_text(text):
                text = ""
                self.log("    ⚠ متن نویزی/CTA («مشاهده») حذف شد.")

            # پستِ خالی (بدون متن و بدون فایل آماده) نباید ارسال شود
            if not files and not text.strip():
                skipped += 1
                if dry:
                    self.log("    ⤼ خالی است (بدون متن و فایل) — کنار رفت.")
                elif p.get("media"):
                    store.set_status(mid, "error")
                    store.save()
                    self.log("    ⤼ رسانه دارد ولی فایلی آماده نیست — در اجرای بعدی دوباره تلاش می‌شود.")
                else:
                    store.set_status(mid, "empty")
                    store.save()
                    self.log("    ⤼ بدون متن و بدون فایل — کنار رفت.")
                if progress:
                    progress({"phase": "upload", "platform": self.label, "done": n,
                              "total": total, "last_dur": time.time() - t0,
                              "sent": sent, "skipped": skipped, "dry": would})
                continue

            if dry:
                would += 1
                self.log("    🧪 [شبیه‌سازی] ارسال نشد.")
                if progress:
                    progress({"phase": "upload", "platform": self.label, "done": n,
                              "total": total, "last_dur": time.time() - t0,
                              "sent": sent, "skipped": skipped, "dry": would})
                continue

            # پاست غنی فقط وقتی هیچ دگرگونی‌ای روی متن اعمال نشده
            rich_html = None
            if rich_on and len(text) <= CAPTION_LIMIT and policy.has_formatting(p.get("html")):
                from .eitaa_scraper import html_to_text
                from bs4 import BeautifulSoup
                try:
                    plain_html = html_to_text(BeautifulSoup(p.get("html") or "", "html.parser"))
                    if plain_html.strip() == text.strip():
                        rich_html = policy.html_subset(p.get("html"))
                except Exception:
                    rich_html = None

            flood_retry = {"used": False}

            def send(chunk, ch_files, ch_html=None):
                try:
                    return self.post(chunk, ch_files, html=ch_html, stop_check=stop_check)
                except StopRequested:
                    raise
                except Exception as e:
                    if policy.FloodGuard.is_flood(e) and not flood_retry["used"]:
                        flood_retry["used"] = True
                        w = flood.on_error()
                        self.log(f"    🌊 پیام محدودیت ارسال — {min(int(w), 60)}s صبر و تلاش دوباره…")
                        time.sleep(min(w, 60))
                        r = self.post(chunk, ch_files, html=ch_html, stop_check=stop_check)
                        flood.on_ok()
                        return r
                    raise

            try:
                ok = True
                if files and len(text) > CAPTION_LIMIT:
                    ok = send("", files)
                    if ok:
                        time.sleep(2)
                        chunks = split_text(text)
                        for i, chunk in enumerate(chunks):
                            ok = send(chunk, [])
                            if not ok:
                                break
                            if i < len(chunks) - 1:
                                time.sleep(max(2, delay / 2))
                elif not files and len(text) > TEXT_LIMIT:
                    chunks = split_text(text)
                    for i, chunk in enumerate(chunks):
                        ok = send(chunk, [])
                        if not ok:
                            break
                        if i < len(chunks) - 1:
                            time.sleep(max(2, delay / 2))
                else:
                    ok = send(text, files, rich_html)

                if ok:
                    store.set_status(mid, "posted")
                    store.bump_sent(1)
                    sent += 1
                    scap.charge(files)
                    self.log("    ✓ ارسال شد (تأیید شد)")
                else:
                    skipped += 1
                    store.set_status(mid, "error")
                    store.save()
                    self.log("    ⤼ ارسال تأیید نشد/رد شد — ⛔ صف همین‌جا می‌ایستد تا ترتیب پست‌ها بهم نریزد؛")
                    self.log("       در اجرای بعدی از همین پست دوباره تلاش می‌شود.")
                    break
            except StopRequested:
                self.log("⏸ توقف وسط آپلود — پست فعلی تأیید نشده؛ در اجرای بعدی دوباره تلاش می‌شود.")
                break
            except KeyboardInterrupt:
                raise
            except Exception as e:
                skipped += 1
                store.set_status(mid, "error")
                store.save()
                self.log(f"    ✖ خطا: {e}")
                self.log("    ⛔ صف متوقف شد تا ترتیب پست‌ها بهم نریزد (در اجرای بعدی ادامه).")
                break
            store.save()

            if progress:
                progress({"phase": "upload", "platform": self.label, "done": n,
                          "total": total, "last_dur": time.time() - t0,
                          "sent": sent, "skipped": skipped, "dry": would})

            if n < total:
                self._countdown(delay, stop_check)

        extra = f" | 🧪 {would} شبیه‌سازی" if would else ""
        extra += f" | 🔎 {filtered} فیلترشده" if filtered else ""
        extra += " | 🛑 سقف روزانه" if capped else ""
        extra += f" | 📋 {deselected} بدون انتخاب" if deselected else ""
        self.log(f"🏁 {self.label}: {sent} ارسال‌شده، {skipped} رد‌شده{extra}.")
        return {"sent": sent, "skipped": skipped, "filtered": filtered,
                "dry": would, "capped": capped, "deselected": deselected}

    def _countdown(self, sec: float, stop_check=None):
        sec = int(sec)
        while sec > 0:
            if stop_check and stop_check():
                return
            try:
                print(f"\r    ⏳ مکث ضدفلود: {sec:3d}s ", end="", flush=True)
            except Exception:
                pass  # pythonw / کنسول بسته — فقط صبر کن
            time.sleep(1)
            sec -= 1
        try:
            print("\r" + " " * 40 + "\r", end="", flush=True)
        except Exception:
            pass

    # ---------- test ----------
    def send_test_message(self) -> bool:
        ok = self.post(f"✅ تست اتصال E2T → {self.label} — این پیام آزمایشی است.", [])
        self.log(("✓" if ok else "✖") + f" پیام تست {self.label}: " + ("ارسال شد." if ok else "ارسال نشد."))
        return ok


class TelegramComposer(WebComposer):
    """تلگرام وب — تشخیص خودکار لاگین و باز کردن چت با @name."""
    key = "telegram"

    def _ver(self):
        v = (self.cfg.get("web_version") or "k").lower()
        return v if v in ("k", "a") else "k"

    def open(self):
        ver = self._ver()
        url = f"{self._base()}/{ver}/"
        self.page = self.session.find_page(f"{self._base()}/{ver}")
        if self.page is None or self.page.is_closed():
            self.page = self.session.context.new_page()
            self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
        else:
            try:
                if f"/{ver}/" not in self.page.url:
                    self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
            except Exception:
                pass
        return self.page

    def wait_ready(self, stop_check=None):
        if self._composer_visible():
            self.log("✓ تلگرام آماده است.")
            return True
        self.log("⏳ بررسی وضعیت ورود به تلگرام …")
        end = time.time() + 600
        told = False
        while time.time() < end:
            if stop_check and stop_check():
                return False
            if self._composer_visible():
                self.log("✓ تلگرام آماده شد.")
                return True
            if not told and self._login_marker():
                told = True
                self.log("🔐 در مرورگر QR را با گوشی اسکن کن (فقط بار اول؛ لاگین ذخیره می‌ماند).")
            time.sleep(2)
        return self.prompt({
            "kind": "login",
            "platform": self.label,
            "text": "ورود خودکار به تلگرام تأیید نشد. اگر لاگین کردی «ادامه» را بزن.",
        })

    def chat_urls(self, target: str):
        name = target.lstrip("@").strip()
        base = f"{self._base()}/{self._ver()}"
        return [f"{base}/@{name}", f"{base}/#/im?p=@{name}", f"{base}/#{name}"]

    def _verify_chat(self) -> bool:
        try:
            titles = self.page.evaluate(JS_PEER_TITLES)
            name = (self._target or "").lstrip("@").strip().lower()
            if titles and name and any(name in t.lower() for t in titles):
                return True
        except Exception:
            pass
        return self._composer_visible()

    def open_chat(self, target: str):
        self._target = target or ""
        return super().open_chat(target)

    def _countdown(self, sec: float, stop_check=None):
        # در GUI کنسول خط نمی‌نویسیم؛ فقط صبر
        try:
            super()._countdown(sec, stop_check)
        except Exception:
            time.sleep(sec)


class BaleComposer(WebComposer):
    key = "bale"


class RubikaComposer(WebComposer):
    key = "rubika"


_COMPOSERS = {
    "telegram": TelegramComposer,
    "bale": BaleComposer,
    "rubika": RubikaComposer,
}


def make_composer(key: str, session, cfg, log=print, prompt=None) -> WebComposer:
    cls = _COMPOSERS.get(key)
    if cls is None:
        raise ValueError(f"پلتفرم ناشناخته: {key}")
    return cls(session, cfg, log=log, prompt=prompt)


# سازگاری با نام قبلی
TelegramPoster = TelegramComposer
