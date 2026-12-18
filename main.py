# -*- coding: utf-8 -*-
import atexit
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from datetime import datetime, timedelta

import psutil
import requests
import telebot
from flask import Flask

# --- Flask Keep Alive ---
app = Flask(__name__)


@app.route("/")
def home():
    return "I am MI TEAM File Host"


@app.route("/health")
def health():
    return {"status": "ok", "bot_locked": bot_locked, "active_users": len(active_users)}


def run_flask():
    port = int(os.environ.get("PORT", "8080"))
    app.run(host="0.0.0.0", port=port)


def keep_alive():
    t = threading.Thread(target=run_flask, daemon=True)
    t.start()
    print("Flask Keep-Alive started.")


# --- Configuration (MI TEAM) ---
TOKEN = os.environ.get("BOT_TOKEN", "9256413801:AAG8VVOU2Yoa9H8s-WcXHZ5oT9pTfUJC5l0")
OWNER_ID = int(os.environ.get("OWNER_ID", "6985943036"))
ADMIN_ID = int(os.environ.get("ADMIN_ID", str(OWNER_ID)))
YOUR_USERNAME = os.environ.get("OWNER_USERNAME", "@king_shahid_BD")
UPDATE_CHANNEL = os.environ.get("UPDATE_CHANNEL", "-1002477870092")
BRAND_NAME = os.environ.get("BRAND_NAME", "MI TEAM")
BRAND_MOTTO = "নিখুঁত ও নির্ভুল কাজের প্রতিশ্রুতি"

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_BOTS_DIR = os.path.join(BASE_DIR, "upload_bots")
DATA_DIR = os.path.join(BASE_DIR, "inf")
DATABASE_PATH = os.path.join(DATA_DIR, "bot_data.db")

FREE_USER_LIMIT = 5
SUBSCRIBED_USER_LIMIT = 29
ADMIN_LIMIT = 99999
OWNER_LIMIT = float("inf")
MAX_FILE_SIZE = 20 * 1024 * 1024

os.makedirs(UPLOAD_BOTS_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)

bot = telebot.TeleBot(TOKEN)

# --- State ---
DB_LOCK = threading.Lock()
STATE_LOCK = threading.Lock()
bot_scripts = {}
user_subscriptions = {}
user_files = {}
active_users = set()
admin_ids = {ADMIN_ID, OWNER_ID}
bot_locked = False
pending_approvals = {}

# --- Logging ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("mi_team_host")

# --- Premium Emojis ---
PEM = {
    "ok": '<tg-emoji emoji-id="6111726981760423576">✅</tg-emoji>',
    "no": '<tg-emoji emoji-id="6311965254817423602">❌</tg-emoji>',
    "warn": '<tg-emoji emoji-id="6314510813214284503">⚠️</tg-emoji>',
    "admin": '<tg-emoji emoji-id="5353032893096567467">📊</tg-emoji>',
    "user": '<tg-emoji emoji-id="5352861489541714456">👤</tg-emoji>',
    "money": '<tg-emoji emoji-id="6111799373434197692">💸</tg-emoji>',
    "msg": '<tg-emoji emoji-id="5337302974806922068">💬</tg-emoji>',
    "rocket": '<tg-emoji emoji-id="5352597830089347330">🚀</tg-emoji>',
    "pin": '<tg-emoji emoji-id="6111410240807245099">📌</tg-emoji>',
    "hi": '<tg-emoji emoji-id="5353027129250453493">👋</tg-emoji>',
    "wait": '<tg-emoji emoji-id="6233136657722251031">⏳</tg-emoji>',
    "bell": '<tg-emoji emoji-id="6260082445018731350">🔔</tg-emoji>',
    "crown": '<tg-emoji emoji-id="6183661284467152997">👑</tg-emoji>',
    "gear": '<tg-emoji emoji-id="6260111633616475361">⚙️</tg-emoji>',
    "check": '<tg-emoji emoji-id="6188038822509418008">✅</tg-emoji>',
    "file": '<tg-emoji emoji-id="5352721946054268944">📁</tg-emoji>',
    "gift": '<tg-emoji emoji-id="6111799373434197692">🎁</tg-emoji>',
}


def escape_html(text):
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def raw_send(chat_id, text, reply_keyboard=None, parse_mode="HTML"):
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }
    if reply_keyboard:
        payload["reply_markup"] = {
            "keyboard": reply_keyboard,
            "resize_keyboard": True,
        }
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            json=payload,
            timeout=60,
        )
        return r.json()
    except Exception as e:
        logger.error("raw_send err: %s", e)
        return {}


def rbtn(text, emoji_id=None, style=None):
    b = {"text": text}
    if emoji_id:
        b["icon_custom_emoji_id"] = emoji_id
    if style:
        b["style"] = style
    return b


