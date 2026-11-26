# Telegram Account Manager Userbot

A lightweight, customizable Telegram **Userbot** built with [Telethon](https://docs.telethon.dev/) for running directly on Android (Termux) or Linux/VPS.

## Features
- **Live Region-Aware Name Clock**: Automatically displays the current time next to your Telegram name (e.g. `YourName` + `🕒 𝟏𝟖:𝟒𝟓` → `🕒 𝟏𝟖:𝟒𝟔`) synced to the start of every minute.
- **Automatic Region / Timezone Detection**:
  - `auto` mode reads Android's active timezone (`getprop persist.sys.timezone`), so traveling across regions updates your clock automatically.
  - `ip` mode detects timezone from IP geolocation (great on remote servers).
  - Manual override anytime from any Telegram chat using `.tz cairo`, `.tz london`, `.tz Europe/Paris`, or `.tz UTC+3`.
- **Clock Customizations**:
  - Placement in **Last Name** (`last_name`) or **First Name** (`first_name`)
  - 6 Unicode digit styles (`bold`, `mono`, `double`, `sans`, `plain`, `super`)
  - 24-hour or 12-hour AM/PM format
  - Dynamic 12-hour clock emojis (`🕐`..`🕧`), static emoji, custom emoji, or none
  - Optional prefix (e.g. `|` or `•`) and timezone badge (`(EET)`)
  - Automatically backs up your real name/bio and restores them on `.clock off` / `.bio off`
- **Dynamic Bio**: Customizable bio template with `{time}`, `{date}`, `{day}`, `{region}`, `{emoji}`, and rotating `{quote}` placeholders.
- **AFK Auto-Reply**: Replies when you're away (with elapsed time and per-chat cooldown) and optionally disables automatically when you message someone.
- **Account Utilities**: `.alive`, `.ping`, `.type` animation, `.save` to Saved Messages (including TTL media), `.purge`, and optional DM `.antidelete` / edit logger.

---

## Quick Start (Termux)

### 1. Get your Telegram API keys
Standard `@BotFather` bots cannot edit your personal Telegram profile. You need personal MTProto keys:
1. Open [https://my.telegram.org](https://my.telegram.org) and sign in with your Telegram phone number.
2. Open **API development tools** and create an application (any app title/short name works).
3. Copy your **`api_id`** and **`api_hash`**.

### 2. Run the Setup Wizard & Start
```bash
cd ~/tg-userbot
./run.sh --setup
```
Follow the prompts to enter your `API_ID`, `API_HASH`, pick your clock style, and verify your Telegram login code.

Then start the bot anytime:
```bash
./run.sh
```

### 3. Keep it running in the background on Android
Android may freeze background processes unless you acquire a Termux wake lock:
```bash
termux-wake-lock
cd ~/tg-userbot && nohup ./run.sh > /dev/null 2>&1 &
```

---

## Deploy 24/7 to Railway (Cloud Hosting)

You can run the bot 24/7 on [Railway](https://railway.com) even when your phone's Wi-Fi is off.

1. **Export your session & clock config locally** (never share or commit this output):
   ```bash
   cd ~/tg-userbot
   ./.venv/bin/python export_session.py
   ```
   This prints `API_ID`, `API_HASH`, `SESSION_STRING`, `CMD_PREFIX`, `DEFAULT_TIMEZONE`, and `CONFIG_JSON`.
2. **Push this project to a private GitHub repository** (`.gitignore` automatically excludes `.env`, `*.session`, and `config.json`).
3. **Create a new Railway project** → **Deploy from GitHub repo** (Railway will detect `Dockerfile` via `railway.toml`).
4. Open **Variables** in Railway and paste the exported values (`API_ID`, `API_HASH`, `SESSION_STRING`, `DEFAULT_TIMEZONE`, `CONFIG_JSON`).
5. **Important:** Stop `./run.sh` on Termux once Railway is running so two copies aren't updating your profile simultaneously.

---

## Command Reference
Type any command in **Saved Messages** (or any chat — the message edits itself cleanly):

### Live Clock
- `.clock` / `.clock status` — Show settings and live preview
- `.clock on` / `.clock off` — Enable clock or restore your original name
- `.clock place last` / `.clock place first` — Put clock in Last Name or First Name
- `.clock styles` — Preview all digit styles
- `.clock style <bold|mono|double|sans|plain|super>`
- `.clock format <24h|12h>`
- `.clock emoji <auto|static|none|🔥>`
- `.clock prefix <text|none>` — Text before clock (e.g. `.clock prefix |`)
- `.clock name <YourName|reset>` — Customize your First Name
- `.clock tzbadge on|off` — Show timezone abbreviation like `(EET)`

### Region & Timezone
- `.tz` — Show current detected region & local time
- `.tz auto` — Auto-detect from Android phone timezone
- `.tz ip` — Auto-detect from IP geolocation
- `.tz <city/zone>` — e.g. `.tz cairo`, `.tz dubai`, `.tz Europe/London`, `.tz UTC+3`
- `.tz search <query>` — Search available IANA timezones

### Dynamic Bio
- `.bio` / `.bio status` — Preview current bio
- `.bio on` / `.bio off` — Enable or restore original bio
- `.bio template {emoji} {time} ({region}) • {quote}`
- `.bio quotes Quote 1 | Quote 2 | Quote 3`
- `.bio rotate <minutes>`
- `.bio maxlen <70|140>`

### AFK & Utilities
- `.afk [reason]` / `.afk off` / `.afk status`
- `.afk autooff on|off` / `.afk cooldown <seconds>`
- `.alive`, `.ping`, `.type <text>`, `.save` (reply), `.purge [count]`
- `.antidelete on|off|status` / `.antidelete edits on|off`
- `.help [clock|tz|bio|afk|utils]`
