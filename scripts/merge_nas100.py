import argparse,csv,json,pathlib
from datetime import datetime,timezone
p=argparse.ArgumentParser()
p.add_argument('--year',type=int,required=True);p.add_argument('--raw',required=True);p.add_argument('--output',required=True)
a=p.parse_args();out=pathlib.Path(a.output);out.mkdir(parents=True,exist_ok=True)
report={'year':a.year,'source':'Dukascopy (NOT Pepperstone)','instrument':'usatechidxusd','timezone':'UTC','sides':{}}
for side in ('bid','ask'):
 files=sorted(pathlib.Path(a.raw).glob(f'nas100-{a.year}-??-{side}.csv'))
 if not files:raise RuntimeError('No files for '+side)
 seen=set();count=0;dup=0;first=None;last=None
 with (out/f'NAS100_M1_{a.year}_{side.upper()}.csv').open('w',newline='') as f:
  w=csv.writer(f);w.writerow(['timestamp','open','high','low','close','volume'])
  for file in files:
   with file.open(newline='') as inp:
    for row in csv.DictReader(inp):
     ts=int(row['timestamp'])
     if ts in seen:dup+=1;continue
     seen.add(ts)
     o,h,l,c=[float(row[k]) for k in ('open','high','low','close')]
     if l<=0 or h<max(o,l,c) or l>min(o,h,c):raise ValueError(f'Bad OHLC {file} {ts}')
     w.writerow([ts,row['open'],row['high'],row['low'],row['close'],row.get('volume','')])
     count+=1;first=ts if first is None else min(first,ts);last=ts if last is None else max(last,ts)
 if not count:raise RuntimeError('Empty '+side)
 report['sides'][side]={'rows':count,'duplicates':dup,'months_found':len(files),'first_utc':datetime.fromtimestamp(first/1000,timezone.utc).isoformat(),'last_utc':datetime.fromtimestamp(last/1000,timezone.utc).isoformat()}
(out/f'NAS100_M1_{a.year}_quality.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
