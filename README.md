# Telegram Auto Rename Bot

A small Telegram bot that renames files. Send a file, reply with a new name, and get a renamed copy back.

## Features

- Renames documents, videos, audio files and animations.
- Keeps the caption and basic media details.
- Keeps the old extension when the new name has no extension.
- Removes folder paths and unsafe characters from names.
- Works in private chats.
- Handles files up to 2000 MB. You can set a lower limit.
- Optional user allowlist.
- No database. Pending files are kept in memory.

## Requirements

- Python 3.10 or newer.
- A Telegram bot token from [@BotFather](https://t.me/BotFather).
- Telegram API credentials (`API_ID` and `API_HASH`) from [my.telegram.org/apps](https://my.telegram.org/apps).
- Free disk space for the largest file you want to rename.

## Setup

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy the bot token.
2. Log in at [my.telegram.org/apps](https://my.telegram.org/apps) and create an application. Copy the API ID and API hash.
3. Clone this repository and enter the folder:

   ```bash
   git clone https://github.com/AnimeSparta/telegram-auto-rename-bot.git
   cd telegram-auto-rename-bot
   ```

4. Create a virtual environment and install the dependencies:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

   On Windows, use `.venv\Scripts\activate` instead of `source .venv/bin/activate`.

5. Create your settings file:

   ```bash
   cp .env.example .env
   ```

   Open `.env` and fill in `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` and `TELEGRAM_BOT_TOKEN`.

6. Start the bot:

   ```bash
   python bot.py
   ```

7. Open your bot in Telegram and send `/start`.

Optionally, install the speedup extras for faster encryption: `pip install "pyrofork[speedup]==2.3.69"`.

## Docker

```bash
docker build -t telegram-auto-rename-bot .
docker run --rm --env-file .env telegram-auto-rename-bot
```

The container needs enough temporary disk space for the files it renames.

## Use

1. Send a document, video, audio file or animation to the bot in a private chat.
2. The bot shows the current name and asks for a new name.
3. Send the new name. For example, send `Holiday video` for `video_2026.mp4` to get `Holiday video.mp4`. If you send `Holiday video.mkv`, the new extension is used.
4. The bot downloads the file, uploads it with the new name and posts it as a reply to the original file.

Commands:

| Command | Action |
| --- | --- |
| `/start` | Show the instructions and clear a pending rename. |
| `/help` | Show the instructions. |
| `/cancel` | Stop the current rename. |

The original file stays in the chat. Delete it yourself if you do not need it.

## Configuration

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `TELEGRAM_API_ID` | Yes | - | API ID from my.telegram.org. |
| `TELEGRAM_API_HASH` | Yes | - | API hash from my.telegram.org. |
| `TELEGRAM_BOT_TOKEN` | Yes | - | Bot token from @BotFather. |
| `MAX_FILE_SIZE_MB` | No | `2000` | Maximum file size in MB. Allowed range: 1 to 2000. |
| `ALLOWED_USER_IDS` | No | empty | Comma-separated Telegram user IDs that may use the bot. Empty means everyone. |

## Limits and notes

- The bot downloads each file to a temporary folder and uploads it again. Renaming takes time and disk space, mostly for large files.
- Telegram bots can work with files up to 2000 MB with Pyrofork. Larger files are rejected.
- Photos, stickers, voice messages and video notes have no changeable file name. The bot rejects them.
- Pending rename state is in memory. A restart clears it, so send the file again after a restart.
- The bot uses one process. Do not run two copies with the same bot token.
- The bot only works in private chats. It ignores group messages.

## Project layout

```text
bot.py                  Entry point
rename_bot/app.py       Telegram handlers and rename flow
rename_bot/config.py    Environment settings
rename_bot/filenames.py File name checks and cleanup
rename_bot/state.py     Pending file state
tests/                  Unit tests for file names and state
```

Run the tests with:

```bash
python -m unittest discover -s tests -v
```

## Security

- Do not share your bot token or API hash.
- `.env` and session files are excluded from Git.
- Set `ALLOWED_USER_IDS` if you want only selected people to use the bot.
