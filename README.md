# Odisha ILL & Telecom Tender Intelligence

A Docker-deployable, AI-assisted public tender discovery and screening application for Odisha. It stores tender leads in PostgreSQL, analyses public search results and linked PDFs, sends urgent email alerts for newly detected High-relevance leads, emails a daily Excel workbook at 08:30 Asia/Kolkata, and provides a password-protected web dashboard.

## What it does

- Searches public web-indexed tender information across Odisha eProcurement, Odisha Government tender listings, CPPP/eProcurement, GeM BidPlus, central eTender and organisation websites.
- Searches a broad telecom vocabulary (ILL, dedicated Internet, bandwidth, MPLS, WAN, OFC, OPGW, fibre, Wi-Fi, LAN, NOC, data-centre/DR connectivity, SIP, VSAT, etc.).
- Includes a growing organisation discovery strategy, not just a fixed organisation whitelist.
- Reads text PDFs linked directly in search results; uses Tesseract OCR for scanned PDFs where possible.
- Uses OpenAI Responses API structured output for extraction. If the API is unavailable, keyword fallback is clearly marked for manual review.
- Deduplicates on canonical source URL, tracks first/last seen and source runs, and exports Excel.
- Runs discovery every `DISCOVERY_INTERVAL_HOURS` (default 4); daily email report at 08:30 IST; urgent email on newly detected High relevance records.

## Important coverage limits

This is an opportunity discovery system, not an official procurement feed or guarantee of complete coverage. Odisha's NIC eProcurement public advanced search and active-tender search pages display CAPTCHA controls; the system deliberately does not solve/bypass CAPTCHA or authenticate as a bidder. It parses only publicly visible listing pages and uses search discovery for portal and organisation coverage. CPPP and GeM may also paginate, change markup, restrict downloads or expose results differently over time. Search engines can index late or omit tenders. Some PDF links are only discoverable after opening tender-detail pages, which may need a portal-specific permitted adapter. Review `Source activity` and always verify each tender on the issuer's portal, including corrigenda and deadline changes.

No bid submission, bidder login, DSC operation or automated purchase is performed.

## Prerequisites

- Linux VPS (Ubuntu 22.04/24.04 recommended), 2 vCPU / 4 GB RAM minimum; 4 vCPU / 8 GB for heavier OCR and crawling.
- Docker Engine and Docker Compose plugin.
- Domain name pointed to the VPS public IP; TCP ports 80 and 443 open.
- OpenAI API key and Tavily API key.
- SMTP mailbox and app password / SMTP credentials.

## Quick deployment

```bash
unzip odisha_tender_intel.zip
cd odisha_tender_intel
cp .env.example .env
nano .env
```

Set at least:

```env
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4.1-mini
TAVILY_API_KEY=...
DOMAIN=tenders.yourdomain.in
POSTGRES_PASSWORD=use-a-long-random-password
DATABASE_URL=postgresql+psycopg://tender:use-a-long-random-password@db:5432/tenders
APP_SECRET=use-a-long-random-secret
ADMIN_USER=your-admin-user
ADMIN_PASSWORD=use-a-unique-long-password
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-mailbox@gmail.com
SMTP_PASSWORD=your-mailbox-app-password
EMAIL_FROM=your-mailbox@gmail.com
EMAIL_TO=biswal.soumya@powergrid.in,recipient2@example.com
```

`EMAIL_TO` can be a comma-separated list. Configure SMTP provider policies to permit outbound mail. For Gmail, use an app password where available, not your account password.

Start the stack:

```bash
docker compose up -d --build
docker compose logs -f app
```

Open `https://tenders.yourdomain.in`. Browser will ask for HTTP Basic credentials from `ADMIN_USER` and `ADMIN_PASSWORD`.

Run first collection from dashboard using **Run collection now**. This may consume API credits. Default cap is 80 queries per run; increase `MAX_SEARCH_QUERIES_PER_RUN` gradually after monitoring costs and source quality.

