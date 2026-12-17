"""Maakt ontbrekende mp3's en bouwt de podcastfeed in site/."""
import html, os, pathlib, re, shutil, subprocess, sys
from datetime import datetime, timezone
from email.utils import format_datetime

VOICE = os.environ.get("VOICE", "nl_NL-ronnie-medium")
BASE = os.environ["BASE_URL"].rstrip("/")
KEEP = 52  # aantal afleveringen in de feed
ROOT = pathlib.Path(__file__).parent
SITE = ROOT / "site"

def parse(path):
    m = re.fullmatch(r"# (.+?)\n+## Script\n+(.+?)\n+## Bronnen\n+(.+)",
                     path.read_text(encoding="utf-8").strip(), re.S)
    if not m:
        sys.exit(f"{path.name}: verwacht '# titel', '## Script' en '## Bronnen'")
    return [x.strip() for x in m.groups()]

def make_audio(text, mp3):
    wav = mp3.with_suffix(".wav")
    subprocess.run([sys.executable, "-m", "piper", "-m", VOICE, "--data-dir",
                    str(ROOT / "voices"), "-f", str(wav)],
                   input=text, text=True, encoding="utf-8", check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav),
                    "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "44100",
                    "-b:a", "96k", str(mp3)], check=True)
    wav.unlink()

def seconds(mp3):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "format=duration", "-of", "csv=p=0", str(mp3)], text=True)
    return round(float(out))

def main():
    shutil.rmtree(SITE, ignore_errors=True)
    (SITE / "audio").mkdir(parents=True)
    (ROOT / "audio").mkdir(exist_ok=True)
    items = []
    for ep in sorted((ROOT / "episodes").glob("*.md"), reverse=True)[:KEEP]:
        date = datetime.strptime(ep.stem, "%Y-%m-%d").replace(hour=4, tzinfo=timezone.utc)
        title, script, notes = parse(ep)
        mp3 = ROOT / "audio" / f"{ep.stem}.mp3"
        if not mp3.exists():
            make_audio(script, mp3)
        shutil.copy(mp3, SITE / "audio")
        items.append(f"""<item><title>{html.escape(title)}</title>
<description>{html.escape(notes)}</description>
<guid isPermaLink="false">workday-{ep.stem}</guid>
<pubDate>{format_datetime(date)}</pubDate>
<enclosure url="{BASE}/audio/{mp3.name}" length="{mp3.stat().st_size}" type="audio/mpeg"/>
<itunes:duration>{seconds(mp3)}</itunes:duration></item>""")
    (SITE / "feed.xml").write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>
<title>Workday-update</title><link>{BASE}/</link><language>nl</language>
<description>Wekelijkse update over Workday, gemaakt met AI op basis van openbare bronnen. Geen publicatie van Workday.</description>
<itunes:block>Yes</itunes:block><itunes:explicit>false</itunes:explicit>
{chr(10).join(items)}
</channel></rss>
""", encoding="utf-8")
    (SITE / "index.html").write_text('<!DOCTYPE html><html lang="nl"><meta charset="utf-8">'
        '<meta name="robots" content="noindex"><title>Workday-update</title>'
        '<p><a href="feed.xml">Podcastfeed</a></p></html>', encoding="utf-8")

main()
