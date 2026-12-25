"""Core media processing: yt-dlp download, ffprobe, viral moment detection, overlays, FFmpeg render."""
from __future__ import annotations

import json
import re
import subprocess
import uuid
from pathlib import Path
from typing import Any

import numpy as np

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"


def run_cmd(cmd: list[str], timeout: int = 300) -> subprocess.CompletedProcess:
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "Unknown error").strip()
        raise RuntimeError(err[-1200:])
    return res


def probe_media(path: Path) -> dict[str, Any]:
    cmd = [
        FFPROBE,
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    res = run_cmd(cmd, timeout=30)
    data = json.loads(res.stdout)
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(fmt.get("duration") or (v_stream or {}).get("duration") or 0.0)
    width = int((v_stream or {}).get("width") or 0)
    height = int((v_stream or {}).get("height") or 0)
    return {
        "duration": round(duration, 3),
        "width": width,
        "height": height,
        "has_video": v_stream is not None,
        "has_audio": a_stream is not None,
        "size_mb": round(int(fmt.get("size") or path.stat().st_size) / (1024 * 1024), 2),
    }


def make_thumbnail(video_path: Path, thumb_path: Path, at_sec: float = 1.0) -> None:
    try:
        run_cmd([
            FFMPEG, "-y",
            "-ss", f"{max(0.0, at_sec):.2f}",
            "-i", str(video_path),
            "-frames:v", "1",
            "-vf", "scale=480:-2",
            "-q:v", "4",
            str(thumb_path),
        ], timeout=30)
    except Exception:
        # Fallback to first frame
        run_cmd([
            FFMPEG, "-y",
            "-i", str(video_path),
            "-frames:v", "1",
            "-vf", "scale=480:-2",
            "-q:v", "4",
            str(thumb_path),
        ], timeout=30)


def detect_local_browsers() -> list[str]:
    """Return browsers whose cookie directories exist on this machine/server."""
    home = Path.home()
    checks = {
        "chrome": [
            home / "Library/Application Support/Google/Chrome",
            home / ".config/google-chrome",
        ],
        "safari": [
            home / "Library/Cookies/Cookies.binarycookies",
            home / "Library/Containers/com.apple.Safari/Data/Library/Cookies/Cookies.binarycookies",
        ],
        "brave": [
            home / "Library/Application Support/BraveSoftware/Brave-Browser",
            home / ".config/BraveSoftware/Brave-Browser",
        ],
        "firefox": [
            home / "Library/Application Support/Firefox/Profiles",
            home / ".mozilla/firefox",
        ],
        "edge": [
            home / "Library/Application Support/Microsoft Edge",
            home / ".config/microsoft-edge",
        ],
    }
    available = []
    for name, paths in checks.items():
        found = False
        for p in paths:
            try:
                if p.exists():
                    found = True
                    break
            except OSError:
                continue
        if found:
            available.append(name)
    return available


def download_video(
    url: str,
    videos_dir: Path,
    ytdlp_bin: str,
    cookies_browser: str = "",
    cookies_file: Path | None = None,
) -> dict[str, Any]:
    vid_id = uuid.uuid4().hex[:10]
    out_tmpl = str(videos_dir / f"{vid_id}.%(ext)s")
    info_path = videos_dir / f"{vid_id}.info.json"

    cmd = [
        ytdlp_bin,
        "--no-playlist",
        "--merge-output-format", "mp4",
        "-f", "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/bv*[height<=1080]+ba/b",
        "--write-info-json",
        "--no-warnings",
        "-o", out_tmpl,
    ]
    local_browsers = set(detect_local_browsers())
    req_browser = (cookies_browser or "").strip().lower()

    if cookies_file and cookies_file.exists():
        cmd.extend(["--cookies", str(cookies_file)])
    elif req_browser in local_browsers:
        cmd.extend(["--cookies-from-browser", req_browser])
    elif req_browser and req_browser != "file":
        # Cloud server (e.g. Render Linux Docker) has no desktop Chrome/Safari cookies.
        # Proceed cleanly without --cookies-from-browser instead of crashing immediately.
        pass
    cmd.append(url)

    run_cmd(cmd, timeout=300)

    # Locate downloaded media file
    candidates = [
        p for p in videos_dir.glob(f"{vid_id}.*")
        if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov", ".m4v"}
    ]
    if not candidates:
        raise RuntimeError("Download completed but video file was not found.")
    raw_file = candidates[0]

    # Ensure browser-playable H.264/AAC mp4 if needed
    final_file = videos_dir / f"{vid_id}.mp4"
    if raw_file.suffix.lower() != ".mp4":
        run_cmd([
            FFMPEG, "-y", "-i", str(raw_file),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
            str(final_file),
        ], timeout=300)
        raw_file.unlink(missing_ok=True)
    else:
        final_file = raw_file

    title = url
    platform = "web"
    if info_path.exists():
        try:
            meta = json.loads(info_path.read_text(encoding="utf-8"))
            title = meta.get("title") or title
            platform = meta.get("extractor_key") or meta.get("extractor") or platform
        except Exception:
            pass
        info_path.unlink(missing_ok=True)

    probe = probe_media(final_file)
    thumb_path = videos_dir / f"{vid_id}.jpg"
    make_thumbnail(final_file, thumb_path, at_sec=min(1.5, probe["duration"] * 0.15))

    return {
        "id": vid_id,
        "title": title[:120],
        "platform": platform,
        "source_url": url,
        "filename": final_file.name,
        "thumbnail": thumb_path.name if thumb_path.exists() else "",
        **probe,
    }


def detect_viral_moments(
    video_path: Path,
    duration: float,
    has_audio: bool,
    clip_length: float = 18.0,
    max_moments: int = 6,
) -> list[dict[str, Any]]:
    """Find exciting high-energy moments using audio RMS spikes + energy jumps."""
    clip_length = max(5.0, min(60.0, float(clip_length)))
    if duration <= clip_length + 1.0:
        return [{
            "start": 0.0,
            "end": round(duration, 2),
            "score": 90,
            "reason": "Full Short Clip",
        }]

    if not has_audio:
        step = max(clip_length, duration / max(1, max_moments))
        out = []
        t = 0.0
        while t < duration - 2.0 and len(out) < max_moments:
            e = min(duration, t + clip_length)
            out.append({
                "start": round(t, 2),
                "end": round(e, 2),
                "score": 70 - len(out) * 4,
                "reason": "Even Segment (No Audio)",
            })
            t += step
        return out

    # Decode mono 8kHz s16le PCM directly to pipe
    res = subprocess.run([
        FFMPEG, "-v", "error",
        "-i", str(video_path),
        "-vn", "-ac", "1", "-ar", "8000",
        "-f", "s16le", "-",
    ], capture_output=True, timeout=120)

    if res.returncode != 0 or not res.stdout:
        return [{"start": 0.0, "end": round(min(duration, clip_length), 2), "score": 75, "reason": "Opening Hook"}]

    pcm = np.frombuffer(res.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    sec_len = 8000
    n_secs = max(1, len(pcm) // sec_len)
    trimmed = pcm[: n_secs * sec_len].reshape(n_secs, sec_len)

    # Energy per second & peak jump (reactions, laughs, impacts, shout-outs)
    rms = np.sqrt(np.mean(trimmed ** 2, axis=1) + 1e-10)
    peak = np.max(np.abs(trimmed), axis=1)
    diff = np.abs(np.diff(rms, prepend=rms[0]))

    def norm(arr: np.ndarray) -> np.ndarray:
        hi = float(np.percentile(arr, 98))
        lo = float(np.percentile(arr, 10))
        if hi - lo < 1e-6:
            return np.zeros_like(arr)
        return np.clip((arr - lo) / (hi - lo), 0.0, 1.5)

    n_rms = norm(rms)
    n_peak = norm(peak)
    n_diff = norm(diff)
    sec_score = 0.48 * n_rms + 0.30 * n_diff + 0.22 * n_peak

    win = max(5, min(n_secs, int(round(clip_length))))
    kernel = np.ones(win, dtype=np.float32) / win
    win_scores = np.convolve(sec_score, kernel, mode="valid")
    if win_scores.size == 0:
        return [{"start": 0.0, "end": round(duration, 2), "score": 88, "reason": "Full Highlight"}]

    # Slightly favor opening hook + peaks without heavy overlap
    order = np.argsort(win_scores)[::-1]
    selected: list[dict[str, Any]] = []
    min_gap = max(3.0, clip_length * 0.65)
    top_val = float(win_scores[order[0]]) if order.size else 1.0

    for idx in order:
        start = float(idx)
        end = min(duration, start + clip_length)
        if any(not (end <= s["start"] + 1.0 or start >= s["end"] - 1.0) and abs(start - s["start"]) < min_gap for s in selected):
            continue
        raw_val = float(win_scores[idx])
        score_pct = int(round(min(99, max(52, 55 + 43 * (raw_val / max(top_val, 1e-4))))))

        seg_diff = float(np.mean(n_diff[int(start): int(end)]))
        seg_peak = float(np.mean(n_peak[int(start): int(end)]))
        if seg_diff > 0.68:
            reason = "Big Reaction Spike"
        elif seg_peak > 0.72:
            reason = "High Energy Peak"
        elif start <= 5.0:
            reason = "Strong Opening Hook"
        else:
            reason = "Engaging Moment"

        selected.append({
            "start": round(start, 2),
            "end": round(end, 2),
            "score": score_pct,
            "reason": reason,
        })
        if len(selected) >= max_moments:
            break

    selected.sort(key=lambda x: x["score"], reverse=True)
    return selected


def _pick_font_path(text: str) -> str | None:
    has_devanagari = any("\u0900" <= ch <= "\u097f" for ch in text)
    if has_devanagari:
        candidates = [
            "/System/Library/Fonts/Kohinoor.ttc",
            "/Library/Fonts/Arial Unicode.ttf",
            "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
            "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
        ]
    else:
        candidates = [
            "/System/Library/Fonts/Supplemental/Arial Black.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/Library/Fonts/Arial Unicode.ttf",
            "/System/Library/Fonts/Kohinoor.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        ]
    for p in candidates:
        if Path(p).exists():
            return p
    return None


def make_text_overlay_png(
    text: str,
    out_path: Path,
    canvas_w: int,
    canvas_h: int,
    position: str = "top",
    color: str = "#ffffff",
    bg_style: str = "pill_dark",
    font_size: int = 58,
) -> Path:
    """Create a crisp transparent PNG with bold viral-style banner/caption text."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    font_path = _pick_font_path(text)
    font = None
    scaled_size = max(24, int(font_size * (canvas_w / 1080.0)))
    if font_path:
        try:
            font = ImageFont.truetype(font_path, scaled_size)
        except Exception:
            font = None
    if font is None:
        font = ImageFont.load_default()

    # Word wrap to max 86% canvas width
    max_w = int(canvas_w * 0.84)
    words = text.strip().split()
    lines: list[str] = []
    cur = ""
    for w in words:
        trial = f"{cur} {w}".strip()
        bbox = draw.textbbox((0, 0), trial, font=font, stroke_width=4)
        if bbox[2] - bbox[0] <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if not lines:
        img.save(out_path, "PNG")
        return out_path

    line_metrics = []
    for line in lines:
        bb = draw.textbbox((0, 0), line, font=font, stroke_width=4)
        line_metrics.append((bb[2] - bb[0], bb[3] - bb[1]))
    line_gap = max(10, int(scaled_size * 0.28))
    total_text_h = sum(h for _, h in line_metrics) + line_gap * (len(lines) - 1)
    max_line_w = max(w for w, _ in line_metrics)

    if position == "top":
        base_y = int(canvas_h * 0.11)
    elif position == "center":
        base_y = int((canvas_h - total_text_h) / 2)
    else:
        base_y = int(canvas_h * 0.77 - total_text_h / 2)

    pad_x = max(24, int(scaled_size * 0.52))
    pad_y = max(16, int(scaled_size * 0.34))
    box_x1 = int((canvas_w - max_line_w) / 2 - pad_x)
    box_y1 = int(base_y - pad_y)
    box_x2 = int((canvas_w + max_line_w) / 2 + pad_x)
    box_y2 = int(base_y + total_text_h + pad_y)

    if bg_style == "pill_dark":
        draw.rounded_rectangle([box_x1, box_y1, box_x2, box_y2], radius=28, fill=(10, 12, 18, 205))
    elif bg_style == "pill_yellow":
        draw.rounded_rectangle([box_x1, box_y1, box_x2, box_y2], radius=28, fill=(250, 204, 21, 240))
    elif bg_style == "pill_red":
        draw.rounded_rectangle([box_x1, box_y1, box_x2, box_y2], radius=28, fill=(239, 68, 68, 235))

    y = base_y
    for line, (lw, lh) in zip(lines, line_metrics):
        x = int((canvas_w - lw) / 2)
        stroke_fill = (0, 0, 0, 230) if bg_style != "pill_yellow" else (15, 15, 15, 255)
        draw.text(
            (x, y),
            line,
            font=font,
            fill=color,
            stroke_width=3 if bg_style.startswith("pill_") else 6,
            stroke_fill=stroke_fill,
        )
        y += lh + line_gap

    img.save(out_path, "PNG")
    return out_path


def _aspect_dims(aspect: str) -> tuple[int, int]:
    if aspect == "9:16_crop" or aspect == "9:16_blur":
        return 1080, 1920
    if aspect == "1:1":
        return 1080, 1080
    return 1920, 1080


def _atempo_chain(speed: float) -> str:
    speed = max(0.5, min(2.5, float(speed)))
    filters = []
    while speed > 2.0:
        filters.append("atempo=2.0")
        speed /= 2.0
    while speed < 0.5:
        filters.append("atempo=0.5")
        speed /= 0.5
    filters.append(f"atempo={speed:.4f}")
    return ",".join(filters)


def extract_waveform_bars(
    video_path: Path,
    duration: float,
    has_audio: bool,
    bins: int = 160,
) -> list[float]:
    """Return normalized RMS amplitude bars (0..1) for UI waveform scrubbing."""
    bins = max(20, min(400, int(bins)))
    if not has_audio or duration <= 0.1:
        return [0.08] * bins

    res = subprocess.run([
        FFMPEG, "-v", "error",
        "-i", str(video_path),
        "-vn", "-ac", "1", "-ar", "4000",
        "-f", "s16le", "-",
    ], capture_output=True, timeout=90)

    if res.returncode != 0 or not res.stdout:
        return [0.1] * bins

    pcm = np.frombuffer(res.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    if pcm.size < bins:
        return [0.1] * bins

    chunk_size = pcm.size // bins
    trimmed = pcm[: chunk_size * bins].reshape(bins, chunk_size)
    rms = np.sqrt(np.mean(trimmed ** 2, axis=1) + 1e-10)
    peak = float(np.percentile(rms, 98))
    if peak < 1e-5:
        return [0.05] * bins
    normed = np.clip(rms / peak, 0.03, 1.0)
    return [round(float(x), 3) for x in normed]


def render_timeline(
    clips: list[dict[str, Any]],
    sfx_events: list[dict[str, Any]],
    voiceover_events: list[dict[str, Any]],
    text_overlays: list[dict[str, Any]],
    aspect: str,
    master_original_volume: float,
    output_path: Path,
    temp_dir: Path,
    auto_duck: bool = False,
    duck_level: float = 0.2,
) -> dict[str, Any]:
    """Merge multiple clips, apply Indian dub voiceover, meme SFX, framing & hook text overlays."""
    if not clips:
        raise ValueError("Add at least one clip to the timeline before exporting.")

    out_w, out_h = _aspect_dims(aspect)
    temp_dir.mkdir(parents=True, exist_ok=True)
    rendered_parts: list[Path] = []
    total_duration = 0.0

    # Step 1: Normalize and cut each clip to an identical intermediate TS/MP4 segment
    # (Super reliable even when merging Douyin + YouTube + Bilibili clips with mixed codecs!)
    for i, clip in enumerate(clips):
        src_path = Path(clip["path"])
        start = max(0.0, float(clip["start"]))
        end = max(start + 0.3, float(clip["end"]))
        dur = end - start
        speed = max(0.5, min(2.5, float(clip.get("speed", 1.0))))
        clip_vol = max(0.0, min(2.0, float(clip.get("orig_volume", 1.0)))) * max(0.0, min(2.0, float(master_original_volume)))
        flip_h = bool(clip.get("flip_h", False))
        has_audio = bool(clip.get("has_audio", True))

        part_path = temp_dir / f"part_{i:03d}.mp4"
        pts_factor = 1.0 / speed
        extra_v = f",hflip" if flip_h else ""

        if aspect == "9:16_blur":
            vf = (
                f"[0:v]setpts={pts_factor:.5f}*(PTS-STARTPTS),fps=30,format=yuv420p{extra_v},split=2[bg][fg];"
                f"[bg]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h},gblur=sigma=24[bg2];"
                f"[fg]scale={out_w}:{out_h}:force_original_aspect_ratio=decrease[fg2];"
                f"[bg2][fg2]overlay=(W-w)/2:(H-h)/2,setsar=1[vout]"
            )
        elif aspect == "9:16_crop" or aspect == "1:1":
            vf = (
                f"[0:v]setpts={pts_factor:.5f}*(PTS-STARTPTS),fps=30,format=yuv420p{extra_v},"
                f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h},setsar=1[vout]"
            )
        else:
            vf = (
                f"[0:v]setpts={pts_factor:.5f}*(PTS-STARTPTS),fps=30,format=yuv420p{extra_v},"
                f"scale={out_w}:{out_h}:force_original_aspect_ratio=decrease,"
                f"pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1[vout]"
            )

        out_dur = dur / speed
        if has_audio and clip_vol > 0.001:
            af = (
                f"[0:a]asetpts=PTS-STARTPTS,{_atempo_chain(speed)},volume={clip_vol:.3f},"
                f"aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[aout]"
            )
            cmd = [
                FFMPEG, "-y",
                "-ss", f"{start:.3f}",
                "-t", f"{dur:.3f}",
                "-i", str(src_path),
                "-filter_complex", f"{vf};{af}",
                "-map", "[vout]", "-map", "[aout]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                "-t", f"{out_dur:.3f}",
                str(part_path),
            ]
        else:
            cmd = [
                FFMPEG, "-y",
                "-ss", f"{start:.3f}",
                "-t", f"{dur:.3f}",
                "-i", str(src_path),
                "-f", "lavfi", "-t", f"{out_dur:.3f}", "-i", "anullsrc=r=44100:cl=stereo",
                "-filter_complex", vf,
                "-map", "[vout]", "-map", "1:a:0",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                "-shortest",
                str(part_path),
            ]

        run_cmd(cmd, timeout=240)
        rendered_parts.append(part_path)
        total_duration += out_dur

    # Step 2: Concatenate normalized parts
    concat_list = temp_dir / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in rendered_parts),
        encoding="utf-8",
    )
    merged_path = temp_dir / "merged.mp4"
    run_cmd([
        FFMPEG, "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_list),
        "-c", "copy",
        str(merged_path),
    ], timeout=180)

    # Step 3: Mix SFX + Voiceovers + PNG Text Overlays in one clean pass
    has_audio_overlays = bool(sfx_events or voiceover_events)
    has_text_overlays = bool([t for t in text_overlays if (t.get("text") or "").strip()])

    if not has_audio_overlays and not has_text_overlays:
        run_cmd([
            FFMPEG, "-y", "-i", str(merged_path),
            "-c", "copy", "-movflags", "+faststart",
            str(output_path),
        ], timeout=120)
        return {"duration": round(total_duration, 2), "width": out_w, "height": out_h}

    inputs: list[str] = ["-i", str(merged_path)]
    filter_parts: list[str] = []
    next_idx = 1

    # Optional auto-duck original audio while voiceover dub speaks
    vo_windows: list[tuple[float, float]] = []
    for vo in voiceover_events:
        s = max(0.0, float(vo.get("at_sec", 0.0)))
        d = max(0.2, float(vo.get("duration", 2.0)))
        vo_windows.append((s, min(total_duration + 0.5, s + d)))

    if auto_duck and vo_windows and master_original_volume > 0.001:
        duck_f = max(0.0, min(1.0, float(duck_level)))
        cond = "+".join(f"between(t,{s:.2f},{e:.2f})" for s, e in vo_windows)
        filter_parts.append(f"[0:a]volume='if({cond},{duck_f:.3f},1.0)':eval=frame[basea]")
        audio_labels = ["[basea]"]
    else:
        audio_labels = ["[0:a]"]

    # Add Voiceover inputs
    for vo in voiceover_events:
        vo_path = Path(vo["path"])
        if not vo_path.exists():
            continue
        delay_ms = max(0, int(round(float(vo.get("at_sec", 0.0)) * 1000)))
        vol = max(0.0, min(3.0, float(vo.get("volume", 1.2))))
        lbl = f"[vo{next_idx}]"
        inputs.extend(["-i", str(vo_path)])
        filter_parts.append(
            f"[{next_idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"volume={vol:.3f},adelay={delay_ms}|{delay_ms}{lbl}"
        )
        audio_labels.append(lbl)
        next_idx += 1

    # Add SFX inputs
    for sfx in sfx_events:
        sfx_path = Path(sfx["path"])
        if not sfx_path.exists():
            continue
        delay_ms = max(0, int(round(float(sfx.get("at_sec", 0.0)) * 1000)))
        vol = max(0.0, min(3.0, float(sfx.get("volume", 1.0))))
        lbl = f"[sfx{next_idx}]"
        inputs.extend(["-i", str(sfx_path)])
        filter_parts.append(
            f"[{next_idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"volume={vol:.3f},adelay={delay_ms}|{delay_ms}{lbl}"
        )
        audio_labels.append(lbl)
        next_idx += 1

    if len(audio_labels) > 1:
        amix_in = "".join(audio_labels)
        filter_parts.append(
            f"{amix_in}amix=inputs={len(audio_labels)}:duration=first:dropout_transition=0:normalize=0,"
            f"alimiter=limit=0.95[aout]"
        )
        audio_map = "[aout]"
    else:
        audio_map = "0:a"

    # Add PNG text overlays
    video_map = "0:v"
    v_stage = "[0:v]"
    for ti, ov in enumerate(text_overlays):
        txt = (ov.get("text") or "").strip()
        if not txt:
            continue
        start_s = max(0.0, float(ov.get("start_sec", 0.0)))
        end_s = min(total_duration + 0.5, max(start_s + 0.3, float(ov.get("end_sec", total_duration))))
        png_path = temp_dir / f"overlay_{ti:02d}.png"
        make_text_overlay_png(
            text=txt,
            out_path=png_path,
            canvas_w=out_w,
            canvas_h=out_h,
            position=ov.get("position", "top"),
            color=ov.get("color", "#ffffff"),
            bg_style=ov.get("bg_style", "pill_dark"),
            font_size=int(ov.get("font_size", 58)),
        )
        inputs.extend(["-i", str(png_path)])
        out_v = f"[ov{ti}]"
        filter_parts.append(
            f"{v_stage}[{next_idx}:v]overlay=0:0:enable='between(t,{start_s:.2f},{end_s:.2f})'{out_v}"
        )
        v_stage = out_v
        video_map = out_v
        next_idx += 1

    cmd = [FFMPEG, "-y", *inputs, "-filter_complex", ";".join(filter_parts), "-map", video_map, "-map", audio_map]
    if video_map == "0:v":
        cmd.extend(["-c:v", "copy"])
    else:
        cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"])
    cmd.extend([
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-t", f"{total_duration:.3f}",
        "-movflags", "+faststart",
        str(output_path),
    ])
    run_cmd(cmd, timeout=300)

    return {"duration": round(total_duration, 2), "width": out_w, "height": out_h}
