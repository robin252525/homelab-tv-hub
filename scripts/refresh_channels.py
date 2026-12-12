import os
import re
import json
import socket
import urllib.request
import concurrent.futures
from pathlib import Path

# Force IPv4 & strict socket timeout so dead IPv6 endpoints never stall probes
socket.setdefaulttimeout(5)
_orig_getaddrinfo = socket.getaddrinfo
def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)
socket.getaddrinfo = _ipv4_getaddrinfo

BASE = "https://iptv-org.github.io/iptv"
SOURCES = [
    ("PL",    "pl", f"{BASE}/countries/pl.m3u"),
    ("PL",    "pl", f"{BASE}/languages/pol.m3u"),
    ("NEWS",  "en", f"{BASE}/categories/news.m3u"),
    ("MOVIE", "en", f"{BASE}/categories/movies.m3u"),
    ("DOC",   "en", f"{BASE}/categories/documentary.m3u"),
    ("DOC",   "en", f"{BASE}/categories/science.m3u"),
    ("SPORT", "en", f"{BASE}/categories/sports.m3u"),
    ("MUSIC", "en", f"{BASE}/categories/music.m3u"),
    ("INTL",  "de", f"{BASE}/languages/deu.m3u"),
    ("INTL",  "fr", f"{BASE}/languages/fra.m3u"),
    ("INTL",  "es", f"{BASE}/languages/spa.m3u"),
    ("INTL",  "uk", f"{BASE}/languages/ukr.m3u"),
]

IP_RE = re.compile(r"^https?://\d+\.\d+\.\d+\.\d+")
ABC_DUP_RE = re.compile(r"abc news live ([2-9]|10)\b", re.I)

GOOD_GLOBAL_KEYWORDS = {
    "NEWS": ["euronews", "dw ", "france 24", "al jazeera", "bloomberg", "reuters", "sky news", "cnbc", "abc news", "cbs news", "nbc news", "nhk world", "trt world", "cna", "bbc", "wion", "i24", "arirang", "cheddar", "scripps", "fox weather", "weather", "africanews"],
    "MOVIE": ["rakuten", "pluto", "film", "movie", "cinema", "action", "thriller", "sci-fi", "scifi", "comedy", "classic", "horror", "western", "drama", "amc", "miramax", "lionsgate", "sony", "paramount", "shout", "plex", "samsung"],
    "DOC": ["doc", "history", "nature", "wild", "earth", "travel", "geo", "planet", "crime", "smithsonian", "curiosity", "discovery", "bbc", "nova", "arte", "pbs", "love nature", "real stories", "timeline", "waterbear", "nasa", "space", "science"],
    "SPORT": ["red bull", "fifa", "pfl", "mma", "ufc", "boxing", "tennis", "golf", "racer", "motorsport", "racing", "extreme", "surf", "ski", "snow", "bike", "cycling", "fuel tv", "sport", "esport", "poker", "billiard", "snooker", "nba", "nfl", "nhl", "mlb", "olympic", "f1", "wrc", "glory", "kickboxing", "wrestling"],
    "MUSIC": ["4 fun", "4fun", "eska", "polo", "mtv", "vh1", "vevo", "trace", "stingray", "deluxe", "clubbing", "rock", "jazz", "classic", "chill", "lounge", "hits", "pop", "dance", "hip hop", "retro", "80s", "90s", "music", "concert", "qello", "mezzo"],
    "INTL": ["news", "tv", "hd", "arte", "dw", "ard", "zdf", "welt", "ntv", "euronews", "france", "bfm", "rtve", "24h", "telemundo", "espreso", "suspilne", "1+1", "ictv", "unian", "freedom", "film", "sport", "music", "doc", "pluto", "rakuten"],
}
SKIP_WORDS_EN = ["geo-blocked", "not 24/7", "vertical", "mongolia", "albania", "tacna", "arabia", "russian", "hindi", "urdu", "bengali", "tamil", "telugu", "persian", "farsi", "arabic", "chinese", "korean", "vietnamese", "thai", "indonesian", "malay", "asianet", "asharq", "china travel"]

