"""Research + script writing with the Gemini API (free tier friendly)."""
import json
import re
import time

import requests

from . import config

BASE = "https://generativelanguage.googleapis.com/v1beta"
_MODELS = None


def _headers():
    return {"x-goog-api-key": config.env("GEMINI_API_KEY"), "Content-Type": "application/json"}


def _candidate_models():
    """Newest Pro/Flash text models first; falls back automatically on quota errors."""
    global _MODELS
    if _MODELS:
        return _MODELS
    forced = config.env("GEMINI_MODEL", required=False)
    r = requests.get(f"{BASE}/models", headers=_headers(), params={"pageSize": 200}, timeout=60)
    r.raise_for_status()
    scored = []
    bad = ("lite", "image", "tts", "live", "audio", "embedding", "computer", "robotics", "native", "learnlm", "nano")
    for m in r.json().get("models", []):
        name = m["name"].split("/")[-1]
        if "generateContent" not in m.get("supportedGenerationMethods", []):
            continue
        mm = re.match(r"gemini-(\d+(?:\.\d+)?)-(pro|flash)", name)
        if not mm or any(b in name for b in bad):
            continue
        version = float(mm.group(1))
        stable = 0 if ("preview" in name or "exp" in name) else 1
        tier = 1 if mm.group(2) == "pro" else 0
        scored.append(((version, tier, stable), name))
    scored.sort(reverse=True)
    names = [n for _, n in scored]
    _MODELS = ([forced] if forced else []) + [n for n in names if n != forced]
    if not _MODELS:
        raise SystemExit("No Gemini text model available for this key")
    print("Gemini models (in order):", _MODELS[:6])
    return _MODELS


def generate(prompt, search=False, json_mode=False, temperature=0.8, quick=False):
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": 16384},
    }
    if search:
        body["tools"] = [{"google_search": {}}]
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    last = None
    models = _candidate_models()[:2] if quick else _candidate_models()
    for model in models:
        for attempt in range(1 if quick else 3):
            try:
                r = requests.post(f"{BASE}/models/{model}:generateContent", headers=_headers(), json=body,
                                  timeout=480)
            except requests.RequestException as e:
                last = f"{model}: network/timeout {e}"
                print("  [gemini]", last[:200])
                time.sleep(10)
                continue
            if r.status_code == 200:
                data = r.json()
                cands = data.get("candidates") or []
                if not cands:
                    last = f"{model}: empty response {data}"
                    break
                parts = cands[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts).strip()
                if not text:
                    last = f"{model}: no text ({cands[0].get('finishReason')})"
                    break
                sources = []
                for ch in cands[0].get("groundingMetadata", {}).get("groundingChunks", []) or []:
                    web = ch.get("web") or {}
                    if web.get("title"):
                        sources.append(web["title"])
                print(f"  [gemini] {model} ok ({len(text)} chars)")
                return text, sorted(set(sources))
            last = f"{model}: HTTP {r.status_code} {r.text[:1500]}"
            if "limit: 0" in r.text or "free_tier" in r.text.lower() and r.status_code == 429:
                break  # this model has no quota for the key; do not waste requests retrying
            if r.status_code in (429, 500, 503) and attempt < 2:
                time.sleep(30 * (attempt + 1))
                continue
            break  # 400/403/404 or exhausted retries -> next model
        print("  [gemini] fallback:", last)
    raise RuntimeError(f"All Gemini models failed. Last error: {last}")


def _json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    start = text.find("{")
    end = text.rfind("}")
    return json.loads(text[start:end + 1])


RESEARCH_PROMPT = """You are the lead researcher for "American Money Crisis", a YouTube channel that explains
US money, credit, housing and the economy for everyday Americans and new immigrants.

Video topic: "{topic}"
Today's date: {today}

Use Google Search. Build a research brief a scriptwriter can rely on:
1. 12-20 specific, CURRENT facts and numbers (each with the month/year and the organization it comes from:
   e.g. CFPB, Federal Reserve, BLS, Census, FICO, Experian, IRS, SSA, state agencies, major banks).
   Prefer official and primary sources. Never invent a number; if unsure, leave it out.
2. Rules/laws/thresholds that matter (with the year they apply to).
3. 3-5 common myths or mistakes people make on this topic, with the correct facts.
4. One short, realistic example scenario with simple math (clearly marked as an illustrative example).
5. The surprising angle most videos miss.
Write plain text with headings. End with a line "SOURCES:" listing the organizations/pages you used."""


