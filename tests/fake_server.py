# -*- coding: utf-8 -*-
"""سرور قلابی: شبیه‌ساز پیش‌نمایش ایتا + شبیه‌ساز وب‌اپ تلگرام برای تست end-to-end."""
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
MP4 = b"\x00\x00\x00\x18ftypmp44\x00\x00\x00\x00mp44isom" + b"\x00" * 64
OGG = b"OggS" + b"\x00" * 64
PDF = b"%PDF-1.4\n%fake\n" + b"0" * 64
SVG = b"<svg xmlns='http://www.w3.org/2000/svg' width='10' height='10'></svg>"

MONTHS_FA = {2: "اردیبهشت", 3: "خرداد", 4: "تیر", 5: "مرداد"}


def post_jmd(i: int):
    """تاریخ شمسی هر پست (روز+ماه، بدون سال — مثل پیش‌نمایش ایتا):
    پست ۱..۱۰ → اردیبهشت ۱..۱۰، ۱۱..۲۰ → خرداد، ۲۱..۳۰ → تیر، ۳۱+ → مرداد"""
    month = min(5, (i - 1) // 10 + 2)
    day = (i - 1) % 10 + 1
    return month, day

PAGE_TMPL = """<!doctype html><html><head><meta charset="utf-8"><title>Fake Eitaa</title></head><body>
<img src="/img/Eitaa-Logo-Full.svg" class="site-logo">
{body}
</body></html>"""

TG_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Fake Telegram WebK</title></head><body>
<span class="peer-title">TestTarget</span>
<div class="chat"><div class="messages"></div></div>
<div class="composer">
  <div id="editable" class="input-field-input" contenteditable="true"></div>
  <input type="file" id="fileinput" accept="image/*,video/*" multiple style="display:none">
  <button class="btn-send" onclick="send()">&#10148;</button>
<div id="uprog" class="progress-bar" style="display:none">uploading…</div>
</div>
<script>
function mkMsg(caption, statusCls, statusChar){
  const box = document.querySelector('.messages');
  const div = document.createElement('div');
  div.className = 'message outgoing';
  const cap = document.createElement('span');
  cap.className = 'caption';
  cap.textContent = caption;
  const st = document.createElement('i');
  st.className = 'message-status ' + statusCls;
  st.textContent = statusChar;
  div.appendChild(cap); div.appendChild(st);
  box.appendChild(div);
  return {div, st};
}
function setTick(m){ m.st.className = 'message-status tick'; m.st.textContent = '\u2713'; }
function send(){
  const e = document.getElementById('editable');
  const t = e.innerText;
  const inp = document.getElementById('fileinput');
  const files = Array.from(inp.files).map(f => f.name);
  const payload = {caption: t, files: files, html: e.innerHTML};
  // پیام «در حال ارسال» (ساعت) بلافاصله در چت ظاهر می‌شود
  const msg = mkMsg(payload.caption, 'clock pending', '🕐');
  const doFetch = () => fetch('/tg_send', {method:'POST', headers:{'Content-Type':'application/json'},
                     body: JSON.stringify(payload)})
    .then(() => { inp.value=''; e.textContent='';
                  const pr=document.getElementById('uprog'); if(pr) pr.style.display='none';
                  setTick(msg); });   // ← تیک ✓ مثل پیام‌رسان‌های واقعی
  if (window.__never_clear) {
    // شبیه‌سازی آپلود گیرکرده: پیام می‌ماند (ساعت)، ارسالی هم انجام نمی‌شود
    const pr = document.getElementById('uprog');
    if (pr) pr.style.display = 'block';
    return;
  }
  const slow = window.__slow_ms || 0;
  if (slow > 0) {
    // شبیه‌سازی آپلود کند: نشانگر پیشرفت و پیامِ ساعت‌دار تا «ارسال» واقعی می‌ماند
    const pr = document.getElementById('uprog');
    if (pr) pr.style.display = 'block';
    setTimeout(doFetch, slow);
  } else {
    doFetch();
  }
}
</script>
</body></html>"""


def post_text(i: int) -> str:
    t = f"پست شمارهٔ {i} — سلام <b>دنیا</b> {i}"
    if i % 4 == 0:
        t += "<br>خط دوم با <i>تاکید</i> و <a href='https://example.com/foo'>متن لینک</a>"
    if i % 4 == 1:
        t += " می‌‌زنیم"  # نیم‌فاصله (ZWNJ)
    return t


def media_html(i: int, chan: str) -> str:
    out = []
    if i % 3 == 0:
        out.append(
            f"<a class='tgme_widget_message_photo_wrap' href='/s/{chan}/{i}' "
            f"style=\"background-image:url('/media/p{i}.png');width:300px\"></a>"
        )
    if i % 5 == 0:
        out.append(f"<video class='tgme_widget_message_video' src='/media/v{i}.mp4' controls></video>")
    if i % 7 == 0:
        out.append(
            f"<a class='tgme_widget_message_file' href='/media/f{i}.pdf'>"
            f"<div class='tgme_widget_message_file_title'>فایل {i}</div></a>"
        )
    if i == 26:
        out.append("<video class='tgme_widget_message_video_round' src='/media/r26.mp4' controls></video>")
    if i == 27:
        out.append("<audio class='tgme_widget_message_voice' src='/media/a27.ogg' controls></audio>")
    return "".join(out)


def build_channel_page(chan: str, posts) -> str:
    blocks = []
    for p in posts:
        i = p["id"]
        fwd = ""
        if p.get("fwd"):
            fwd = "<div class='tgme_widget_message_forwarded_from'>هدایت شده از کانال دیگر</div>"
        blocks.append(f"""
<div class="tgme_widget_message_wrap"><div class="tgme_widget_message" data-post="{chan}/{i}">
  <a class="tgme_widget_message_user" href="/{chan}"><div class="tgme_widget_message_user_avatar" style="background-image:url('/img/avatar.png')"></div></a>
  <div class="tgme_widget_message_bubble">
    <div class="tgme_widget_message_owner"><span class="tgme_widget_message_title">Fake Channel</span></div>
    {fwd}
    <div class="tgme_widget_message_text">{p['text']}</div>
    {media_html(i, chan)}
    <div class="tgme_widget_message_footer"><span class="tgme_widget_message_views">{i * 7} مشاهده</span>
    <a class="tgme_widget_message_time" href="/s/{chan}/{i}">۱۰:{i:02d}</a>
    <span class="tgme_widget_message_date">{p['date']}</span></div>
  </div>
</div></div>""")
    body = "".join(blocks)
    if posts:
        low = min(p["id"] for p in posts)
        if low > 1:
            body += f'<a class="tme_prev" href="/{chan}?before={low}&q=">مطالب قبلی</a>'
    return PAGE_TMPL.format(body=body)


def make_posts(chan: str, top: int, count: int):
    """newest-first: از top به پایین count تا"""
    out = []
    for i in range(top, top - count, -1):
        if i < 1:
            break
        m, d = post_jmd(i)
        out.append({
            "id": i,
            "text": post_text(i) if i != 12 else ("متن طولانی " * 520),
            "fwd": (i == 9),
            "views": i * 7,
            "time": f"۱۰:{i:02d}",
            "date": f"{d} {MONTHS_FA[m]}",
        })
    return out


class FakeHandler(BaseHTTPRequestHandler):
    state = {"sent": []}
    chan = "testchan"
    top = 30  # id جدیدترین پست کانال (برای تست incremental تغییر می‌کند)

    def log_message(self, *a):
        pass

    def _send(self, code, body: bytes, ctype="text/html; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        qs = {}
        if "?" in self.path:
            for kv in self.path.split("?", 1)[1].split("&"):
                k, _, v = kv.partition("=")
                qs[k] = v
        if path == "/tg_state":
            self._send(200, json.dumps(self.state, ensure_ascii=False).encode(), "application/json")
            return
        if path.startswith(("/k", "/a", "/tg", "/web")):
            self._send(200, TG_PAGE.encode())
            return
        if path == f"/{self.chan}":
            before = int(qs.get("before", 0))
            if before == 0:
                posts = make_posts(self.chan, self.top, 10)    # newest page
            else:
                posts = make_posts(self.chan, before - 1, 10)  # <before
            self._send(200, build_channel_page(self.chan, posts).encode())
            return
        if path.startswith("/media/p") and path.endswith(".png"):
            self._send(200, PNG, "image/png")
            return
        if path.startswith("/media/v") and path.endswith(".mp4"):
            self._send(200, MP4, "video/mp4")
            return
        if path.startswith("/media/r") and path.endswith(".mp4"):
            self._send(200, MP4, "video/mp4")
            return
        if path.startswith("/media/a") and path.endswith(".ogg"):
            self._send(200, OGG, "audio/ogg")
            return
        if path.startswith("/media/f") and path.endswith(".pdf"):
            self._send(200, PDF, "application/pdf")
            return
        if path.startswith("/img/"):
            self._send(200, SVG, "image/svg+xml")
            return
        # هر آدرس دیگر = صفحهٔ وب‌اپ پیام‌رسان (تلگرام/بله قلابی)
        self._send(200, TG_PAGE.encode())
        return

    def do_POST(self):
        if self.path == "/tg_send":
            n = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(n).decode("utf-8"))
            import time as _time
            data["ts"] = _time.time()
            self.state["sent"].append(data)
            self._send(200, b'{"ok":true}', "application/json")
            return
        self._send(404, b"not found")


def start_server(chan="testchan"):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeHandler)
    FakeHandler.chan = chan

    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv
