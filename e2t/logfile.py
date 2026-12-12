# -*- coding: utf-8 -*-
"""لاگ روزانهٔ فایلی: logs/YYYY-MM-DD.log با مهر زمانی."""
from datetime import datetime
from pathlib import Path


class DailyLog:
    """قابل فراخوانی مثل print — هر خط را در فایل امروز هم می‌نویسد."""

    def __init__(self, base_dir="logs", also_print=True):
        self.base = Path(base_dir)
        self.base.mkdir(parents=True, exist_ok=True)
        self.also_print = also_print
        self._path = self.base / f"{datetime.now():%Y-%m-%d}.log"
        self._fh = open(self._path, "a", encoding="utf-8")

    @property
    def path(self):
        return self._path

    def __call__(self, msg="", *a):
        line = str(msg)
        try:
            self._fh.write(f"[{datetime.now():%H:%M:%S}] {line}\n")
            self._fh.flush()
        except OSError:
            pass
        if self.also_print:
            try:
                print(line, *a)
            except Exception:
                pass  # stdout ندارد (pythonw) — فقط فایل مهم است

    def close(self):
        try:
            self._fh.close()
        except OSError:
            pass
