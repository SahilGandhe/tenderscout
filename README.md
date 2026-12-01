# TenderScout

Finds Indian government **IT/software tenders** worth bidding on, so small IT
companies stop missing them. Free to run, pure Python 3 standard library.

**Data sources (public, no login, no API key):**
- CPPP "latest active tenders" feed - `eprocure.gov.in`
- GeM bids, via the feed CPPP itself publishes (`gemdata`) - direct GeM
  (`bidplus.gem.gov.in`) blocks connections from outside India

## Run it

```bash
python3 scraper.py                 # fetch latest 5 pages of each feed (~50+ tenders)
python3 scraper.py --max-pages 20  # deeper sweep
python3 test_scraper.py            # offline tests, no internet needed
```

Output:
- `data/tenders.json` - every tender seen (deduped by official tender id)
- `data/digest.txt` - only the **new IT/software** tenders, ready to copy into
  an email or Telegram message

The digest is **link-first by design**. Each entry is: the tender title, our
own short relevance note (which IT keywords matched), the official portal
link, and the closing date. We never copy or republish tender descriptions,
portal HTML, or tender documents - bidders always read and bid on the
official portal.

## Important: where it can run

NIC portals (eprocure.gov.in) block many foreign cloud IPs. Run it from your
own machine in India - that always works. The GitHub Actions workflow
(`.github/workflows/scrape.yml`) is included but may be geo-blocked; test it
once, and if the fetch fails, keep running locally (1 minute a day).

## Fair-use rules (built in - do not remove)

- Runs fetch few pages, 1.5s apart, with an identifying User-Agent
- 1-2 runs per day maximum
- Always link back to the official portal; never republish tender PDFs
- We link to public records; bidding always happens on the official portal

## Roadmap (matches the pilot plan)

- [x] Step 1: scraper + IT filter + digest (this)
- [ ] Step 2: landing page (`landing/index.html`) + 10-20 free pilot users,
      digest sent manually for 2 weeks
- [ ] Step 3: AI summary + eligibility matching (free-tier Gemini/Groq)
- [ ] Step 4: Telegram bot delivery (free) + paid plan via Razorpay links
