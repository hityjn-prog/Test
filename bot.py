#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Telegram bot: sends Free Fire profile likes (LikeProfile) to a given player ID
using the ready accounts (uid:password_hash) — login logic reused from gen.py/login.py.

- Instant send when an ID is added
- Automatic daily resend at 05:00 Algiers time
- Every user: up to 10 IDs + chooses the number of likes
- Admin: unlimited + add/delete any user's IDs
- Cache / temp files cleanup after every send
"""
import asyncio
import logging
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import ff

# ============================ Config ============================
BOT_TOKEN = "7373420615:9257511243:AAGfmmJWI3kb43xP2uWfL4rIUUVfzcUY_Xc"
ADMIN_ID = 7373420615

MAX_IDS_PER_USER = 10          # max IDs per user
MAX_LIKES = 200                # available accounts = max likes per run
THREADS = 12                   # worker threads while sending
DAILY_HOUR = 5                 # 05:00 Algiers time (UTC+1)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data.db")
ACCOUNTS_PATH = os.path.join(BASE_DIR, "accounts.txt")
ALGIERS = timezone(timedelta(hours=1), "Algeria")

logging.basicConfig(format="%(asctime)s [%(levelname)s] %(message)s", level=logging.INFO)
log = logging.getLogger("zaka-likes")

POOL = None
SEND_LOCK = asyncio.Lock()
RUNNING = set()


# ============================ Database ============================
def now_str():
    return datetime.now(ALGIERS).strftime("%Y-%m-%d %H:%M:%S")


def db_init():
    c = sqlite3.connect(DB_PATH)
    c.executescript(
        """
        CREATE TABLE IF NOT EXISTS users(
          user_id INTEGER PRIMARY KEY,
          username TEXT,
          first_name TEXT,
          created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS targets(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          owner_id INTEGER NOT NULL,
          target_id TEXT NOT NULL,
          likes INTEGER NOT NULL DEFAULT 200,
          active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT,
          last_run TEXT,
          last_ok INTEGER DEFAULT 0,
          UNIQUE(owner_id, target_id)
        );
        CREATE INDEX IF NOT EXISTS idx_targets_owner ON targets(owner_id);
        """
    )
    c.commit()
    c.close()


def q_all(sql, args=()):
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    rows = c.execute(sql, args).fetchall()
    c.close()
    return [dict(r) for r in rows]


def q_one(sql, args=()):
    rows = q_all(sql, args)
    return rows[0] if rows else None


def q_run(sql, args=()):
    c = sqlite3.connect(DB_PATH)
    c.execute(sql, args)
    c.commit()
    c.close()


def ensure_user(u):
    q_run(
        "INSERT INTO users(user_id, username, first_name, created_at) VALUES(?,?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, first_name=excluded.first_name",
        (u.id, u.username or "", u.first_name or "", now_str()),
    )


def count_targets(owner_id):
    r = q_one("SELECT COUNT(*) AS n FROM targets WHERE owner_id=? AND active=1", (owner_id,))
    return r["n"] if r else 0


def get_target(owner_id, target_id):
    return q_one(
        "SELECT * FROM targets WHERE owner_id=? AND target_id=? AND active=1",
        (owner_id, str(target_id)),
    )


def add_target(owner_id, target_id, likes):
    q_run(
        "INSERT INTO targets(owner_id, target_id, likes, active, created_at) VALUES(?,?,?,1,?) "
        "ON CONFLICT(owner_id, target_id) DO UPDATE SET likes=excluded.likes, active=1",
        (owner_id, str(target_id), int(likes), now_str()),
    )
    return get_target(owner_id, target_id)


def delete_target(row_id):
    q_run("DELETE FROM targets WHERE id=?", (row_id,))


def list_targets(owner_id):
    return q_all("SELECT * FROM targets WHERE owner_id=? AND active=1 ORDER BY id", (owner_id,))


def all_active_targets():
    return q_all("SELECT * FROM targets WHERE active=1 ORDER BY id")


# ============================ Cleanup after every send ============================
def cleanup_after_send():
    """Runs after every send: clears the cache and removes non-essential files."""
    try:
        ff.cleanup(POOL)
    except Exception:
        pass
    try:
        shutil.rmtree(os.path.join(BASE_DIR, "__pycache__"), ignore_errors=True)
    except Exception:
        pass
    try:
        for name in os.listdir(BASE_DIR):
            if name in ("data.db", "accounts.txt", "bot.py", "ff.py"):
                continue
            if name.endswith((".tmp", ".log")) or name.endswith("-journal") or name.endswith("-wal"):
                try:
                    os.remove(os.path.join(BASE_DIR, name))
                except Exception:
                    pass
    except Exception:
        pass


# ============================ Keyboards ============================
def kb(rows):
    return InlineKeyboardMarkup(rows)


def btn(text, data):
    return InlineKeyboardButton(text, callback_data=data)


def main_menu(admin=False):
    rows = [
        [btn("➕ Add ID", "add")],
        [btn("📋 My IDs", "my"), btn("🗑 Delete ID", "my")],
        [btn("👤 My Account", "me")],
    ]
    if admin:
        rows.append([btn("🛠 Admin Panel", "adm")])
    return kb(rows)


def likes_menu(prefix, extra_label="✏️ Custom amount"):
    rows = [
        [btn("200", f"{prefix}:200"), btn("150", f"{prefix}:150")],
        [btn("100", f"{prefix}:100"), btn("50", f"{prefix}:50")],
        [btn(extra_label, f"{prefix}:c")],
        [btn("❌ Cancel", "cancel")],
    ]
    return kb(rows)


# ============================ Sending likes ============================
async def run_target_job(app, chat_id, row, header=None):
    tid = str(row["target_id"])
    need = int(row["likes"])
    key = (row["owner_id"], tid)
    if key in RUNNING:
        try:
            await app.bot.send_message(chat_id, f"⏳ ID {tid} is already being sent right now.")
        except Exception:
            pass
        return

    RUNNING.add(key)
    title = header or "⏳ Sending"
    try:
        msg = await app.bot.send_message(
            chat_id, f"{title} for <b>{tid}</b>\n⏳ Waiting...", parse_mode=ParseMode.HTML
        )
    except Exception:
        msg = None

    prog = {"d": 0, "o": 0, "f": 0}

    def on_prog(d, o, f, t):
        prog["d"], prog["o"], prog["f"] = d, o, f

    ok = fail = total = 0
    try:
        async with SEND_LOCK:
            loop = asyncio.get_running_loop()
            fut = loop.run_in_executor(None, lambda: ff.send_likes(POOL, tid, need, on_prog))
            while not fut.done():
                await asyncio.sleep(5)
                if fut.done():
                    break
                if msg:
                    try:
                        await app.bot.edit_message_text(
                            f"{title} for <b>{tid}</b>\n"
                            f"✅ OK: {prog['o']}  |  ❌ Failed: {prog['f']}  |  ⏳ Left: {max(0, need - prog['d'])}",
                            chat_id, msg.message_id, parse_mode=ParseMode.HTML,
                        )
                    except Exception:
                        pass
            ok, fail, total = await fut
    except Exception:
        log.exception("send_likes failed for %s", tid)
        ok, fail, total = 0, need, need
    finally:
        RUNNING.discard(key)
        # Cache + temp files cleanup after every send
        try:
            await asyncio.to_thread(cleanup_after_send)
        except Exception:
            log.exception("cleanup failed")

    try:
        q_run(
            "UPDATE targets SET last_run=?, last_ok=? WHERE owner_id=? AND target_id=?",
            (now_str(), ok, row["owner_id"], tid),
        )
    except Exception:
        pass

    done_text = (
        f"✅ Done sending to <b>{tid}</b>\n\n"
        f"• OK: <b>{ok}</b>\n• Failed: <b>{fail}</b>\n• Total: {total}\n"
        f"🧹 Cache and temp files cleaned"
    )
    if msg:
        try:
            await app.bot.edit_message_text(done_text, chat_id, msg.message_id, parse_mode=ParseMode.HTML)
            return
        except Exception:
            pass
    try:
        await app.bot.send_message(chat_id, done_text, parse_mode=ParseMode.HTML)
    except Exception:
        pass


async def run_all_targets(app):
    rows = all_active_targets()
    for r in rows:
        try:
            await run_target_job(app, r["owner_id"], r, header="🔁 Daily send (05:00)")
        except Exception:
            log.exception("daily target failed: %s", r)


async def daily_loop(app):
    log.info("Daily scheduler started — 05:00 Algiers")
    while True:
        try:
            now = datetime.now(ALGIERS)
            nxt = now.replace(hour=DAILY_HOUR, minute=0, second=0, microsecond=0)
            if nxt <= now:
                nxt += timedelta(days=1)
            await asyncio.sleep(max(5.0, (nxt - now).total_seconds()))
            log.info("Daily run started")
            await run_all_targets(app)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("daily loop error")
            await asyncio.sleep(30)


# ============================ Helpers ============================
def is_admin(uid):
    return int(uid) == int(ADMIN_ID)


def valid_target(text):
    t = (text or "").strip()
    return t.isdigit() and 4 <= len(t) <= 16


def our_likes(user_id):
    r = q_one("SELECT COALESCE(SUM(likes),0) AS s FROM targets WHERE owner_id=? AND active=1", (user_id,))
    return r["s"] if r else 0


# ============================ Commands ============================
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    ensure_user(u)
    ctx.user_data["state"] = None
    admin = is_admin(u.id)
    used = count_targets(u.id)
    limit = "∞" if admin else str(MAX_IDS_PER_USER)
    text = (
        f"👋 Welcome <b>{u.first_name or 'there'}</b>\n\n"
        "This bot sends <b>Free Fire profile likes</b> to a chosen player ID using ready, active accounts.\n\n"
        "• Tap <b>➕ Add ID</b> and send the player ID — sending starts right away\n"
        "• You choose how many likes to send\n"
        f"• Your IDs: <b>{used}/{limit}</b>\n"
        "• Automatic daily resend at <b>05:00</b> Algiers time 🔁\n\n"
        "Pick an option below 👇"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=main_menu(admin))


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await cmd_start(update, ctx)


async def cmd_panel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not is_admin(u.id):
        return
    await send_admin_panel(update.effective_chat.id, ctx, edit=False)


async def cmd_targets(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await show_my_targets(update.effective_chat.id, update.effective_user.id, ctx, edit=False)


async def cmd_send(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not is_admin(u.id):
        return
    parts = (update.message.text or "").split()
    if len(parts) < 2 or not valid_target(parts[1]):
        await update.message.reply_text("Usage: /send <id> [likes 1-200]")
        return
    tid = parts[1]
    n = MAX_LIKES
    if len(parts) >= 3 and parts[2].isdigit():
        n = max(1, min(MAX_LIKES, int(parts[2])))
    await update.message.reply_text(f"✅ Admin: sending {n} likes to {tid} …")
    await run_target_job(
        ctx.application, update.effective_chat.id,
        {"owner_id": u.id, "target_id": tid, "likes": n}, header="📤 Admin send",
    )


async def cmd_del(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not is_admin(u.id):
        return
    parts = (update.message.text or "").split()
    if len(parts) == 2:
        rows = q_all("SELECT id, owner_id FROM targets WHERE target_id=?", (parts[1],))
    elif len(parts) >= 3:
        rows = q_all(
            "SELECT id, owner_id FROM targets WHERE target_id=? AND owner_id=?",
            (parts[2], int(parts[1]) if parts[1].lstrip("-").isdigit() else -1),
        )
    else:
        await update.message.reply_text("Usage: /del <id>   or   /del <user_id> <id>")
        return
    if not rows:
        await update.message.reply_text("No such ID found.")
        return
    for r in rows:
        delete_target(r["id"])
    await update.message.reply_text(f"🗑 Deleted {len(rows)} record(s) for ID {parts[-1]}.")


async def cmd_users(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not is_admin(u.id):
        return
    await send_admin_users(update.effective_chat.id, ctx, edit=False)


# ============================ Screens ============================
async def show_my_targets(chat_id, uid, ctx, edit=True, message_id=None):
    rows = list_targets(uid)
    if not rows:
        text = "📋 You have no IDs yet.\nTap ➕ Add ID."
        markup = kb([[btn("➕ Add ID", "add")], [btn("⬅️ Back", "menu")]])
    else:
        lines = ["📋 <b>Your IDs:</b>\n"]
        kb_rows = []
        for i, r in enumerate(rows, 1):
            lines.append(f"{i}. <code>{r['target_id']}</code> — {r['likes']} likes")
            kb_rows.append([btn(f"🗑 Delete {r['target_id']}", f"del:{r['id']}")])
        kb_rows.append([btn("⬅️ Back", "menu")])
        text = "\n".join(lines)
        markup = kb(kb_rows)
    if edit and message_id:
        try:
            await ctx.bot.edit_message_text(text, chat_id, message_id, parse_mode=ParseMode.HTML, reply_markup=markup)
            return
        except Exception:
            pass
    await ctx.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def send_admin_panel(chat_id, ctx, edit=True, message_id=None):
    users = q_one("SELECT COUNT(*) AS n FROM users")["n"]
    targets = q_one("SELECT COUNT(*) AS n FROM targets WHERE active=1")["n"]
    accs = len(POOL) if POOL else 0
    cached = len(POOL._jwt) if POOL else 0
    text = (
        "🛠 <b>Admin Panel</b>\n\n"
        f"👥 Users: <b>{users}</b>\n"
        f"🎯 Active IDs: <b>{targets}</b>\n"
        f"🧩 Accounts: <b>{accs}</b> (cached tokens: {cached})\n"
        f"🕒 Daily send: <b>05:00</b> Algiers time\n"
    )
    markup = kb([
        [btn("📤 Send likes to an ID", "adm_send")],
        [btn("👥 Users", "adm_users")],
        [btn("🔄 Resend to all", "adm_all")],
        [btn("⬅️ Back", "menu")],
    ])
    if edit and message_id:
        try:
            await ctx.bot.edit_message_text(text, chat_id, message_id, parse_mode=ParseMode.HTML, reply_markup=markup)
            return
        except Exception:
            pass
    await ctx.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def send_admin_users(chat_id, ctx, edit=True, message_id=None):
    users = q_all("SELECT user_id, username, first_name FROM users ORDER BY user_id")
    if not users:
        text = "No users yet."
        markup = kb([[btn("⬅️ Back", "adm")]])
    else:
        lines = ["👥 <b>Users:</b>\n"]
        kb_rows = []
        for u in users[:40]:
            n = count_targets(u["user_id"])
            lines.append(f"• <code>{u['user_id']}</code> — {n} ID(s)")
            kb_rows.append([btn(f"{u['user_id']} ({n})", f"admu:{u['user_id']}")])
        kb_rows.append([btn("⬅️ Back", "adm")])
        text = "\n".join(lines)
        markup = kb(kb_rows)
    if edit and message_id:
        try:
            await ctx.bot.edit_message_text(text, chat_id, message_id, parse_mode=ParseMode.HTML, reply_markup=markup)
            return
        except Exception:
            pass
    await ctx.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def show_admin_user(chat_id, ctx, uid, edit=True, message_id=None):
    rows = list_targets(uid)
    lines = [f"👤 User <code>{uid}</code>\n"]
    kb_rows = []
    if not rows:
        lines.append("No IDs.")
    else:
        for i, r in enumerate(rows, 1):
            lines.append(f"{i}. <code>{r['target_id']}</code> — {r['likes']} likes")
            kb_rows.append([btn(f"🗑 Delete {r['target_id']}", f"admd:{r['id']}")])
    kb_rows.append([btn("➕ Add an ID for this user", f"adma:{uid}")])
    kb_rows.append([btn("⬅️ Back", "adm_users")])
    text = "\n".join(lines)
    markup = kb(kb_rows)
    if edit and message_id:
        try:
            await ctx.bot.edit_message_text(text, chat_id, message_id, parse_mode=ParseMode.HTML, reply_markup=markup)
            return
        except Exception:
            pass
    await ctx.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, reply_markup=markup)


# ============================ Callbacks ============================
async def on_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data or ""
    try:
        await q.answer()
    except Exception:
        pass
    uid = update.effective_user.id
    chat_id = update.effective_chat.id
    ensure_user(update.effective_user)
    mid = q.message.message_id if q.message else None

    if data == "menu":
        ctx.user_data["state"] = None
        admin = is_admin(uid)
        used = count_targets(uid)
        limit = "∞" if admin else str(MAX_IDS_PER_USER)
        text = f"👋 Main menu — your IDs: <b>{used}/{limit}</b>\n\nPick an action 👇"
        await q.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=main_menu(admin))
        return

    if data == "cancel":
        ctx.user_data["state"] = None
        ctx.user_data.pop("draft", None)
        await q.edit_message_text("Cancelled.", reply_markup=main_menu(is_admin(uid)))
        return

    if data == "add":
        used = count_targets(uid)
        if not is_admin(uid) and used >= MAX_IDS_PER_USER:
            await q.edit_message_text(
                f"⚠️ You reached the limit ({MAX_IDS_PER_USER} IDs).\nDelete an ID first to add another one.",
                reply_markup=kb([[btn("🗑 Delete ID", "my")], [btn("⬅️ Back", "menu")]]),
            )
            return
        ctx.user_data["state"] = "add_id"
        ctx.user_data.pop("draft", None)
        left = "∞" if is_admin(uid) else str(MAX_IDS_PER_USER - used)
        await q.edit_message_text(
            f"✏️ Send the <b>player ID</b> (digits only)\nIDs left: <b>{left}</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=kb([[btn("❌ Cancel", "cancel")]]),
        )
        return

    if data == "my":
        await show_my_targets(chat_id, uid, ctx, edit=True, message_id=mid)
        return

    if data == "me":
        used = count_targets(uid)
        limit = "∞" if is_admin(uid) else str(MAX_IDS_PER_USER)
        accs = len(POOL) if POOL else 0
        text = (
            "👤 <b>My account</b>\n\n"
            f"🆔 Your ID: <code>{uid}</code>\n"
            f"🎯 Your IDs: <b>{used}/{limit}</b>\n"
            f"❤️ Total likes requested: <b>{our_likes(uid)}</b>\n"
            f"🧩 Sending accounts: <b>{accs}</b>\n"
            f"🕒 Daily resend: <b>05:00</b> (Algiers)"
        )
        await q.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb([[btn("⬅️ Back", "menu")]]))
        return

    if data.startswith("del:"):
        rid = int(data.split(":")[1])
        row = q_one("SELECT * FROM targets WHERE id=? AND owner_id=?", (rid, uid))
        if not row:
            try:
                await q.answer("ID not found", show_alert=True)
            except Exception:
                pass
            return
        delete_target(rid)
        await show_my_targets(chat_id, uid, ctx, edit=True, message_id=mid)
        return

    if data.startswith("lk:") or data.startswith("alk:"):
        prefix, val = data.split(":", 1)
        if val == "c":
            if prefix == "alk":
                ctx.user_data["state"] = "adm_send_likes"
            else:
                ctx.user_data["state"] = "add_likes"
            await q.edit_message_text(
                f"✏️ Send the number of likes (1 - {MAX_LIKES}):",
                reply_markup=kb([[btn("❌ Cancel", "cancel")]]),
            )
            return
        n = max(1, min(MAX_LIKES, int(val)))
        if prefix == "alk":
            draft = ctx.user_data.get("draft") or {}
            tid = draft.get("target_id")
            if not tid:
                try:
                    await q.answer("Start again", show_alert=True)
                except Exception:
                    pass
                return
            ctx.user_data["state"] = None
            ctx.user_data.pop("draft", None)
            await q.edit_message_text(f"✅ Admin: sending {n} likes to {tid} …")
            await run_target_job(
                ctx.application, chat_id, {"owner_id": ADMIN_ID, "target_id": tid, "likes": n},
                header="📤 Admin send",
            )
            return
        draft = ctx.user_data.get("draft") or {}
        tid = draft.get("target_id")
        if not tid:
            try:
                await q.answer("Start again", show_alert=True)
            except Exception:
                pass
            return
        ctx.user_data["state"] = None
        ctx.user_data.pop("draft", None)
        row = add_target(uid, tid, n)
        await q.edit_message_text(
            f"✅ Added <b>{tid}</b> — likes: <b>{n}</b>\n🚀 Sending now…",
            parse_mode=ParseMode.HTML,
        )
        asyncio.create_task(run_target_job(ctx.application, chat_id, row))
        return

    # ---------- Admin panel ----------
    if not is_admin(uid):
        return

    if data.startswith("al2:"):
        val = data.split(":", 1)[1]
        draft = ctx.user_data.get("draft") or {}
        tid = draft.get("target_id")
        tuid = draft.get("owner_id")
        if not tid or not tuid:
            try:
                await q.answer("Start again", show_alert=True)
            except Exception:
                pass
            return
        if val == "c":
            ctx.user_data["state"] = "adm_add_likes"
            await q.edit_message_text(
                f"✏️ Send the number of likes (1 - {MAX_LIKES}):",
                reply_markup=kb([[btn("❌ Cancel", "cancel")]]),
            )
            return
        n = max(1, min(MAX_LIKES, int(val)))
        ctx.user_data["state"] = None
        ctx.user_data.pop("draft", None)
        row = add_target(tuid, tid, n)
        await q.edit_message_text(
            f"✅ Added <b>{tid}</b> for user <code>{tuid}</code> ({n} likes) — sending…",
            parse_mode=ParseMode.HTML,
        )
        asyncio.create_task(run_target_job(ctx.application, chat_id, row))
        return

    if data == "adm":
        await send_admin_panel(chat_id, ctx, edit=True, message_id=mid)
        return

    if data == "adm_send":
        ctx.user_data["state"] = "adm_send_id"
        ctx.user_data.pop("draft", None)
        await q.edit_message_text(
            "📤 Send the <b>target ID</b> (digits only):",
            parse_mode=ParseMode.HTML,
            reply_markup=kb([[btn("❌ Cancel", "cancel")]]),
        )
        return

    if data == "adm_users":
        await send_admin_users(chat_id, ctx, edit=True, message_id=mid)
        return

    if data == "adm_all":
        await q.edit_message_text("🔄 Resending to all active IDs…")
        asyncio.create_task(run_all_targets(ctx.application))
        return

    if data.startswith("admu:"):
        tuid = int(data.split(":")[1])
        await show_admin_user(chat_id, ctx, tuid, edit=True, message_id=mid)
        return

    if data.startswith("admd:"):
        rid = int(data.split(":")[1])
        row = q_one("SELECT * FROM targets WHERE id=?", (rid,))
        if row:
            delete_target(rid)
            await show_admin_user(chat_id, ctx, row["owner_id"], edit=True, message_id=mid)
        return

    if data.startswith("adma:"):
        tuid = int(data.split(":")[1])
        ctx.user_data["state"] = "adm_add_owner"
        ctx.user_data["draft"] = {"owner_id": tuid}
        await q.edit_message_text(
            f"✏️ Send the ID you want to add for user <code>{tuid}</code>:",
            parse_mode=ParseMode.HTML,
            reply_markup=kb([[btn("❌ Cancel", "cancel")]]),
        )
        return


# ============================ Text messages ============================
async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    ensure_user(u)
    text = (update.message.text or "").strip()
    state = ctx.user_data.get("state")
    chat_id = update.effective_chat.id

    if state == "add_id":
        if not valid_target(text):
            await update.message.reply_text("⚠️ Invalid ID. Send digits only (example: 1234567890).")
            return
        if get_target(u.id, text):
            ctx.user_data["state"] = None
            await update.message.reply_text(
                f"⚠️ ID <code>{text}</code> is already added.",
                parse_mode=ParseMode.HTML,
                reply_markup=main_menu(is_admin(u.id)),
            )
            return
        used = count_targets(u.id)
        if not is_admin(u.id) and used >= MAX_IDS_PER_USER:
            ctx.user_data["state"] = None
            await update.message.reply_text(
                f"⚠️ You reached the limit ({MAX_IDS_PER_USER} IDs).", reply_markup=main_menu(is_admin(u.id))
            )
            return
        ctx.user_data["draft"] = {"target_id": text}
        ctx.user_data["state"] = "add_likes"
        await update.message.reply_text(
            f"🎯 ID: <code>{text}</code>\n\nHow many likes? (1 - {MAX_LIKES})",
            parse_mode=ParseMode.HTML,
            reply_markup=likes_menu("lk"),
        )
        return

    if state == "add_likes":
        if not text.isdigit() or not (1 <= int(text) <= MAX_LIKES):
            await update.message.reply_text(f"⚠️ Send a number from 1 to {MAX_LIKES}.")
            return
        n = int(text)
        draft = ctx.user_data.get("draft") or {}
        tid = draft.get("target_id")
        if not tid:
            ctx.user_data["state"] = None
            await update.message.reply_text("Start again.", reply_markup=main_menu(is_admin(u.id)))
            return
        ctx.user_data["state"] = None
        ctx.user_data.pop("draft", None)
        row = add_target(u.id, tid, n)
        await update.message.reply_text(
            f"✅ Added <b>{tid}</b> — likes: <b>{n}</b>\n🚀 Sending now…",
            parse_mode=ParseMode.HTML,
        )
        asyncio.create_task(run_target_job(ctx.application, chat_id, row))
        return

    if state == "adm_send_id" and is_admin(u.id):
        if not valid_target(text):
            await update.message.reply_text("⚠️ Invalid ID. Send digits only.")
            return
        ctx.user_data["draft"] = {"target_id": text}
        ctx.user_data["state"] = "adm_send_likes"
        await update.message.reply_text(
            f"🎯 ID: <code>{text}</code>\n\nHow many likes? (1 - {MAX_LIKES})",
            parse_mode=ParseMode.HTML,
            reply_markup=likes_menu("alk"),
        )
        return

    if state == "adm_send_likes" and is_admin(u.id):
        if not text.isdigit() or not (1 <= int(text) <= MAX_LIKES):
            await update.message.reply_text(f"⚠️ Send a number from 1 to {MAX_LIKES}.")
            return
        n = int(text)
        draft = ctx.user_data.get("draft") or {}
        tid = draft.get("target_id")
        ctx.user_data["state"] = None
        ctx.user_data.pop("draft", None)
        if not tid:
            return
        await update.message.reply_text(f"📤 Sending {n} likes to {tid} …")
        await run_target_job(
            ctx.application, chat_id, {"owner_id": ADMIN_ID, "target_id": tid, "likes": n},
            header="📤 Admin send",
        )
        return

    if state == "adm_add_owner" and is_admin(u.id):
        draft = ctx.user_data.get("draft") or {}
        tuid = draft.get("owner_id")
        if not valid_target(text) or not tuid:
            await update.message.reply_text("⚠️ Invalid ID. Send digits only.")
            return
        ctx.user_data["draft"] = {"target_id": text, "owner_id": tuid}
        ctx.user_data["state"] = "adm_add_likes"
        await update.message.reply_text(
            f"🎯 Adding <code>{text}</code> for user <code>{tuid}</code>\nHow many likes?",
            parse_mode=ParseMode.HTML,
            reply_markup=likes_menu("al2"),
        )
        return

    if state == "adm_add_likes" and is_admin(u.id):
        if not text.isdigit() or not (1 <= int(text) <= MAX_LIKES):
            await update.message.reply_text(f"⚠️ Send a number from 1 to {MAX_LIKES}.")
            return
        n = int(text)
        draft = ctx.user_data.get("draft") or {}
        tid = draft.get("target_id")
        tuid = draft.get("owner_id")
        ctx.user_data["state"] = None
        ctx.user_data.pop("draft", None)
        if not tid or not tuid:
            return
        row = add_target(tuid, tid, n)
        await update.message.reply_text(
            f"✅ Added <b>{tid}</b> for user <code>{tuid}</code> ({n} likes) — sending…",
            parse_mode=ParseMode.HTML,
        )
        asyncio.create_task(run_target_job(ctx.application, chat_id, row))
        return

    await update.message.reply_text("Press /start to open the menu.", reply_markup=main_menu(is_admin(u.id)))


# ============================ Startup ============================
async def post_init(app: Application):
    app.bot_data["daily_task"] = asyncio.create_task(daily_loop(app))
    log.info("Bot initialized — accounts=%s", len(POOL) if POOL else 0)


def main():
    global POOL
    if ":" not in BOT_TOKEN or len(BOT_TOKEN.split(":", 1)[1]) < 20:
        print("=" * 60)
        print("BOT_TOKEN is incomplete!")
        print('Set the full token on the line: BOT_TOKEN = "7373420615:...."')
        print("(the part after the colon is required from BotFather)")
        print("=" * 60)
        sys.exit(1)

    db_init()
    if not os.path.exists(ACCOUNTS_PATH):
        print("accounts.txt not found!")
        sys.exit(1)

    POOL = ff.AccountPool(ACCOUNTS_PATH, threads=THREADS)
    log.info("Loaded %s accounts", len(POOL))

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .concurrent_updates(True)
        .build()
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("menu", cmd_start))
    app.add_handler(CommandHandler("panel", cmd_panel))
    app.add_handler(CommandHandler("targets", cmd_targets))
    app.add_handler(CommandHandler("send", cmd_send))
    app.add_handler(CommandHandler("del", cmd_del))
    app.add_handler(CommandHandler("users", cmd_users))
    app.add_handler(CallbackQueryHandler(on_cb))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    log.info("Bot starting...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
