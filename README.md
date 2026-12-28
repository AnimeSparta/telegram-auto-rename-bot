# Telegram Auto Rename Bot

A small Telegram bot that renames files. Send one file, or send a batch and give one format. The bot renames the files by their episode numbers.

## Features

- Renames documents, videos, audio files and animations.
- Batch mode: collect several files, send one format such as `My Show S01E{episode:02}`, and get all files back with new names.
- Queue: the bot renames 2 files at a time for each user. More files wait in a queue until a place is free.
- Reads episode numbers from common file name patterns, with the batch position as a fallback.
- Adds ` (2)`, ` (3)` and so on when two files get the same name.
- Changes the caption to the new file name. If the caption shows the old file name, the bot replaces it there.
- Optional custom thumbnail: set one photo with `/thumb` and the bot adds it to each renamed file.
- Optional media metadata: set tags such as title, artist and comment with `/meta`. The bot writes them into each video or audio file it renames.
- Start menu: `/start` shows a photo, your bot text and buttons for User Settings and your channel links.
- Shortener access: other users get 12 hours of access after they finish a short link. It uses Vplink by default. The owner and granted users skip it.
- Database channel: the bot also saves a copy of each renamed file in your channel, with the user name and file details in the caption.
- Keeps basic media details.
- Keeps each old extension when a new name has no file extension.
- Removes folder paths and unsafe characters from names.
- Access control: the owner and granted users always have access. The owner can give access to other users with `/grant` (or `/allow`) and remove it with `/deny`. Set `SHORTENER_ENABLED=false` to keep the bot private.
- Works in private chats.
- Handles files up to 2000 MB each. You can set a lower limit.
- Optional MongoDB storage: set `MONGODB_URI` to save the bot settings in MongoDB. Without it, the bot saves settings in JSON files.
- Open batches, queued files and pending files are kept in memory.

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

Metadata tags use ffmpeg. The `imageio-ffmpeg` package in `requirements.txt` provides an ffmpeg program. To use your own ffmpeg, set `FFMPEG_BINARY` to its path.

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
- On hosts with a temporary disk, set `MONGODB_URI` to keep settings in MongoDB. See MongoDB storage below.

### MongoDB storage (optional)

By default the bot saves its settings in JSON files. On hosts with a temporary disk, the bot forgets these settings after a restart or redeploy. To keep them, connect a free MongoDB Atlas database:

