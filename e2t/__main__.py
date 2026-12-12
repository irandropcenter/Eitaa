# -*- coding: utf-8 -*-
"""نقطهٔ ورود: پیش‌فرض پنل گرافیکی؛ با --cli منوی متنی."""
import sys


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if "--cli" in sys.argv or "cli" in args:
        from .cli import main as cli_main
        cli_main()
    else:
        from .gui import main as gui_main
        gui_main()


if __name__ == "__main__":
    main()
