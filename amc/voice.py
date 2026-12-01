"""Narration with Microsoft neural voices via edge-tts (free, no key) + word timings for captions."""
import asyncio
import json
import subprocess

import edge_tts

from . import config

PAUSE = 0.35  # breathing room between sections (seconds)


async def _tts(text, mp3_path):
    words = []
    comm = edge_tts.Communicate(text, config.VOICE, rate=config.VOICE_RATE, boundary="WordBoundary")
    with open(mp3_path, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({"start": chunk["offset"] / 1e7,
                              "end": (chunk["offset"] + chunk["duration"]) / 1e7,
                              "text": chunk["text"]})
    return words


def duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "default=nw=1:nk=1", str(path)])
    return float(out)


def narrate(script, work):
    """Creates one WAV per section (with a short pause) and returns per-section durations + word timings."""
    vdir = work / "voice"
    vdir.mkdir(parents=True, exist_ok=True)
    offset = 0.0
    all_words = []
    for i, sec in enumerate(script["sections"]):
        mp3 = vdir / f"s{i:02d}.mp3"
        wav = vdir / f"s{i:02d}.wav"
        for attempt in range(4):
            try:
                words = asyncio.run(_tts(sec["narration"], mp3))
                if duration(mp3) > 1:
                    break
            except Exception as e:  # network hiccups
                print("  tts retry", attempt, str(e)[:120])
                import time; time.sleep(3 + attempt * 5)
        else:
            raise RuntimeError(f"TTS failed for section {i}")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-af", f"apad=pad_dur={PAUSE}",
                        "-ar", "48000", "-ac", "2", str(wav)], check=True)
        d = duration(wav)
        sec["audio"] = str(wav)
        sec["start"] = offset
        sec["duration"] = d
        for w in words:
            all_words.append({"start": w["start"] + offset, "end": w["end"] + offset, "text": w["text"]})
        offset += d
        print(f"  voice s{i}: {d:.1f}s")
    # one continuous narration track
    lst = vdir / "list.txt"
    lst.write_text("".join(f"file '{s['audio']}'\n" for s in script["sections"]))
    full = work / "narration.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(full)], check=True)
    (work / "words.json").write_text(json.dumps(all_words))
    return full, all_words, offset