SCRIPT_PROMPT = """You write long-form YouTube scripts for "American Money Crisis" (faceless channel: narrator
voice + stock footage + data charts). Audience: everyday Americans and immigrants new to the US money system.
Tone: calm, clear, a little urgent, never fear-mongering, never clickbait lies. Never claim a specific point drop ("up to 45 points") or legal claim unless it is in the research brief. Plain 8th-grade English,
short sentences, talk directly to "you". No filler like "In today's video", "buckle up", "let's dive in",
"delve", "game-changer", "in conclusion". No em dashes.

TOPIC: "{topic}"

RESEARCH BRIEF (only use facts from here; never invent numbers):
{research}

RETENTION RULES:
- Section 1 is the HOOK (55-80 words): open with the most surprising fact, question or consequence in the
  FIRST sentence. Then promise exactly what the viewer will learn, and tease one thing that comes at the end
  ("stay to the end for the one most people get wrong"). No channel intro, no "subscribe" here.
- Then 5-8 body sections. Each opens with a mini-hook, gives concrete steps/numbers, and ends with a
  curiosity bridge into the next section. Use one illustrative example with simple math somewhere.
- Put the strongest/most surprising point in the LAST body section (pay off the tease from the hook).
- Around the middle, one short natural line asking viewers to subscribe if this is helping.
- Final section (40-70 words): quick recap of the 3 biggest takeaways, a question to answer in the comments,
  and a one-line reminder that this is education, not financial advice.
- Total narration {min_words}-{max_words} words.

VISUALS: for every section give an ordered list of visual beats, roughly one beat per 15 narration words.
Beat types:
  {{"type":"stock","query":"2-4 word Pixabay stock VIDEO search, literal and visual, e.g. 'credit card payment', 'texas highway', 'family budget kitchen'"}}
  {{"type":"chart","series":"<ID from the list below>","years":<5-25>,"title":"short chart title"}}
  {{"type":"stat","big":"short number like $6,380 or 22.8%","label":"what it means, max 8 words","source":"org, year"}}
  {{"type":"title","text":"short on-screen heading, max 6 words"}}
Mostly stock beats. Use 2-4 charts per video ONLY where the series genuinely fits the narration.
Use stat cards when the narration says a key number. Start most body sections with a title beat.
Allowed FRED chart series: {series}

Return ONLY JSON:
{{
 "title": "YouTube title, max 70 chars, curiosity + clear benefit, true to the content",
 "thumbnail_text": "2-4 punchy words, ALL CAPS",
 "thumbnail_query": "Pixabay photo search for a strong, emotional thumbnail background",
 "description": "2-3 sentence YouTube description summary (no hashtags, no links)",
 "tags": ["8-15 search tags"],
 "comment_question": "question for viewers",
 "sources": ["organization - what was used"],
 "sections": [ {{"heading": "short chapter name", "narration": "...", "visuals": [ ... ]}} ]
}}"""


NO_SEARCH_NOTE = """

IMPORTANT: you cannot browse right now. For anything that changes often (rates, prices, averages, limits)
use ONLY the LIVE US DATA above, or describe it without a precise number. Stable rules (how credit scores,
taxes, loans work; long-standing laws) are fine. Mark yearly thresholds with the year you know them for and
say "check the current figure" where it matters. Never invent statistics."""

REVIEW_PROMPT = """You are a strict editor and fact-checker for a finance YouTube channel.
Compare the SCRIPT JSON to the RESEARCH BRIEF.
Fix in place:
- Any number, date, law or claim NOT supported by the research: remove or soften it.
- Weak hook: rewrite section 1 so the first sentence is a real pattern-interrupt (surprising fact/consequence).
- Boring stretches, repetition, generic AI phrasing ("delve", "landscape", "navigate", "game-changer",
  "in today's video", "buckle up"), em dashes: rewrite.
- Make sure every body section ends with a curiosity bridge and the final payoff matches the hook's tease.
- Total narration must be {min_words}-{max_words} words (currently {words}). Expand with useful, specific
  detail from the research or trim filler to hit the range.
- Keep the same JSON structure and visual beat rules; chart series must stay in: {series}.
Return ONLY the corrected JSON.

RESEARCH BRIEF:
{research}

SCRIPT JSON:
{script}"""


