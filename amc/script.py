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
        "generationConfig": {"temperature": temperature, "maxOutputTokens": 32768},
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


SCRIPT_PROMPT = """You write long-form YouTube scripts for "American Money Crisis", a faceless documentary-style
finance channel (narrator voice + stock footage + data charts). Audience: everyday Americans and immigrants new to
the US money system. Your scripts must feel like a gripping mini-documentary, NOT a lecture or a blog post read aloud.
Energy: exciting and motivating. The viewer should finish feeling "I can actually do this": empowering
language, wins and quick action steps, momentum building toward the end, never doom-and-gloom.

TOPIC: "{topic}"

RESEARCH BRIEF (only use facts from here; never invent numbers):
{research}

STYLE (study these techniques and use ALL of them):
1. COLD OPEN SCENE: the first words put the viewer inside a concrete scene they can picture
   ("Open your banking app and look at your last payment..." / "Drive through any American suburb and look at the
   lawns..."). Sensory, specific, second person. No intro, no greeting, no channel name.
2. OPEN LOOP: right after the scene, say something like "Hold on to that picture, because we're coming back to it."
   Then pay it off in the very last section (callback to the opening scene).
3. THE HIDDEN TRUTH: name the thing "almost nobody says out loud" / the real reason behind the obvious headline.
4. ROADMAP + PROMISE: "So in this video, we're going through..." list 3-4 things, end with
   "By the end, you won't look at X the same way again. Let's get into it."
5. A RECURRING EXAMPLE CHARACTER with a name and simple numbers (e.g. "Maria and Jose aren't real people, but you
   know a hundred couples just like them."). Come back to them 2-3 times as the story moves.
6. RHETORICAL Q AND SHORT ANSWER: "Is that really true? Pretty much, yes." Questions as section transitions.
7. RHYTHM: mix long sentences with short punchy fragments. "No warning. No letter. Just a lower score."
   Contractions, spoken American English, 8th-grade words. Talk to "you".
8. Every section opens with a hook line and ends with a bridge that makes the next section feel necessary.
9. Save the strongest reveal for the last body section. Around the middle, one natural line:
   "If this is already useful, hit subscribe, because..." (one sentence).
10. ENDING: callback to the cold-open scene, the 2-3 key takeaways in plain words, a specific question for the
   comments, like/subscribe, and a one-line tease of what's next. One short line: education, not financial advice.
Never use: "In today's video", "buckle up", "let's dive in", "delve", "landscape", "navigate", "game-changer",
"in conclusion", "it's important to note", em dashes. Never fear-monger or exaggerate. Never claim a specific point
drop, dollar figure or legal rule unless it is in the research brief.

LENGTH: {min_words}-{max_words} words of narration across 7-9 sections (section 1 = cold open + loop + roadmap,
about 110-170 words).

VISUALS: for every section give an ordered list of visual beats, roughly one beat per 12 narration words, in the
order the narration mentions them. Beat types:
  {{"type":"stock","query":"2-4 word literal Pixabay VIDEO search that matches the sentence, e.g. 'credit card payment', 'for sale sign house', 'worried woman bills', 'texas highway'"}}
  {{"type":"chart","series":"<ID from the list below>","years":<5-25>,"title":"short chart title"}}
  {{"type":"stat","big":"short number like $6,380 or 22.8%","label":"plain-English meaning, max 9 words","source":"org, year"}}
  {{"type":"title","text":"short on-screen heading, max 5 words"}}
Mostly stock beats that literally show what is being said. 2-4 charts per video only where the series truly fits.
A stat card every time the narration says an important number. Start most body sections with a title beat.
Allowed FRED chart series: {series}

Return ONLY JSON:
{{
 "title": "YouTube title, max 70 chars, curiosity + clear benefit, true to the content",
 "thumbnail_text": "2-4 punchy words, ALL CAPS",
 "thumbnail_query": "Pixabay photo search for a strong, emotional thumbnail background",
 "thumbnail": {{"lines": [{{"text": "max 10 chars ALL CAPS"}}, {{"text": "KEY WORD", "box": "gold"}}, {{"text": "max 10 chars"}}],
               "badge": "1-2 word red tag or empty", "arrow": "up|down|", "accent": "green (good news) | red (warning) | gold",
               "photo": "Pixabay people photo search showing a strong emotion that fits, e.g. 'shocked man', 'happy woman', 'worried couple'"}},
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
- Weak hook: section 1 must open with a concrete, visual cold-open scene, then an open loop ("hold on to that..."),
  the hidden truth, and a roadmap ending "Let's get into it." The final section must call back to that scene.
- Flat delivery: rewrite lecture-like sentences into spoken storytelling: rhetorical questions with short answers,
  punchy fragments, the named example character returning, curiosity bridges between sections.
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


def make_script(topic, today, notes=""):
    series = ", ".join(f"{k} ({v[0]})" for k, v in config.FRED_SERIES.items())
    print("Researching:", topic)
    snapshot = fred_snapshot()
    rp = (("VERIFIED BREAKING FACTS (true as of today, newer than your training data; they override what you "
           "remember and MUST be used):\n" + notes + "\n\n") if notes else "") + RESEARCH_PROMPT.format(topic=topic, today=today) + "\n\nLIVE US DATA (FRED, use these exact figures for current numbers):\n" + snapshot
    try:
        research, grounded = generate(rp, search=True, temperature=0.4, quick=True)
    except RuntimeError as e:
        print("  Google Search grounding not available on this key (free tier). Using model knowledge + live FRED data.")
        research, grounded = generate(rp + NO_SEARCH_NOTE, temperature=0.3)
        grounded = []
    research = (("VERIFIED BREAKING FACTS:\n" + notes + "\n\n") if notes else "") + "LIVE FRED DATA:\n" + snapshot + "\n\n" + research
    hook_note = ""
    try:
        from . import package
        hooks = package.best_hooks(topic, research)
        if hooks:
            hook_note = ("\n\nOPENING HOOK (scored best of 8 against 21 hook formulas, formula: "
                         f"{hooks[0]['formula']}): the narration of section 1 MUST start with this exact sentence, "
                         f"then flow into the cold-open scene:\n\"{hooks[0]['hook']}\"")
    except Exception as e:
        print("  hook step skipped:", e)
    print("Writing script")
    raw, _ = generate(hook_note + "\n\n" + SCRIPT_PROMPT.format(topic=topic, research=research, series=series,
                                           min_words=config.MIN_WORDS, max_words=config.MAX_WORDS),
                      json_mode=True, temperature=0.9)
    try:
        script = _json(raw)
    except Exception:
        print("  script JSON invalid, retrying once")
        raw, _ = generate(hook_note + "\n\n" + SCRIPT_PROMPT.format(topic=topic, research=research, series=series,
                                               min_words=config.MIN_WORDS, max_words=config.MAX_WORDS),
                          json_mode=True, temperature=0.8)
        script = _json(raw)
    for i in range(2):
        words = word_count(script)
        print(f"Review pass {i + 1} (words={words})")
        raw, _ = generate(REVIEW_PROMPT.format(research=research, script=json.dumps(script), words=words,
                                               series=series, min_words=config.MIN_WORDS,
                                               max_words=config.MAX_WORDS),
                          json_mode=True, temperature=0.5)
        try:
            fixed = _json(raw)
            if len(fixed.get("sections", [])) >= len(script["sections"]) - 1 and word_count(fixed) > words * 0.7:
                script = fixed
            else:
                print("  review output looked truncated; keeping previous version")
        except Exception as e:
            print("  review output not valid JSON; keeping previous version:", str(e)[:120])
        if config.MIN_WORDS * 0.9 <= word_count(script) <= config.MAX_WORDS * 1.1:
            break
    script["topic"] = topic
    script["research"] = research
    script["grounding_sources"] = grounded
    _sanitize(script)
    try:
        from . import package
        package.package(script)
    except Exception as e:
        print("  packaging step skipped:", e)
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
