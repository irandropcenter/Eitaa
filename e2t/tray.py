# -*- coding: utf-8 -*-
"""آیکون کوچک سیستم (System Tray) — در صورت در دسترس بودن pystray/Pillow."""


class Tray:
    def __init__(self, on_show=None, on_quit=None, log=print):
        self.on_show = on_show
        self.on_quit = on_quit
        self.log = log
        self._icon = None
        self.started = False

    @staticmethod
    def available() -> bool:
        try:
            import pystray  # noqa: F401
            from PIL import Image  # noqa: F401
            return True
        except Exception:
            return False

    def start(self, title: str = "E2T") -> bool:
        if not self.available():
            return False
        try:
            import threading
            from PIL import Image, ImageDraw
            import pystray

            img = Image.new("RGB", (64, 64), (25, 130, 80))
            d = ImageDraw.Draw(img)
            d.ellipse((10, 10, 54, 54), fill=(255, 255, 255))
            d.ellipse((24, 24, 40, 40), fill=(25, 130, 80))
            menu = pystray.Menu(
                pystray.MenuItem("نمایش پنجره",
                                 lambda: self.on_show and self.on_show(),
                                 default=True),
                pystray.MenuItem("خروج", self._quit),
            )
            self._icon = pystray.Icon("e2t", img, title, menu)
            threading.Thread(target=self._icon.run, daemon=True).start()
            self.started = True
            return True
        except Exception as e:
            self.log(f"(آیکون سیستم در دسترس نیست: {e})")
            return False

    def _quit(self):
        self.stop()
        if self.on_quit:
            self.on_quit()

    def stop(self):
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
        self.started = False