def get_main_kb(user_id):
    if user_id in admin_ids:
        return [
            [rbtn("📢 Updates Channel", "5352597830089347330", "primary")],
            [
                rbtn("📤 Upload File", "5352721946054268944", "primary"),
                rbtn("📂 Check Files", "6188447235244562676", "primary"),
            ],
            [
                rbtn("⚡ Bot Speed", "6186175669991379791", "primary"),
                rbtn("📊 Statistics", "5353032893096567467", "success"),
            ],
            [
                rbtn("💳 Subscriptions", "6111799373434197692", "primary"),
                rbtn("📢 Broadcast", "5337302974806922068", "success"),
            ],
            [
                rbtn("🔒 Lock Bot", "6311965254817423602", "danger"),
                rbtn("🟢 Running All Code", "5352597830089347330", "success"),
            ],
            [
                rbtn("👑 Admin Panel", "6183661284467152997", "primary"),
                rbtn("📞 Contact Owner", "5337302974806922068", "primary"),
            ],
        ]
    return [
        [rbtn("📢 Updates Channel", "5352597830089347330", "primary")],
        [
            rbtn("📤 Upload File", "5352721946054268944", "primary"),
            rbtn("📂 Check Files", "6188447235244562676", "primary"),
        ],
        [
            rbtn("⚡ Bot Speed", "6186175669991379791", "primary"),
            rbtn("📊 Statistics", "5353032893096567467", "success"),
        ],
        [rbtn("📞 Contact Owner", "5337302974806922068", "primary")],
    ]


# --- DB ---
def get_db_conn():
    conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db():
    with DB_LOCK:
        conn = get_db_conn()
        try:
            c = conn.cursor()
            c.execute("CREATE TABLE IF NOT EXISTS subscriptions (user_id INTEGER PRIMARY KEY, expiry TEXT)")
            c.execute(
                "CREATE TABLE IF NOT EXISTS user_files "
                "(user_id INTEGER, file_name TEXT, file_type TEXT, PRIMARY KEY (user_id, file_name))"
            )
            c.execute("CREATE TABLE IF NOT EXISTS active_users (user_id INTEGER PRIMARY KEY)")
            c.execute("CREATE TABLE IF NOT EXISTS admins (user_id INTEGER PRIMARY KEY)")
            c.execute(
                "CREATE TABLE IF NOT EXISTS pending_approvals "
                "(aid TEXT PRIMARY KEY, user_id INTEGER, file_name TEXT, file_type TEXT, "
                "file_path TEXT, user_folder TEXT, chat_id INTEGER, message_id INTEGER, created_at TEXT)"
            )
            c.execute("INSERT OR IGNORE INTO admins (user_id) VALUES (?)", (OWNER_ID,))
            if ADMIN_ID != OWNER_ID:
                c.execute("INSERT OR IGNORE INTO admins (user_id) VALUES (?)", (ADMIN_ID,))
            conn.commit()
        finally:
            conn.close()


def load_data():
    with DB_LOCK:
        conn = get_db_conn()
        try:
            c = conn.cursor()
            user_subscriptions.clear()
            user_files.clear()
            active_users.clear()
            pending_approvals.clear()

            for u, e in c.execute("SELECT user_id, expiry FROM subscriptions"):
                try:
                    user_subscriptions[u] = {"expiry": datetime.fromisoformat(e)}
                except Exception:
                    pass
            for u, fn, ft in c.execute("SELECT user_id, file_name, file_type FROM user_files"):
                user_files.setdefault(u, []).append((fn, ft))
            active_users.update(x for (x,) in c.execute("SELECT user_id FROM active_users"))
            admin_ids.update(x for (x,) in c.execute("SELECT user_id FROM admins"))
            for aid, uid, fn, ft, fp, uf, cid, mid, created in c.execute(
                "SELECT aid, user_id, file_name, file_type, file_path, user_folder, chat_id, message_id, created_at "
                "FROM pending_approvals"
            ):
                pending_approvals[aid] = {
                    "user_id": uid,
                    "file_name": fn,
                    "file_type": ft,
                    "file_path": fp,
                    "user_folder": uf,
                    "chat_id": cid,
                    "message_id": mid,
                    "created_at": created,
                }
        finally:
            conn.close()


init_db()
load_data()


def get_user_folder(uid):
    folder = os.path.join(UPLOAD_BOTS_DIR, str(uid))
    os.makedirs(folder, exist_ok=True)
    return folder


def is_safe_filename(fn):
    if not fn or "/" in fn or "\\" in fn or ".." in fn:
        return False
    return True


def get_user_file_limit(uid):
    if uid == OWNER_ID:
        return OWNER_LIMIT
    if uid in admin_ids:
        return ADMIN_LIMIT
    sub = user_subscriptions.get(uid)
    if sub and sub.get("expiry") and sub["expiry"] > datetime.now():
        return SUBSCRIBED_USER_LIMIT
    return FREE_USER_LIMIT


def get_user_file_count(uid):
    return len(user_files.get(uid, []))


def close_log_file(info):
    lf = info.get("log_file") if info else None
    if lf and hasattr(lf, "close") and not lf.closed:
        try:
            lf.close()
        except Exception:
            pass


def is_bot_running(owner, fn):
    key = f"{owner}_{fn}"
    with STATE_LOCK:
        info = bot_scripts.get(key)
        if not info or not info.get("process"):
            return False
        try:
            p = psutil.Process(info["process"].pid)
            running = p.is_running() and p.status() != psutil.STATUS_ZOMBIE
            if not running:
                close_log_file(info)
                bot_scripts.pop(key, None)
            return running
        except psutil.NoSuchProcess:
            close_log_file(info)
            bot_scripts.pop(key, None)
            return False
        except Exception:
            return False


