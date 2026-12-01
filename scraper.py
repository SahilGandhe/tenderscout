#!/usr/bin/env python3
"""
TenderScout - finds IT/software tenders on India's public procurement portals.

What it does:
  1. Fetches the newest pages of the CPPP "latest active tenders" feed
     (eprocure.gov.in) and the GeM-bids feed that CPPP mirrors.
  2. Parses each row: title, organisation, ref no, published/closing dates.
  3. Keeps only IT/software/services tenders (see IT_INCLUDE / IT_EXCLUDE).
  4. Dedupes against data/tenders.json and appends only new tenders.
  5. Writes a plain-text digest of new IT tenders to data/digest.txt.

Why these URLs:
  - Direct GeM (bidplus.gem.gov.in) refuses connections from outside India,
    so we use the GeM feed that CPPP itself publishes (gemdata).
  - Keyword search on the portals is captcha-gated; the public "latest
    tenders" listing is not.

Fair-use rules (do not remove):
  - Run at most 1-2 times a day. Fetch few pages (default 5 = ~50 tenders).
  - Identifying User-Agent. ~1.5s pause between pages.
  - Always link back to the official portal. Never republish tender PDFs.

Pure Python 3 standard library - no pip install needed.
"""

import base64
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "tenders.json"
DIGEST_PATH = DATA_DIR / "digest.txt"

CPPP_LATEST = "https://eprocure.gov.in/cppp/latestactivetendersnew/cpppdata"
CPPP_GEM_FEED = "https://eprocure.gov.in/cppp/latestactivetendersnew/gemdata"

USER_AGENT = "TenderScout/0.1 (tender alert prototype; contact: sahil.gandhe1996@gmail.com)"
PAGE_DELAY_SECONDS = 1.5
REQUEST_TIMEOUT = 30
IST = timezone(timedelta(hours=5, minutes=30))

# --- IT/software filter -----------------------------------------------------
# First, a tender title must match IT_INCLUDE...
IT_INCLUDE = re.compile(
    r"\b(software|website|web\s?portal|portal development|mobile app|android|ios app|"
    r"app(lication)? development|erp|sap|crm|e-?governance|digitization|digitisation|"
    r"cloud|data\s?cent(re|er)|cyber\s?security|it\s?services|it\s?infrastructure|"
    r"api|ai\b|machine learning|amc of (software|computers|it)|computerisation|"
    r"computerization|hiring of (software|it)|manpower for (software|it))\b",
    re.IGNORECASE,
)
# ...and must NOT match IT_EXCLUDE (pure hardware/goods supply is not our niche).
IT_EXCLUDE = re.compile(
    r"\b(laptop|desktop|printer|scanner|toner|cartridge|photocopier|ups\b|"
    r"supply of (computer|hardware|laptop|desktop)|cctv camera(?!.*software))\b",
    re.IGNORECASE,
)

MONTHS = {
    "jan": "01", "feb": "02", "mar": "03", "apr": "04", "may": "05", "jun": "06",
    "jul": "07", "aug": "08", "sep": "09", "oct": "10", "nov": "11", "dec": "12",
}


def parse_ist_date(raw):
    """'16-Jul-2026 03:00 PM' -> '2026-07-16T15:00:00+05:30'; None if unparseable."""
    m = re.match(r"^\s*(\d{1,2})-([A-Za-z]{3})-(\d{4})\s+(\d{1,2}):(\d{2})\s*(AM|PM)\s*$", raw, re.I)
    if not m:
        return None
    d, mon, y, hh, mm, ap = m.groups()
    month = MONTHS.get(mon.lower())
    if not month:
        return None
    hour = int(hh) % 12 + (12 if ap.upper() == "PM" else 0)
    return f"{y}-{month}-{int(d):02d}T{hour:02d}:{mm}:00+05:30"


def strip_tags(s):
    return re.sub(r"<[^>]+>", "", s)


def decode_entities(s):
    return (
        s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
        .replace("&quot;", '"').replace("&#039;", "'").replace("&#39;", "'")
        .replace("&nbsp;", " ")
    )


def tender_id_from_url(url):
    """CPPP detail URLs carry base64 segments delimited by 'A13h1';
    the LAST segment is the canonical tender id (stable dedupe key)."""
    segs = url.split("A13h1")[1:]
    if not segs:
        return None
    try:
        raw = base64.b64decode(segs[-1]).decode("utf-8", errors="replace")
        tid = re.sub(r"[^\x20-\x7E]", "", raw).strip()
        return tid or None
    except Exception:
        return None