## Operating configuration

| Setting | Default | Purpose |
|---|---:|---|
| `DISCOVERY_INTERVAL_HOURS` | 4 | Search interval; 24×7 worker schedule |
| `DAILY_REPORT_HOUR` | 8 | Daily report hour, IST |
| `DAILY_REPORT_MINUTE` | 30 | Daily report minute |
| `MAX_SEARCH_QUERIES_PER_RUN` | 80 | Search budget cap |
| `MAX_RESULTS_PER_QUERY` | 8 | Results per query |
| `MAX_AI_ANALYSES_PER_RUN` | 120 | Maximum AI document analyses per cycle (cost guardrail) |
| `MAX_DOCUMENT_MB` | 20 | PDF download size cap |
| `ENABLE_OCR` | true | OCR scanned PDFs if Tesseract installed |
| `EXTRA_SOURCE_URLS` | empty | Comma-separated public organisation sites to include in search discovery |

The default search query budget intentionally caps cost. The query list is broad, but a cap means not all generated queries run in every cycle. To cover the full generated query set, raise the cap and monitor Tavily usage. For reliable full coverage, implement source-specific API/RSS/export adapters wherever an authority provides an authorised feed.

## Security checklist before production

1. Replace all sample passwords and secrets. Do not commit `.env` to Git.
2. Use a dedicated SMTP account and API keys with least privilege.
3. Restrict dashboard access further using VPN, IP allowlisting or an identity-aware proxy if this is an internal corporate tool.
4. Keep Docker, OS and Python dependencies patched.
5. Back up PostgreSQL daily and test restore.
6. Set VPS firewall to expose only SSH (restricted), HTTP and HTTPS. PostgreSQL is not published to the host.
7. Do not upload confidential tender/bid information or internal corporate documents to third-party AI services without organisational approval.
8. For enterprise use, add SSO/RBAC, audit logs, secrets manager, malware scanning and a separate worker process before scaling beyond one instance.

## Backup / restore

Backup:

```bash
docker compose exec -T db pg_dump -U tender tenders > backup_$(date +%F).sql
```

Restore into an empty database:

```bash
cat backup_YYYY-MM-DD.sql | docker compose exec -T db psql -U tender -d tenders
```

## Logs and health

```bash
docker compose ps
docker compose logs --tail=200 app
curl -u "$ADMIN_USER:$ADMIN_PASSWORD" https://tenders.yourdomain.in/health
```

## Local development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# For local development, set DATABASE_URL=sqlite:///./data/tenders.db
uvicorn app.main:app --reload
```

## Extending source coverage

`app/sources.py` contains `PORTALS`, `ORG_SEEDS`, `KEYWORDS`, `build_queries()`, `parse_odisha_public_listing()` and `discover()`. Add a portal adapter only after checking its published terms, robots policy, available public export/API and request limits. Record source health in `source_runs`. Prefer official APIs, RSS feeds, downloadable public datasets or documented search interfaces over scraping. Never bypass CAPTCHA, login, rate limits or other technical controls.

## Data fields

Tender ID, title, organisation, buyer category, service, Odisha location, bandwidth, estimated value, EMD, published/closing/pre-bid dates, contract duration, AI relevance, recommendation, source URL, document URL, source excerpt, status, first/last seen and verification timestamp.

## Known next production hardening items

- Portal-specific CPPP/GeM/NIC adapters based on current permitted interfaces or authorised feeds.
- Follow tender-detail links and corrigenda to refresh status/deadlines.
- Multi-page PDF/document attachment discovery, ZIP/BOQ parsing and OCR language packs.
- Organisation registry crawler to discover new Odisha buyers and map parent departments.
- Separate worker queue and distributed scheduler for multi-instance deployment.
- Review workflow to mark qualified, rejected, bid/no-bid and assign account owners.