def kill_process_tree(info):
    if not info:
        return
    try:
        p = info.get("process")
        if p and getattr(p, "pid", None):
            try:
                parent = psutil.Process(p.pid)
                children = parent.children(recursive=True)
                for ch in children:
                    try:
                        ch.terminate()
                    except Exception:
                        pass
                _, alive = psutil.wait_procs(children, timeout=1.5)
                for ch in alive:
                    try:
                        ch.kill()
                    except Exception:
                        pass
                try:
                    parent.terminate()
                    parent.wait(timeout=1.5)
                except psutil.TimeoutExpired:
                    parent.kill()
                except psutil.NoSuchProcess:
                    pass
            except psutil.NoSuchProcess:
                pass
    except Exception as e:
        logger.error("kill err: %s", e)
    finally:
        close_log_file(info)


# --- Auto Install ---
TELEGRAM_MODULES = {
    "telebot": "pyTelegramBotAPI",
    "telegram": "python-telegram-bot",
    "aiogram": "aiogram",
    "pyrogram": "pyrogram",
    "telethon": "telethon",
    "requests": "requests",
    "bs4": "beautifulsoup4",
    "pillow": "Pillow",
    "pil": "Pillow",
    "cv2": "opencv-python",
    "yaml": "PyYAML",
    "dotenv": "python-dotenv",
    "pandas": "pandas",
    "numpy": "numpy",
    "flask": "Flask",
    "psutil": "psutil",
    "uuid": None,
    "asyncio": None,
    "json": None,
    "datetime": None,
    "os": None,
    "sys": None,
    "re": None,
    "time": None,
    "math": None,
    "random": None,
    "logging": None,
    "threading": None,
    "subprocess": None,
    "zipfile": None,
    "tempfile": None,
    "shutil": None,
    "sqlite3": None,
    "atexit": None,
}


def attempt_install_pip(mod, chat_id, reply_to_id=None):
    pkg = TELEGRAM_MODULES.get(mod.lower(), mod)
    if pkg is None:
        return False
    raw_send(chat_id, f"🐍 Installing <code>{escape_html(pkg)}</code>...")
    r = subprocess.run(
        [sys.executable, "-m", "pip", "install", pkg],
        capture_output=True,
        text=True,
        check=False,
        encoding="utf-8",
        errors="ignore",
    )
    if r.returncode == 0:
        raw_send(chat_id, f"{PEM['ok']} Installed <code>{escape_html(pkg)}</code>.")
        return True
    err = escape_html((r.stderr or r.stdout)[-3000:])
    raw_send(chat_id, f"{PEM['no']} Failed to install <code>{escape_html(pkg)}</code>.\n<pre>{err}</pre>")
    return False


def attempt_install_npm(mod, folder, chat_id):
    try:
        raw_send(chat_id, f"🟠 Installing npm <code>{escape_html(mod)}</code>...")
        r = subprocess.run(
            ["npm", "install", mod],
            capture_output=True,
            text=True,
            check=False,
            cwd=folder,
            encoding="utf-8",
            errors="ignore",
        )
        if r.returncode == 0:
            raw_send(chat_id, f"{PEM['ok']} npm <code>{escape_html(mod)}</code> installed.")
            return True
        err = escape_html((r.stderr or r.stdout)[-3000:])
        raw_send(chat_id, f"{PEM['no']} npm install failed.\n<pre>{err}</pre>")
        return False
    except FileNotFoundError:
        raw_send(chat_id, f"{PEM['no']} 'npm' not found on server.")
        return False


# --- DB Ops ---
def save_user_file(uid, fn, ft="py"):
    with DB_LOCK:
        conn = get_db_conn()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO user_files (user_id, file_name, file_type) VALUES (?, ?, ?)",
                (uid, fn, ft),
            )
            conn.commit()
        finally:
            conn.close()
    items = [(n, t) for n, t in user_files.get(uid, []) if n != fn]
    items.append((fn, ft))
    user_files[uid] = items


def remove_user_file_db(uid, fn):
    with DB_LOCK:
        conn = get_db_conn()
        try:
            conn.execute("DELETE FROM user_files WHERE user_id = ? AND file_name = ?", (uid, fn))
            conn.commit()
        finally:
            conn.close()
    if uid in user_files:
        user_files[uid] = [f for f in user_files[uid] if f[0] != fn]
        if not user_files[uid]:
            del user_files[uid]


def add_active_user(uid):
    active_users.add(uid)
    with DB_LOCK:
        conn = get_db_conn()
        try:
            conn.execute("INSERT OR IGNORE INTO active_users (user_id) VALUES (?)", (uid,))
            conn.commit()
        finally:
            conn.close()


def save_subscription(uid, exp):
    with DB_LOCK:
        conn = get_db_conn()
        try:
            conn.execute("INSERT OR REPLACE INTO subscriptions (user_id, expiry) VALUES (?, ?)", (uid, exp.isoformat()))
            conn.commit()
        finally:
            conn.close()
    user_subscriptions[uid] = {"expiry": exp}


def remove_subscription_db(uid):
    with DB_LOCK:
        conn = get_db_conn()
        try:
            conn.execute("DELETE FROM subscriptions WHERE user_id = ?", (uid,))
            conn.commit()
        finally:
            conn.close()
    user_subscriptions.pop(uid, None)