def parse_page(html, source_feed):
    """Parse one CPPP 'latest active tenders' page.

    Row shape (7 cells): Sl.No | e-Published | Closing | Opening |
    <a href=DETAIL>TITLE</a>/REF/ID | Organisation | Corrigendum.
    Gotcha: rows contain commented-out <td>s - strip HTML comments first.
    Returns (tenders, skipped_count).
    """
    html = re.sub(r"<!--[\s\S]*?-->", "", html)
    tenders, skipped = [], 0
    for row in re.split(r"<tr[^>]*>", html)[1:]:
        cells = [m.strip() for m in re.findall(r"<td[^>]*>([\s\S]*?)</td>", row)]
        if len(cells) < 7:
            continue  # header/footer fragment
        link = re.search(r'<a href="([^"]+)"[^>]*>([\s\S]*?)</a>([^<]*)', cells[4])
        published_at = parse_ist_date(strip_tags(cells[1]))
        closing_at = parse_ist_date(strip_tags(cells[2]))
        if not link or not published_at or not closing_at:
            skipped += 1
            continue
        source_url, raw_title, rest = link.groups()
        tid = tender_id_from_url(source_url)
        title = re.sub(r"\s+", " ", decode_entities(strip_tags(raw_title))).strip()
        org = re.sub(r"\s+", " ", decode_entities(strip_tags(cells[5]))).strip()
        if not tid or not title or not org:
            skipped += 1
            continue
        ref = re.sub(r"/[^/]*$", "", decode_entities(rest.strip().lstrip("/"))).strip()
        tenders.append({
            "id": tid,
            "title": title,
            "ref_no": ref,
            "organisation": org,
            "published_at": published_at,
            "closing_at": closing_at,
            "opening_at": parse_ist_date(strip_tags(cells[3])),
            "source_url": source_url,
            "feed": source_feed,
            "has_corrigendum": strip_tags(cells[6]).strip() != "--",
            "is_it": bool(IT_INCLUDE.search(title) and not IT_EXCLUDE.search(title)),
        })
    return tenders, skipped


def fetch_page(base, page):
    url = base if page == 1 else f"{base}?page={page}"
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept-Language": "en-IN",  # GePNIC portals return HTTP 500 on 'Accept-Language: *'
    })
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as res:
        return res.read().decode("utf-8", errors="replace")


def load_db():
    if DB_PATH.exists():
        return json.loads(DB_PATH.read_text(encoding="utf-8"))
    return []


def save_db(rows):
    DATA_DIR.mkdir(exist_ok=True)
    DB_PATH.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")


def relevance_note(title):
    """Our own one-line relevance note: which IT keywords matched.
    This is TenderScout's text, not portal content. Eligibility itself is
    always verified in the official tender document on the portal."""
    hits = sorted({m.group(0).lower() for m in IT_INCLUDE.finditer(title)})
    if not hits:
        return "Matched the IT/software filter."
    return ("Matched IT keyword(s): " + ", ".join(hits)
            + ". Verify eligibility in the official tender document.")


def write_digest(new_it):
    now = datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST")
    # Link-first by design: title + our own note + official link + last date.
    # Never copy tender descriptions, HTML or documents from the portal.
    lines = [f"TenderScout digest - {now}", f"{len(new_it)} new IT/software tenders", ""]
    for t in new_it:
        lines += [
            f"* {t['title']}",
            f"  Note: {relevance_note(t['title'])}",
            f"  Link: {t['source_url']}",
            f"  Closing: {t['closing_at']}",
            f"  Buyer: {t['organisation']} | Ref: {t['ref_no'] or '-'}",
            "",
        ]
    DIGEST_PATH.write_text("\n".join(lines), encoding="utf-8")
    return "\n".join(lines)


def run(max_pages=5, fixture=None):
    feeds = [(CPPP_LATEST, "cppp"), (CPPP_GEM_FEED, "gem")]
    all_rows, total_skipped = [], 0
    if fixture:
        rows, skipped = parse_page(Path(fixture).read_text(encoding="utf-8", errors="replace"), "fixture")
        all_rows, total_skipped = rows, skipped
    else:
        for base, feed_name in feeds:
            for page in range(1, max_pages + 1):
                try:
                    html = fetch_page(base, page)
                except Exception as e:
                    print(f"  WARN: {feed_name} page {page} failed: {e}", file=sys.stderr)
                    break  # do not hammer a struggling portal
                rows, skipped = parse_page(html, feed_name)
                all_rows.extend(rows)
                total_skipped += skipped
                if page == 1 and not rows:
                    print(f"  WARN: {feed_name} page 1 parsed 0 rows - markup may have changed", file=sys.stderr)
                time.sleep(PAGE_DELAY_SECONDS)

    db = load_db()
    known = {t["id"] for t in db}
    new_rows = [t for t in all_rows if t["id"] not in known]
    new_it = [t for t in new_rows if t["is_it"]]
    if new_rows:
        save_db(db + new_rows)
    digest = write_digest(new_it)
    print(f"Fetched {len(all_rows)} rows ({total_skipped} skipped), "
          f"{len(new_rows)} new, {len(new_it)} new IT/software.")
    print(digest)


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="TenderScout: IT tender finder (CPPP + GeM feed)")
    p.add_argument("--max-pages", type=int, default=5, help="pages per feed (10 tenders/page)")
    p.add_argument("--fixture", help="parse a saved HTML page instead of fetching live (offline test)")
    args = p.parse_args()
    run(max_pages=args.max_pages, fixture=args.fixture)
