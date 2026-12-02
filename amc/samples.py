"""Voice samples so the owner can pick a narrator. Trigger with 'SAMPLES' in triggers/run.txt."""
import asyncio
import base64
import subprocess
from pathlib import Path

import edge_tts
import requests

from . import config
from .script import BASE, _headers

TEXT = ("Open your banking app right now and look at your last credit card payment. Paid in full. On time. "
        "Every single month. Now open your credit score. It dropped. Forty points, sometimes more. "
        "You did everything right, and the system still punished you. Hold on to that, because it is not a glitch. "
        "It is how American credit actually works, and almost nobody explains it. "
        "By the end of this video, you will know exactly why it happens, and the one simple date that fixes it.")

STYLE = ("You are a top YouTube documentary narrator for a US personal finance channel. Read this like a gripping "
         "story: confident, warm, slightly urgent, natural American delivery, real pauses for suspense, punch the key "
         "words, speed up on lists and slow down on the reveal. Never sound robotic.\n\n")

GEMINI_VOICES = ["Charon", "Orus", "Fenrir", "Iapetus", "Algenib", "Puck", "Kore", "Sulafat"]
EDGE_VOICES = [("en-US-AndrewMultilingualNeural", "+12%"), ("en-US-BrianMultilingualNeural", "+10%"),
               ("en-US-ChristopherNeural", "+10%"), ("en-US-SteffanNeural", "+10%")]


def tts_models():
    r = requests.get(f"{BASE}/models", headers=_headers(), params={"pageSize": 200}, timeout=60)
    names = [m["name"].split("/")[-1] for m in r.json().get("models", [])]
    return sorted([n for n in names if "tts" in n], reverse=True)


def gemini_tts(model, voice, text, out_mp3):
    body = {"contents": [{"parts": [{"text": STYLE + text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
    r = requests.post(f"{BASE}/models/{model}:generateContent", headers=_headers(), json=body, timeout=300)
    if r.status_code != 200:
        return f"HTTP {r.status_code} {r.text[:400]}"
    part = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
    pcm = base64.b64decode(part["data"])
    rate = 24000
    mt = part.get("mimeType", "")
    if "rate=" in mt:
        rate = int(mt.split("rate=")[1].split(";")[0])
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "-",
                    "-b:a", "128k", str(out_mp3)], input=pcm, check=True)
    return "ok"


async def _edge(voice, rate, out):
    await edge_tts.Communicate(TEXT, voice, rate=rate).save(str(out))


def run():
    out = config.ROOT / "samples"
    out.mkdir(exist_ok=True)
    models = tts_models()
    print("TTS models:", models)
    for v in GEMINI_VOICES:
        for m in models[:3]:
            res = gemini_tts(m, v, TEXT, out / f"gemini_{v}.mp3")
            print("gemini", m, v, res[:300])
            if res == "ok":
                break
    for v, rate in EDGE_VOICES:
        try:
            asyncio.run(_edge(v, rate, out / f"edge_{v.split('-')[2]}.mp3"))
            print("edge", v, "ok")
        except Exception as e:
            print("edge", v, e)
