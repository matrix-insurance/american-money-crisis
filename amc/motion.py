"""Animated title / stat / chart beats rendered from motion/index.html (Lemo-Opuscar "Data Storytelling" style)
with the library's headless-browser renderer. Falls back to the old still cards if anything fails."""
import json
import os
import subprocess
import uuid
from datetime import datetime
from pathlib import Path

from . import config

LIB = os.environ.get("LEMO_LIB", str(Path.home() / "lemo-opuscar"))
MOTION = config.ROOT / "motion"


def available():
    return Path(LIB, "core/render/video.mjs").exists()


def _chart_job(beat, dur):
    from .visuals import fred_series
    sid = beat["series"]
    label, mode = config.FRED_SERIES[sid]
    data = fred_series(sid, beat.get("years", 15))
    step = max(1, len(data) // 160)  # keep it readable: at most ~160 marks
    data = data[::step] + ([data[-1]] if (len(data) - 1) % step else [])
    pts = [[i, round(v, 3)] for i, (_, v) in enumerate(data)]
    years = sorted({d[:4] for d, _ in data})
    ticks = []
    for y in years[:: max(1, len(years) // 4)] + [years[-1]]:
        i = next(i for i, (d, _) in enumerate(data) if d.startswith(y))
        if not ticks or ticks[-1][1] != y:
            ticks.append([i, y])
    unit_fmt = "%" if ("%" in label or mode == "yoy") else ("$" if "$" in label else "")
    last_d, last_v = data[-1]
    when = datetime.strptime(last_d, "%Y-%m-%d").strftime("%b %Y")
    val = (f"{last_v:,.1f}%" if unit_fmt == "%" else f"${last_v:,.0f}" if unit_fmt == "$" and last_v >= 100
           else f"${last_v:,.2f}" if unit_fmt == "$" else f"{last_v:,.1f}")
    rising = last_v >= data[0][1]
    return {"type": "chart", "dur": dur, "title": beat.get("title") or label, "unit": label, "unit_fmt": unit_fmt,
            "points": pts, "xlabels": ticks, "note": f"{val} ({when})", "source": f"FRED, {sid}",
            "lead": "red" if rising else "blue"}


def render(beat, dur, out_mp4: Path):
    t = beat["type"]
    if t == "chart":
        job = _chart_job(beat, dur)
    elif t == "stat":
        job = {"type": "stat", "dur": dur, "big": beat.get("big", ""), "label": beat.get("label", ""),
               "source": beat.get("source", "")}
    else:
        job = {"type": "title", "dur": dur, "text": beat.get("text", ""), "kicker": beat.get("kicker", "")}
    jobs = MOTION / "jobs"
    jobs.mkdir(exist_ok=True)
    name = f"j_{uuid.uuid4().hex[:10]}.json"
    (jobs / name).write_text(json.dumps(job))
    raw = out_mp4.with_suffix(".raw.mp4")
    try:
        subprocess.run(["node", "core/render/video.mjs", str(MOTION), "--fps", str(config.FPS), "--workers", "3",
                        "--q", f"f={name}", "--out", str(raw)], cwd=LIB, check=True, timeout=900,
                       stdout=subprocess.DEVNULL)
    finally:
        (jobs / name).unlink(missing_ok=True)
    frames = max(1, int(round(dur * config.FPS)))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-vf",
                    f"scale={config.W}:{config.H},fps={config.FPS},setsar=1,tpad=stop_mode=clone:stop_duration=1",
                    "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                    "-pix_fmt", "yuv420p", "-r", str(config.FPS), "-an", str(out_mp4)], check=True)
    raw.unlink(missing_ok=True)
