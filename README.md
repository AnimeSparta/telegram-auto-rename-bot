# Telegram Auto Rename Bot

A small Telegram bot that renames files. Send one file, or send a batch and give one format. The bot renames the files by their episode numbers.

## Features

- Renames documents, videos, audio files and animations.
- Batch mode: collect several files, send one format such as `My Show S01E{episode:02}`, and get all files back with new names.
- Reads episode numbers from common file name patterns, with the batch position as a fallback.
- Adds ` (2)`, ` (3)` and so on when two files get the same name.
- Keeps the caption and basic media details.
- Keeps each old extension when a new name has no file extension.
- Removes folder paths and unsafe characters from names.
- Works in private chats.
- Handles files up to 2000 MB each. You can set a lower limit.
- Optional user allowlist.
- No database. Open batches and pending files are kept in memory.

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

Use the bot in a private chat.

### Rename one file

1. Send a document, video, audio file or animation to the bot.
2. The bot shows the current name and asks for a new name.
3. Send the new name. For example, send `Holiday video` for `video_2026.mp4` to get `Holiday video.mp4`. If you send `Holiday video.mkv`, the new extension is used.
4. The bot downloads the file, uploads it with the new name and posts it as a reply to the original file.

### Rename a batch by episode number

1. Send `/batch`. This clears any open batch or single-file rename.
2. Send all files for the batch. The bot replies `Added file 1: ...` for each file. Send `/done` when you finish.
3. Send the naming format. Use `{episode}` or `{ep}` for the episode number.
4. The bot reads each episode number, renames all files and sends them back.

Format examples:

| Format | Original file | New name |
| --- | --- | --- |
| `My Show S01E{episode:02}` | `Show - 01.mkv` | `My Show S01E01.mkv` |
| `My Show - {ep:02}` | `Show - 02.mp4` | `My Show - 02.mp4` |
| `My Show S01E{episode:02}.mkv` | `Show - 03.mp4` | `My Show S01E03.mkv` |

Rules for batch mode:

- `{episode}` and `{ep}` give the same number. Add `:02` for two digits, or `:03` for three digits.
- The bot reads episode numbers from names like `S01E02`, `E02`, `EP02`, `Episode 2`, `1x02`, `第2集`, `[02]` and `Show - 02`.
- If a file name has no episode number, the bot uses its position in the batch: 1, 2, 3, and so on.
- If two files get the same name, the bot adds ` (2)`, ` (3)` and so on.
- If the format has no common file extension, each file keeps its old extension. Endings such as `.S01E01` or `.1080p` do not count as file extensions.
- If a format ends with a file extension, the bot uses that extension for every file. This changes the name only, not the file contents.
- If one file fails, the bot continues with the other files and shows a summary at the end.

The original files stay in the chat. Delete them yourself if you do not need them.

### Commands

| Command | Action |
| --- | --- |
| `/start` | Show the instructions and clear any open rename or batch. |
| `/help` | Show the instructions. |
| `/batch` | Start a new batch and clear the old one. |
| `/done` | Finish adding files to the batch and ask for the naming format. |
| `/cancel` | Stop the current rename or clear the open batch. |

## Configuration

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `TELEGRAM_API_ID` | Yes | - | API ID from my.telegram.org. |
| `TELEGRAM_API_HASH` | Yes | - | API hash from my.telegram.org. |
| `TELEGRAM_BOT_TOKEN` | Yes | - | Bot token from @BotFather. |
| `MAX_FILE_SIZE_MB` | No | `2000` | Maximum file size in MB for each file. Allowed range: 1 to 2000. |
| `ALLOWED_USER_IDS` | No | empty | Comma-separated Telegram user IDs that may use the bot. Empty means everyone. |

## Limits and notes

- The bot downloads each file to a temporary folder and uploads it again. Renaming takes time and disk space, mostly for large files.
- In a batch, files are handled one by one. A long batch can take a long time.
- Telegram bots can work with files up to 2000 MB with Pyrofork. Larger files are rejected.
- Photos, stickers, voice messages and video notes have no changeable file name. The bot rejects them.
- Open batches and pending rename state are in memory. A restart clears them, so start again after a restart.
- The bot uses one process. Do not run two copies with the same bot token.
- The bot only works in private chats. It ignores group messages.

## Project layout

```text
bot.py                  Entry point
rename_bot/app.py       Telegram handlers and single/batch rename flow
rename_bot/batch.py     Episode number reading and naming format logic
rename_bot/config.py    Environment settings
rename_bot/filenames.py File name checks and cleanup
rename_bot/state.py     Pending file and batch state
tests/                  Unit tests for file names, batch naming and state
```

Run the tests with:

```bash
python -m unittest discover -s tests -v
```

## Security

- Do not share your bot token or API hash.
- `.env` and session files are excluded from Git.
- Set `ALLOWED_USER_IDS` if you want only selected people to use the bot.
