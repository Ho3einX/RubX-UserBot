# Installation

## 1. Python and the code

```bash
python3 --version          # 3.10 or newer
git clone https://github.com/Ho3einX/RubX-UserBot.git
cd RubX-UserBot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` installs RubX from GitHub and Rich. To use a local RubX
checkout instead: `pip install -e /path/to/RubX`.

## 2. Optional extras

| Extra | Install | Enables |
| --- | --- | --- |
| Pillow | `pip install Pillow` | photo thumbnails in RubX (without it photos are sent as documents), `.compress`, image `.convert`, GIF frame counts |
| qrcode | `pip install qrcode` | `.qr` |
| ffmpeg | your package manager (`apt install ffmpeg`) | audio/video `.convert`, `.extractaudio` |

Commands that need a missing extra answer with a clear "needs … which is not
installed" message instead of failing.

## 3. First run and login

```bash
python main.py
```

You are asked for the phone number, the SMS code and, if set, the two-step
password. The session is saved in `storage/sessions/<name>.rp`. Later runs
start without questions.

Alternatively provide a RubX string session:

```bash
export RUBX_USERBOT_SESSION_STRING="..."
```

## 4. Directories

```
storage/sessions   RubX session files (mode 700)
storage/userbot.db database
storage/downloads  files downloaded with .download; the only place media commands read local files from
storage/cache      temporary conversion files
storage/backups    .backup and .export output
storage/plugins    approved third-party plugins
logs/              rotating log files (2 MB × 5)
```

All of them are git-ignored.

## 5. Running as a service (systemd)

```ini
[Unit]
Description=RubX Userbot
After=network-online.target

[Service]
WorkingDirectory=/opt/RubX-UserBot
ExecStart=/opt/RubX-UserBot/.venv/bin/python main.py
Restart=on-failure
Environment=RUBX_USERBOT_LANG=fa

[Install]
WantedBy=multi-user.target
```

Log in once interactively before enabling the service, because the service
cannot answer the login prompts. `.restart` re-executes the process in place;
`.shutdown` exits cleanly (systemd will not restart it with `on-failure`).

## 6. Updating

```bash
git pull
pip install -r requirements.txt --upgrade
```

Database migrations run automatically at start-up. Take a `.backup` first.
