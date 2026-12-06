"""Visual beats: Pixabay stock video/photos, animated FRED charts, stat and title cards."""
import hashlib
import re
import math
import subprocess
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import requests  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

from . import config  # noqa: E402

W, H, FPS = config.W, config.H, config.FPS
X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", str(FPS), "-an"]
FALLBACK_QUERIES = ["money", "american city", "dollar bills", "office work", "family home", "busy street"]


class Stock:
    """Pixabay search with de-duplication across the whole video."""

    def __init__(self, cache: Path):
        self.cache = cache
        self.cache.mkdir(parents=True, exist_ok=True)
        self.used = set()
        raw = config.env("PIXABAY_API_KEY")
        m = re.search(r"key=([^&\s]+)", raw)
        self.key = m.group(1) if m else raw  # accepts a bare key or a pasted API URL
        self._results = {}

    def _search(self, kind, query):
        k = (kind, query)
        if k not in self._results:
            url = "https://pixabay.com/api/videos/" if kind == "video" else "https://pixabay.com/api/"
            params = {"key": self.key, "q": query[:90], "per_page": 30, "safesearch": "true"}
            if kind == "photo":
                params.update(image_type="photo", orientation="horizontal", min_width=1600)
            try:
                r = requests.get(url, params=params, timeout=40)
                r.raise_for_status()
                self._results[k] = r.json().get("hits", [])
            except Exception as e:
                print("  pixabay error", query, str(e).split(" for url")[0])
                self._results[k] = []
        return self._results[k]

    def _download(self, url, suffix):
        name = hashlib.md5(url.encode()).hexdigest() + suffix
        p = self.cache / name
        if not p.exists():
            with requests.get(url, stream=True, timeout=120) as r:
                r.raise_for_status()
                with open(p, "wb") as f:
                    for c in r.iter_content(1 << 20):
                        f.write(c)
        return p

    def get(self, query, prefer="video"):
        """Returns (path, 'video'|'photo'). Tries the query, simpler variants, then generic fallbacks."""
        words = query.split()
        variants = [query]
        if len(words) > 2:
            variants.append(" ".join(words[:2]))
        if len(words) > 1:
            variants.append(words[-1])
        variants += FALLBACK_QUERIES
        kinds = ["video", "photo"] if prefer == "video" else ["photo", "video"]
        for q in variants:
            for kind in kinds:
                for hit in self._search(kind, q):
                    hid = (kind, hit["id"])
                    if hid in self.used:
                        continue
                    if kind == "video":
                        vids = hit.get("videos", {})
                        pick = None
                        for size in ("large", "medium"):
                            v = vids.get(size) or {}
                            if v.get("url") and v.get("width", 0) >= 1280:
                                pick = v["url"]
                                break
                        if not pick or hit.get("duration", 0) < 4:
                            continue
                        self.used.add(hid)
                        return self._download(pick, ".mp4"), "video"
                    url = hit.get("largeImageURL")
                    if url:
                        self.used.add(hid)
                        return self._download(url, ".jpg"), "photo"
        raise RuntimeError(f"No stock media found for '{query}'")


def fred_series(series_id, years):
    params = {"series_id": series_id, "api_key": config.env("FRED_API_KEY"), "file_type": "json",
              "observation_start": f"{1900}-01-01"}
    r = requests.get("https://api.stlouisfed.org/fred/series/observations", params=params, timeout=60)
    r.raise_for_status()
    obs = [(o["date"], float(o["value"])) for o in r.json()["observations"] if o["value"] not in (".", "")]
    from datetime import date
    if config.FRED_SERIES[series_id][1] == "yoy":
        by = {d: v for d, v in obs}
        out = []
        for d, v in obs:
            prev = f"{int(d[:4]) - 1}{d[4:]}"
            if prev in by and by[prev]:
                out.append((d, (v / by[prev] - 1) * 100))
        obs = out
    cutoff = f"{date.today().year - int(years)}-01-01"
    obs = [(d, v) for d, v in obs if d >= cutoff]
    if len(obs) < 3:
        raise RuntimeError(f"FRED {series_id}: not enough data")
    return obs


def _font(size, head=True):
    path = config.first_existing(config.HEAD_FONT_CANDIDATES if head else config.BODY_FONT_CANDIDATES)
    return ImageFont.truetype(path, size)


