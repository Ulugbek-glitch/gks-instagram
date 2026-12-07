#!/usr/bin/env python3
"""GKS Academics — kunlik Telegram quiz va e'lonlar.

telegram/quiz/quizzes.json dagi bugungi (Toshkent sanasi) savolni kanalga Telegram'ning o'z
quiz'i sifatida yuboradi: obunachi javobni bosgach, to'g'ri javob va izoh ko'rinadi.
telegram/quiz/elonlar.json da shu sana uchun matn bo'lsa, quizdan oldin oddiy xabar qilib yuboradi.

quizzes.json:
    {"2026-11-10": {"question": "...", "options": ["...", "...", "...", "..."], "correct": 1,
                    "explanation": "..."}, ...}
    correct — to'g'ri variantning 0 dan boshlanadigan tartib raqami.
Limitlar: savol 1–300 belgi, 2–10 variant (har biri 1–100 belgi), izoh ≤200 belgi va ≤2 qator tashlash.
elonlar.json: {"2026-11-09": "e'lon matni (≤4096 belgi)", ...}
    Rasmli e'lon: {"SANA": {"text": "...", "html": "telegram/quiz/elon/SANA.html"}} — rasm elon_rasm.py
    bilan yasaladi; matn ≤1024 bo'lsa rasm izohi bo'ladi, aks holda rasmdan keyin alohida xabar.

Ishga tushiruvchi: telegram/send_post.py (telegram.yml: har kuni 20:37 Toshkent) yoki qo'lda.
Muhit: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (standart @gks_academic),
       QUIZ_DATE=YYYY-MM-DD — o'sha kungi quiz/e'lonni vaqtdan qat'i nazar yuboradi (ixtiyoriy),
       QUIZ_AFTER=HH:MM — bundan oldin avtomatik yubormaydi (standart 20:00),
       QUIZ_STATE — holat fayli (standart telegram/quiz/sent.json).
Holat kalitlari "quiz:SANA" va "elon:SANA" — har biri bir marta. Faqat standart kutubxona.
"""
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BANK = HERE / "quizzes.json"
NOTES = HERE / "elonlar.json"
STATE = Path(os.environ.get("QUIZ_STATE") or HERE / "sent.json")
TZ = dt.timezone(dt.timedelta(hours=5))  # Toshkent
NL = chr(10)


def log(msg):
    print(msg, flush=True)


def summary(msg):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(msg + NL)


def u16(s):
    return len(s.encode("utf-16-le")) // 2


def check(q):
    """Telegram limitlarini tekshiradi. Muammo bo'lsa — uning matni, aks holda bo'sh qator."""
    opts = q.get("options") or []
    if not 1 <= u16(q.get("question", "")) <= 300:
        return "savol bo'sh yoki 300 belgidan uzun"
    if not 2 <= len(opts) <= 10:
        return "variantlar soni 2–10 bo'lishi kerak"
    if any(not 1 <= u16(o) <= 100 for o in opts):
        return "variantlardan biri bo'sh yoki 100 belgidan uzun"
    c = q.get("correct")
    if not isinstance(c, int) or isinstance(c, bool) or not 0 <= c < len(opts):
        return "correct (to'g'ri variant tartib raqami, 0 dan) noto'g'ri"
    ex = q.get("explanation", "")
    if u16(ex) > 200 or ex.count(NL) > 2:
        return "izoh 200 belgidan uzun yoki 2 tadan ortiq qator tashlash bor"
    return ""


def api(token, method, fields):
    base = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
    req = urllib.request.Request(f"{base}/bot{token}/{method}", data=urllib.parse.urlencode(fields).encode())
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        try:
            data = json.loads(e.read().decode() or "{}")
        except ValueError:
            data = {"description": str(e.reason)}
        data.setdefault("error_code", e.code)
    if not data.get("ok"):
        raise RuntimeError(f"Telegram xatosi {data.get('error_code')}: {data.get('description')}")
    return data["result"]


def load(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save(state):
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + NL, encoding="utf-8")


def send(token, chat, date, now, state, key, what, method, fields):
    """Bitta xabarni yuboradi va holatni saqlaydi. 0 — yaxshi, 1 — xato."""
    try:
        msg = api(token, method, fields)
    except (RuntimeError, urllib.error.URLError, TimeoutError, OSError) as e:
        log(f"::error::{date}: {what} yuborilmadi — {e}")
        summary(f"❌ {date}: {what} yuborilmadi — {e}")
        return 1
    state[key] = {"sent_at": now.isoformat(timespec="seconds"), "chat": chat,
                  "message_id": msg.get("message_id")}
    save(state)
    log(f"{date}: {what} yuborildi -> {chat}")
    summary(f"✅ {date}: {what} {chat} kanaliga yuborildi.")
    return 0


