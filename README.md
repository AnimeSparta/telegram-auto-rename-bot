# Telegram Auto Rename Bot

A small Telegram bot that renames files. Send one file, or send a batch and give one format. The bot renames the files by their episode numbers.

## Features

- Renames documents, videos, audio files and animations.
- Batch mode: collect several files, send one format such as `My Show S01E{episode:02}`, and get all files back with new names.
- Queue: the bot renames 2 files at a time for each user. More files wait in a queue until a place is free.
- Reads episode numbers from common file name patterns, with the batch position as a fallback.
- Adds ` (2)`, ` (3)` and so on when two files get the same name.
- Keeps the caption and updates the old file name in it to the new name.
- Optional custom thumbnail: set one photo with `/thumb` and the bot adds it to each renamed file.
- Keeps basic media details.
- Keeps each old extension when a new name has no file extension.
- Removes folder paths and unsafe characters from names.
- Works in private chats.
- Handles files up to 2000 MB each. You can set a lower limit.
- Private by default: only the owner can use the bot. The owner can give access to other users with `/grant` (or `/allow`) and remove it with `/deny`.
- No database. Open batches, queued files and pending files are kept in memory.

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

   Open `.env` and fill in `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_BOT_TOKEN` and `OWNER_ID`. `OWNER_ID` is your Telegram user ID. To find it, send a message to the bot; the bot shows your ID in its reply.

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

## Deploy to a cloud platform

The bot runs as a background worker and does not need an HTTP port. If you deploy it as a Web Service (for example on Render), the bot also starts a small health server on the `PORT` variable that the host sets. It answers `GET /` with `200 ok`. Workers skip this server.

All platforms use the same settings: `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_BOT_TOKEN` and `OWNER_ID`. Set them as environment variables or secrets in the platform dashboard. Do not commit them.

### Heroku

The repo has `Procfile`, `.python-version` and `app.json`.

1. Create an app in the Heroku Dashboard and connect this GitHub repo. Or use the CLI:

   ```bash
   heroku login
   heroku create your-bot-name
   heroku config:set TELEGRAM_API_ID=... TELEGRAM_API_HASH=... TELEGRAM_BOT_TOKEN=... OWNER_ID=...
   git push heroku main
   ```

2. Turn on the worker dyno. The `app.json` file does this when you create the app from the Heroku Dashboard. For a CLI app, run:

   ```bash
   heroku ps:scale worker=1
   ```

3. Check the logs:

   ```bash
   heroku logs --tail
   ```

Heroku has no free dynos. The `app.json` file uses one `basic` worker dyno. Edit the size if you need more disk or memory.

### Render

The repo has `render.yaml` for a Background Worker.

1. In the Render Dashboard, choose **New > Blueprint** and select this repository.
2. Enter `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_BOT_TOKEN` and `OWNER_ID` when Render asks for them.
3. Apply the blueprint. Render builds and starts the worker.

To set it up by hand, create a **Background Worker** with build command `pip install -r requirements.txt` and start command `python bot.py`. Add the same environment variables.

You can also create a **Web Service** with the same settings. Render sets `PORT` for you and the health server answers it. Render Web Services on the free plan sleep after 15 minutes without traffic, and then the bot goes offline. Use a Background Worker or a paid Web Service to keep the bot online.

### Koyeb

The repo has a `Dockerfile` and a `Procfile`.

1. In the Koyeb Dashboard, create a service and connect this GitHub repo.
2. Set the service type to **Worker**.
3. Choose the **Dockerfile** builder, or use the **Buildpack** builder and set the run command to `python bot.py`.
4. Add `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_BOT_TOKEN` and `OWNER_ID` as environment variables.
5. Deploy the service. Do not expose a port.

### Notes for cloud platforms

- Use only one worker instance. Two copies with the same bot token conflict.
- The bot stores open batches in memory. A restart or redeploy clears them.
- The owner can give access to other users with `/grant` (or `/allow`). The bot saves this list in `data/allowed_users.json`. On cloud platforms the disk is temporary, so the list can clear after a redeploy. To keep the list, set `ACCESS_FILE` to a path on a persistent disk.
- The bot saves user thumbnails in `data/thumbnails`. This folder is on the temporary disk on cloud platforms. Set `THUMBNAIL_DIR` to a path on a persistent disk to keep thumbnails after a redeploy.
- Renaming uses temporary disk space in `/tmp`. The disk is temporary on all these platforms. For files near 2000 MB, choose an instance or dyno with enough disk. You can also set `MAX_FILE_SIZE_MB` to a lower value.
- The repo is private. Connect your GitHub account to the platform so it can read the repo.

## Use

Use the bot in a private chat.

### Rename one file

