"""FastAPI backend for Viral Clip Studio (multi-platform clip, merge, SFX & Indian dub editor)."""
from __future__ import annotations

import json
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from media import (
    detect_local_browsers,
    detect_viral_moments,
    download_video,
    extract_waveform_bars,
    make_thumbnail,
    probe_media,
    render_timeline,
)
from sfx_gen import VAULT_CATEGORIES, ensure_starter_sfx

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
VIDEOS_DIR = DATA_DIR / "videos"
SFX_DIR = DATA_DIR / "sfx"
VO_DIR = DATA_DIR / "voiceovers"
EXPORTS_DIR = DATA_DIR / "exports"
TMP_DIR = DATA_DIR / "tmp"
FRONTEND_DIR = ROOT / "frontend"

VIDEOS_META = DATA_DIR / "videos.json"
SFX_META = DATA_DIR / "sfx.json"
VO_META = DATA_DIR / "voiceovers.json"
EXPORTS_META = DATA_DIR / "exports.json"
COOKIES_FILE = DATA_DIR / "cookies.txt"

YTDLP_BIN = str(ROOT / ".venv" / "bin" / "yt-dlp") if (ROOT / ".venv" / "bin" / "yt-dlp").exists() else (shutil.which("yt-dlp") or "yt-dlp")

for d in (VIDEOS_DIR, SFX_DIR, VO_DIR, EXPORTS_DIR, TMP_DIR):
    d.mkdir(parents=True, exist_ok=True)


def _read_json(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []


def _write_json(path: Path, data: list[dict[str, Any]]) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


# Seed copyright-free starter meme SFX on startup
ensure_starter_sfx(SFX_DIR, SFX_META)

app = FastAPI(title="Viral Clip Studio", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
app.mount("/media/videos", StaticFiles(directory=str(VIDEOS_DIR)), name="videos")
app.mount("/media/sfx", StaticFiles(directory=str(SFX_DIR)), name="sfx")
app.mount("/media/voiceovers", StaticFiles(directory=str(VO_DIR)), name="voiceovers")
app.mount("/media/exports", StaticFiles(directory=str(EXPORTS_DIR)), name="exports")


# --- Schemas ---

class DownloadRequest(BaseModel):
    url: str
    cookies_browser: str = ""


class DetectRequest(BaseModel):
    clip_length: float = 18.0
    max_moments: int = 6


class TimelineClip(BaseModel):
    video_id: str
    start: float
    end: float
    speed: float = 1.0
    orig_volume: float = 1.0
    flip_h: bool = False
    label: str = ""


class SfxEvent(BaseModel):
    sfx_id: str
    at_sec: float = 0.0
    volume: float = 1.0


class VoiceoverEvent(BaseModel):
    voiceover_id: str
    at_sec: float = 0.0
    volume: float = 1.25


class TextOverlay(BaseModel):
    text: str
    start_sec: float = 0.0
    end_sec: float = 5.0
    position: str = "top"
    color: str = "#ffffff"
    bg_style: str = "pill_dark"
    font_size: int = 58


class RenderRequest(BaseModel):
    title: str = "viral_short"
    aspect: str = "9:16_blur"
    master_original_volume: float = 0.2
    auto_duck: bool = False
    duck_level: float = 0.2
    clips: list[TimelineClip] = Field(default_factory=list)
    sfx_events: list[SfxEvent] = Field(default_factory=list)
    voiceover_events: list[VoiceoverEvent] = Field(default_factory=list)
    text_overlays: list[TextOverlay] = Field(default_factory=list)


# --- Routes ---

@app.get("/", response_class=HTMLResponse)
def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, Any]:
    browsers = detect_local_browsers()
    return {
        "ok": True,
        "ytdlp_ready": Path(YTDLP_BIN).exists(),
        "available_browsers": browsers,
        "has_cookies_file": COOKIES_FILE.exists(),
        "videos": len(_read_json(VIDEOS_META)),
        "sfx": len(_read_json(SFX_META)),
        "voiceovers": len(_read_json(VO_META)),
        "exports": len(_read_json(EXPORTS_META)),
    }


@app.post("/api/cookies/upload")
async def upload_cookies(file: UploadFile = File(...)) -> dict[str, Any]:
    raw = await file.read()
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="cookies.txt file is too large.")
    text = raw.decode("utf-8", errors="ignore")
    if "\t" not in text and "Netscape" not in text:
        raise HTTPException(status_code=400, detail="Valid Netscape-format cookies.txt upload karo.")
    COOKIES_FILE.write_bytes(raw)
    return {"ok": True, "has_cookies_file": True}


