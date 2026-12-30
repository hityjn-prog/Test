Free Fire Likes Bot — Railway deployment guide
================================================

Contents:
  bot.py            Telegram bot (buttons + users + admin + daily send at 05:00)
  ff.py             Login (token:grant + MajorLogin) + LikeProfile
  accounts.txt      200 accounts (uid:password_hash) — active
  requirements.txt  Dependencies
  Procfile          Start command
  railway.json      Railway settings
  .python-version   Python version

Before deploying:
1) Token: open bot.py and edit this line:
      BOT_TOKEN = "7373420615:PUT_FULL_TOKEN_HERE"
   Put the full BotFather token there (looks like: 7373420615:AAH...).
   (7373420615 alone is only the bot ID — the part after the colon is required.)
2) Upload the folder as-is to Railway (or push it to GitHub, then "Deploy from repo").
3) Railway runs `python bot.py` automatically — no webhook or domain needed.

Storage note:
  data.db is local inside the container. To keep IDs between deployments,
  add a Volume in Railway and mount it on the project path.

How the bot works:
  • /start — main menu and buttons
  • ➕ Add ID — send a player ID → choose the number of likes → sending starts immediately
  • 📋 My IDs / 🗑 Delete ID
  • 👤 My Account
  • Admin (7373420615): 🛠 Admin Panel — send to any ID, users list,
    add/delete any user's IDs, resend to all.
  • Automatic daily send at 05:00 Algiers time (UTC+1) for all active IDs.
  • After every send: cache (tokens/sessions) and temp files are cleaned automatically.

Admin commands:
  /panel             Admin panel
  /send <id> [n]     Immediate send with a given number of likes (1-200)
  /del <id>          Delete an ID from all users
  /del <user> <id>   Delete an ID from a specific user
  /users             Users list
