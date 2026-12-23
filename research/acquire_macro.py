#!/usr/bin/env python3
"""Official CPI/NFP/FOMC calendar collector. Research only; never authorizes trading.
Outputs candidate timestamps plus audit coverage; unverified until human review.
"""
import csv, re, sys, pathlib, datetime as dt
from urllib.parse import urljoin
from zoneinfo import ZoneInfo
import requests
from bs4 import BeautifulSoup
ROOT=pathlib.Path("macro_data"); ROOT.mkdir(exist_ok=True)
S=requests.Session();S.headers.update({"User-Agent":"AlgoGold research calendar (noncommercial; contact via GitHub)"})
ET=ZoneInfo("America/New_York")
events=[]; audit=[]
def get(url):
    r=S.get(url,timeout=35);r.raise_for_status();return BeautifulSoup(r.text,"html.parser")
def add(day,clock,kind,url,detail):
    local=dt.datetime.combine(day,clock,tzinfo=ET)
    events.append(dict(timestamp_utc=local.astimezone(dt.timezone.utc).isoformat(),date_et=day.isoformat(),time_et=clock.strftime("%H:%M"),event=kind,source_url=url,description=detail,verification_status="candidate"))
for year in range(2015,2027):
    url=f"https://www.bls.gov/schedule/{year}/home.htm"
    counts={"CPI":0,"NFP":0}
    try:
        soup=get(url)
        for tr in soup.select("tr"):
            cells=[" ".join(c.stripped_strings) for c in tr.find_all(["td","th"])]
            line=" | ".join(cells)
            kind="CPI" if "Consumer Price Index for" in line else "NFP" if "Employment Situation for" in line else None
            if not kind:continue
            match=re.search(r"(?i)(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+20\d{2}",line)
            clock=re.search(r"\b(\d{1,2}):(\d{2})\s*(AM|PM)\b",line,re.I)
            if not match or not clock:continue
            day=dt.datetime.strptime(match.group(0).replace(",",""),"%B %d %Y").date()
            hour=int(clock.group(1))%12+(12 if clock.group(3).upper()=="PM" else 0)
            if day.year!=year:continue
            add(day,dt.time(hour,int(clock.group(2))),kind,url,line[:240]);counts[kind]+=1
        audit.append(dict(year=year,source="BLS",status="downloaded",cpi=counts["CPI"],nfp=counts["NFP"],fomc="",coverage_pass=counts["CPI"]>=10 and counts["NFP"]>=10,notes="Manual date/time audit required"))
    except Exception as e:
        audit.append(dict(year=year,source="BLS",status="ERROR",cpi=0,nfp=0,fomc="",coverage_pass=False,notes=str(e)[:200]))
# Federal Reserve statement archive. Do not infer publication time from meeting date.
url="https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
try:
    soup=get(url); links={}
    for a in soup.select("a[href]"):
        href=urljoin(url,a["href"])
        m=re.search(r"monetary(20\d{6})a(?:\.htm)?",href)
        if m and "statement" in a.get_text(" ",strip=True).lower():links[m.group(1)]=href
    for year in range(2015,2027):
        found=0
        for key,href in links.items():
            if not key.startswith(str(year)):continue
            try:
                page=get(href);txt=page.get_text(" ",strip=True)
                # FOMC releases typically 14:00 ET; time remains candidate until verified.
                day=dt.datetime.strptime(key,"%Y%m%d").date()
                add(day,dt.time(14,0),"FOMC",href,"FOMC statement; 14:00 ET ASSUMED, VERIFY")
                found+=1
            except Exception:continue
        audit.append(dict(year=year,source="FOMC",status="downloaded",cpi="",nfp="",fomc=found,coverage_pass=found>=7,notes="14:00 ET assumed; verify individual statement time"))
except Exception as e:
    for year in range(2015,2027):
        audit.append(dict(year=year,source="FOMC",status="ERROR",cpi="",nfp="",fomc=0,coverage_pass=False,notes=str(e)[:200]))
events=list({(x["timestamp_utc"],x["event"]):x for x in events}.values())
events.sort(key=lambda x:x["timestamp_utc"])
for filename,rows,cols in [
 ("macro_events_UNVERIFIED.csv",events,["timestamp_utc","date_et","time_et","event","source_url","description","verification_status"]),
 ("macro_coverage_audit.csv",audit,["year","source","status","cpi","nfp","fomc","coverage_pass","notes"])]:
    with (ROOT/filename).open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows)
print(f"Candidate events: {len(events)}; coverage checks: {sum(bool(a['coverage_pass']) for a in audit)}/{len(audit)}")
print("NO TRADE: candidate timestamps are NOT verified, macro guard stays fail-closed.")