1. Create a free cluster at [MongoDB Atlas](https://www.mongodb.com/cloud/atlas).
2. Create a database user with a username and password.
3. In **Network Access**, add an IP address. Use `0.0.0.0/0` if your host does not give a fixed IP address.
4. Copy the connection string. It looks like `mongodb+srv://user:password@cluster0.example.mongodb.net/`.
5. Set `MONGODB_URI` to the connection string in your host settings. Keep it secret.
6. Restart the bot.

When `MONGODB_URI` is set, the bot saves these items in one MongoDB database: allowed users, metadata tags, file type settings, shortener settings, access passes and thumbnails. The default database name is `telegram_auto_rename_bot`. Set `MONGODB_DB` to use another name.

The bot still downloads and uploads the files to rename through the host. MongoDB only stores the small settings data.

## Use

Use the bot in a private chat.

### Start menu

Send `/start` to open the main menu. The menu shows a photo, your title and description, the key features, the user info and the maintainer name. It has these buttons:

- **User Settings** opens the settings screen. It lists the commands and has buttons for Auto Rename Format, Thumbnail, Caption, File Type, Metadata, Donate, Sequence and Home.
- **Updates**, **Support**, **About** and **Developer** open your links. `About` opens an info screen when `ABOUT_URL` is empty.

Set the menu texts and links in `.env` or in your host settings. See the configuration table below. If you do not set a link, its button opens a short info screen instead.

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

The bot changes the caption of the file to the new file name. If the caption shows the old file name, the bot replaces the old name there. For example, a caption `[S01 Ep-164] Gintama [720p]` for the file `[S01 Ep-164] Gintama [720p].mkv` becomes `[S01 Ep-164] Test [720p]` when you rename the file to `[S01 Ep-164] Test [720p].mkv`. If the caption shows other text, the bot uses the new file name without extension as the caption. This works for all file types, including PDF files. A file with no caption stays without a caption.

### File type

You can choose how the bot sends your renamed files:

1. Send `/filetype` or tap **User Settings > File Type** in the menu.
2. Choose one of these:

| Setting | Result |
| --- | --- |
| `auto` | Keep the type you send. A video stays a video. A file stays a file. This is the default. |
| `file` | Send every renamed file as a file (document). |
| `media` | Send a file with a video extension (for example `.mkv` or `.mp4`) as a video, and a file with an audio extension (for example `.mp3`) as audio. |

You can also send `/filetype file`, `/filetype media` or `/filetype auto`. The setting is saved for your account in `data/output_modes.json`. It works for single files and batches. If Telegram cannot play a file as media, the bot sends it as a file instead. This setting does not change the file data or the file extension.

### Thumbnail

You can set one custom thumbnail for all files you rename:

1. Send a photo to the bot with `/thumb` as the caption. Or reply `/thumb` to a photo.
2. The bot saves the photo as your thumbnail. The photo file must be 200 KB or less.
3. Each file the bot sends has this thumbnail. This works for documents, videos, audio files and animations.

Send `/thumb` alone to see if a thumbnail is set. Send `/delthumb` to remove it. On cloud platforms the disk is temporary, so set the thumbnail again after a redeploy unless you use a persistent disk or MongoDB storage.

### Metadata

You can add tags inside your video and audio files. Telegram and media players show these tags in file details.

1. Send `/meta` with key=value pairs. For example: `/meta title={name} | artist=Sparta_Anime`
2. The bot saves the tags for your account. Each video or audio file you rename gets these tags before upload.

Use `{name}` for the new file name without extension and `{filename}` for the full new file name. For example, `My Show S01E01.mkv` gives `{name}` = `My Show S01E01`.

You can use these tags: `title`, `artist`, `album`, `author`, `comment`, `genre`, `date`, `copyright`.

Examples:

```text
/meta title={name} | artist=Sparta | comment=Join @Sparta_Anime
/meta title=My Show | artist=Sparta
/meta artist=
```

The last example removes only the `artist` tag. Send `/meta` alone to see your current tags. Send `/delmeta` to remove all tags.

Tags work on video and audio files such as `.mkv`, `.mp4`, `.mp3`, `.m4a` and `.flac`. Other files, such as `.pdf` or `.zip`, upload without changes. The bot rewrites the file with the tags, so it takes extra time and temporary disk space about the size of the file. It does not change the audio or video quality. If adding tags fails, the bot still sends the renamed file without the new tags.

### Shortener access

Other users must open a short link to get access. The bot uses Vplink by default (`https://vplink.in/api?api={key}&url={url}`). The owner and the users the owner grants (`/allow`, `/grant`) always have access. They never open a short link.

As the owner, set the shortener from the bot chat. You do not need to change host settings:

1. Send `/setshortener vplink YOUR_API_KEY` to use Vplink. Replace `YOUR_API_KEY` with your Vplink API key.
2. Send `/shortener` to check the settings. The bot hides most of the key.
3. Send `/delshortener` to turn the short link off. The bot is private again.

You can also set another shortener: send `/setshortener LINK_TEMPLATE YOUR_API_KEY`. The bot saves your choice in `data/shortener.json`, and the choice overrides the host settings. On hosts with a temporary disk, set it again after a redeploy unless you use MongoDB storage. To keep the bot private with host settings only, set `SHORTENER_ENABLED=false`.

How it works for other users:

1. The user sends a message or `/start` to the bot.
2. The bot replies with a `Get 12 Hours Access` button. The button has a short link. The link goes to the bot with a one-time token for that user.
3. The user finishes the short link. Telegram opens the bot and sends the token to the bot.
4. The bot gives the user a pass for 12 hours and shows the menu.
5. After the pass ends, the user must open a new short link.

You can change the hours with `SHORTENER_HOURS`. You can change how long a short link stays valid with `SHORTENER_TOKEN_MINUTES`. The pass is saved in `data/access_passes.json` or in MongoDB when `MONGODB_URI` is set.

To use your own shortener, set `SHORTENER_API_URL` to a URL template with `{url}` for the link to shorten and `{key}` for `SHORTENER_API_KEY`. Examples:

```text
SHORTENER_API_URL=https://vplink.in/api?api={key}&url={url}
SHORTENER_API_URL=https://gplinks.in/api?api={key}&url={url}
```

The bot reads the short link from the API reply. It accepts plain text or JSON. If the shortener API fails, the bot sends the direct bot link so users can still get access. To turn the feature off, set `SHORTENER_ENABLED=false` or `SHORTENER_API_URL=off`.

### Database channel

You can keep a copy of each renamed file in a Telegram channel. This helps you check which files users rename and who sends them.

1. Create a channel (or use an existing one) and add your bot as an admin. Give the bot permission to post messages.
2. Set `DATABASE_CHANNEL_ID` to the channel ID (for example `-1001234567890`) or to the public channel username (for example `@my_channel`).
3. Restart the bot.

After each rename, the bot sends the file to the channel. The file keeps the new name, thumbnail and metadata. The caption in the channel shows the new name, old name, user name, user ID, file type, size and time.

The bot copies the file from the chat with the user. If the copy fails, the bot forwards the file to the channel and sends the details in a text message. If both fail, the user still gets the renamed file. The bot logs the problem in its logs.

Leave `DATABASE_CHANNEL_ID` empty to turn this off. Do not use the same chat as the user chat. Use a channel.

### Commands

| Command | Action |
| --- | --- |
| `/start` | Show the main menu with buttons and clear any open rename or batch. |
| `/help` | Show the full text instructions. |
| `/batch` | Start a new batch and clear the old one. |
| `/done` | Finish adding files to the batch and ask for the naming format. |
| `/cancel` | Stop the current rename or clear the open batch. |
| `/thumb` | Set or show your thumbnail photo. |
| `/delthumb` | Remove your thumbnail. |
| `/filetype` | Show your file type setting. Send `/filetype file`, `/filetype media` or `/filetype auto` to change it. |
| `/meta` | Show or set media metadata tags. Example: `/meta title={name} | artist=Sparta` |
| `/metadata` | Same as `/meta`. |
| `/delmeta` | Remove all your metadata tags. |
| `/grant USER_ID` | Owner only. Give a user access to the bot. |
| `/allow USER_ID` | Owner only. Same as `/grant`. |
| `/deny USER_ID` | Owner only. Remove a user's access. |
| `/users` | Owner only. Show who can use the bot. |
| `/shortener` | Owner only. Show the short link settings. |
| `/setshortener vplink YOUR_API_KEY` | Owner only. Use Vplink for the short link. You can also send `/setshortener LINK_TEMPLATE YOUR_API_KEY` for another shortener. |
| `/delshortener` | Owner only. Turn the short link off. Then only the owner and granted users have access. |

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
| `METADATA_FILE` | No | `data/metadata.json` | File that saves user metadata tags. |
| `OUTPUT_FILE` | No | `data/output_modes.json` | File that saves each user's file type setting. |
| `DATABASE_CHANNEL_ID` | No | - | Channel that gets a copy of each renamed file. Use a channel ID or `@channelusername`. Add the bot as an admin. |
| `FFMPEG_BINARY` | No | ffmpeg on `PATH` or from `imageio-ffmpeg` | Path to the ffmpeg program used for metadata tags. |
| `BOT_PHOTO` | No | - | Photo on the `/start` menu. Use a URL or a local file path. |
| `BOT_TITLE` | No | `Auto Rename Bot` | Title on the `/start` menu. |
| `BOT_DESCRIPTION` | No | Short bot text | Description under the title. |
| `BOT_FEATURES` | No | 4 example features | Key features on the `/start` menu. Separate items with `\|`. |
| `MAINTAINER` | No | - | Name or link shown in "Maintained by". |
| `UPDATES_URL` | No | - | Link for the Updates button. Use a URL or `@username`. |
| `SUPPORT_URL` | No | - | Link for the Support button. |
| `ABOUT_URL` | No | - | Link for the About button. |
| `DEVELOPER_URL` | No | - | Link for the Developer button. |
| `SEQUENCE_URL` | No | - | Link for the Sequence button in User Settings. |
| `DONATE_URL` | No | - | Link for the Donate button in User Settings. |
| `SHORTENER_ENABLED` | No | `true` | Set to `false` to turn off the short link and keep the bot private. |
| `SHORTENER_API_URL` | No | Vplink API | Shortener API URL template with `{url}` and optional `{key}`. Use `off` to turn off the short link. |
| `SHORTENER_API_KEY` | No | - | API key for the shortener. Vplink needs this. |
| `SHORTENER_HOURS` | No | `12` | Hours of access for one pass. |
| `SHORTENER_TOKEN_MINUTES` | No | `15` | Minutes a short link stays valid. |
| `BOT_USERNAME` | No | Bot username from Telegram | Bot username for the access link. |
| `ACCESS_PASS_FILE` | No | `data/access_passes.json` | File that saves active access passes. |
| `SHORTENER_SETTINGS_FILE` | No | `data/shortener.json` | File that saves the shortener that the owner sets with `/setshortener`. |
| `MONGODB_URI` | No | - | MongoDB connection string. When set, the bot saves its settings in MongoDB instead of JSON files. |
| `MONGODB_DB` | No | `telegram_auto_rename_bot` | MongoDB database name used with `MONGODB_URI`. |

## Limits and notes

- The bot downloads each file to a temporary folder and uploads it again. Renaming takes time and disk space, mostly for large files.
- In a batch, the bot handles files 2 at a time. A long batch can take a long time.
- Telegram bots can work with files up to 2000 MB with Pyrofork. Larger files are rejected.
- Photos, stickers, voice messages and video notes have no changeable file name. The bot rejects them.
- Thumbnail photos must be 200 KB or less. Telegram does not accept larger thumbnails.
- Metadata tags need ffmpeg. `requirements.txt` includes `imageio-ffmpeg` for this. Adding tags rewrites the file once without re-encoding, so it needs time and temporary disk space about the size of the file. The bot sends the file without new tags if ffmpeg is missing or fails.
- Metadata tags are saved in `data/metadata.json`. On cloud platforms the disk is temporary, so set the tags again after a redeploy unless you use a persistent disk or MongoDB storage.
- Open batches, queued files and pending rename state are in memory. A restart clears them, so start again after a restart.
- The bot makes the database channel copy after it sends the file to the user. Telegram copies the file on its side, so the bot does not download or upload it again. Check that the bot is an admin in the channel, or the copy fails and only the user gets the file.
- The bot uses one process. Do not run two copies with the same bot token.
- The bot only works in private chats. It ignores group messages.
- The owner and the users the owner allows always have access. Other users get a 12-hour pass after they finish a short link. With `SHORTENER_ENABLED=false`, other users get a reply with their own user ID, so they can ask the owner for access. The owner and granted users never need the short link.

## Project layout

```text
bot.py                  Entry point
rename_bot/access.py    Owner and allowed-user list
rename_bot/app.py       App setup, health server and entry point
rename_bot/batch.py     Episode number reading and naming format logic
rename_bot/commands.py  Command handlers for /start, /help, /meta, /thumb and batches
rename_bot/config.py    Environment settings
rename_bot/filenames.py File name checks and cleanup
rename_bot/flows.py     File and text handlers and single/batch rename flows
rename_bot/menu.py     /start menu, user settings screen and buttons
rename_bot/metadata.py  User metadata tags and ffmpeg tagging
rename_bot/shortener.py Short link access passes and one-time tokens
rename_bot/state.py     Pending file queue and batch state
rename_bot/storage.py   JSON file or MongoDB storage for settings
rename_bot/thumbnails.py User thumbnail photos
rename_bot/transfer.py  Download, tag and upload of files
rename_bot/ui.py        Reply texts and progress messages
tests/                  Unit tests for file names, batch naming, state, metadata and access
```

Run the tests with:

```bash
python -m unittest discover -s tests -v
```

## Security

- Do not share your bot token or API hash.
- `.env` and session files are excluded from Git.
- Set `OWNER_ID` to lock the bot to you. Use `/grant` to share it with other people.
- Keep `SHORTENER_API_KEY` in your host secrets or `.env`. Do not commit it.
