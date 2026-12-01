"""Plans visual beats against the narration, renders them, burns captions, mixes music."""
import math
import random
import subprocess
from pathlib import Path

from . import config, visuals

MUSIC_DIR = config.ROOT / "assets" / "music"


def plan_beats(script):
    """Split each section's duration into beats of ~6.5s; fill extra beats by reusing stock queries."""
    for sec in script["sections"]:
        d = sec["duration"]
        given = list(sec["visuals"])
        n = max(len(given), math.ceil(d / config.SECONDS_PER_BEAT))
        # never let a single beat run too short
        n = max(1, min(n, int(d // 3)))
        stock_q = [v["query"] for v in given if v["type"] == "stock"] or [sec.get("heading", "money")]
        beats = given[:n]
        i = 0
        while len(beats) < n:
            beats.append({"type": "stock", "query": stock_q[i % len(stock_q)]})
            i += 1
        # interleave extras so stock clips are spread out, keep the first beat first
        weights = []
        for b in beats:
            weights.append({"chart": 1.6, "stat": 0.8, "title": 0.55}.get(b["type"], 1.0))
        total_w = sum(weights)
        durs = [d * w / total_w for w in weights]
        # snap to frames, fix rounding on the last beat
        durs = [round(x * config.FPS) / config.FPS for x in durs]
        durs[-1] = round(d * config.FPS) / config.FPS - sum(durs[:-1])
        sec["beats"] = [dict(b, dur=x) for b, x in zip(beats, durs)]


def _ass_time(t):
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def captions(words, out_ass: Path):
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) >= 6 or w["end"] - cur[0]["start"] > 2.4 or w["start"] - cur[-1]["end"] > 0.45):
            groups.append(cur)
            cur = []
        cur.append(w)
        if w["text"].endswith((".", "?", "!")):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {config.W}
PlayResY: {config.H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,DejaVu Sans,58,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,3,14,0,2,200,200,70,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for i, g in enumerate(groups):
        start = g[0]["start"]
        end = g[-1]["end"] + 0.15
        if i + 1 < len(groups):
            end = min(end, groups[i + 1][0]["start"])
        text = " ".join(w["text"] for w in g).replace("{", "(").replace("}", ")")
        lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Cap,,0,0,0,,{text}")
    out_ass.write_text(head + "\n".join(lines) + "\n")
    return out_ass


def build(script, work: Path, narration: Path, words, out_mp4: Path):
    plan_beats(script)
    clips = work / "clips"
    clips.mkdir(parents=True, exist_ok=True)
    stock = visuals.Stock(work / "stock")
    order = []
    for si, sec in enumerate(script["sections"]):
        for bi, beat in enumerate(sec["beats"]):
            out = clips / f"s{si:02d}_b{bi:02d}.mp4"
            if not out.exists():
                visuals.render_beat(beat, beat["dur"], out, stock, work / "tmp")
            order.append(out)
        print(f"  visuals s{si}: {len(sec['beats'])} beats")
    lst = work / "clips.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in order))
    ass = captions(words, work / "captions.ass")

    music = sorted(p for p in MUSIC_DIR.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a")) \
        if MUSIC_DIR.exists() else []
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(narration)]
    if music:
        cmd += ["-stream_loop", "-1", "-i", str(random.choice(music))]
        afilter = ("[2:a]volume=0.07,afade=t=in:d=2[m];[1:a][m]amix=inputs=2:duration=first:normalize=0,"
                   "loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    else:
        afilter = "[1:a]loudnorm=I=-14:TP=-1.5:LRA=11[a]"
    cmd += ["-filter_complex", f"[0:v]ass={ass}[v];{afilter}", "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(out_mp4)]
    subprocess.run(cmd, check=True)
    thumb = visuals.thumbnail(script, stock, out_mp4.with_name("thumbnail.jpg"))
    return out_mp4, thumb