@app.delete("/api/cookies")
def delete_cookies() -> dict[str, Any]:
    COOKIES_FILE.unlink(missing_ok=True)
    return {"ok": True, "has_cookies_file": False}


@app.get("/api/videos")
def list_videos() -> list[dict[str, Any]]:
    return _read_json(VIDEOS_META)


@app.post("/api/download")
def api_download(req: DownloadRequest) -> dict[str, Any]:
    url = req.url.strip()
    if not url or not (url.startswith("http://") or url.startswith("https://")):
        raise HTTPException(status_code=400, detail="Valid http/https video link daalo (YouTube, Bilibili, Douyin, TikTok, Instagram, etc.).")
    use_browser = req.cookies_browser.strip().lower()
    use_file = COOKIES_FILE if (use_browser == "file" and COOKIES_FILE.exists()) else None
    try:
        entry = download_video(
            url=url,
            videos_dir=VIDEOS_DIR,
            ytdlp_bin=YTDLP_BIN,
            cookies_browser=use_browser,
            cookies_file=use_file,
        )
    except Exception as exc:
        err_s = str(exc)
        if "Sign in to confirm" in err_s or "bot" in err_s.lower():
            hint = "YouTube ne cloud IP pe bot-check lagaya hai — 'cookies.txt' upload karke try karo ya right side se local MP4 file upload karo."
        elif "cookies" in err_s.lower():
            hint = "Is cloud server pe Chrome cookies available nahi hain — 'Cookies: None' rakho ya 'cookies.txt' upload karo."
        else:
            hint = "Download failed. Agar link blocked hai to right side se local MP4 upload kar sakte ho."
        raise HTTPException(status_code=500, detail=f"{hint} Error: {err_s}")
    entry["created_at"] = int(time.time())
    items = _read_json(VIDEOS_META)
    items.insert(0, entry)
    _write_json(VIDEOS_META, items)
    return entry


@app.post("/api/upload-video")
async def api_upload_video(file: UploadFile = File(...), title: str = Form("")) -> dict[str, Any]:
    ext = Path(file.filename or "video.mp4").suffix.lower()
    if ext not in {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}:
        raise HTTPException(status_code=400, detail="Supported formats: mp4, mov, mkv, webm, m4v, avi")

    vid_id = uuid.uuid4().hex[:10]
    raw_path = VIDEOS_DIR / f"{vid_id}{ext}"
    with raw_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    try:
        probe = probe_media(raw_path)
    except Exception as exc:
        raw_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Invalid video file: {exc}")

    thumb_path = VIDEOS_DIR / f"{vid_id}.jpg"
    try:
        make_thumbnail(raw_path, thumb_path, at_sec=min(1.5, probe["duration"] * 0.15))
    except Exception:
        pass

    entry = {
        "id": vid_id,
        "title": (title.strip() or Path(file.filename or "Local Video").stem)[:120],
        "platform": "Local Upload",
        "source_url": "",
        "filename": raw_path.name,
        "thumbnail": thumb_path.name if thumb_path.exists() else "",
        "created_at": int(time.time()),
        **probe,
    }
    items = _read_json(VIDEOS_META)
    items.insert(0, entry)
    _write_json(VIDEOS_META, items)
    return entry