def add_admin_db(uid):
    with DB_LOCK:
        conn = get_db_conn()
        try:
            conn.execute("INSERT OR IGNORE INTO admins (user_id) VALUES (?)", (uid,))
            conn.commit()
        finally:
            conn.close()
    admin_ids.add(uid)


def remove_admin_db(uid):
    if uid == OWNER_ID:
        return False
    with DB_LOCK:
        conn = get_db_conn()
        try:
            cur = conn.execute("DELETE FROM admins WHERE user_id = ?", (uid,))
            conn.commit()
            admin_ids.discard(uid)
            return cur.rowcount > 0
        finally:
            conn.close()


def save_pending_approval_db(aid, item):
    with DB_LOCK:
        conn = get_db_conn()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO pending_approvals "
                "(aid, user_id, file_name, file_type, file_path, user_folder, chat_id, message_id, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    aid,
                    item["user_id"],
                    item["file_name"],
                    item["file_type"],
                    item["file_path"],
                    item["user_folder"],
                    item.get("chat_id", item["user_id"]),
                    item.get("message_id", 0),
                    datetime.now().isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()


def pop_pending_approval_db(aid):
    with DB_LOCK:
        conn = get_db_conn()
        try:
            conn.execute("DELETE FROM pending_approvals WHERE aid = ?", (aid,))
            conn.commit()
        finally:
            conn.close()
    return pending_approvals.pop(aid, None)


# --- Script Runners ---
def run_script_to_chat(path, owner, folder, fn, chat_id, attempt=1):
    if attempt > 2:
        raw_send(chat_id, f"{PEM['no']} Failed to start <code>{escape_html(fn)}</code> after 2 attempts.")
        return
    key = f"{owner}_{fn}"
    if not os.path.exists(path):
        remove_user_file_db(owner, fn)
        raw_send(chat_id, f"{PEM['no']} Script <code>{escape_html(fn)}</code> not found.")
        return

    if attempt == 1:
        cp = subprocess.Popen(
            [sys.executable, path],
            cwd=folder,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="ignore",
        )
        try:
            _, err = cp.communicate(timeout=5)
            if cp.returncode != 0 and err:
                m = re.search(r"ModuleNotFoundError: No module named '(.+?)'", err)
                if m and attempt_install_pip(m.group(1).strip(), chat_id):
                    time.sleep(2)
                    threading.Thread(
                        target=run_script_to_chat,
                        args=(path, owner, folder, fn, chat_id, attempt + 1),
                        daemon=True,
                    ).start()
                    return
                raw_send(
                    chat_id,
                    f"{PEM['no']} Pre-check error in <code>{escape_html(fn)}</code>:\n<pre>{escape_html(err[:800])}</pre>",
                )
                return
        except subprocess.TimeoutExpired:
            cp.kill()
            cp.communicate()
        except FileNotFoundError:
            raw_send(chat_id, f"{PEM['no']} Python not found.")
            return

    if is_bot_running(owner, fn):
        with STATE_LOCK:
            old = bot_scripts.pop(key, None)
        if old:
            kill_process_tree(old)

    log_path = os.path.join(folder, f"{os.path.splitext(fn)[0]}.log")
    lf = open(log_path, "w", encoding="utf-8", errors="ignore")
    pr = subprocess.Popen(
        [sys.executable, path],
        cwd=folder,
        stdout=lf,
        stderr=lf,
        stdin=subprocess.PIPE,
        encoding="utf-8",
        errors="ignore",
    )
    with STATE_LOCK:
        bot_scripts[key] = {
            "process": pr,
            "log_file": lf,
            "file_name": fn,
            "type": "py",
            "start_time": datetime.now(),
        }
    raw_send(chat_id, f"{PEM['ok']} Python script <code>{escape_html(fn)}</code> started! (PID: <code>{pr.pid}</code>)")


def run_js_script_to_chat(path, owner, folder, fn, chat_id, attempt=1):
    if attempt > 2:
        raw_send(chat_id, f"{PEM['no']} Failed to start <code>{escape_html(fn)}</code> after 2 attempts.")
        return
    key = f"{owner}_{fn}"
    if not os.path.exists(path):
        remove_user_file_db(owner, fn)
        raw_send(chat_id, f"{PEM['no']} Script <code>{escape_html(fn)}</code> not found.")
        return

    if attempt == 1:
        try:
            cp = subprocess.Popen(
                ["node", path],
                cwd=folder,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="ignore",
            )
            try:
                _, err = cp.communicate(timeout=5)
                if cp.returncode != 0 and err:
                    m = re.search(r"Cannot find module '(.+?)'", err)
                    if m:
                        mod = m.group(1).strip()
                        if not mod.startswith((".", "/")) and attempt_install_npm(mod, folder, chat_id):
                            time.sleep(2)
                            threading.Thread(
                                target=run_js_script_to_chat,
                                args=(path, owner, folder, fn, chat_id, attempt + 1),
                                daemon=True,
                            ).start()
                            return
                    raw_send(
                        chat_id,
                        f"{PEM['no']} Pre-check error in <code>{escape_html(fn)}</code>:\n<pre>{escape_html(err[:800])}</pre>",
                    )
                    return
            except subprocess.TimeoutExpired:
                cp.kill()
                cp.communicate()
        except FileNotFoundError:
            raw_send(chat_id, f"{PEM['no']} 'node' not found on server.")
            return

    if is_bot_running(owner, fn):
        with STATE_LOCK:
            old = bot_scripts.pop(key, None)
        if old:
            kill_process_tree(old)

    log_path = os.path.join(folder, f"{os.path.splitext(fn)[0]}.log")
    lf = open(log_path, "w", encoding="utf-8", errors="ignore")
    pr = subprocess.Popen(
        ["node", path],
        cwd=folder,
        stdout=lf,
        stderr=lf,
        stdin=subprocess.PIPE,
        encoding="utf-8",
        errors="ignore",
    )
    with STATE_LOCK:
        bot_scripts[key] = {
            "process": pr,
            "log_file": lf,
            "file_name": fn,
            "type": "js",
            "start_time": datetime.now(),
        }
    raw_send(chat_id, f"{PEM['ok']} JS script <code>{escape_html(fn)}</code> started! (PID: <code>{pr.pid}</code>)")


