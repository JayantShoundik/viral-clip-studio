# Viral Clip Studio v2

Personal multi-platform tool to turn videos from **YouTube, Douyin, Bilibili, TikTok, Instagram, Facebook, X**, or local MP4s into **Indian-dubbed 9:16 vertical Shorts/Reels** with merged clips, meme SFX, voiceovers, auto-ducking, and hook text banners.

## ✨ v2 Features
- **Dual-Mode Live Player:** Switch between **Source Clip (Cut)** and **Final Preview (Live Mix)** to watch & hear merged clips + SFX + Dub + Mute/Duck + Text Hook banners *before* rendering.
- **Interactive Multi-Track Timeline:** Always-visible CapCut-style timeline with draggable red playhead, zoom, **`✂ Split at Playhead`**, and **drag-to-move SFX / DUB / TXT blocks**.
- **One-Tap Audio Control + Auto-Duck:** `🔇 Mute 0%`, `Minimal 15%`, `45%`, `100%` right under the player — plus **Auto-Duck on Dub** (works in both live preview and FFmpeg export!).
- **Clickable Source Waveform & `✓ Added` Badges:** Spot loud reactions visually and immediately see which clips are already on the timeline.
- **8 Starter Copyright-Free SFX:** `HAAA?! Shock Gasp`, `Ha-Ha-Ha Laugh`, `Faat / Goofy Pop`, `Vine Boom`, `Whoosh`, `Ding`, `Sad Trombone`, `Deadpan Thud` — plus custom `.mp3/.wav` upload & live mic recording.
- **Built-in Visual `? Guide` Tab:** Step-by-step pipeline diagram, timeline beat-sync visual map, audio ducking comparison, and keyboard shortcuts.

## 🚀 Run Locally (Fastest — Recommended)
```bash
git clone https://github.com/JayantShoundik/viral-clip-studio.git
cd viral-clip-studio
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./run.sh
```
Open **http://127.0.0.1:8765** *(requires `ffmpeg` installed on your machine).*

## 🌐 Live Links
- **Full Live Studio (Render — Docker + FFmpeg + yt-dlp):** https://viral-clip-studio-hbnz.onrender.com
- **Visual Guide (GitHub Pages):** https://jayantshoundik.github.io/viral-clip-studio/

## Host Your Own Copy (Optional)
GitHub Pages only serves static HTML/CSS/JS — it cannot run Python/FFmpeg/yt-dlp. To host your own copy:

### Option A: Render (Free Docker Service)
1. Push this repo to GitHub.
2. Go to [render.com](https://render.com) → **New → Web Service** (or **Blueprint**) → connect this repository.
3. Render auto-detects `render.yaml` & `Dockerfile` (includes `ffmpeg`, Hindi fonts `fonts-noto-core`, and `yt-dlp`).
4. Click **Deploy** and use the generated `https://*.onrender.com` URL!

### Option B: Railway
1. Connect this GitHub repo at [railway.app](https://railway.app) → it automatically builds from `Dockerfile`.

## 📖 Visual Guide (Static)
See the live GitHub Pages visual guide (once enabled from `docs/`):  
`https://jayantshoundik.github.io/viral-clip-studio/`
