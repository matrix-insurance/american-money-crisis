"""yt-viral, automated weekly: read competitors' public RSS feeds (title + views), rank every video as a multiple
of its OWN channel's median (swipe.py logic), then turn the outliers into new pending topics for this channel."""
import csv
import importlib.util
import re
import statistics
import xml.etree.ElementTree as ET
from datetime import date

import requests

from . import config
from .script import _json, generate

UA = {"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"}
COMPETITORS = config.ROOT / "research" / "competitors.txt"
NS = {"a": "http://www.w3.org/2005/Atom", "media": "http://search.yahoo.com/mrss/",
      "yt": "http://www.youtube.com/xml/schemas/2015"}

spec = importlib.util.spec_from_file_location("swipe", config.ROOT / "vendor" / "yas" / "swipe.py")
swipe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(swipe)


def channel_id(handle):
    if handle.startswith("UC"):
        return handle
    r = requests.get(f"https://www.youtube.com/{handle}", headers=UA, cookies={"CONSENT": "YES+1"}, timeout=40)
    m = re.search(r'"(?:channelId|externalId)":"(UC[\w-]{22})"', r.text) or re.search(r"channel/(UC[\w-]{22})", r.text)
    return m.group(1) if m else None


def feed(cid):
    r = requests.get(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}", headers=UA, timeout=40)
    root = ET.fromstring(r.content)
    name = root.findtext("a:title", default=cid, namespaces=NS)
    vids = []
    for e in root.findall("a:entry", NS):
        stats = e.find("media:group/media:community/media:statistics", NS)
        vids.append({"channel": name, "title": e.findtext("a:title", namespaces=NS),
                     "views": int(stats.get("views", 0)) if stats is not None else 0,
                     "url": (e.find("a:link", NS).get("href") if e.find("a:link", NS) is not None else "")})
    return vids


def outliers(min_multiple=1.5):
    handles = [l.split("#")[0].strip() for l in COMPETITORS.read_text().splitlines() if l.split("#")[0].strip()]
    rows = []
    for h in handles:
        try:
            cid = channel_id(h)
            if not cid:
                print("  viral: no channel id for", h)
                continue
            v = feed(cid)
            print(f"  viral: {h} -> {len(v)} videos")
            rows += v
        except Exception as e:
            print("  viral: failed", h, e)
    by = {}
    for r in rows:
        by.setdefault(r["channel"], []).append(r)
    out = []
    for ch, vids in by.items():
        if len(vids) < 4:
            continue
        med = statistics.median([v["views"] for v in vids]) or 1
        for v in vids:
            m = v["views"] / med
            if m >= min_multiple:
                out.append(dict(v, median=int(med), multiple=round(m, 2), formula=swipe.classify(v["title"])))
    out.sort(key=lambda r: -r["multiple"])
    return out


def run():
    outs = outliers()
    existing = list(csv.DictReader(open(config.TOPICS_CSV, encoding="utf-8")))
    have = "\n".join(r["title"] for r in existing)
    lines = "\n".join(f"{o['multiple']}x [{o['formula']}] {o['title']} ({o['channel']})" for o in outs[:20])
    report = [f"# Viral research {date.today()}", "", "Outliers (views as a multiple of the channel's own median):", "",
              lines or "(none found)"]
    if outs:
        prompt = f"""These competitor videos beat their own channel's median by the shown multiple:
{lines}

Our channel "American Money Crisis" explains US money for everyday Americans and immigrants new to the US.
Write 6 NEW video topics for us that reuse the winning angle/formula of the top outliers but are our own, specific,
practical and true (no news we cannot verify). Each under 70 characters. Do not repeat any of our existing topics:
{have[-4000:]}
Return ONLY JSON: {{"topics": ["..."]}}"""
        raw, _ = generate(prompt, json_mode=True, temperature=0.8)
        new = [t.strip() for t in _json(raw).get("topics", []) if t.strip() and t.strip() not in have]
        fields = list(existing[0].keys())
        rows = [{"id": f"v{date.today():%m%d}-{i}", "title": t, "status": "pending", "date": "", "youtube_url": ""}
                for i, t in enumerate(new, 1)]
        pending_first = rows + existing  # viral-inspired topics go to the front of the queue
        with open(config.TOPICS_CSV, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(pending_first)
        report += ["", "New topics added to the front of topics.csv:", ""] + [f"- {t}" for t in new]
        print("  viral: added", new)
    out = config.ROOT / "research" / f"viral-{date.today()}.md"
    out.write_text("\n".join(report) + "\n")
