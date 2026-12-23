#!/usr/bin/env python3
"""CPI/NFP/FOMC official calendar collector; unverified research data, fail closed."""
import csv,datetime as dt,pathlib,re,sys
from urllib.parse import urljoin
from zoneinfo import ZoneInfo
import requests
from bs4 import BeautifulSoup
OUT=pathlib.Path("macro_data");OUT.mkdir(exist_ok=True)
S=requests.Session();S.headers.update({"User-Agent":"Mozilla/5.0 (compatible; AlgoGoldMacroResearch/2.0)"})
TZ=ZoneInfo("America/New_York")
MONTHS={m.lower():i for i,m in enumerate(["","January","February","March","April","May","June","July","August","September","October","November","December"]) if m}
MONTHS.update({m[:3]:v for m,v in list(MONTHS.items())})
events=[]; audit=[]
def soup(url):
    r=S.get(url,timeout=40);r.raise_for_status()
    if len(r.content)<300:raise ValueError("Unexpected short HTML")
    return BeautifulSoup(r.content,"html.parser")
def date_from(text,year):
    s=re.sub(r"\s+"," ",text.replace("\xa0"," "))
    for pat in [r"\b(?P<m>January|February|March|April|May|June|July|August|September|October|November|December|Jan\.?|Feb\.?|Mar\.?|Apr\.?|Jun\.?|Jul\.?|Aug\.?|Sep\.?|Sept\.?|Oct\.?|Nov\.?|Dec\.?)\s+(?P<d>\d{1,2})(?:,?\s+(?P<y>20\d\d))?\b",
                r"\b(?P<m>\d{1,2})/(?P<d>\d{1,2})/(?P<y>20\d\d)\b"]:
        match=re.search(pat,s,re.I)
        if match:
            mo=match["m"].lower().replace(".","")
            month=int(mo) if mo.isdigit() else MONTHS.get(mo[:3])
            try:return dt.date(int(match.groupdict().get("y") or year),month,int(match["d"]))
            except (ValueError,TypeError):pass
    return None
def time_from(text):
    m=re.search(r"\b(\d{1,2}):(\d{2})\s*(AM|PM|ET|EST|EDT)?\b",text,re.I)
    if not m:return None
    h=int(m[1]);minute=int(m[2]);suffix=(m[3] or "").upper()
    if suffix in ("AM","PM"):h=h%12+(12 if suffix=="PM" else 0)
    if h>23 or minute>59:return None
    return dt.time(h,minute)
def add(day,clock,kind,url,detail,confidence="candidate"):
    timestamp=dt.datetime.combine(day,clock,tzinfo=TZ).astimezone(dt.timezone.utc).isoformat()
    events.append(dict(timestamp_utc=timestamp,date_et=day.isoformat(),time_et=clock.strftime("%H:%M"),event=kind,source_url=url,description=detail[:250],verification_status=confidence))
# Fast static CSV mirrors (third-party compilation; must be audited).
# Never infer missing timestamps or treat these files as officially verified.
import io
CSV_MIRRORS={
    "CPI":"https://multialphas.com/assets/tools/econ-events/python/cpi-release-dates.csv",
    "NFP":"https://multialphas.com/assets/tools/econ-events/python/nfp-release-dates.csv",
}
def read_mirror(kind,url):
    response=S.get(url,timeout=(5,12))
    response.raise_for_status()
    if len(response.content)>2_000_000:raise ValueError("CSV unexpectedly large")
    content=response.content.decode("utf-8-sig")
    reader=csv.DictReader(io.StringIO(content))
    if not reader.fieldnames:raise ValueError("Missing CSV header")
    rows=list(reader)
    if not rows:raise ValueError("Empty CSV")
    found=set()
    for record in rows:
        cols={str(k).strip().lower():str(v or "").strip() for k,v in record.items() if k}
        def pick(*names):
            for name in names:
                if cols.get(name):return cols[name]
            return ""
        # Prefer an explicit timezone-aware ISO UTC timestamp.
        value=pick("timestamp_utc","datetime_utc","release_datetime_utc","scheduled_at","utc","date_utc","release_utc")
        parsed=None
        if value:
            try:
                parsed=dt.datetime.fromisoformat(value.replace("Z","+00:00"))
                if parsed.tzinfo is None:parsed=None
            except ValueError:pass
        if parsed is None:
            et=pick("datetime_et","timestamp_et","release_datetime_et","date_et","release_date_et","datetime_ny")
            if et:
                try:
                    parsed=dt.datetime.fromisoformat(et.replace("Z","+00:00"))
                    if parsed.tzinfo is None:parsed=parsed.replace(tzinfo=TZ)
                except ValueError:pass
        if parsed is None:
            date=pick("release_date","date","date_et","scheduled_date","event_date")
            time=pick("time_et","release_time","time","scheduled_time_et")
            if date and time:
                try:
                    day=dt.date.fromisoformat(date[:10])
                    clock=dt.time.fromisoformat(time.replace(" ET","").replace(" EST","").replace(" EDT",""))
                    parsed=dt.datetime.combine(day,clock,tzinfo=TZ)
                except ValueError:pass
        if parsed is None:continue
        eastern=parsed.astimezone(TZ)
        if not (2015<=eastern.year<=2026):continue
        # Reject timezones/times that contradict standard BLS 08:30 ET publication.
        if (eastern.hour,eastern.minute)!=(8,30):continue
        key=(kind,eastern.date())
        if key in found:continue
        found.add(key)
        add(eastern.date(),eastern.time().replace(tzinfo=None),kind,url,
            "Third-party mirror; official source verification pending","candidate_third_party")
    return found,len(rows),list(reader.fieldnames)