@app.delete("/api/videos/{video_id}")
def delete_video(video_id: str) -> dict[str, bool]:
    items = _read_json(VIDEOS_META)
    target = next((v for v in items if v["id"] == video_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Video not found")
    (VIDEOS_DIR / target["filename"]).unlink(missing_ok=True)
    if target.get("thumbnail"):
        (VIDEOS_DIR / target["thumbnail"]).unlink(missing_ok=True)
    (VIDEOS_DIR / f"{video_id}.wave.json").unlink(missing_ok=True)
    _write_json(VIDEOS_META, [v for v in items if v["id"] != video_id])
    return {"ok": True}


@app.get("/api/videos/{video_id}/waveform")
def api_waveform(video_id: str, bins: int = 160) -> dict[str, Any]:
    items = _read_json(VIDEOS_META)
    video = next((v for v in items if v["id"] == video_id), None)
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")
    cache_path = VIDEOS_DIR / f"{video_id}.wave.json"
    if cache_path.exists():
        try:
            bars = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(bars, list) and len(bars) > 0:
                return {"video_id": video_id, "duration": float(video.get("duration", 0.0)), "bars": bars}
        except Exception:
            pass
    vpath = VIDEOS_DIR / video["filename"]
    if not vpath.exists():
        raise HTTPException(status_code=404, detail="Video file missing on disk")
    bars = extract_waveform_bars(
        video_path=vpath,
        duration=float(video.get("duration", 0.0)),
        has_audio=bool(video.get("has_audio", True)),
        bins=bins,
    )
    try:
        cache_path.write_text(json.dumps(bars), encoding="utf-8")
    except Exception:
        pass
    return {"video_id": video_id, "duration": float(video.get("duration", 0.0)), "bars": bars}


@app.post("/api/videos/{video_id}/detect-moments")
def api_detect_moments(video_id: str, req: DetectRequest) -> dict[str, Any]:
    items = _read_json(VIDEOS_META)
    video = next((v for v in items if v["id"] == video_id), None)
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")
    vpath = VIDEOS_DIR / video["filename"]
    if not vpath.exists():
        raise HTTPException(status_code=404, detail="Video file missing on disk")
    moments = detect_viral_moments(
        video_path=vpath,
        duration=float(video.get("duration", 0.0)),
        has_audio=bool(video.get("has_audio", True)),
        clip_length=req.clip_length,
        max_moments=req.max_moments,
    )
    return {"video_id": video_id, "moments": moments}


# --- SFX Library ---

class SfxPatchRequest(BaseModel):
    name: str | None = None
    tag: str | None = None


@app.get("/api/sfx/categories")
def list_sfx_categories() -> list[dict[str, Any]]:
    return VAULT_CATEGORIES


@app.get("/api/sfx")
def list_sfx() -> list[dict[str, Any]]:
    return _read_json(SFX_META)


@app.post("/api/sfx/upload-batch")
async def upload_sfx_batch(
    files: list[UploadFile] = File(...),
    tag: str = Form("Custom"),
) -> dict[str, Any]:
    allowed = {".mp3", ".wav", ".m4a", ".ogg", ".webm", ".aac", ".flac"}
    added = []
    errors = []
    items = _read_json(SFX_META)
    clean_tag = (tag.strip() or "Custom")[:24]

    for file in files:
        ext = Path(file.filename or "sound.mp3").suffix.lower() or ".mp3"
        if ext not in allowed:
            errors.append(f"{file.filename}: unsupported format")
            continue
        sid = f"sfx_{uuid.uuid4().hex[:8]}"
        out_path = SFX_DIR / f"{sid}{ext}"
        with out_path.open("wb") as f:
            shutil.copyfileobj(file.file, f)
        try:
            probe = probe_media(out_path)
        except Exception as exc:
            out_path.unlink(missing_ok=True)
            errors.append(f"{file.filename}: {exc}")
            continue
        entry = {
            "id": sid,
            "name": Path(file.filename or "Custom SFX").stem.replace("_", " ").replace("-", " ").strip()[:60] or "Custom SFX",
            "tag": clean_tag,
            "filename": out_path.name,
            "duration": round(float(probe.get("duration") or 0.0), 2),
            "builtin": False,
        }
        items.insert(0, entry)
        added.append(entry)

    if added:
        _write_json(SFX_META, items)
    return {"added": added, "errors": errors, "count": len(added)}


@app.patch("/api/sfx/{sfx_id}")
def patch_sfx(sfx_id: str, req: SfxPatchRequest) -> dict[str, Any]:
    items = _read_json(SFX_META)
    target = next((x for x in items if x["id"] == sfx_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="SFX not found")
    if req.name is not None and req.name.strip():
        target["name"] = req.name.strip()[:60]
    if req.tag is not None and req.tag.strip():
        target["tag"] = req.tag.strip()[:24]
    _write_json(SFX_META, items)
    return target


@app.post("/api/sfx/upload")
async def upload_sfx(
    file: UploadFile = File(...),
    name: str = Form(""),
    tag: str = Form("Custom"),
) -> dict[str, Any]:
    ext = Path(file.filename or "sound.mp3").suffix.lower() or ".webm"
    if ext not in {".mp3", ".wav", ".m4a", ".ogg", ".webm", ".aac", ".flac"}:
        raise HTTPException(status_code=400, detail="Supported audio: mp3, wav, m4a, ogg, webm, aac, flac")
    sid = f"sfx_{uuid.uuid4().hex[:8]}"
    out_path = SFX_DIR / f"{sid}{ext}"
    with out_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        probe = probe_media(out_path)
    except Exception as exc:
        out_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Invalid audio file: {exc}")

    entry = {
        "id": sid,
        "name": (name.strip() or Path(file.filename or "Custom SFX").stem)[:60],
        "tag": (tag.strip() or "Custom")[:24],
        "filename": out_path.name,
        "duration": round(float(probe.get("duration") or 0.0), 2),
        "builtin": False,
    }
    items = _read_json(SFX_META)
    items.insert(0, entry)
    _write_json(SFX_META, items)
    return entry


@app.delete("/api/sfx/{sfx_id}")
def delete_sfx(sfx_id: str) -> dict[str, bool]:
    items = _read_json(SFX_META)
    target = next((x for x in items if x["id"] == sfx_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="SFX not found")
    (SFX_DIR / target["filename"]).unlink(missing_ok=True)
    _write_json(SFX_META, [x for x in items if x["id"] != sfx_id])
    return {"ok": True}


# --- Voiceovers (Indian Dub Audio) ---

@app.get("/api/voiceovers")
def list_voiceovers() -> list[dict[str, Any]]:
    return _read_json(VO_META)


@app.post("/api/voiceovers/upload")
async def upload_voiceover(
    file: UploadFile = File(...),
    name: str = Form(""),
) -> dict[str, Any]:
    ext = Path(file.filename or "voice.webm").suffix.lower() or ".webm"
    if ext not in {".mp3", ".wav", ".m4a", ".ogg", ".webm", ".aac", ".flac"}:
        raise HTTPException(status_code=400, detail="Unsupported audio format")
    vid = f"vo_{uuid.uuid4().hex[:8]}"
    out_path = VO_DIR / f"{vid}{ext}"
    with out_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        probe = probe_media(out_path)
    except Exception as exc:
        out_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Invalid audio file: {exc}")

    entry = {
        "id": vid,
        "name": (name.strip() or f"Voiceover {time.strftime('%H:%M:%S')}")[:60],
        "filename": out_path.name,
        "duration": round(float(probe.get("duration") or 0.0), 2),
        "created_at": int(time.time()),
    }
    items = _read_json(VO_META)
    items.insert(0, entry)
    _write_json(VO_META, items)
    return entry


@app.delete("/api/voiceovers/{vo_id}")
def delete_voiceover(vo_id: str) -> dict[str, bool]:
    items = _read_json(VO_META)
    target = next((x for x in items if x["id"] == vo_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Voiceover not found")
    (VO_DIR / target["filename"]).unlink(missing_ok=True)
    _write_json(VO_META, [x for x in items if x["id"] != vo_id])
    return {"ok": True}


# --- Render / Exports ---

@app.get("/api/exports")
def list_exports() -> list[dict[str, Any]]:
    return _read_json(EXPORTS_META)


@app.post("/api/render")
def api_render(req: RenderRequest) -> dict[str, Any]:
    if not req.clips:
        raise HTTPException(status_code=400, detail="Timeline me kam se kam 1 clip add karo!")

    videos_map = {v["id"]: v for v in _read_json(VIDEOS_META)}
    sfx_map = {s["id"]: s for s in _read_json(SFX_META)}
    vo_map = {v["id"]: v for v in _read_json(VO_META)}

    resolved_clips = []
    for c in req.clips:
        v = videos_map.get(c.video_id)
        if not v:
            raise HTTPException(status_code=404, detail=f"Video {c.video_id} not found")
        vpath = VIDEOS_DIR / v["filename"]
        if not vpath.exists():
            raise HTTPException(status_code=404, detail=f"Source video missing: {v['title']}")
        resolved_clips.append({
            "path": str(vpath),
            "start": c.start,
            "end": min(float(v.get("duration", c.end)), c.end) if v.get("duration") else c.end,
            "speed": c.speed,
            "orig_volume": c.orig_volume,
            "flip_h": c.flip_h,
            "has_audio": bool(v.get("has_audio", True)),
        })

    resolved_sfx = []
    for ev in req.sfx_events:
        s = sfx_map.get(ev.sfx_id)
        if s:
            resolved_sfx.append({
                "path": str(SFX_DIR / s["filename"]),
                "at_sec": ev.at_sec,
                "volume": ev.volume,
            })

    resolved_vo = []
    for ev in req.voiceover_events:
        vo = vo_map.get(ev.voiceover_id)
        if vo:
            resolved_vo.append({
                "path": str(VO_DIR / vo["filename"]),
                "at_sec": ev.at_sec,
                "volume": ev.volume,
                "duration": float(vo.get("duration") or 2.0),
            })

    exp_id = uuid.uuid4().hex[:10]
    safe_slug = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in (req.title or "short").strip())[:40] or "short"
    out_filename = f"{safe_slug}_{exp_id}.mp4"
    out_path = EXPORTS_DIR / out_filename
    job_tmp = TMP_DIR / exp_id

    try:
        info = render_timeline(
            clips=resolved_clips,
            sfx_events=resolved_sfx,
            voiceover_events=resolved_vo,
            text_overlays=[t.model_dump() for t in req.text_overlays],
            aspect=req.aspect,
            master_original_volume=req.master_original_volume,
            output_path=out_path,
            temp_dir=job_tmp,
            auto_duck=req.auto_duck,
            duck_level=req.duck_level,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Render failed: {exc}")
    finally:
        shutil.rmtree(job_tmp, ignore_errors=True)

    size_mb = round(out_path.stat().st_size / (1024 * 1024), 2) if out_path.exists() else 0.0
    entry = {
        "id": exp_id,
        "title": (req.title or "Viral Short")[:80],
        "filename": out_filename,
        "aspect": req.aspect,
        "clips_count": len(resolved_clips),
        "sfx_count": len(resolved_sfx),
        "voiceover_count": len(resolved_vo),
        "size_mb": size_mb,
        "created_at": int(time.time()),
        **info,
    }
    items = _read_json(EXPORTS_META)
    items.insert(0, entry)
    _write_json(EXPORTS_META, items)
    return entry


@app.delete("/api/exports/{exp_id}")
def delete_export(exp_id: str) -> dict[str, bool]:
    items = _read_json(EXPORTS_META)
    target = next((x for x in items if x["id"] == exp_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Export not found")
    (EXPORTS_DIR / target["filename"]).unlink(missing_ok=True)
    _write_json(EXPORTS_META, [x for x in items if x["id"] != exp_id])
    return {"ok": True}
