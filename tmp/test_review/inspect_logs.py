from pathlib import Path
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import json,collections,statistics,math,hashlib
ROOT=Path(__file__).resolve().parents[2]; TZ=ZoneInfo('Asia/Seoul'); DAY='2026-11-18'
def key(r):return tuple(r.get(k) for k in ('run_id','model_id','case_id','repeat_id'))
def dt(r):
 try:return datetime.fromisoformat(r['started_at']).astimezone(TZ)
 except (KeyError,ValueError,TypeError):return None
def quant(v):return sorted(v)[math.ceil((len(v)-1)*.95)] if v else None
def stats(rows):
 lat=[float(r['total_latency_ms'])/1000 for r in rows if isinstance(r.get('total_latency_ms'),(int,float))]
 counts=collections.Counter((r.get('model_id'),r.get('case_id')) for r in rows)
 errorrows=[r for r in rows if r.get('error_type')]
 return {'runs':len(rows),'correct':sum(r.get('oracle_correct') is True for r in rows),'errors':dict(collections.Counter(r.get('error_type') for r in errorrows)), 'returned_wrong':sum(not r.get('error_type') and r.get('oracle_correct') is not True for r in rows),'cases':len({r.get('case_id') for r in rows}),'base_functions':len({r.get('oracle_case_id') for r in rows}),'repeats_min':min(counts.values()) if counts else 0,'repeats_max':max(counts.values()) if counts else 0,'repeat_ids':sorted({r.get('repeat_id') for r in rows},key=str),'latency_n':len(lat),'mean_seconds':statistics.mean(lat) if lat else None,'p95_seconds':quant(lat),'max_seconds':max(lat) if lat else None,'providers':dict(collections.Counter(r.get('provider') for r in rows)),'modes':dict(collections.Counter(r.get('execution_mode') for r in rows))}
files=[];allrows=[];mainrows=[];dayrows=[];profiles=[];failure_examples=[];dup_details=[];casehashes=collections.defaultdict(set);last=[]
for p in sorted((ROOT/'results').rglob('*.jsonl')):
 data=p.read_bytes();rows=[];bad=[]
 for no,line in enumerate(data.decode(errors='replace').splitlines(),1):
  if not line.strip():continue
  try:r=json.loads(line)
  except json.JSONDecodeError:bad.append(no);continue
  if not isinstance(r,dict):bad.append(no);continue
  rows.append(r)
 day=[r for r in rows if dt(r) and dt(r).date().isoformat()==DAY]
 allrows.extend(rows);dayrows.extend(day)
 latest={};hist=collections.defaultdict(list)
 for no,r in enumerate(rows,1):
  latest[key(r)]=r;hist[key(r)].append((no,r))
  if dt(r):
   duration=r.get('total_latency_ms')
   ended=dt(r)+timedelta(milliseconds=duration) if isinstance(duration,(int,float)) and duration>=0 else None
   last.append({'file':str(p.relative_to(ROOT)),'row':no,'started_at_kst':dt(r).isoformat(),'derived_end_kst':ended.isoformat() if ended else None})
 info={'path':str(p.relative_to(ROOT)),'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'raw_rows':len(rows),'unique_keys':len(latest),'extra_attempt_rows':len(rows)-len(latest),'invalid_lines':bad,'day_rows':len(day),'stats':stats(list(latest.values())),'mtime_kst':datetime.fromtimestamp(p.stat().st_mtime,TZ).isoformat()}
 files.append(info)
 if p.name.endswith('paper-eval-v1.jsonl'):
  mainrows.extend(rows)
  info['profile_stats']={m:stats([r for r in latest.values() if r.get('model_id')==m]) for m in sorted({r.get('model_id') for r in rows},key=str)}
  info['first_attempt_stats']=stats([v[0][1] for v in hist.values()]); info['day_stats']=stats(day)
  info['sample_errors']=[{'case_id':r.get('case_id'),'repeat_id':r.get('repeat_id'),'error_type':r.get('error_type'),'error_message':str(r.get('error_message'))[:350]} for r in latest.values() if r.get('error_type')][:10]
  info['failure_labels']=dict(collections.Counter((str(r.get('error_type'))+': '+str(r.get('error_message','')).split('\n')[0][:100]) for r in latest.values() if r.get('error_type')))
  info['wrong_flags']={k:sum(not r.get('error_type') and r.get('oracle_correct') is not True and r.get(k) is False for r in latest.values()) for k in ['oracle_type_correct','oracle_status_correct']}
  info['approved_wrong']=sum(r.get('validator_decision')=='valid' and r.get('oracle_correct') is not True for r in latest.values())
  info['per_role_calls']=dict(collections.Counter(call.get('role') for r in latest.values() for call in r.get('llm_calls',[])))
  info['route_counts']=dict(collections.Counter((r.get('selected_route') or {}).get('executor_type','not_recorded') for r in latest.values() if isinstance(r.get('selected_route'),dict)))
  info['mean_telemetry_seconds']={field:statistics.mean([sum(float((call.get('usage') or {}).get(field) or 0)/1000 for call in r.get('llm_calls',[])) for r in latest.values() if r.get('llm_calls')]) if any(r.get('llm_calls') for r in latest.values()) else None for field in ['_provider_latency_ms','_rate_limit_wait_ms','_retry_wait_ms']}
  for k,attempts in hist.items():
   if len(attempts)>1:
    dup_details.append({'path':str(p.relative_to(ROOT)),'key':k,'attempts':len(attempts),'lines':[a[0] for a in attempts],'error_types':[a[1].get('error_type') for a in attempts],'oracle_correct':[a[1].get('oracle_correct') for a in attempts]})
  for r in rows:
   if r.get('case_hash'):casehashes[r['case_id']].add(r['case_hash'])
latestmain={}
for r in mainrows:latestmain[key(r)]=r
out={'checked_at_kst':datetime.now(TZ).isoformat(),'target_day':DAY,'raw_file_count':len(files),'all_rows':len(allrows),'all_day_rows':len(dayrows),'all_day_stats':stats(dayrows),'providers_all':dict(collections.Counter(r.get('provider') for r in allrows)),'models_all':dict(collections.Counter(r.get('model_id') for r in allrows)),'main_raw_rows':len(mainrows),'main_unique':len(latestmain),'main_extra_attempts':len(mainrows)-len(latestmain),'main_latest_stats':stats(list(latestmain.values())),'main_first_stats':stats(list({key(r):r for r in reversed(mainrows)}.values())),'main_casehash_conflicts':{k:list(v) for k,v in casehashes.items() if len(v)>1},'last_start':max(last,key=lambda r:r['started_at_kst']) if last else None,'last_derived_end':max((x for x in last if x['derived_end_kst']),key=lambda r:r['derived_end_kst']) if last else None,'files':files,'duplicates':dup_details}
(ROOT/'tmp/test_review/audit_snapshot.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps({k:v for k,v in out.items() if k not in ['files','models_all','duplicates']},ensure_ascii=False,indent=2))
for f in files:
 if f['path'].endswith('paper-eval-v1.jsonl') or f['day_rows']:
  print(f['path'],f['raw_rows'],f['unique_keys'],'day',f['day_rows']);print(json.dumps(f['profile_stats'] if 'profile_stats' in f else f['stats'],ensure_ascii=False))
print('DUPLICATES',json.dumps(dup_details,ensure_ascii=False))
