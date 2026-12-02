"""Run: python -m amc.main [--topic "..."] [--no-upload]
Picks the next pending topic from topics.csv, makes the video, uploads it PRIVATE, writes a review file."""
import argparse
import csv
import json
import os
import re
from datetime import date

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
        s = scriptmod.make_script(topic, today)
        sp.write_text(json.dumps(s, indent=2))
    (work / "script.json").write_text(json.dumps(s, indent=2))

    narration, words, total = voice.narrate(s, work)
    video = work / "video.mp4"
    video, thumb = assemble.build(s, work, narration, words, video)
    desc = description(s)

    post_id, url = None, None
    if not a.no_upload and os.environ.get("UPLOAD", "true").lower() == "true":
        post_id, url = upload.upload(str(video), str(thumb), s["title"], desc, s.get("tags", []))
        mark_topic(topic, "uploaded-private", url or "")
    else:
        mark_topic(topic, "rendered", "")

    # review file for the human check
    (outdir / "script.json").write_text(json.dumps({k: v for k, v in s.items() if k != "research"}, indent=2))
    (outdir / "research.md").write_text(s.get("research", ""))
    (outdir / "thumbnail.jpg").write_bytes(thumb.read_bytes())
    review = [f"# {s['title']}", "", f"- Topic: {topic}", f"- Length: {fmt(total)}",
              f"- YouTube (PRIVATE until you approve): {url or 'not uploaded'}", f"- Zernio post: {post_id}",
              "", "## Before you click Public", "- Watch the hook (first 30s) and spot-check numbers vs research.md",
              "- Check thumbnail.jpg and the title", "- In YouTube Studio: Visibility -> Public (or Schedule)",
              "", "## Title", s["title"], "", "## Description", "```", desc, "```", "", "## Script"]
    for sec in s["sections"]:
        review += [f"### [{fmt(sec['start'])}] {sec['heading']}", sec["narration"], ""]
    (outdir / "REVIEW.md").write_text("\n".join(review))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write(f"## {s['title']}\n\nLength {fmt(total)}. YouTube (private): {url}\n\n"
                    f"Review file: output/{outdir.name}/REVIEW.md\n")
    print("DONE", s["title"], url)


if __name__ == "__main__":
    main()
