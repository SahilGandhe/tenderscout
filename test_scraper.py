#!/usr/bin/env python3
"""Offline tests for TenderScout. Run: python3 test_scraper.py
Uses a synthetic CPPP-style fixture (tests/fixtures/cppp-page.html - same
markup shape, all data invented) plus a synthetic IT row. No internet needed.
Portal pages are never saved into this repo."""

import base64
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scraper

FIXTURE = Path(__file__).resolve().parent / "tests" / "fixtures" / "cppp-page.html"


def b64(s):
    return base64.b64encode(s.encode()).decode()


def fake_cell(title, ref, tid):
    url = f"https://eprocure.gov.in/x?p={b64('a')}A13h1{b64(tid)}"
    return f'<td><a href="{url}">{title}</a>/{ref}/{tid}</td>'


def make_row(title, ref, tid, org, closing="15-Jan-2027 05:00 PM"):
    return (
        "<tr><td>1.</td><td>01-Dec-2026 10:00 AM</td>"
        f"<td>{closing}</td><td>15-Jan-2027 05:30 PM</td>"
        f"{fake_cell(title, ref, tid)}<td>{org}</td><td>--</td></tr>"
    )


def check(name, cond):
    print(("PASS" if cond else "FAIL"), "-", name)
    if not cond:
        check.failed += 1


check.failed = 0

# 1. Synthetic CPPP-style fixture parses
rows, skipped = scraper.parse_page(FIXTURE.read_text(encoding="utf-8", errors="replace"), "cppp")
check("fixture yields tender rows", len(rows) >= 5)
check("every row has id, title, org, dates",
      all(t["id"] and t["title"] and t["organisation"] and t["closing_at"] for t in rows))

# 2. IST date parsing
check("IST date", scraper.parse_ist_date("16-Jul-2026 03:00 PM") == "2026-07-16T15:00:00+05:30")
check("bad date returns None", scraper.parse_ist_date("soon") is None)

# 3. Tender id from A13h1 base64 URL
url = f"https://eprocure.gov.in/x?p={b64('noise')}A13h1{b64('2026_ABC_12345')}"
check("tender id decoded from URL", scraper.tender_id_from_url(url) == "2026_ABC_12345")

# 4. IT filter: catches software work
it_html = make_row("Development and maintenance of web portal for transport department",
                   "IT/2026/01", "2026_TD_999", "Transport Department")
rows, _ = scraper.parse_page(it_html, "test")
check("IT tender detected", len(rows) == 1 and rows[0]["is_it"] is True)

# 5. IT filter: rejects pure hardware supply
hw_html = make_row("Supply of laptop and printer for district office",
                   "HW/2026/02", "2026_DO_111", "District Office")
rows, _ = scraper.parse_page(hw_html, "test")
check("hardware supply excluded", len(rows) == 1 and rows[0]["is_it"] is False)

# 6. Non-IT work ignored
civil_html = make_row("Construction of boundary wall and repair of road",
                      "CW/2026/03", "2026_CPWD_7", "CPWD")
rows, _ = scraper.parse_page(civil_html, "test")
check("civil work not flagged IT", len(rows) == 1 and rows[0]["is_it"] is False)

# 7. Commented-out <td> does not shift columns
commented = it_html.replace("<td>1.</td>", "<td>1.</td><!-- <td>junk</td> -->")
rows, _ = scraper.parse_page(commented, "test")
check("HTML comments stripped before parsing", len(rows) == 1 and rows[0]["organisation"] == "Transport Department")

# 8. End-to-end with --fixture writes digest without internet
with tempfile.TemporaryDirectory() as tmp:
    orig_db, orig_digest = scraper.DB_PATH, scraper.DIGEST_PATH
    scraper.DB_PATH = Path(tmp) / "tenders.json"
    scraper.DIGEST_PATH = Path(tmp) / "digest.txt"
    scraper.run(fixture=str(FIXTURE))
    check("db file written", scraper.DB_PATH.exists())
    check("digest written", scraper.DIGEST_PATH.exists() and "digest" in scraper.DIGEST_PATH.read_text())
    scraper.DB_PATH, scraper.DIGEST_PATH = orig_db, orig_digest

print()
print("ALL PASS" if check.failed == 0 else f"{check.failed} FAILURES")
sys.exit(1 if check.failed else 0)
