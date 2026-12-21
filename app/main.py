import os, csv, io, smtplib, secrets, logging, re
from datetime import datetime, timezone, date
from zoneinfo import ZoneInfo
from dateutil import parser as date_parser
from email.message import EmailMessage
from typing import Optional
import requests
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy import create_engine, String, Text, DateTime, Integer, select, desc, text as sql_text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from apscheduler.schedulers.background import BackgroundScheduler

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("tender-intel")
app = FastAPI(title="Odisha ILL & Telecom Tender Intelligence", version="1.0.0")
security = HTTPBasic()

def database_url():
    url = os.getenv("DATABASE_URL", "sqlite:////srv/app/data/tenders.db")
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://") and "+" not in url.split("://")[0]:
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url

DB_URL = database_url()
connect_args = {"check_same_thread": False} if DB_URL.startswith("sqlite") else {}
engine = create_engine(DB_URL, connect_args=connect_args, pool_pre_ping=True)
Session = sessionmaker(bind=engine, expire_on_commit=False)

class Base(DeclarativeBase): pass
class Tender(Base):
    __tablename__ = "tenders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(1000), index=True)
    organization: Mapped[str] = mapped_column(String(500), default="Unknown")
    location: Mapped[str] = mapped_column(String(300), default="Odisha")
    published: Mapped[str] = mapped_column(String(100), default="")
    deadline: Mapped[str] = mapped_column(String(100), default="")
    url: Mapped[str] = mapped_column(String(2000), unique=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(100), default="Telecom")
    relevance: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(100), default="Web discovery")
    status: Mapped[str] = mapped_column(String(20), default="inactive", index=True)
    status_updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

Base.metadata.create_all(engine)

def migrate_tender_status_schema():
    columns = {column["name"] for column in __import__("sqlalchemy").inspect(engine).get_columns("tenders")}
    with engine.begin() as conn:
        if "status" not in columns:
            conn.execute(sql_text("ALTER TABLE tenders ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'inactive'"))
        if "status_updated_at" not in columns:
            conn.execute(sql_text("ALTER TABLE tenders ADD COLUMN status_updated_at TIMESTAMP"))

migrate_tender_status_schema()

KEYWORDS = {
 "ILL": ["internet leased line", "ill", "leased line", "bandwidth", "100 mbps", "200 mbps", "300 mbps"],
 "WAN/MPLS": ["mpls", "wan", "sd-wan", "vpn", "network connectivity"],
 "OFC/OPGW": ["ofc", "optical fibre", "optical fiber", "opgw", "fiber cable", "fibre cable", "dark fiber", "duct"],
 "Telecom": ["telecom", "lan", "wifi", "wi-fi", "router", "switch", "sip trunk", "voip", "vsat", "noc"],
 "Data Centre": ["data centre", "data center", "disaster recovery", "dc dr", "cloud hosting", "server hosting"]
}
ODISHA_TERMS = ["odisha", "orissa", "bhubaneswar", "cuttack", "rourkela", "sambalpur", "berhampur", "jajpur", "paradip", "talcher", "angul", "jharsuguda", "balasore", "koraput"]

def classify(text):
    value = (text or "").lower()
    score = sum(3 for words in KEYWORDS.values() for word in words if word in value)
    score += 2 if any(x in value for x in ODISHA_TERMS) else 0
    category = next((k for k, words in KEYWORDS.items() if any(w in value for w in words)), "Telecom")
    return min(score, 100), category

def auth(creds: HTTPBasicCredentials = Depends(security)):
    user = os.getenv("ADMIN_USER", "admin")
    password = os.getenv("ADMIN_PASSWORD", "")
    if not password:
        raise HTTPException(status_code=503, detail="Set ADMIN_PASSWORD in Render environment variables.")
    if not (secrets.compare_digest(creds.username, user) and secrets.compare_digest(creds.password, password)):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials", headers={"WWW-Authenticate":"Basic"})
    return creds.username