def _fit_lines(draw, text, font_fn, max_w, start_size, min_size=40, max_lines=3):
    size = start_size
    while size >= min_size:
        font = font_fn(size)
        words, lines, cur = text.split(), [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if draw.textlength(t, font=font) <= max_w:
                cur = t
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
        if len(lines) <= max_lines and all(draw.textlength(l, font=font) <= max_w for l in lines):
            return font, lines
        size -= 6
    return font_fn(min_size), lines


def _bg():
    img = Image.new("RGB", (W, H), config.NAVY)
    d = ImageDraw.Draw(img)
    for y in range(H):  # soft vertical gradient
        t = y / H
        c = tuple(int(a + (b - a) * t) for a, b in zip((18, 41, 74), (8, 20, 36)))
        d.line([(0, y), (W, y)], fill=c)
    return img


def _draw_center(d, text, font, y_top, fill, **kw):
    """Draw text horizontally centered with its real ink box starting at y_top; returns ink bottom."""
    l, t, r, b = d.textbbox((0, 0), text, font=font, stroke_width=kw.get("stroke_width", 0))
    d.text(((W - (r - l)) / 2 - l, y_top - t), text, font=font, fill=fill, **kw)
    return y_top + (b - t)


def stat_card(beat, out_png):
    img = _bg()
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 24, H], fill=config.RED)
    big = beat.get("big", "")
    font, _ = _fit_lines(d, big, lambda s: _font(s), W - 300, 280, 110, 1)
    lf, llines = _fit_lines(d, beat.get("label", ""), lambda s: _font(s, head=False), W - 420, 64, 40, 2)
    # measure block, keep it above the caption zone (bottom ~ 900px)
    bl, bt, br, bb = d.textbbox((0, 0), big, font=font)
    big_h = bb - bt
    line_h = [d.textbbox((0, 0), l, font=lf)[3] - d.textbbox((0, 0), l, font=lf)[1] for l in llines]
    block = big_h + 60 + sum(line_h) + 18 * (len(llines) - 1)
    y = max(90, (860 - block) / 2)
    y = _draw_center(d, big, font, y, config.GOLD, stroke_width=3, stroke_fill="#000000")
    y += 60
    for l, h in zip(llines, line_h):
        _draw_center(d, l, lf, y, config.WHITE)
        y += h + 18
    if beat.get("source"):
        sf = _font(30, head=False)
        _draw_center(d, "Source: " + beat["source"], sf, min(y + 30, 880), config.GREY)
    img.save(out_png)


def title_card(beat, out_png, number=None):
    img = _bg()
    d = ImageDraw.Draw(img)
    text = beat.get("text", "").upper()
    font, lines = _fit_lines(d, text, lambda s: _font(s), W - 360, 170, 80, 3)
    total = len(lines) * (font.size + 16)
    y = (860 - total) / 2 + 40
    bar_y = y - 50
    d.rectangle([(W - 220) / 2, bar_y, (W + 220) / 2, bar_y + 14], fill=config.RED)
    for l in lines:
        tw = d.textlength(l, font=font)
        d.text(((W - tw) / 2, y), l, font=font, fill=config.WHITE)
        y += font.size + 16
    img.save(out_png)


def chart_frames(beat, frames_dir: Path, n_frames=90):
    sid = beat["series"]
    label = config.FRED_SERIES[sid][0]
    data = fred_series(sid, beat.get("years", 15))
    from datetime import datetime
    xs = [datetime.strptime(d, "%Y-%m-%d") for d, _ in data]
    ys = [v for _, v in data]
    frames_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.weight": "bold"})
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100, facecolor=config.NAVY)
    ax = fig.add_axes([0.08, 0.22, 0.86, 0.57], facecolor=config.NAVY)
    ymin, ymax = min(ys), max(ys)
    pad = (ymax - ymin) * 0.12 or 1
    title = beat.get("title") or label
    fig.text(0.08, 0.89, title, color="white", fontsize=44, fontweight="bold")
    fig.text(0.08, 0.83, label, color=config.GREY, fontsize=24)
    fig.text(0.08, 0.012, f"Source: FRED, Federal Reserve Bank of St. Louis ({sid})", color=config.GREY, fontsize=18)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(colors=config.GREY, labelsize=22)
    ax.grid(axis="y", color="#2a4166", linewidth=1)
    ax.set_xlim(xs[0], xs[-1])
    ax.set_ylim(ymin - pad, ymax + pad)
    line, = ax.plot([], [], color=config.GOLD, linewidth=6, solid_capstyle="round")
    fill = None
    dot, = ax.plot([], [], "o", color=config.RED, markersize=18)
    ann = ax.text(0, 0, "", color="white", fontsize=30, fontweight="bold")
    n = len(xs)
    for f in range(n_frames):
        t = (f + 1) / n_frames
        t = 1 - (1 - t) ** 3  # ease-out
        k = max(2, int(math.ceil(n * t)))
        line.set_data(xs[:k], ys[:k])
        if fill:
            fill.remove()
        fill = ax.fill_between(xs[:k], ys[:k], ymin - pad, color=config.GOLD, alpha=0.12)
        dot.set_data([xs[k - 1]], [ys[k - 1]])
        v = ys[k - 1]
        ann.set_text(f"{v:,.1f}" + ("%" if "%" in label or config.FRED_SERIES[sid][1] == "yoy" else ""))
        ann.set_position((xs[k - 1], v + pad * 0.35))
        ann.set_ha("right" if k > n * 0.8 else "center")
        fig.savefig(frames_dir / f"f{f:04d}.png", facecolor=config.NAVY)
    plt.close(fig)
    return frames_dir