# --- Notifications ---
def notify_admin_new_file(aid, uid, uname, fname, fn, ft, is_zip=False):
    txt = (
        f"{PEM['bell']} <b>{escape_html(BRAND_NAME)} — New File Approval Needed!</b>\n\n"
        f"{PEM['user']} Name: <b>{escape_html(fname)}</b>\n"
        f"{PEM['user']} Username: @{escape_html(uname or 'N/A')}\n"
        f"{PEM['user']} User ID: <code>{uid}</code>\n"
        f"{PEM['file']} File: <code>{escape_html(fn)}</code> ({ft.upper()})"
        + (" [ZIP]" if is_zip else "")
        + f"\n{PEM['pin']} Approval ID: <code>{aid}</code>\n"
        f"👉 Send: <code>approve {aid}</code> or <code>reject {aid}</code>"
    )
    for admin in set([int(ADMIN_ID)] + list(admin_ids)):
        raw_send(admin, txt)


def notify_user_approved(uid, fn, ft):
    raw_send(
        uid,
        f"{PEM['ok']} <b>Approved & Started!</b>\nFile: <code>{escape_html(fn)}</code> ({ft.upper()})",
        reply_keyboard=get_main_kb(uid),
    )


def notify_user_rejected(uid, fn, reason=""):
    raw_send(
        uid,
        f"{PEM['no']} <b>Rejected!</b>\nFile: <code>{escape_html(fn)}</code>\nReason: {escape_html(reason)}",
        reply_keyboard=get_main_kb(uid),
    )


# --- File Handling ---
def handle_zip(content, zname, message):
    uid = message.from_user.id
    folder = get_user_folder(uid)
    tdir = tempfile.mkdtemp(prefix=f"u_{uid}_zip_")
    try:
        zp = os.path.join(tdir, zname)
        with open(zp, "wb") as f:
            f.write(content)
        with zipfile.ZipFile(zp, "r") as z:
            root_abs = os.path.abspath(tdir)
            for m in z.infolist():
                target = os.path.abspath(os.path.join(tdir, m.filename))
                if not target.startswith(root_abs):
                    raise zipfile.BadZipFile("Unsafe ZIP path")
            z.extractall(tdir)

        items = os.listdir(tdir)
        req = os.path.join(tdir, "requirements.txt")
        if os.path.exists(req):
            raw_send(message.chat.id, f"{PEM['wait']} Installing Python dependencies...")
            subprocess.run([sys.executable, "-m", "pip", "install", "-r", req], check=False)
        pkg = os.path.join(tdir, "package.json")
        if os.path.exists(pkg):
            raw_send(message.chat.id, f"{PEM['wait']} Installing Node dependencies...")
            subprocess.run(["npm", "install"], cwd=tdir, check=False)

        main_s, ft = None, None
        for p in ("main.py", "bot.py", "app.py"):
            if p in items:
                main_s, ft = p, "py"
                break
        if not main_s:
            for p in ("index.js", "main.js", "bot.js", "app.js"):
                if p in items:
                    main_s, ft = p, "js"
                    break
        if not main_s:
            py_f = [f for f in items if f.endswith(".py")]
            js_f = [f for f in items if f.endswith(".js")]
            if py_f:
                main_s, ft = py_f[0], "py"
            elif js_f:
                main_s, ft = js_f[0], "js"
        if not main_s:
            raw_send(message.chat.id, f"{PEM['no']} No .py or .js file found inside ZIP.")
            return

        for name in os.listdir(tdir):
            src, dst = os.path.join(tdir, name), os.path.join(folder, name)
            if os.path.isdir(dst):
                shutil.rmtree(dst)
            elif os.path.exists(dst):
                os.remove(dst)
            shutil.move(src, dst)

        save_user_file(uid, main_s, ft)
        aid = str(uuid.uuid4())[:8].upper()
        item = {
            "user_id": uid,
            "file_name": main_s,
            "file_type": ft,
            "file_path": os.path.join(folder, main_s),
            "user_folder": folder,
            "chat_id": message.chat.id,
            "message_id": message.message_id,
        }
        pending_approvals[aid] = item
        save_pending_approval_db(aid, item)
        raw_send(
            uid,
            f"{PEM['wait']} ZIP extracted. Approval ID: <code>{aid}</code>",
            reply_keyboard=get_main_kb(uid),
        )
        notify_admin_new_file(aid, uid, message.from_user.username, message.from_user.first_name, main_s, ft, is_zip=True)
    finally:
        shutil.rmtree(tdir, ignore_errors=True)