1. Send a document, video, audio file or animation to the bot.
2. The bot shows the current name and asks for a new name.
3. Send the new name. For example, send `Holiday video` for `video_2026.mp4` to get `Holiday video.mp4`. If you send `Holiday video.mkv`, the new extension is used.
4. The bot downloads the file, uploads it with the new name and posts it as a reply to the original file.

If you send many files one after another without `/batch`, the bot does not replace your earlier files. It asks for names for the first 2 files and keeps the rest in a queue. When a file is done, the bot asks for the name of the next queued file.

### Rename a batch by episode number

1. Send `/batch`. This clears any open batch or single-file rename.
2. Send all files for the batch. The bot replies `Added file 1: ...` for each file. Send `/done` when you finish.
3. Send the naming format. Use `{episode}` or `{ep}` for the episode number.
4. The bot reads each episode number, renames all files and sends them back. The bot works on 2 files at the same time and keeps the rest in a queue. The status message shows how many files are in the queue.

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

### Caption

The bot keeps the caption of the file. If the caption shows the old file name, the bot changes it to the new file name. For example, a caption `[S01 Ep-164] Gintama [720p]` for the file `[S01 Ep-164] Gintama [720p].mkv` becomes `[S01 Ep-164] Test [720p]` when you rename the file to `[S01 Ep-164] Test [720p].mkv`. A caption with no old file name stays the same.

### Thumbnail

You can set one custom thumbnail for all files you rename:

1. Send a photo to the bot with `/thumb` as the caption. Or reply `/thumb` to a photo.
2. The bot saves the photo as your thumbnail. The photo file must be 200 KB or less.
3. Each file the bot sends has this thumbnail. This works for documents, videos, audio files and animations.

Send `/thumb` alone to see if a thumbnail is set. Send `/delthumb` to remove it. On cloud platforms the disk is temporary, so set the thumbnail again after a redeploy unless you use a persistent disk.

### Commands

| Command | Action |
| --- | --- |
| `/start` | Show the instructions and clear any open rename or batch. |
| `/help` | Show the instructions. |
| `/batch` | Start a new batch and clear the old one. |
| `/done` | Finish adding files to the batch and ask for the naming format. |
| `/cancel` | Stop the current rename or clear the open batch. |
| `/thumb` | Set or show your thumbnail photo. |
| `/delthumb` | Remove your thumbnail. |
| `/grant USER_ID` | Owner only. Give a user access to the bot. |
| `/allow USER_ID` | Owner only. Same as `/grant`. |
| `/deny USER_ID` | Owner only. Remove a user's access. |
| `/users` | Owner only. Show who can use the bot. |

## Configuration

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `TELEGRAM_API_ID` | Yes | - | API ID from my.telegram.org. |
| `TELEGRAM_API_HASH` | Yes | - | API hash from my.telegram.org. |
| `TELEGRAM_BOT_TOKEN` | Yes | - | Bot token from @BotFather. |
| `MAX_FILE_SIZE_MB` | No | `2000` | Maximum file size in MB for each file. Allowed range: 1 to 2000. |
| `OWNER_ID` | Yes | - | Your Telegram user ID. The owner always has access and can allow other users. |
| `ACCESS_FILE` | No | `data/allowed_users.json` | File that saves the user IDs the owner allows. |
| `THUMBNAIL_DIR` | No | `data/thumbnails` | Folder that saves user thumbnail photos. |

## Limits and notes

- The bot downloads each file to a temporary folder and uploads it again. Renaming takes time and disk space, mostly for large files.
- In a batch, the bot handles files 2 at a time. A long batch can take a long time.
- Telegram bots can work with files up to 2000 MB with Pyrofork. Larger files are rejected.
- Photos, stickers, voice messages and video notes have no changeable file name. The bot rejects them.
- Thumbnail photos must be 200 KB or less. Telegram does not accept larger thumbnails.
- Open batches, queued files and pending rename state are in memory. A restart clears them, so start again after a restart.
- The bot uses one process. Do not run two copies with the same bot token.
- The bot only works in private chats. It ignores group messages.
- Only the owner and the users the owner allows can use the bot. Other users get a reply with their own user ID, so they can ask the owner for access.

## Project layout

```text
bot.py                  Entry point
rename_bot/access.py    Owner and allowed-user list
rename_bot/app.py       Telegram handlers and single/batch rename flow
rename_bot/batch.py     Episode number reading and naming format logic
rename_bot/config.py    Environment settings
rename_bot/filenames.py File name checks and cleanup
rename_bot/state.py     Pending file queue and batch state
rename_bot/thumbnails.py User thumbnail photos
tests/                  Unit tests for file names, batch naming, state and access
```

Run the tests with:

```bash
python -m unittest discover -s tests -v
```

## Security

- Do not share your bot token or API hash.
- `.env` and session files are excluded from Git.
- Set `OWNER_ID` to lock the bot to you. Use `/grant` to share it with other people.
