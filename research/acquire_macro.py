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
# St Louis Fed FRED economic release calendars: CPI=10, Employment Situation=50.
# FRED calendar timestamps are displayed in US CENTRAL time, NOT New York.
# A calendar event is only a candidate pending independent verification.
CENTRAL=ZoneInfo("America/Chicago")
def parse_fred_calendar(page,year,kind,url):
    # Extract date/time pairs from FRED's calendar DOM in reading order.
    # Require explicit month/day/year and a clock, rather than inventing times.
    raw=page.get_text("\\n",strip=True)
    datepat=re.compile(r"\\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\\s+(January|February|March|April|May|June|July|August|September|October|November|December)\\s+(\\d{1,2}),?\\s+(20\\d{2})",re.I)
    timepat=re.compile(r"\\b(\\d{1,2}):(\\d{2})\\s*(am|pm)\\b",re.I)
    matches=list(datepat.finditer(raw))
    result=[]
    for i,m in enumerate(matches):
        try:day=dt.date(int(m[3]),MONTHS[m[1].lower()],int(m[2]))
        except ValueError:continue
        if day.year!=year:continue
        segment=raw[m.end():matches[i+1].start() if i+1<len(matches) else min(len(raw),m.end()+350)]
        t=timepat.search(segment)
        if not t:continue
        hour=int(t[1])%12+(12 if t[3].lower()=="pm" else 0)
        clock=dt.time(hour,int(t[2]))
        # A FRED page may contain unrelated UI dates; require release title.
        if ("consumer price index" if kind=="CPI" else "employment situation") not in segment.lower():continue
        local=dt.datetime.combine(day,clock,tzinfo=CENTRAL)
        eastern=local.astimezone(TZ)
        add(eastern.date(),eastern.time().replace(tzinfo=None),kind,url,"FRED calendar; converted US Central to Eastern; "+segment[:100])
        result.append(day)
    return len(set(result))
for year in range(2015,2027):
    counts={"CPI":0,"NFP":0}
    errors=[]
    for kind,rid in (("CPI",10),("NFP",50)):
        url=f"https://fred.stlouisfed.org/releases/calendar?rid={rid}&view=year&vs={year}-01-01&ve={year}-12-31"
        try:
            page=soup(url)
            counts[kind]=parse_fred_calendar(page,year,kind,url)
        except Exception as e:errors.append(f"{kind}: {e}")
    ok=counts["CPI"]>=10 and counts["NFP"]>=10
    audit.append(dict(year=year,source="FRED CPI/NFP",status="parsed" if not errors else "ERROR",cpi=counts["CPI"],nfp=counts["NFP"],fomc="",coverage_pass=ok and not errors,notes="; ".join(errors) or "FRED calendar candidate dates; not independently verified"))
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
