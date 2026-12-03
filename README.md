# ViralForge Space — first working MP4

A deliberately small Python MVP: Groq writes a space-video plan, NASA's public image library supplies visuals, Edge TTS narrates each scene, and FFmpeg renders a video. It does **not** add captions.

## 1. Requirements

- Python 3.11+
- FFmpeg (both `ffmpeg` and `ffprobe` must work in a terminal)
- A Groq API key

On Windows, install FFmpeg and add its `bin` folder to PATH. Open a new terminal and check:

```powershell
ffmpeg -version
ffprobe -version
python --version
```

## 2. Set up

Open this folder in VS Code's terminal:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and replace `put_your_groq_api_key_here` with your real key. Never commit `.env` or put your API key in source code.

## 3. Generate the first Short

```powershell
python -m dotenv run -- python main.py --type short
```

If `python -m dotenv` isn't available, use this simpler option: set `GROQ_API_KEY` in the terminal for the current session, then run `python main.py --type short`.

PowerShell session example:

```powershell
$env:GROQ_API_KEY="your-real-key"
python main.py --type short
```

The MP4 and a JSON source log appear in `output/`. The first run needs internet access for Groq, NASA's image API, and text-to-speech.

## 4. Generate a long video

```powershell
python main.py --type long
```

Long-form rendering takes longer and uses more API/network time.

## What this MVP intentionally does not do yet

- No YouTube upload yet.
- No GitHub Actions schedule yet.
- No captions, database, dashboard, or separate backend.
- No AI image generation.

We first need to confirm that the script reliably creates a good MP4. After that, the next step is YouTube upload, then GitHub Actions schedules (daily Shorts and three long videos per week).

## Media and accuracy note

The script records the NASA media URLs it uses, but a NASA Images search result is not a blanket guarantee that every asset is free of third-party restrictions. Check the source and attribution requirements before publishing. Review the science and the final video before enabling automatic public uploads.