def queue_approval(uid, fn, ft, path, folder, message):
    save_user_file(uid, fn, ft)
    aid = str(uuid.uuid4())[:8].upper()
    item = {
        "user_id": uid,
        "file_name": fn,
        "file_type": ft,
        "file_path": path,
        "user_folder": folder,
        "chat_id": message.chat.id,
        "message_id": message.message_id,
    }
    pending_approvals[aid] = item
    save_pending_approval_db(aid, item)
    raw_send(
        uid,
        f"{PEM['ok']} File received. Waiting for Admin Approval. ID: <code>{aid}</code>",
        reply_keyboard=get_main_kb(uid),
    )
    notify_admin_new_file(aid, uid, message.from_user.username, message.from_user.first_name, fn, ft, is_zip=False)


# --- Welcome ---
def send_welcome(chat_id, user_id, first_name, username):
    if bot_locked and user_id not in admin_ids:
        raw_send(chat_id, f"{PEM['warn']} Bot locked by admin.", reply_keyboard=get_main_kb(user_id))
        return
    if user_id not in active_users:
        add_active_user(user_id)
        try:
            bot.send_message(
                OWNER_ID,
                f"🎉 New user: {escape_html(first_name)} (@{escape_html(username or 'N/A')}) <code>{user_id}</code>",
                parse_mode="HTML",
            )
        except Exception:
            pass
    limit = get_user_file_limit(user_id)
    curr = get_user_file_count(user_id)
    lim_str = "Unlimited" if limit == float("inf") else str(limit)
    txt = (
        f"{PEM['hi']} <b>Welcome to {escape_html(BRAND_NAME)}, {escape_html(first_name)}!</b>\n"
        f"<i>{escape_html(BRAND_MOTTO)}</i>\n\n"
        f"{PEM['user']} ID: <code>{user_id}</code>\n"
        f"{PEM['file']} Files: {curr} / {lim_str}\n"
        f"{PEM['gear']} Host Python (.py), JS (.js) or ZIP.\n"
        f"{PEM['warn']} Files require Admin Approval."
    )
    raw_send(chat_id, txt, reply_keyboard=get_main_kb(user_id))


# --- Commands ---
@bot.message_handler(commands=["start", "help"])
def cmd_start(m):
    send_welcome(m.chat.id, m.from_user.id, m.from_user.first_name, m.from_user.username)


@bot.message_handler(commands=["admin"])
def cmd_admin(m):
    if m.from_user.id in admin_ids:
        raw_send(
            m.chat.id,
            f"{PEM['admin']} <b>Admin Panel</b>\n"
            f"• <code>approve ID</code> / <code>reject ID</code>\n"
            f"• <code>addsub ID DAYS</code> / <code>removesub ID</code> / <code>checksub ID</code>\n"
            f"• <code>addadmin ID</code> / <code>removeadmin ID</code> / <code>listadmins</code>",
            reply_keyboard=get_main_kb(m.from_user.id),
        )
    else:
        raw_send(m.chat.id, f"{PEM['no']} Admin only.")


@bot.message_handler(func=lambda m: m.text and (m.text.lower().startswith("approve ") or m.text.lower().startswith("reject ")))
def handle_approval_text(m):
    if m.from_user.id not in admin_ids:
        raw_send(m.chat.id, f"{PEM['no']} Admin only.")
        return
    parts = m.text.strip().split()
    if len(parts) != 2:
        raw_send(m.chat.id, f"{PEM['warn']} Usage: <code>approve ID</code> or <code>reject ID</code>")
        return
    action, aid = parts[0].lower(), parts[1].upper()
    ap = pop_pending_approval_db(aid)
    if not ap:
        raw_send(m.chat.id, f"{PEM['no']} Invalid or already handled Approval ID.")
        return
    uid, fn, ft, fp, folder = ap["user_id"], ap["file_name"], ap["file_type"], ap["file_path"], ap["user_folder"]
    target_chat = ap.get("chat_id") or uid
    if action == "approve":
        runner = run_script_to_chat if ft == "py" else run_js_script_to_chat
        threading.Thread(target=runner, args=(fp, uid, folder, fn, target_chat), daemon=True).start()
        notify_user_approved(uid, fn, ft)
        raw_send(m.chat.id, f"{PEM['ok']} Approved <code>{escape_html(fn)}</code>")
    else:
        if os.path.exists(fp):
            os.remove(fp)
        remove_user_file_db(uid, fn)
        notify_user_rejected(uid, fn, "Admin rejected")
        raw_send(m.chat.id, f"{PEM['no']} Rejected <code>{escape_html(fn)}</code>")