counts_by_year={year:{"CPI":0,"NFP":0} for year in range(2015,2027)}
mirror_errors=[]
for kind,url in CSV_MIRRORS.items():
    try:
        found,n,headers=read_mirror(kind,url)
        for _,day in found:counts_by_year[day.year][kind]+=1
        print(f"MIRROR {kind}: rows={n} matched={len(found)} headers={headers}",flush=True)
    except Exception as e:
        mirror_errors.append(f"{kind}: {type(e).__name__}: {e}")
        print(f"MIRROR ERROR {kind}: {e}",flush=True)
for year in range(2015,2027):
    counts=counts_by_year[year]
    # Avoid assuming exactly 12 releases: holidays/shutdowns can alter counts.
    ok=counts["CPI"]>=10 and counts["NFP"]>=10 and not mirror_errors
    audit.append(dict(year=year,source="CSV mirror CPI/NFP",status="parsed" if not mirror_errors else "ERROR",
        cpi=counts["CPI"],nfp=counts["NFP"],fomc="",coverage_pass=ok,
        notes="Third-party mirror, independent audit pending; "+"; ".join(mirror_errors)))
# FOMC calendar has separate historical pages. Extract exact statement URLs.
base="https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
for year in range(2015,2027):
    url=base if year>=2021 else f"https://www.federalreserve.gov/monetarypolicy/fomchistorical{year}.htm"
    found=set()
    try:
        page=soup(url)
        for a in page.select("a[href]"):
            href=urljoin(url,a["href"])
            m=re.search(r"monetary(20\d{6})a(?:\.htm)?(?:[?#].*)?$",href,re.I)
            if not m:continue
            day=dt.datetime.strptime(m[1],"%Y%m%d").date()
            if day.year!=year:continue
            found.add((day,href))
        for day,href in sorted(found):
            # 14:00 ET is a hypothesis, NOT a source-verified timestamp.
            add(day,dt.time(14),"FOMC",href,"FOMC statement date from official URL; 14:00 ET UNVERIFIED","assumed_time")
        audit.append(dict(year=year,source="FOMC",status="parsed",cpi="",nfp="",fomc=len(found),coverage_pass=len(found)>=7,notes="Statement time assumed, NEVER verified"))
    except Exception as e:
        audit.append(dict(year=year,source="FOMC",status="ERROR",cpi="",nfp="",fomc=0,coverage_pass=False,notes=str(e)[:250]))
events=list({(r["event"],r["timestamp_utc"]):r for r in events}.values())
events.sort(key=lambda r:r["timestamp_utc"])
for filename,rows,cols in [
 ("macro_events_UNVERIFIED.csv",events,["timestamp_utc","date_et","time_et","event","source_url","description","verification_status"]),
 ("macro_coverage_audit.csv",audit,["year","source","status","cpi","nfp","fomc","coverage_pass","notes"])]:
    with (OUT/filename).open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=cols);writer.writeheader();writer.writerows(rows)
passed=sum(bool(r["coverage_pass"]) for r in audit)
print(f"Candidate events: {len(events)}; coverage checks: {passed}/{len(audit)}")
for r in audit:print(f"{r['year']} {r['source']} {r['status']} CPI={r['cpi']} NFP={r['nfp']} FOMC={r['fomc']} PASS={r['coverage_pass']} {r['notes'][:100]}")
print("NO TRADE: candidate events are not validated, especially FOMC release times.")
if passed<len(audit):sys.exit("INCOMPLETE CALENDAR: research artifact retained; NO TRADE")