def send_photo(token, photo, fields):
    """sendPhoto (multipart). Qaytaradi: xabar."""
    import uuid
    boundary = uuid.uuid4().hex
    body = bytearray()
    for name, value in fields.items():
        body += f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode()
        body += str(value).encode() + b"\r\n"
    body += (f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="{photo.name}"\r\n'
             f"Content-Type: image/jpeg\r\n\r\n").encode() + photo.read_bytes() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    base = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
    req = urllib.request.Request(f"{base}/bot{token}/sendPhoto", data=bytes(body),
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        try:
            data = json.loads(e.read().decode() or "{}")
        except ValueError:
            data = {"description": str(e.reason)}
        data.setdefault("error_code", e.code)
    if not data.get("ok"):
        raise RuntimeError(f"Telegram xatosi {data.get('error_code')}: {data.get('description')}")
    return data["result"]


def send_note_with_photo(token, chat, date, now, state, note):
    """E'lon rasm bilan: {"text": "...", "html": "telegram/quiz/elon/SANA.html"}.
    Rasm yasalmasa — faqat matn. Matn 1024 belgidan uzun bo'lsa: avval rasm, keyin matn alohida."""
    import tempfile
    key = f"elon:{date}"
    text = (note.get("text") or "").strip()
    if not 1 <= u16(text) <= 4096:
        log(f"::warning::{date}: e'lon matni bo'sh yoki 4096 belgidan uzun — yuborilmadi.")
        return 1
    photo = None
    tmp = Path(tempfile.mkdtemp())
    html_rel = note.get("html")
    if html_rel:
        try:
            sys.path.insert(0, str(HERE))
            import elon_rasm
            out = tmp / f"elon_{date}.jpg"
            if elon_rasm.render(HERE.parents[1] / html_rel, out):
                photo = out
        except Exception as e:  # rasm xatosi matnni to'xtatmaydi
            log(f"::warning::{date}: e'lon rasmi yasalmadi — {e}")
    text_fields = {"chat_id": chat, "text": text, "link_preview_options": json.dumps({"is_disabled": True})}
    if not photo:
        return send(token, chat, date, now, state, key, "e'lon (rasmsiz)", "sendMessage", text_fields)
    fits = u16(text) <= 1024
    fields = {"chat_id": chat}
    if fits:
        fields["caption"] = text
    try:
        msg = send_photo(token, photo, fields)
    except (RuntimeError, urllib.error.URLError, TimeoutError, OSError) as e:
        log(f"::warning::{date}: rasm yuborilmadi ({e}) — matn yolg'iz yuboriladi.")
        return send(token, chat, date, now, state, key, "e'lon (rasmsiz)", "sendMessage", text_fields)
    state[key] = {"sent_at": now.isoformat(timespec="seconds"), "chat": chat,
                  "message_id": msg.get("message_id"), "photo": True}
    save(state)  # rasm ketdi — qayta yuborilmaydi
    if fits:
        log(f"{date}: e'lon rasm bilan yuborildi -> {chat}")
        summary(f"✅ {date}: e'lon (rasm + matn) {chat} kanaliga yuborildi.")
        return 0
    try:
        msg2 = api(token, "sendMessage", text_fields)
    except (RuntimeError, urllib.error.URLError, TimeoutError, OSError) as e:
        log(f"::error::{date}: e'lon rasmi ketdi, lekin matni yuborilmadi — {e}")
        summary(f"❌ {date}: e'lon rasmi ketdi, matni yuborilmadi — {e}")
        return 1
    state[key]["text_message_id"] = msg2.get("message_id")
    save(state)
    log(f"{date}: e'lon yuborildi (rasm, keyin matn) -> {chat}")
    summary(f"✅ {date}: e'lon (rasm + matn) {chat} kanaliga yuborildi.")
    return 0


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip() or "@gks_academic"
    forced = os.environ.get("QUIZ_DATE", "").strip()
    after = os.environ.get("QUIZ_AFTER", "").strip() or "20:00"
    now = dt.datetime.now(TZ)
    if forced:
        try:
            date = dt.date.fromisoformat(forced).isoformat()
        except ValueError:
            log(f"::error::QUIZ_DATE noto'g'ri: {forced!r} (YYYY-MM-DD ko'rinishida yozing).")
            return 1
    elif now.strftime("%H:%M") < after:
        log(f"Hali erta ({now:%H:%M} Toshkent): quiz va e'lon {after} dan keyin yuboriladi.")
        return 0
    else:
        date = now.date().isoformat()
    if not token:
        log("::warning::TELEGRAM_BOT_TOKEN secret yo'q — quiz va e'lon yuborilmadi.")
        return 0
    state = load(STATE)
    rc = 0

    note = load(NOTES).get(date)
    if isinstance(note, dict) and f"elon:{date}" not in state:
        rc |= send_note_with_photo(token, chat, date, now, state, note)
        note = None
    if note and f"elon:{date}" not in state:
        if not 1 <= u16(note) <= 4096:
            log(f"::warning::{date}: e'lon bo'sh yoki 4096 belgidan uzun — yuborilmadi.")
            rc = 1
        else:
            rc |= send(token, chat, date, now, state, f"elon:{date}", "e'lon", "sendMessage",
                       {"chat_id": chat, "text": note,
                        "link_preview_options": json.dumps({"is_disabled": True})})

    bank = load(BANK)
    problems = {d: e for d, e in ((d, check(q)) for d, q in bank.items()) if e}
    for d, e in sorted(problems.items()):
        log(f"::warning::quizzes.json {d}: {e}")
    key = f"quiz:{date}"
    q = bank.get(date)
    if key in state:
        log(f"{date}: quiz allaqachon yuborilgan ({state[key].get('sent_at')}).")
    elif not q:
        log(f"{date}: quizzes.json da bu sana uchun quiz yo'q.")
        summary(f"ℹ️ {date}: quiz yo'q.")
    elif date in problems:
        summary(f"❌ {date}: {problems[date]} — quiz yuborilmadi.")
        rc = 1
    else:
        fields = {"chat_id": chat, "question": q["question"], "type": "quiz", "is_anonymous": "true",
                  "options": json.dumps([{"text": o} for o in q["options"]], ensure_ascii=False),
                  "correct_option_id": q["correct"]}
        if q.get("explanation"):
            fields["explanation"] = q["explanation"]
        rc |= send(token, chat, date, now, state, key, "quiz", "sendPoll", fields)
    return rc


if __name__ == "__main__":
    sys.exit(main())