@bot.message_handler(func=lambda m: m.text in {
    "📢 Updates Channel", "📤 Upload File", "📂 Check Files", "⚡ Bot Speed",
    "📞 Contact Owner", "📊 Statistics", "💳 Subscriptions", "📢 Broadcast",
    "🔒 Lock Bot", "🟢 Running All Code", "👑 Admin Panel",
})
def handle_btn(m):
    global bot_locked
    t, uid = m.text, m.from_user.id
    if t == "📢 Updates Channel":
        raw_send(m.chat.id, f"{PEM['msg']} Channel: <code>{escape_html(UPDATE_CHANNEL)}</code>", reply_keyboard=get_main_kb(uid))
    elif t == "📤 Upload File":
        raw_send(m.chat.id, f"{PEM['file']} Send .py, .js or .zip (max 20MB).", reply_keyboard=get_main_kb(uid))
    elif t == "📂 Check Files":
        files = user_files.get(uid, [])
        if not files:
            raw_send(m.chat.id, f"{PEM['file']} No files.", reply_keyboard=get_main_kb(uid))
            return
        lines = [f"{PEM['file']} <b>Your files:</b>"]
        for fn, ft in sorted(files):
            status = "🟢 Running" if is_bot_running(uid, fn) else "🔴 Stopped"
            lines.append(f"• <code>{escape_html(fn)}</code> ({ft}) - {status}")
        lines.append("\nCommands: <code>Start file.py</code>, <code>Stop file.py</code>, <code>Logs file.py</code>, <code>Delete file.py</code>")
        raw_send(m.chat.id, "\n".join(lines), reply_keyboard=get_main_kb(uid))
    elif t == "⚡ Bot Speed":
        t0 = time.time()
        wm = bot.reply_to(m, f"{PEM['wait']} Testing...", parse_mode="HTML")
        ms = round((time.time() - t0) * 1000, 2)
        bot.edit_message_text(f"{PEM['rocket']} Speed: {ms} ms", m.chat.id, wm.message_id, parse_mode="HTML")
    elif t == "📞 Contact Owner":
        raw_send(m.chat.id, f"Owner: {escape_html(YOUR_USERNAME)}", reply_keyboard=get_main_kb(uid))
    elif t == "📊 Statistics":
        with STATE_LOCK:
            keys = list(bot_scripts.items())
        running = sum(1 for k, v in keys if is_bot_running(int(k.split("_", 1)[0]), v["file_name"]))
        raw_send(
            m.chat.id,
            f"👥 Users: {len(active_users)} | 📂 Files: {sum(len(v) for v in user_files.values())} | "
            f"🟢 Running: {running} | ⏳ Pending: {len(pending_approvals)}",
            reply_keyboard=get_main_kb(uid),
        )
    elif uid not in admin_ids:
        raw_send(m.chat.id, f"{PEM['no']} Admin only.", reply_keyboard=get_main_kb(uid))
    elif t == "🔒 Lock Bot":
        bot_locked = not bot_locked
        raw_send(m.chat.id, "🔒 Bot locked." if bot_locked else "🔓 Bot unlocked.", reply_keyboard=get_main_kb(uid))
    elif t == "🟢 Running All Code":
        started = 0
        for tuid, files in list(user_files.items()):
            uf = get_user_folder(tuid)
            for fn, ft in files:
                if not is_bot_running(tuid, fn):
                    fp = os.path.join(uf, fn)
                    if os.path.exists(fp):
                        runner = run_script_to_chat if ft == "py" else run_js_script_to_chat
                        threading.Thread(target=runner, args=(fp, tuid, uf, fn, m.chat.id), daemon=True).start()
                        started += 1
                        time.sleep(0.3)
        raw_send(m.chat.id, f"{PEM['ok']} Triggered {started} scripts.", reply_keyboard=get_main_kb(uid))
    elif t == "📢 Broadcast":
        msg = bot.reply_to(m, "Send broadcast text (/cancel to abort):")
        bot.register_next_step_handler(msg, process_broadcast)
    elif t == "💳 Subscriptions":
        raw_send(m.chat.id, "Use: <code>addsub ID DAYS</code> / <code>removesub ID</code> / <code>checksub ID</code>", reply_keyboard=get_main_kb(uid))
    elif t == "👑 Admin Panel":
        raw_send(m.chat.id, "Use: <code>addadmin ID</code> / <code>removeadmin ID</code> / <code>listadmins</code>", reply_keyboard=get_main_kb(uid))


def process_broadcast(m):
    if not m.text or m.text.strip().lower() == "/cancel":
        raw_send(m.chat.id, "Cancelled.")
        return
    sent = 0
    for u in list(active_users):
        try:
            bot.send_message(u, f"{PEM['bell']} {escape_html(m.text)}", parse_mode="HTML")
            sent += 1
            time.sleep(0.05)
        except Exception:
            pass
    raw_send(m.chat.id, f"{PEM['ok']} Broadcast sent to {sent} users.")