LANG_NORM = {
    "pol": "pl", "pl": "pl", "polish": "pl", "pl-pl": "pl",
    "eng": "en", "en": "en", "english": "en", "en-us": "en", "en-gb": "en",
    "deu": "de", "ger": "de", "de": "de", "german": "de", "de-de": "de",
    "fra": "fr", "fre": "fr", "fr": "fr", "french": "fr", "fr-fr": "fr",
    "spa": "es", "es": "es", "spanish": "es", "es-es": "es",
    "ukr": "uk", "uk": "uk", "ukrainian": "uk", "uk-ua": "uk",
    "ita": "it", "it": "it", "por": "pt", "pt": "pt", "jpn": "ja", "ja": "ja",
}

def norm_lang(raw):
    if not raw:
        return ""
    k = raw.strip().lower().split("_")[0]
    if k in LANG_NORM:
        return LANG_NORM[k]
    base = k.split("-")[0]
    return LANG_NORM.get(base, base if len(base) == 2 else "")

def guess_lang_from_name(name, default_lang):
    nl = name.lower()
    if any(w in nl for w in ["poland", "polsat", "polski", "tvp", "puls", "telewizja", "kujawy", "luban", "zary", "bialogard", "echo24", "4 fun", "sfera tv", "ewtn poland", "euronews (720p)"]):
        return "pl"
    if any(w in nl for w in ["german", "deutsch", "ard ", "zdf ", "welt ", "deluxe"]):
        return "de"
    if any(w in nl for w in ["french", "français", "france 24 (f", "bfm"]):
        return "fr"
    if any(w in nl for w in ["spanish", "espanol", "español", "rtve", "telemundo", "crimen"]):
        return "es"
    if any(w in nl for w in ["ukrain", "espreso", "suspilne", "unian", "ictv"]):
        return "uk"
    return default_lang or "en"

def parse_hls_tracks(body, fallback_lang):
    audio_langs = []
    sub_langs = []
    has_subs = False
    for line in body.splitlines():
        if line.startswith("#EXT-X-MEDIA:"):
            m_type = re.search(r"TYPE=([A-Z-]+)", line)
            m_lang = re.search(r'LANGUAGE="([^"]+)"', line)
            if not m_type:
                continue
            t = m_type.group(1)
            l = norm_lang(m_lang.group(1)) if m_lang else ""
            if t == "AUDIO":
                if l and l not in audio_langs:
                    audio_langs.append(l)
            elif t in ("SUBTITLES", "CLOSED-CAPTIONS"):
                has_subs = True
                if l and l not in sub_langs:
                    sub_langs.append(l)
        elif "CLOSED-CAPTIONS=" in line and 'CLOSED-CAPTIONS=NONE' not in line:
            has_subs = True
    if not audio_langs and fallback_lang:
        audio_langs.append(fallback_lang)
    primary = audio_langs[0] if audio_langs else fallback_lang
    return primary, audio_langs, has_subs, sub_langs