def extract_deadline(item):
    # Only treat a tender as active when a future submission/closing date is known.
    for field in ("deadline", "closing_date", "submission_deadline", "bid_submission_end_date", "last_date"):
        value = item.get(field)
        if value:
            try:
                parsed = date_parser.parse(str(value), dayfirst=True, fuzzy=True)
                return parsed.date().isoformat()
            except (ValueError, TypeError, OverflowError):
                pass
    text = " ".join(str(item.get(k) or "") for k in ("title", "content", "snippet"))
    patterns = [
        r"(?:bid|tender|online)?[ ]*(?:submission|closing|end)[ ]*(?:date|deadline)?[: -]*([^.;]{0,70})",
        r"(?:last date|due date|deadline)(?: for (?:submission|bid))?[: -]*([^.;]{0,70})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            candidate = match.group(1)
            date_match = re.search(r"([0-9]{1,2}[/-][0-9]{1,2}[/-][0-9]{2,4}|[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{1,2} +[A-Za-z]{3,9} +[0-9]{4})", candidate)
            if date_match:
                try:
                    return date_parser.parse(date_match.group(1), dayfirst=True).date().isoformat()
                except (ValueError, TypeError, OverflowError):
                    pass
    return ""

CLOSED_MARKERS = ("tender cancelled", "tender canceled", "tender withdrawn",
                  "bid opening completed", "contract awarded", "work awarded",
                  "submission closed", "tender closed", "archived")

def tender_status(title, summary, deadline):
    text_value = " ".join((title or "", summary or "")).lower()
    if any(marker in text_value for marker in CLOSED_MARKERS):
        return "inactive"
    if not deadline:
        return "inactive"
    try:
        closing = date_parser.parse(str(deadline), dayfirst=True).date()
        return "active" if closing >= datetime.now(ZoneInfo("Asia/Kolkata")).date() else "inactive"
    except (ValueError, TypeError, OverflowError):
        return "inactive"

def is_active_tender(tender):
    return tender.status == "active"

def active_rows(rows):
    return [row for row in rows if is_active_tender(row)]

def refresh_tender_status():
    # Recalculate status without deleting historical tender records.
    changed = 0
    with Session() as db:
        rows = list(db.scalars(select(Tender)))
        now = datetime.now(timezone.utc)
        for tender in rows:
            new_status = tender_status(tender.title, tender.summary, tender.deadline)
            if tender.status != new_status:
                tender.status = new_status
                tender.status_updated_at = now
                changed += 1
            elif tender.status_updated_at is None:
                tender.status_updated_at = now
        db.commit()
    log.info("Tender status refresh completed; %s records changed", changed)
    return changed

def add_result(item):
    title = str(item.get("title") or "").strip()
    url = str(item.get("url") or "").strip()
    if not title or not url or not url.startswith(("https://", "http://")): return False
    blob = " ".join([title, str(item.get("content") or ""), str(item.get("snippet") or "")])
    score, category = classify(blob)
    with Session() as db:
        if db.scalar(select(Tender).where(Tender.url == url)): return False
        deadline = extract_deadline(item)
        summary = str(item.get("content") or item.get("snippet") or "")[:5000]
        db.add(Tender(title=title[:1000], organization=str(item.get("organization") or item.get("source") or "Unknown")[:500],
          location="Odisha" if any(x in blob.lower() for x in ODISHA_TERMS) else "India",
          published=str(item.get("published_date") or ""), deadline=deadline, status=tender_status(title, summary, deadline), status_updated_at=datetime.now(timezone.utc), url=url,
          summary=summary,
          category=category, relevance=score, source="Tavily"))
        db.commit()
    return True

from app.sources import build_queries, ORG_SEEDS, PORTALS

def discover():
    key = os.getenv("TAVILY_API_KEY", "")
    if not key:
        log.warning("TAVILY_API_KEY not configured; discovery skipped")
        return 0
    queries = build_queries()
    cap = max(1, int(os.getenv("MAX_SEARCH_QUERIES_PER_RUN", "80")))
    max_results = max(1, min(20, int(os.getenv("MAX_RESULTS_PER_QUERY", "8"))))
    interval_hours = max(1, int(os.getenv("DISCOVERY_INTERVAL_HOURS", "4")))
    # Advance one query batch each interval so the full catalogue rotates.
    cycle = int(datetime.now(timezone.utc).timestamp() // (interval_hours * 3600))
    offset = (cycle * cap) % len(queries)
    selected = [queries[(offset + i) % len(queries)] for i in range(min(cap, len(queries)))]
    added = 0
    searched = 0
    for query in selected:
        try:
            resp = requests.post("https://api.tavily.com/search",
              json={"api_key": key, "query": query, "search_depth": "advanced",
                    "max_results": max_results, "include_answer": False,
                    "include_raw_content": True},
              timeout=45)
            resp.raise_for_status()
            searched += 1
            for item in resp.json().get("results", []):
                item.setdefault("source", query.split()[0] if query.startswith("site:") else "Web discovery")
                if add_result(item):
                    added += 1
        except Exception:
            log.exception("Search failed for %s", query)
    log.info("Discovery completed: %s/%s queries, %s new records; %s portal families, %s organisation seeds",
             searched, len(selected), added, len(PORTALS), len(ORG_SEEDS))
    return added

def send_report():
    host=os.getenv("SMTP_HOST"); user=os.getenv("SMTP_USER"); password=os.getenv("SMTP_PASSWORD")
    recipient=os.getenv("EMAIL_TO")
    if not all([host, user, password, recipient]):
        log.warning("SMTP settings incomplete; email report skipped")
        return False
    with Session() as db:
        rows=active_rows(list(db.scalars(select(Tender).order_by(desc(Tender.relevance), desc(Tender.created_at)))))
    output=io.StringIO(); writer=csv.writer(output)
    writer.writerow(["Title","Organization","Location","Published","Deadline","Category","Relevance","URL","Summary"])
    for x in rows: writer.writerow([x.title,x.organization,x.location,x.published,x.deadline,x.category,x.relevance,x.url,x.summary])
    msg=EmailMessage(); msg["Subject"]="Odisha ILL & Telecom Tender Intelligence - "+datetime.now().strftime("%d-%m-%Y")
    msg["From"]=os.getenv("EMAIL_FROM",user); msg["To"]=recipient
    msg.set_content(f"Attached are {len(rows)} discovered tender leads. Verify every opportunity on its official tender portal before bidding.")
    msg.add_attachment(output.getvalue().encode(), maintype="text", subtype="csv", filename="odisha_tender_leads.csv")
    with smtplib.SMTP(host, int(os.getenv("SMTP_PORT","587")), timeout=30) as server:
        server.starttls(); server.login(user,password); server.send_message(msg)
    return True

@app.on_event("startup")
def startup():
    if os.getenv("ENABLE_SCHEDULER","true").lower() == "true":
        scheduler=BackgroundScheduler(timezone="Asia/Kolkata")
        scheduler.add_job(refresh_tender_status,"cron",hour=8,minute=15,id="daily_status_refresh",replace_existing=True, max_instances=1)
        scheduler.add_job(discover,"interval",hours=max(1, int(os.getenv("DISCOVERY_INTERVAL_HOURS", "4"))),id="scheduled_discovery",replace_existing=True,max_instances=1,coalesce=True)
        scheduler.add_job(send_report,"cron",hour=8,minute=30,id="daily_report",replace_existing=True, max_instances=1)
        scheduler.start()
        refresh_tender_status()
        app.state.scheduler=scheduler

@app.get("/health")
def health():
    with Session() as db: db.execute(select(Tender.id).limit(1))
    return {"status":"ok","service":"odisha-tender-intel","time":datetime.now(timezone.utc).isoformat()}

@app.get("/", response_class=HTMLResponse)
def dashboard(user: str = Depends(auth)):
    with Session() as db:
        all_rows=list(db.scalars(select(Tender).order_by(desc(Tender.relevance),desc(Tender.created_at))))
        rows=active_rows(all_rows)[:100]
        total=len(active_rows(all_rows))
    body="".join(f'<tr><td><a href="{r.url}" target="_blank" rel="noopener">{r.title}</a><small>{r.organization} · {r.location}</small></td><td>{r.category}</td><td>{r.relevance}</td><td>{r.deadline or "—"}</td></tr>' for r in rows)
    return f"""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Odisha Tender Intel</title><style>
    body{{font:15px Arial;background:#f4f6f9;color:#172033;margin:0}}header{{background:#102a43;color:white;padding:22px}}main{{max-width:1100px;margin:24px auto;padding:0 16px}}.card{{background:white;padding:18px;border-radius:12px;margin-bottom:16px;box-shadow:0 2px 8px #0001}}button,a.btn{{background:#1261a0;color:white;border:0;padding:10px 14px;border-radius:7px;cursor:pointer;text-decoration:none}}table{{width:100%;border-collapse:collapse}}td,th{{padding:12px;border-bottom:1px solid #e5eaf0;text-align:left}}small{{display:block;color:#68778a;margin-top:5px}}.muted{{color:#68778a}}@media(max-width:650px){{td,th{{padding:8px;font-size:13px}}}}</style></head><body><header><h2>Odisha ILL & Telecom Tender Intelligence</h2><div>Daily opportunity discovery · India Standard Time</div></header><main><div class="card"><h3>{total} active tenders</h3><p class="muted">Showing {len(rows)} active records with a confirmed future deadline. Leads without a verifiable deadline are excluded. Relevance is a keyword score, not a bid recommendation.</p><button onclick="run()">Run discovery now</button> <a class="btn" href="/export.csv">Export CSV</a> <a class="btn" href="/history">Historical tenders</a><p id="status"></p></div><div class="card"><table><thead><tr><th>Opportunity</th><th>Category</th><th>Score</th><th>Deadline</th></tr></thead><tbody>{body or '<tr><td colspan="4">No leads yet. Configure TAVILY_API_KEY and run discovery.</td></tr>'}</tbody></table></div><p class="muted">Discovery results are leads only. Always verify tender notice, eligibility, corrigenda and deadlines on the issuing authority's official portal.</p></main><script>async function run(){{let s=document.getElementById('status');s.textContent='Discovery running…';try{{let r=await fetch('/api/discover',{{method:'POST'}});let j=await r.json();s.textContent=JSON.stringify(j);setTimeout(()=>location.reload(),1500)}}catch(e){{s.textContent='Request failed: '+e}}}}</script></body></html>"""

@app.post("/api/discover")
def api_discover(user: str = Depends(auth)):
    return {"new_records":discover(),"status":"completed"}

@app.get("/history", response_class=HTMLResponse)
def historical_tenders(user: str = Depends(auth)):
    with Session() as db:
        rows = list(db.scalars(select(Tender).where(Tender.status == "inactive").order_by(desc(Tender.deadline), desc(Tender.created_at)).limit(500)))
    body = "".join(f'<tr><td><a href="{r.url}" target="_blank" rel="noopener">{r.title}</a><small>{r.organization} · {r.location}</small></td><td>{r.category}</td><td>{r.deadline or "Not identified"}</td></tr>' for r in rows)
    return f"""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Historical Tenders</title><style>body{{font:15px Arial;background:#f4f6f9;color:#172033;margin:0}}header{{background:#102a43;color:white;padding:22px}}main{{max-width:1100px;margin:24px auto;padding:0 16px}}.card{{background:white;padding:18px;border-radius:12px}}table{{width:100%;border-collapse:collapse}}td,th{{padding:12px;border-bottom:1px solid #e5eaf0;text-align:left}}small{{display:block;color:#68778a;margin-top:5px}}</style></head><body><header><h2>Historical / Inactive Tenders</h2><a href="/" style="color:white">Back to active dashboard</a></header><main><div class="card"><p>{len(rows)} inactive records shown (maximum 500). Records are retained, not deleted.</p><table><thead><tr><th>Opportunity</th><th>Category</th><th>Deadline</th></tr></thead><tbody>{body or '<tr><td colspan="3">No historical records yet.</td></tr>'}</tbody></table></div></main></body></html>"""

@app.get("/export.csv")
def export_csv(user: str = Depends(auth)):
    with Session() as db: rows=active_rows(list(db.scalars(select(Tender).order_by(desc(Tender.relevance),desc(Tender.created_at)))))
    out=io.StringIO(); w=csv.writer(out); w.writerow(["Title","Organization","Location","Published","Deadline","Category","Relevance","URL","Summary"])
    for x in rows: w.writerow([x.title,x.organization,x.location,x.published,x.deadline,x.category,x.relevance,x.url,x.summary])
    return StreamingResponse(iter([out.getvalue()]),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=odisha_tender_leads.csv"})

@app.post("/api/email-report")
def api_email(user: str = Depends(auth)):
    return {"sent":send_report()}
