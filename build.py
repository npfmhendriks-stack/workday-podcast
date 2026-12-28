"""Maakt ontbrekende mp3's en bouwt de podcastfeed in site/."""
import hashlib, html, os, pathlib, re, shutil, subprocess, sys, urllib.request
from datetime import datetime, timezone
from email.utils import format_datetime

VOICE = os.environ.get("VOICE", "nl_NL-ronnie-medium")
BASE = os.environ["BASE_URL"].rstrip("/")
KEEP = 52  # aantal afleveringen in de feed
ROOT = pathlib.Path(__file__).parent
SITE = ROOT / "site"

# Alleen voor de stem: de tekst en notities houden de gewone spelling.
# Links het woord, rechts de klanken (IPA). Langste woorden gaan voor.
UITSPRAAK = {
    "Workday": "ʋˈɵrkdeː", "Sana": "sˈaːnaː", "headless": "hˈɛtlɛs",
    "Extend": "ɛkstˈɛnt", "Orchestrate": "ˈɔrkəstreːt",
    "agents": "ˈeːdʒənts", "agent": "ˈeːdʒənt",
    "API's": "aːpeːˈis", "API": "aːpeːˈi", "AI": "eːˈɑj", "cv's": "seːvˈeːs",
    "Aneel": "ɑnˈil", "Bhusri": "bˈusri", "Barclays": "bˈɑrkleːs",
    "Flex Credits": "flˈɛks krˈɛdɪts", "Pleasanton Weekly": "plˈɛzəntən ʋˈikli",
    "Candidate Skills Match": "kˈɛndideːt skˈɪls mˈɛtʃ",
    "HiredScore": "hˈɑjərt skˈoːr",
}
_WOORDEN = re.compile(r"(?<!\w)(" + "|".join(
    re.escape(w) for w in sorted(UITSPRAAK, key=len, reverse=True)) + r")(?!\w)([.,:;?!]?)")

def spoken(text):
    # Een zin per regel en leestekens binnen het blok: Piper slikt anders
    # de pauze na een vastgelegd woord in.
    text = re.sub(r"(?<=[.?!])\s+", "\n", text.replace("\u2019", "'"))
    return _WOORDEN.sub(lambda m: f"[[ {UITSPRAAK[m[1]]}{m[2]} ]]", text)

AUDIO_HOST = "https://elevenlabsusercontent.com/"

def recorded_audio(stem):
    """Kant-en-klare opname: episodes/<datum>.url bevat een tijdelijke link."""
    link = ROOT / "episodes" / f"{stem}.url"
    if not link.exists():
        return None
    url = link.read_text(encoding="utf-8").strip()
    digest = hashlib.sha256(url.split("?")[0].encode()).hexdigest()[:8]
    mp3 = ROOT / "audio" / f"{stem}-emma-{digest}.mp3"
    if mp3.exists():
        return mp3
    raw = mp3.with_suffix(".download")
    try:
        if not url.startswith(AUDIO_HOST):
            raise ValueError("onverwacht adres")
        with urllib.request.urlopen(url, timeout=60) as r:
            raw.write_bytes(r.read())
        normalize(raw, mp3)
    except Exception as e:
        print(f"::warning::{stem}: opname niet opgehaald ({e}), Piper gebruikt")
        mp3.unlink(missing_ok=True)
        return None
    finally:
        raw.unlink(missing_ok=True)
    for p in (ROOT / "audio").glob(f"{stem}-*.mp3"):
        if p != mp3:
            p.unlink()
    return mp3

def audio_file(stem, script, newest):
    """Nieuwste aflevering opnieuw maken als tekst, stem of uitspraak wijzigt."""
    if recorded := recorded_audio(stem):
        return recorded
    text = spoken(script)
    digest = hashlib.sha256(f"{VOICE}\n{text}".encode()).hexdigest()[:8]
    mp3 = ROOT / "audio" / f"{stem}-{digest}.mp3"
    old = [p for p in sorted((ROOT / "audio").glob(f"{stem}*.mp3")) if p != mp3]
    if mp3.exists():
        return mp3
    if old and not newest:
        return old[-1]
    make_audio(text, mp3)
    for p in old:
        p.unlink()
    return mp3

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
    normalize(wav, mp3)
    wav.unlink()

def normalize(source, mp3):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(source),
                    "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "44100",
                    "-b:a", "96k", str(mp3)], check=True)

def seconds(mp3):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "format=duration", "-of", "csv=p=0", str(mp3)], text=True)
    return round(float(out))

def main():
    shutil.rmtree(SITE, ignore_errors=True)
    (SITE / "audio").mkdir(parents=True)
    (ROOT / "audio").mkdir(exist_ok=True)
    items = []
    episodes = sorted((ROOT / "episodes").glob("*.md"), reverse=True)[:KEEP]
    for ep in episodes:
        date = datetime.strptime(ep.stem, "%Y-%m-%d").replace(hour=4, tzinfo=timezone.utc)
        title, script, notes = parse(ep)
        mp3 = audio_file(ep.stem, script, ep == episodes[0])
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
<description>Wekelijkse update over Workday, gemaakt met AI op basis van openbare bronnen. Geen publicatie van Workday. Stem deels van ElevenLabs (elevenlabs.io).</description>
<itunes:block>Yes</itunes:block><itunes:explicit>false</itunes:explicit>
{chr(10).join(items)}
</channel></rss>
""", encoding="utf-8")
    (SITE / "index.html").write_text('<!DOCTYPE html><html lang="nl"><meta charset="utf-8">'
        '<meta name="robots" content="noindex"><title>Workday-update</title>'
        '<p><a href="feed.xml">Podcastfeed</a></p></html>', encoding="utf-8")

main()