def fred_snapshot():
    import requests as rq
    lines = []
    for sid, (label, mode) in config.FRED_SERIES.items():
        try:
            r = rq.get("https://api.stlouisfed.org/fred/series/observations",
                       params={"series_id": sid, "api_key": config.env("FRED_API_KEY"), "file_type": "json",
                               "sort_order": "desc", "limit": 14}, timeout=30)
            obs = [o for o in r.json()["observations"] if o["value"] not in (".", "")]
            d, v = obs[0]["date"], float(obs[0]["value"])
            if mode == "yoy":
                prev = next((float(o["value"]) for o in obs if o["date"][:4] == str(int(d[:4]) - 1) and o["date"][5:] == d[5:]), None)
                if not prev:
                    continue
                v = (v / prev - 1) * 100
            lines.append(f"- {label}: {v:,.2f} (as of {d}, FRED {sid})")
        except Exception as e:
            print("  fred snapshot skip", sid, e)
    return "\n".join(lines)


def word_count(script):
    return sum(len(s["narration"].split()) for s in script["sections"])


def make_script(topic, today):
    series = ", ".join(f"{k} ({v[0]})" for k, v in config.FRED_SERIES.items())
    print("Researching:", topic)
    snapshot = fred_snapshot()
    rp = RESEARCH_PROMPT.format(topic=topic, today=today) + "\n\nLIVE US DATA (FRED, use these exact figures for current numbers):\n" + snapshot
    try:
        research, grounded = generate(rp, search=True, temperature=0.4, quick=True)
    except RuntimeError as e:
        print("  Google Search grounding not available on this key (free tier). Using model knowledge + live FRED data.")
        research, grounded = generate(rp + NO_SEARCH_NOTE, temperature=0.3)
        grounded = []
    research = "LIVE FRED DATA:\n" + snapshot + "\n\n" + research
    print("Writing script")
    raw, _ = generate(SCRIPT_PROMPT.format(topic=topic, research=research, series=series,
                                           min_words=config.MIN_WORDS, max_words=config.MAX_WORDS),
                      json_mode=True, temperature=0.9)
    script = _json(raw)
    for i in range(2):
        words = word_count(script)
        print(f"Review pass {i + 1} (words={words})")
        raw, _ = generate(REVIEW_PROMPT.format(research=research, script=json.dumps(script), words=words,
                                               series=series, min_words=config.MIN_WORDS,
                                               max_words=config.MAX_WORDS),
                          json_mode=True, temperature=0.5)
        script = _json(raw)
        if config.MIN_WORDS * 0.9 <= word_count(script) <= config.MAX_WORDS * 1.1:
            break
    script["topic"] = topic
    script["research"] = research
    script["grounding_sources"] = grounded
    _sanitize(script)
    print("Final words:", word_count(script), "sections:", len(script["sections"]))
    return script


def _sanitize(script):
    for s in script["sections"]:
        s["narration"] = s["narration"].replace("—", ", ").replace("–", "-").strip()
        clean = []
        for v in s.get("visuals", []):
            t = v.get("type")
            if t == "chart" and v.get("series") not in config.FRED_SERIES:
                v = {"type": "stock", "query": v.get("title") or "us economy"}
                t = "stock"
            if t in ("stock", "chart", "stat", "title"):
                clean.append(v)
        if not clean:
            clean = [{"type": "stock", "query": s.get("heading", "american money")}]
        s["visuals"] = clean
    script["title"] = script["title"][:100]


def diagnose():
    models = _candidate_models()
    print("MODELS:", models)
    ok = None
    for m in models:
        body = {"contents": [{"role": "user", "parts": [{"text": "Reply with the word OK."}]}]}
        try:
            r = requests.post(f"{BASE}/models/{m}:generateContent", headers=_headers(), json=body, timeout=200)
            print(f"--- {m} HTTP {r.status_code}\n{r.text[:1800]}")
            if r.status_code == 200 and not ok:
                ok = m
        except Exception as e:
            print(f"--- {m} EXC {e}")
    if ok:
        body = {"contents": [{"role": "user", "parts": [{"text": "What is today's US federal funds rate? One line."}]}],
                "tools": [{"google_search": {}}]}
        r = requests.post(f"{BASE}/models/{ok}:generateContent", headers=_headers(), json=body, timeout=200)
        print(f"--- SEARCH {ok} HTTP {r.status_code}\n{r.text[:1800]}")
