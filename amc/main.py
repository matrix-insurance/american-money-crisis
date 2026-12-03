"""Run: python -m amc.main [--topic "..."] [--no-upload]
Picks the next pending topic from topics.csv, makes the video, uploads it PRIVATE, writes a review file."""
import argparse
import csv
import json
import os
import re
from datetime import date, datetime, timedelta

from . import assemble, config, script as scriptmod, upload, voice


def next_topic():
    rows = list(csv.DictReader(open(config.TOPICS_CSV, encoding="utf-8")))
    for r in rows:
        if r["status"].strip().lower() == "pending":
            return r["title"].strip()
    raise SystemExit("No pending topics left in topics.csv. Add more rows with status 'pending'.")


def mark_topic(title, status, url=""):
    rows = list(csv.DictReader(open(config.TOPICS_CSV, encoding="utf-8")))
    fields = list(rows[0].keys()) if rows else ["id", "title", "status", "date", "youtube_url"]
    found = False
    for r in rows:
        if r["title"].strip() == title:
            r.update(status=status, date=str(date.today()), youtube_url=url)
            found = True
    if not found:
        rows.append({"id": str(len(rows) + 1), "title": title, "status": status,
                     "date": str(date.today()), "youtube_url": url})
    with open(config.TOPICS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def job_notes(topic):
    """triggers/notes.txt: 'TOPIC: ...' / optional 'RELEASE: YYYY-MM-DDTHH:MM' (US Eastern) / verified facts."""
    p = config.ROOT / "triggers" / "notes.txt"
    if not p.exists():
        return None, ""
    lines = p.read_text().splitlines()
    head = {l.split(":", 1)[0].strip().upper(): l.split(":", 1)[1].strip() for l in lines[:3] if ":" in l}
    if head.get("TOPIC", "").lower() != topic.lower():
        return None, ""
    facts = "\n".join(l for l in lines if not l.upper().startswith(("TOPIC:", "RELEASE:")))
    return head.get("RELEASE"), facts.strip()


def release_time(override=None):
    """Next 12:00 PM US Eastern that is at least 18 hours away (time for the owner to review)."""
    from zoneinfo import ZoneInfo
    if override:
        return datetime.fromisoformat(override).replace(tzinfo=ZoneInfo("America/New_York"))
    now = datetime.now(ZoneInfo("America/New_York"))
    taken_file = config.ROOT / "research" / "release_dates.txt"  # one YYYY-MM-DD per line, one long video per day
    taken = set(taken_file.read_text().split()) if taken_file.exists() else set()
    t = now.replace(hour=12, minute=0, second=0, microsecond=0)
    while t - now < timedelta(hours=18) or t.strftime("%Y-%m-%d") in taken:
        t += timedelta(days=1)
    taken_file.parent.mkdir(exist_ok=True)
    with open(taken_file, "a") as f:
        f.write(t.strftime("%Y-%m-%d") + "\n")
    return t


def fmt(t):
    t = int(t)
    return f"{t // 60}:{t % 60:02d}"


def description(s):
    lines = [s["description"].strip(), "", "Chapters:"]
    for i, sec in enumerate(s["sections"]):
        lines.append(f"{fmt(0 if i == 0 else sec['start'])} {sec['heading'] if i else 'Intro'}")
    lines += ["", f"Question for you: {s.get('comment_question', '')}", "", "Sources:"]
    lines += [f"- {x}" for x in s.get("sources", [])[:12]]
    charts = sorted({b['series'] for sec in s["sections"] for b in sec["beats"] if b["type"] == "chart"})
    lines += [f"- FRED, Federal Reserve Bank of St. Louis: https://fred.stlouisfed.org/series/{c}" for c in charts]
    lines += ["", "Stock footage: Pixabay.",
              "This video is for educational purposes only and is not financial, legal or tax advice. "
              "Rules and numbers change, so check official sources for your situation.",
              "", "#personalfinance #money #usa"]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", default="")
    ap.add_argument("--no-upload", action="store_true")
    a = ap.parse_args()
    if a.topic.strip().upper().startswith("META"):
        import requests
        job = json.loads((config.ROOT / "triggers" / "meta.json").read_text())
        fields = dict(job["fields"])
        if job.get("thumb_path"):
            fields["thumbnailUrl"] = upload._put(str(config.ROOT / job["thumb_path"]), "image/jpeg")
        r = requests.post(f"{upload.API}/posts/{job['post_id']}/update-metadata", headers=upload._h(),
                          json={"platform": "youtube", **fields}, timeout=120)
        print("  metadata update:", r.status_code, r.text[:400])
        r.raise_for_status()
        raise SystemExit(0)
    if a.topic.strip().upper().startswith("VIRAL"):
        from . import viral
        viral.run()
        raise SystemExit(0)
    if a.topic.strip().upper().startswith("THUMB"):
        from . import thumbs
        thumbs.run_job()
        raise SystemExit(0)
    if a.topic.strip().upper().startswith("SAMPLES"):
        from . import samples
        samples.run()
        raise SystemExit(0)
    if a.topic.strip().upper().startswith("DIAGNOSE"):
        scriptmod.diagnose()
        raise SystemExit(0)
    topic = a.topic.strip() or next_topic()
    release_override, notes = job_notes(topic)
    slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:60]
    today = str(date.today())
    work = config.WORK / slug
    work.mkdir(parents=True, exist_ok=True)
    outdir = config.OUTPUT / f"{today}-{slug}"
    outdir.mkdir(parents=True, exist_ok=True)

    sp = config.ROOT / "cache" / f"{slug}.json"  # committed, so a failed run does not redo the script
    sp.parent.mkdir(exist_ok=True)
    if sp.exists():
        s = json.loads(sp.read_text())
    else:
        s = scriptmod.make_script(topic, today, notes)
        sp.write_text(json.dumps(s, indent=2))
    (work / "script.json").write_text(json.dumps(s, indent=2))

    narration, words, total = voice.narrate(s, work)
    video = work / "video.mp4"
    video, thumb = assemble.build(s, work, narration, words, video)
    desc = description(s)

    # Shorts cut from the long video (yt-shorts rules)
    short_files = []
    try:
        from . import shorts
        for i, sh in enumerate(shorts.pick(s, words)):
            f, t = shorts.render(sh, video, work, i)
            short_files.append((sh, f, t))
    except Exception as e:
        print("  shorts skipped:", e)

    post_id, url, release = None, None, None
    short_urls = []
    if not a.no_upload and os.environ.get("UPLOAD", "true").lower() == "true":
        release = release_time(release_override)
        post_id, url = upload.upload(str(video), str(thumb), s["title"], desc, s.get("tags", []),
                                     scheduled_for=release.isoformat(timespec="minutes"))
        for i, (sh, f, t) in enumerate(short_files):
            when = (release + timedelta(days=1 + i)).replace(hour=15)  # 3 PM ET on the following days
            sdesc = f"{sh['title']}\n\nFull video on the channel: {s['title']}\n#shorts #money #usa"
            try:
                spid, surl = upload.upload(str(f), str(t), sh["title"][:95] + " #shorts", sdesc,
                                           s.get("tags", [])[:8], scheduled_for=when.isoformat(timespec="minutes"))
                short_urls.append((sh["title"], when, surl or spid))
            except Exception as e:
                print("  short upload failed:", e)
        mark_topic(topic, "scheduled", url or str(post_id))
    else:
        mark_topic(topic, "rendered", "")
    for i, (sh, f, t) in enumerate(short_files):
        (outdir / f"short{i}.jpg").write_bytes(t.read_bytes())

    # review file for the human check
    (outdir / "script.json").write_text(json.dumps({k: v for k, v in s.items() if k != "research"}, indent=2))
    (outdir / "research.md").write_text(s.get("research", ""))
    (outdir / "thumbnail.jpg").write_bytes(thumb.read_bytes())
    review = [f"# {s['title']}", "", f"- Topic: {topic}", f"- Length: {fmt(total)}",
              f"- Goes PUBLIC automatically at: {release:%a %d %b %Y, %I:%M %p} US Eastern" if release else "- Not uploaded",
              f"- YouTube: {url or 'appears in Studio as Scheduled'}", f"- Zernio post: {post_id}",
              "", "## Shorts", *[f"- {t} -> public {w:%a %d %b %I:%M %p} ET ({u})" for t, w, u in short_urls],
              "", "## Before it goes live", "- Watch the hook (first 30s) and spot-check numbers vs research.md",
              "- Don't like it? Delete it in YouTube Studio before the release time.",
              "", "## Title (best of 10, linted)", s["title"], "",
              *[f"- {c['score']}: {c['title']}" for c in s.get("title_candidates", [])],
              "", "## Target searches", *[f"- {q}" for q in s.get("search_queries", [])],
              "", "## Description", "```", desc, "```", "", "## Script"]
    for sec in s["sections"]:
        review += [f"### [{fmt(sec['start'])}] {sec['heading']}", sec["narration"], ""]
    (outdir / "REVIEW.md").write_text("\n".join(review))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write(f"## {s['title']}\n\nLength {fmt(total)}. Release: {release} ET. {url}\n\n"
                    f"Review file: output/{outdir.name}/REVIEW.md\n")
    print("DONE", s["title"], url)


if __name__ == "__main__":
    main()
