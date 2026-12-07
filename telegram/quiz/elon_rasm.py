#!/usr/bin/env python3
"""E'lon rasmi: HTML shablonni (telegram/quiz/elon/*.html) JPEG ga aylantiradi.

send_quiz.py chaqiradi: elonlar.json dagi qiymat {"text": "...", "html": "telegram/quiz/elon/SANA.html"}
bo'lsa, rasm shu yerda yasaladi va matn bilan birga yuboriladi.
Shablonda: shriftlar repo nisbiy yo'li bilan (../../../fonts/Sora.ttf), logo o'rnida __LOGO__
(assets/logo_dark.b64 dan data URI qo'yiladi). Emoji uchun Noto Color Emoji kerak — yo'q bo'lsa
apt bilan o'rnatiladi. Playwright yo'q bo'lsa pip bilan o'rnatiladi; brauzer: tizimdagi Chrome,
bo'lmasa Playwright Chromium.
Alohida ishga tushirish: python3 telegram/quiz/elon_rasm.py SHABLON.html CHIQISH.jpg
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
W, H = 1080, 1920


def log(msg):
    print(msg, flush=True)


def sh(cmd, timeout=300):
    return subprocess.run(cmd, timeout=timeout, capture_output=True, text=True)


def has_emoji_font():
    r = sh(["fc-list"], 60)
    return r.returncode == 0 and "Noto Color Emoji" in r.stdout


def ensure_emoji_font():
    if has_emoji_font():
        return True
    log("Emoji shrifti o'rnatilmoqda (fonts-noto-color-emoji)...")
    sudo = [] if os.geteuid() == 0 else ["sudo", "-n"]
    sh(sudo + ["apt-get", "update", "-qq"], 300)
    sh(sudo + ["apt-get", "install", "-y", "-qq", "fonts-noto-color-emoji"], 300)
    sh(["fc-cache", "-f"], 120)
    return has_emoji_font()


def ensure_playwright():
    try:
        import playwright  # noqa: F401
        return True
    except ImportError:
        pass
    log("Playwright o'rnatilmoqda...")
    env = {**os.environ, "PIP_BREAK_SYSTEM_PACKAGES": "1"}
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--user", "playwright"],
                   env=env, timeout=300, capture_output=True)
    import site
    import importlib
    usr = site.getusersitepackages()
    if usr not in sys.path:
        sys.path.append(usr)
    importlib.invalidate_caches()
    try:
        import playwright  # noqa: F401
        return True
    except ImportError:
        return False


CHECK = """async () => {
  await document.fonts.ready;
  return {sora: document.fonts.check('800 20px Sora'), manrope: document.fonts.check('600 20px Manrope')};
}"""


def render(template, out):
    """Shablonni JPEG ga aylantiradi. Muvaffaqiyatli bo'lsa True."""
    template, out = Path(template).resolve(), Path(out).resolve()
    if not ensure_emoji_font():
        log("::warning::Emoji shrifti topilmadi — rasm yasalmadi.")
        return False
    if not ensure_playwright():
        log("::warning::Playwright o'rnatilmadi — rasm yasalmadi.")
        return False
    from playwright.sync_api import sync_playwright

    logo = "data:image/png;base64," + "".join((ROOT / "assets" / "logo_dark.b64").read_text().split())
    page_file = template.with_name("_" + template.stem + "_render.html")
    page_file.write_text(template.read_text(encoding="utf-8").replace("__LOGO__", logo), encoding="utf-8")
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="chrome")
            except Exception:
                subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"],
                               timeout=600, capture_output=True)
                browser = p.chromium.launch()
            pg = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=2)
            pg.goto(page_file.as_uri())
            fonts = pg.evaluate(CHECK)
            pg.wait_for_timeout(500)
            if not all(fonts.values()):
                log(f"::warning::Shriftlar yuklanmadi {fonts} — rasm yasalmadi.")
                browser.close()
                return False
            pg.screenshot(path=str(out), type="jpeg", quality=92)
            browser.close()
    finally:
        page_file.unlink(missing_ok=True)
    ok = out.is_file() and out.stat().st_size > 0
    log(f"Rasm yasaldi: {out.name} ({out.stat().st_size // 1024} KB)" if ok else "::warning::Rasm fayli yo'q.")
    return ok


if __name__ == "__main__":
    sys.exit(0 if render(sys.argv[1], sys.argv[2]) else 1)