def render_beat(beat, dur, out_mp4: Path, stock: Stock, tmp: Path):
    """Render one beat to an exact-length 1920x1080 silent clip."""
    t = beat["type"]
    tmp.mkdir(parents=True, exist_ok=True)
    frames = max(1, int(round(dur * FPS)))
    vf_cover = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
    if t in ("chart", "stat", "title"):
        try:
            from . import motion
            if motion.available():
                motion.render(beat, dur, out_mp4)
                return
        except Exception as e:
            print("  motion beat failed, using basic version:", str(e)[:200])
    if t == "chart":
        try:
            fd = chart_frames(beat, tmp / (out_mp4.stem + "_frames"))
            hold = max(0.0, dur - 90 / FPS)
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS), "-i", str(fd / "f%04d.png"),
                            "-vf", f"tpad=stop_mode=clone:stop_duration={hold:.3f},{vf_cover}",
                            "-frames:v", str(frames), *X264, str(out_mp4)], check=True)
            return
        except Exception as e:
            print("  chart failed, using stock:", e)
            beat = {"type": "stock", "query": beat.get("title") or "economy"}
            t = "stock"
    if t in ("stat", "title"):
        png = tmp / (out_mp4.stem + ".png")
        (stat_card if t == "stat" else title_card)(beat, png)
        _punch_in(png, frames, out_mp4)
        return
    path, kind = stock.get(beat.get("query", "money"))
    if kind == "photo":
        _ken_burns(path, frames, out_mp4)
    else:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", str(path),
                        "-vf", f"{vf_cover},fps={FPS},eq=brightness=-0.03:saturation=1.05",
                        "-frames:v", str(frames), *X264, str(out_mp4)], check=True)


def _punch_in(img_path, frames, out_mp4):
    """Card 'pops' in (fast zoom-out over 8 frames) then drifts slowly: feels alive, not static."""
    z = "if(lte(on,8),1.22-0.22*on/8,1+0.0005*(on-8))"
    vf = (f"scale={W * 2}:{H * 2},zoompan=z='{z}':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
          f":s={W}x{H}:fps={FPS},setsar=1")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(img_path), "-vf", vf,
                    "-frames:v", str(frames), *X264, str(out_mp4)], check=True)


def _ken_burns(img_path, frames, out_mp4, zoom_speed=0.0007):
    vf = (f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2},"
          f"zoompan=z='min(zoom+{zoom_speed},1.18)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
          f":s={W}x{H}:fps={FPS},setsar=1")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(img_path), "-vf", vf,
                    "-frames:v", str(frames), *X264, str(out_mp4)], check=True)


def thumbnail(script, stock: Stock, out_jpg: Path):
    try:
        path, kind = stock.get(script.get("thumbnail_query", "worried money"), prefer="photo")
        if kind == "video":
            frame = out_jpg.with_suffix(".frame.jpg")
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "2", "-i", str(path), "-frames:v", "1", str(frame)],
                           check=True)
            path = frame
        bg = Image.open(path).convert("RGB")
    except Exception as e:
        print("  thumbnail bg fallback:", e)
        bg = _bg()
    tw, th = 1280, 720
    scale = max(tw / bg.width, th / bg.height)
    bg = bg.resize((int(bg.width * scale) + 1, int(bg.height * scale) + 1))
    left = (bg.width - tw) // 2
    top = (bg.height - th) // 2
    bg = bg.crop((left, top, left + tw, top + th))
    # darken left side for text
    shade = Image.new("L", (tw, th))
    sd = ImageDraw.Draw(shade)
    for x in range(tw):
        sd.line([(x, 0), (x, th)], fill=int(215 * max(0, 1 - x / (tw * 0.75))))
    dark = Image.new("RGB", (tw, th), (5, 12, 25))
    img = Image.composite(dark, bg, shade)
    d = ImageDraw.Draw(img)
    text = script.get("thumbnail_text", "MONEY TRAP").upper()
    font, lines = _fit_lines(d, text, lambda s: _font(s), 700, 170, 80, 3)
    y = (th - len(lines) * (font.size + 8)) / 2 - 20
    for i, l in enumerate(lines):
        color = config.GOLD if i == len(lines) - 1 else config.WHITE
        d.text((60, y), l, font=font, fill=color, stroke_width=6, stroke_fill="black")
        y += font.size + 8
    d.rectangle([60, y + 40, 260, y + 56], fill=config.RED)
    img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=60))
    img.save(out_jpg, quality=90)
    return out_jpg