def fetch_text(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read().decode("utf-8", errors="ignore")
    except Exception as e:
        print(f"WARN fetch {url}: {e}", flush=True)
        return ""

def parse_m3u(text, default_cat, default_lang):
    items = []
    name = logo = grp = ""
    for line in text.splitlines():
        if line.startswith("#EXTINF:"):
            parts = line.rsplit(",", 1)
            name = parts[1].strip() if len(parts) > 1 else ""
            m_l = re.search(r'tvg-logo="([^"]*)"', line)
            logo = m_l.group(1) if m_l else ""
            m_g = re.search(r'group-title="([^"]*)"', line)
            grp = m_g.group(1) if m_g else default_cat
        elif line.startswith("http") and ".m3u8" in line:
            u = line.strip()
            if name and not IP_RE.match(u):
                cat = default_cat
                if cat == "INTL":
                    gl = grp.lower()
                    if "news" in gl: cat = "NEWS"
                    elif "movie" in gl: cat = "MOVIE"
                    elif "doc" in gl or "sci" in gl: cat = "DOC"
                    elif "sport" in gl: cat = "SPORT"
                    elif "music" in gl: cat = "MUSIC"
                    else: cat = "NEWS"
                lang = guess_lang_from_name(name, default_lang)
                items.append({
                    "cat": cat,
                    "src_bucket": f"{default_cat}_{default_lang}" if default_cat == "INTL" else default_cat,
                    "name": name,
                    "group": grp,
                    "logo": logo,
                    "url": u,
                    "lang": lang,
                })
            name = ""
    return items

limits = {
    "PL": 140,
    "NEWS": 55,
    "MOVIE": 55,
    "DOC": 55,
    "SPORT": 55,
    "MUSIC": 55,
    "INTL_de": 30,
    "INTL_fr": 30,
    "INTL_es": 30,
    "INTL_uk": 30,
}
by_bucket = {k: [] for k in limits}
seen_urls = set()

for cat, dlang, url in SOURCES:
    txt = fetch_text(url)
    for item in parse_m3u(txt, cat, dlang):
        if item["url"] in seen_urls:
            continue
        nl = item["name"].lower()
        if ABC_DUP_RE.search(nl):
            continue
        bucket = item["src_bucket"]
        if cat != "PL":
            if cat != "INTL":
                if any(sw in nl for sw in SKIP_WORDS_EN):
                    continue
                if sum(1 for ch in item["name"] if ord(ch) > 127) > 3:
                    continue
            else:
                if "geo-blocked" in nl or "not 24/7" in nl or "vertical" in nl:
                    continue
            kws = GOOD_GLOBAL_KEYWORDS.get(cat, [])
            if kws and not any(kw in nl for kw in kws):
                continue
        if len(by_bucket[bucket]) >= limits[bucket]:
            continue
        seen_urls.add(item["url"])
        by_bucket[bucket].append(item)

def probe(c):
    try:
        req = urllib.request.Request(c["url"], headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0.0.0 Safari/537.36"})
        with urllib.request.urlopen(req, timeout=5) as r:
            body = r.read(8192).decode("utf-8", errors="ignore")
            if r.status == 200 and "#EXTM3U" in body:
                primary, audio_langs, has_subs, sub_langs = parse_hls_tracks(body, c["lang"])
                return {
                    "cat": c["cat"],
                    "name": c["name"],
                    "group": c["group"],
                    "logo": c["logo"],
                    "url": c["url"],
                    "lang": primary,
                    "audioLangs": audio_langs,
                    "hasSubs": has_subs,
                    "subLangs": sub_langs,
                }
    except Exception:
        pass
    return None

final = []
seen_names = set()
for bucket in ["PL", "NEWS", "MOVIE", "DOC", "SPORT", "MUSIC", "INTL_de", "INTL_fr", "INTL_es", "INTL_uk"]:
    cands = by_bucket[bucket]
    if not cands:
        continue
    ex = concurrent.futures.ThreadPoolExecutor(max_workers=40)
    futs = {ex.submit(probe, c): c for c in cands}
    done, _ = concurrent.futures.wait(futs, timeout=16)
    ok_urls = {}
    for f in done:
        try:
            res = f.result()
            if res:
                ok_urls[res["url"]] = res
        except Exception:
            pass
    ex.shutdown(wait=False, cancel_futures=True)
    added = 0
    for c in cands:
        hit = ok_urls.get(c["url"])
        if not hit:
            continue
        key = re.sub(r"\s*\([^)]*\)|\s*\[[^\]]*\]", "", hit["name"]).strip().lower()
        if (hit["cat"], key) in seen_names:
            continue
        seen_names.add((hit["cat"], key))
        final.append(hit)
        added += 1
    print(f"BUCKET {bucket:8}: {added:3} OK (from {len(cands)})", flush=True)

out = Path(os.environ.get("OUTPUT_PATH", str(Path(__file__).resolve().parent.parent / "playlists" / "official_channels.json")))
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(final, ensure_ascii=False, indent=2), encoding="utf-8")

by_lang = {}
subs_cnt = 0
for c in final:
    by_lang[c["lang"]] = by_lang.get(c["lang"], 0) + 1
    if c.get("hasSubs"):
        subs_cnt += 1
print(f"VERIFIED TOTAL: {len(final)} | BY LANG: {by_lang} | WITH SUBTITLES/CC: {subs_cnt}", flush=True)