@bot.message_handler(func=lambda m: m.text and (
    m.text.startswith(("Start ", "Stop ", "Delete ", "Logs ", "addadmin ", "removeadmin ", "addsub ", "removesub ", "checksub "))
    or m.text.lower() == "listadmins"
))
def handle_text_cmds(m):
    uid, txt = m.from_user.id, m.text.strip()
    low = txt.lower()
    if low == "listadmins" and uid in admin_ids:
        raw_send(m.chat.id, "\n".join(str(a) for a in sorted(admin_ids)))
        return
    if low.startswith("addadmin ") and uid == OWNER_ID:
        try:
            add_admin_db(int(txt.split()[1]))
            raw_send(m.chat.id, "✅ Admin added.")
        except Exception:
            raw_send(m.chat.id, "❌ Usage: addadmin ID")
        return
    if low.startswith("removeadmin ") and uid == OWNER_ID:
        try:
            ok = remove_admin_db(int(txt.split()[1]))
            raw_send(m.chat.id, "✅ Admin removed." if ok else "⚠️ Cannot remove owner/not admin.")
        except Exception:
            raw_send(m.chat.id, "❌ Usage: removeadmin ID")
        return
    if low.startswith("addsub ") and uid in admin_ids:
        try:
            _, sid, days = txt.split()
            save_subscription(int(sid), datetime.now() + timedelta(days=int(days)))
            raw_send(m.chat.id, "✅ Subscription saved.")
        except Exception:
            raw_send(m.chat.id, "❌ Usage: addsub ID DAYS")
        return
    if low.startswith("removesub ") and uid in admin_ids:
        try:
            remove_subscription_db(int(txt.split()[1]))
            raw_send(m.chat.id, "✅ Subscription removed.")
        except Exception:
            raw_send(m.chat.id, "❌ Usage: removesub ID")
        return
    if low.startswith("checksub ") and uid in admin_ids:
        try:
            sub = user_subscriptions.get(int(txt.split()[1]))
            raw_send(m.chat.id, f"Expiry: {sub['expiry']}" if sub else "No sub")
        except Exception:
            raw_send(m.chat.id, "❌ Usage: checksub ID")
        return

    parts = txt.split(maxsplit=1)
    if len(parts) == 2:
        act, fn = parts[0].lower(), parts[1].strip()
        if not is_safe_filename(fn):
            raw_send(m.chat.id, f"{PEM['no']} Invalid filename.")
            return
        owner = uid if any(f[0] == fn for f in user_files.get(uid, [])) else None
        if owner is None and uid in admin_ids:
            owner = next((o for o, fs in user_files.items() if any(f[0] == fn for f in fs)), None)
        if owner is None:
            raw_send(m.chat.id, f"{PEM['no']} File not found.")
            return
        folder = get_user_folder(owner)
        fp = os.path.join(folder, fn)
        key = f"{owner}_{fn}"
        if act == "start":
            ft = next((f[1] for f in user_files[owner] if f[0] == fn), "py")
            runner = run_script_to_chat if ft == "py" else run_js_script_to_chat
            threading.Thread(target=runner, args=(fp, owner, folder, fn, m.chat.id), daemon=True).start()
        elif act == "stop":
            with STATE_LOCK:
                info = bot_scripts.pop(key, None)
            if info:
                kill_process_tree(info)
            raw_send(m.chat.id, f"🛑 Stopped <code>{escape_html(fn)}</code>")
        elif act == "delete":
            with STATE_LOCK:
                info = bot_scripts.pop(key, None)
            if info:
                kill_process_tree(info)
            if os.path.exists(fp):
                os.remove(fp)
            lp = os.path.join(folder, f"{os.path.splitext(fn)[0]}.log")
            if os.path.exists(lp):
                os.remove(lp)
            remove_user_file_db(owner, fn)
            raw_send(m.chat.id, f"🗑️ Deleted <code>{escape_html(fn)}</code>")
        elif act == "logs":
            lp = os.path.join(folder, f"{os.path.splitext(fn)[0]}.log")
            data = open(lp, "r", encoding="utf-8", errors="ignore").read()[-3500:] if os.path.exists(lp) else "No logs"
            raw_send(m.chat.id, f"<pre>{escape_html(data)}</pre>")


@bot.message_handler(content_types=["document"])
def handle_doc(m):
    uid, doc = m.from_user.id, m.document
    if bot_locked and uid not in admin_ids:
        raw_send(m.chat.id, f"{PEM['warn']} Bot locked.")
        return
    if get_user_file_count(uid) >= get_user_file_limit(uid):
        raw_send(m.chat.id, f"{PEM['warn']} File limit reached.")
        return
    fn = os.path.basename(doc.file_name or "")
    if not is_safe_filename(fn):
        raw_send(m.chat.id, f"{PEM['no']} Invalid file name.")
        return
    ext = os.path.splitext(fn)[1].lower()
    if ext not in (".py", ".js", ".zip") or (doc.file_size or 0) > MAX_FILE_SIZE:
        raw_send(m.chat.id, f"{PEM['no']} Only .py, .js, .zip (max 20MB).")
        return
    fi = bot.get_file(doc.file_id)
    content = bot.download_file(fi.file_path)
    folder = get_user_folder(uid)
    if ext == ".zip":
        handle_zip(content, fn, m)
    else:
        fp = os.path.join(folder, fn)
        with open(fp, "wb") as f:
            f.write(content)
        queue_approval(uid, fn, ext.lstrip("."), fp, folder, m)


def cleanup():
    with STATE_LOCK:
        items = list(bot_scripts.items())
        bot_scripts.clear()
    for _, info in items:
        kill_process_tree(info)


atexit.register(cleanup)

if __name__ == "__main__":
    keep_alive()
    while True:
        try:
            bot.infinity_polling(logger_level=logging.INFO, timeout=60, long_polling_timeout=30)
        except requests.exceptions.ReadTimeout:
            time.sleep(5)
        except requests.exceptions.ConnectionError:
            time.sleep(15)
        except Exception as e:
            logger.exception("Polling error: %s", e)
            time.sleep(30)
