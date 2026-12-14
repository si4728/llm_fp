from pathlib import Path
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import json,collections,hashlib,statistics,math
ROOT=Path(__file__).resolve().parents[2];s=json.loads((ROOT/'tmp/test_review/audit_snapshot.json').read_text());tz=ZoneInfo('Asia/Seoul')
files=[f for f in s['files'] if f['path'].endswith('paper-eval-v1.jsonl')]
ids={f['path']:f'R{i:02d}' for i,f in enumerate(files,1)}
def link(p):return f'[{p}]({p})'
def stats(rows):
 latest={}
 for r in rows:latest[tuple(r.get(k) for k in ('run_id','model_id','case_id','repeat_id'))]=r
 vals=list(latest.values());lat=sorted(float(r['total_latency_ms'])/1000 for r in vals if isinstance(r.get('total_latency_ms'),(int,float)))
 return {'n':len(vals),'correct':sum(r.get('oracle_correct') is True for r in vals),'errors':sum(bool(r.get('error_type')) for r in vals),'cases':len({r['case_id'] for r in vals}),'mean':statistics.mean(lat) if lat else None,'p95':lat[math.ceil((len(lat)-1)*.95)] if lat else None}
rows_by_file={f['path']:[json.loads(l) for l in (ROOT/f['path']).read_text().splitlines() if l.strip()] for f in files}
allmain=[r for rows in rows_by_file.values() for r in rows]
key=lambda r:tuple(r.get(k) for k in ('run_id','model_id','case_id','repeat_id'))
def fam(path):
 return 'Qwen2.5-3B' if 'qwen2-5-3b' in path else 'Qwen3-8B' if 'qwen3-8b' in path else 'Qwen3-14B' if 'qwen3-14b' in path else 'Groq GPT-OSS-120B' if 'groq' in path else 'Gemini 3.5 Flash-Lite'
def disp(m):return {'qwen2.5:3b':'Qwen2.5-3B','qwen3-8b-q4-k-m':'Qwen3-8B Q4_K_M','qwen3-14b-q4-k-m':'Qwen3-14B Q4_K_M','openai/gpt-oss-120b':'GPT-OSS-120B','gemini-3.5-flash-lite':'Gemini 3.5 Flash-Lite','groq-openai-gpt-oss-120b':'GPT-OSS-120B'}.get(m,m)
def pct(c,n):return f'{100*c/n:.2f}%' if n else '—'
L=[]
def a(t=''):L.append(t)
a('# LLM 함수 위임 실험 코드 및 실행 로그 점검 보고서')
a();a(f'- 점검 시각: **{s["checked_at_kst"]}** (한국시간, UTC+09:00).')
a('- 대상 일자: **2026년 11월 18일 00:00:00 이상, 11월 19일 00:00:00 미만 KST**.')
a(f'- 프로젝트: `{ROOT}`.')
a('- 이번 점검은 기존 코드·설정·파일만 읽고 집계했다. 모델 호출, 실험 재실행, 과거 JSONL 수정, 단위 테스트 재실행은 하지 않았다.')
a('- 집계 보조 코드와 파일별 SHA256·통계 스냅샷은 `tmp/test_review/`에 저장했다. 이 보고서가 새 실험 수행 실적을 만들지는 않는다.')
a();a('## 1. 핵심 결론')
a();a('1. **요청한 실험 1의 A~D와 실제 실행된 A~D는 다르다.** 실제는 A=`llm_only`(계획·실행·검증), B=`hybrid`(기존 함수), C=`multi_llm`(두 모델), D=`adaptive`(함수/LLM 경로 선택)이다. 요청한 D의 Python 코드 생성·격리 실행은 검사 범위에서 구현·실행 증거를 찾지 못했다.')
a('2. **11월 18일 시작 기준 실제 저장 실행은 133건**이며 모두 Groq D 적응형 실험이다. 75개 고유 문항, 18개 기반 기능, 정답 122건, 실행 오류 0건이다. 일관된 5회 반복 전체가 아니라 여러 날에 걸친 900건 중 당일 부분집합이다.')
a('3. **누적 Groq 본평가는 2,700개 실행 키를 모두 기록**했고 정답 2,285건(84.63%), 실행 오류 10건을 포함한다. 저장 완료는 모든 응답이 정상·정답이라는 뜻이 아니다. `skip_failed_on_resume=false`이므로 재개하면 오류 키를 다시 시도할 수 있다.')
a('4. **7,200건 원계획에 부합한다고 확인된 실험 완료는 0건**이다. 이는 해당 계획에 대한 완료 증거가 없다는 뜻이며 모든 모델 호출이 미실행이었다는 뜻이 아니다. 원계획 7,200건의 이행은 확인되지 않았다. 다른 구조로 수행한 최신 시도 9,328건을 7,200건의 달성 실적으로 바꾸어 계산할 수 없다.')
a('5. **현재 `paper-eval-v1` 본평가 15개 파일은 원시 9,342행, 고유 키 9,328개, 추가 시도 14행(11개 반복 키)**이다. 정확도와 지연 표는 최신 시도만 반영했다. 이는 최초 시도 정확도와 다르다.')
a();a(f'주요 근거: {link("Experiment_1_Implementation_Request.md")}, {link("src/experiment_loop.py")}(31행 실행기 매핑), {link("cases/delegation_evaluation_v1.manifest.json")}(실험 1 제외를 명시), 아래 R01~R15 원시 파일.')
a();a('## 2. 실행 방식의 실제 의미와 요청 정의 대조')
a();a('| 표기 | 요청한 실험 1 | 현재 코드와 실제 로그 | 판단 및 근거 |');a('|---|---|---|---|')
a('| A | 첫 LLM 응답을 최종 결과로 채점하는 직접 실행 | Planner → Executor → Validator → Oracle, `llm_only` | 요청한 단일 직접 호출과 다름. `src/runner.py:10`, `src/planner.py`, `src/executor.py`, `src/validator.py` |')
a('| B | 동일 모델의 독립된 대화에 작업 지시를 넘기는 LLM → LLM 위임 | 함수명만 LLM이 선택하고 인자는 코드로 바인딩하여 기존 Python 함수를 실행, `hybrid` | 요청 B에 해당하지 않음. 기능상 요청 C에 가깝지만 LLM 인자 생성 조건도 다름. `src/hybrid_runner.py:39` |')
a('| C | LLM이 반환한 함수명·인자를 검증하여 기존 Python 함수 호출 | 서로 다른 두 모델이 계획·실행을 분담하고 Validator 사용, `multi_llm` | 요청 C가 아님. 요청 B와도 동일 모델·정상 호출 수·첫 시도 조건이 다름. `src/multi_llm_runner.py:16` |')
a('| D | 매 반복 새 Python 함수를 생성하여 제한된 환경에서 실행 | 허용 함수 또는 Executor LLM 경로 선택, `adaptive` | 코드 생성·실행 실험이 아님. `src/adaptive_runner.py:60` |')
a();a('`main.py`에는 `run`/`analyze` 진입점만 있고, 검사한 `src/`, `scripts/`, `config/`, `tests/`에는 요청된 실험 1 전용 12조건·20문항·30회 실행기와 생성 코드 격리 실행기를 확인하지 못했다. `src/backend.py`의 `subprocess` 호출은 Ollama 기동·모델 준비 용도이며 생성 코드 샌드박스가 아니다. 응답에 코드 문자열이 등장해도 실행 증거로 보지 않는다.')
a();a('현재 Planner·Executor·Hybrid·Adaptive는 형식 실패에 최대 2회 모델 호출을 허용하고, 백엔드는 HTTP 재시도도 한다. 따라서 최신 시도 정답률을 요청서의 **무수정 첫 시도 정답률**이라고 서술하면 안 된다. 이 보고서 이후 모든 A/B/C/D는 별도 표시가 없는 한 **현재 코드의 표기**다.')
a();a('## 3. 실제 로그 위치와 마지막 실행 시각')
a();a(f'- 실행별 원시 기록: `{ROOT}/results/raw/*.jsonl`. JSONL의 `started_at`은 UTC이며 본 보고서에서 KST로 변환했다.')
a('- 콘솔 기록: `results/logs/*.log`. 일부 파일은 비어 있거나 오래되어 최신 완료 판단의 기준으로 삼을 수 없다.')
a(f'- 전수 조사: `results/**/*.jsonl` **{s["raw_file_count"]}개 파일, {s["all_rows"]:,}개 유효 JSON 객체 행**. 빈 줄 제외. JSON 파싱 불가 행 0개. 이 전체에는 개발·스모크·파일럿·negative control·과거 설계가 섞여 있어 모두 같은 본평가로 합산하지 않는다.')
last=s['last_start'];fpath=last['file'];mtime=next(f['mtime_kst'] for f in s['files'] if f['path']==fpath)
a(f'- 마지막 시작 기록: **2026-11-18 10:23:18.669923 KST**, {link(fpath)} **900행**.')
a(f'- 해당 행의 `total_latency_ms=130.485`를 더한 계산상 반환 시각: **2026-11-18 10:23:18.800408 KST**. 파일 수정 시각: `{mtime}`. 별도의 `ended_at` 필드나 프로세스 종료 메시지가 아니므로 정확한 OS 프로세스 종료 시각으로 단정하지 않는다.')
a('- 마지막 시작 행은 Qwen2.5-3B가 라우팅한 tool 경로다. 매우 짧은 이 한 행의 지연을 Groq API 일반 응답 속도로 해석하지 않는다.')
a();a('| 콘솔 파일 | 파일 수정 시각 KST | 확인 내용 |');a('|---|---|---|')
for p in sorted((ROOT/'results/logs').glob('*.log')):
 notes='이전 일자의 콘솔 로그, 11월 18일 종료 증거 아님'
 if p.stat().st_size==0:notes='0바이트, 실제 실행 결과 확인 불가'
 if p.name=='groq-paper-eval-v1.log':notes='2026-11-09의 429 재시도 기록에서 끝남. 최신 Groq C/D 콘솔 기록 아님'
 a(f'| {link(str(p.relative_to(ROOT)))} | {datetime.fromtimestamp(p.stat().st_mtime,tz).strftime("%Y-%m-%d %H:%M:%S")} | {notes} |')
a();a('## 4. 11월 18일 당일 수행분')
a();a('시간 필터는 파일명이나 수정일이 아니라 `started_at`의 KST 날짜다. **133건 모두 Groq D, `provider=composite`, `execution_mode=adaptive`**이다. `composite`는 Groq와 로컬 Ollama 결합 프로필을 뜻하며 모의 모델이라는 뜻이 아니다.')
a();a('| 계획/라우터 → 실행 모델 | 당일 시작 저장 건수 | 고유 문항 | 정답 | 정답률 |');a('|---|---:|---:|---:|---:|')
dayfile=next(f for f in files if f['day_rows']);dayall=[]
for r in rows_by_file[dayfile['path']]:
 if datetime.fromisoformat(r['started_at']).astimezone(tz).date().isoformat()=='2026-11-18':dayall.append(r)
for m in sorted({r['model_id'] for r in dayall}):
 rr=[r for r in dayall if r['model_id']==m];st=stats(rr);label=' → '.join(disp(x) for x in m.split('__to__'))
 a(f'| {label} | {st["n"]} | {st["cases"]} | {st["correct"]} | {pct(st["correct"],st["n"])} |')
daystats=s['all_day_stats']
a(f'| **당일 합계** | **133** | **75** | **122** | **{pct(122,133)}** |')
a();a('- 당일 최초 시작: **00:02:27.206528 KST**(R13 768행), 마지막 시작: **10:23:18.669923 KST**(R13 900행)。')
a('- 당일 부분집합의 반복 번호는 1~5이며, 프로필·문항별 관측 반복 수는 1~4회다. 당일에 각 문항을 새로 5회 반복한 것이 아니다. 프로필별 49문항은 서로 겹치므로 98문항으로 합산하지 않는다.')
a(f'- 당일 평균 지연 **{daystats["mean_seconds"]:.3f}초**, P95 **{daystats["p95_seconds"]:.3f}초**, 표본 133건. 실행 오류 0건, 반환됐으나 Oracle 오답 11건. 당일 키 중복 추가 행 0개.')
a('- 전날 23:53:13.274422 KST에 시작한 R13 767행은 지연을 더하면 당일 00:02:27.165902 KST에 끝난 것으로 계산된다. 따라서 **시작일 기준 133건**, 계산상 반환일 기준 **134건**이다. 전날 시작 1건을 섞어 두 기준의 분모를 혼용하지 않는다.')
a();a('## 5. 누적 본평가 모델별 실행 방식별 결과')
a();a('범위는 이름이 정확히 `paper-eval-v1.jsonl`로 끝나는 15개 파일이다. 고유 키는 `(run_id, model_id, case_id, repeat_id)`이며 같은 키는 파일 기록 순서상 마지막 행을 채택한다. 완전 기록된 프로필은 90문항 × 5회 = 450건이다. C/D는 각 방향이 별도 프로필이므로 파일 단위로는 900건이다.')
a();a('프로필의 `X → Y`는 Router/Planner가 X, Executor가 Y라는 뜻이다. C/D의 Validator는 프로필의 `validator_model`을 따른다. D에서 tool 경로를 택하면 Y 모델을 호출하지 않을 수 있다.')
a();a('### 5.1 단일 모델 A와 기존 함수 B')
a();a('| 모델 | 현재 방식 | 기록/계획 | 고유 문항 | 문항당 관측 반복 | 정답/기록 | 정답률 | 실행 오류 | 평균 지연 초 | P95 초 | 근거 |');a('|---|---|---:|---:|---|---:|---:|---:|---:|---:|---|')
for f in files:
 st=f['stats'];g=next(iter(rows_by_file[f['path']]))['experimental_group']
 if g not in 'AB':continue
 a(f'| {fam(f["path"])} | {g} {"역할별 LLM" if g=="A" else "기존 함수"} | {st["runs"]}/450 | {st["cases"]} | {st["repeats_min"]}~{st["repeats_max"]} | {st["correct"]}/{st["runs"]} | {pct(st["correct"],st["runs"])} | {sum(st["errors"].values())} | {st["mean_seconds"]:.3f} | {st["p95_seconds"]:.3f} | {ids[f["path"]]} |')
a();a('Gemini B/C/D의 `paper-eval-v1` 파일은 없다. 과거 18문항 파일럿의 Gemini B/C/D를 가져와 90문항 완료처럼 기재하지 않는다.')
a();a('### 5.2 두 모델 C와 적응형 D의 방향별 결과')
a();a('| 계열 | 현재 방식 | Router/Planner → Executor | 기록 | 문항×반복 | 정답 | 정답률 | 오류 | 평균 초 | P95 초 | 근거 |');a('|---|---|---|---:|---|---:|---:|---:|---:|---:|---|')
for f in files:
 g=rows_by_file[f['path']][0]['experimental_group']
 if g not in 'CD':continue
 for m,st in f['profile_stats'].items():
  label=' → '.join(disp(x) for x in m.split('__to__'))
  a(f'| {fam(f["path"])} | {g} | {label} | {st["runs"]} | {st["cases"]}×{st["repeats_min"]} | {st["correct"]} | {pct(st["correct"],st["runs"])} | {sum(st["errors"].values())} | {st["mean_seconds"]:.3f} | {st["p95_seconds"]:.3f} | {ids[f["path"]]} |')
a();a('### 5.3 Groq A~D 파일 단위 누적 집계')
a();a('| 현재 그룹 | 정답/키数 | 정답률 | 실행 오류 | 평균 지연 초 | P95 秒 |');a('|---|---:|---:|---:|---:|---:|')
groqrows=[]
for f in files:
 if 'groq' not in f['path']:continue
 st=f['stats'];g=rows_by_file[f['path']][0]['experimental_group'];groqrows+=rows_by_file[f['path']]
 a(f'| {g} | {st["correct"]}/{st["runs"]} | {pct(st["correct"],st["runs"])} | {sum(st["errors"].values())} | {st["mean_seconds"]:.3f} | {st["p95_seconds"]:.3f} |')
gst=stats(groqrows)
a(f'| **全体** | **{gst["correct"]}/{gst["n"]}** | **{pct(gst["correct"],gst["n"])}** | **{gst["errors"]}** | **{gst["mean"]:.3f}** | **{gst["p95"]:.3f}** |')
a();a('C/D는 2개 방향 합산이므로 A/B와 표본 수가 다르다. 그룹 집계 정답률만으로 특정 한 모델의 단독 능력이나 동일 조건의 인과 효과를 단정하지 않는다.')
a();a('## 6. 정답 및 실패 유형 해석')
a();a('- 정답은 `oracle_correct is True`. 값, 기대 자료형, 상태 계약을 `src/oracle.py`에서 판정한다. Validator의 `valid` 승인과 독립 Oracle 정답은 다르다.')
a('- `error_type`이 있는 행도 분모에 포함한다. 오류로 실행기가 끝나면 그 전 단계에 정상 Executor 응답이 있었더라도 현재 예외 처리에서는 `oracle_correct=False`로 저장된다.')
a('- 예외 없는 Oracle 오답과 실행 실패를 분리한다. 누적 본평가 최신 시도는 **정답 7,814 + 정상 반환 오답 1,497 + 실행 오류 17 = 9,328건**이다. 전체에는 미완료 Gemini가 포함되어 통합 모델 성능 지표로 권장하지 않는다.')
a();a('| 프로필/그룹 | 최신 실행 오류 | 추적 가능한 원인 | 근거 |');a('|---|---|---|---|')
a('| Groq A | ValueError 5건 | `SCHEMA_TYPE_expected`: Validator의 expected 필드 스키마 검증에서 실패 | R03, `src/validator.py:16`, `src/parser.py:23` |')
a('| Groq C | ValueError 4건 | `SCHEMA_TYPE_expected`: 같은 Validator 단계 실패 | R10, 예: 845행 traceback |')
a('| Groq D | ValueError 1건 | `PAYLOAD_MISSING_value`: 선택 함수의 payload 인자 바인딩 실패 | R13 219행, `src/adaptive_runner.py:71`, `src/tools.py:113` |')
a('| Qwen2.5-3B B | ValueError 5건 | `PAYLOAD_MISSING_value`: 잘못된 함수 선택 후 필요한 payload 인자 없음 | R06, `src/hybrid_runner.py`, `src/tools.py` |')
a('| Gemini A | ValueError 1건, GeminiQuotaExhausted 1건 | `JSON_PARSE_ERROR`, 일일 무료 API 요청 한도 소진 HTTP 429 | R02, `src/backend.py` |')
a();a('대표 오답은 라벨 대소문자, 숫자/문자열·boolean 자료형, 성공/오류 상태, 문자·공백 수 계산, 등급 판정, 잘못된 tool 선택 등이다. 아래 표의 자료형·상태 오답은 **중복 가능한 부분집합**이므로 합산해 전체 오답 수로 만들지 않는다.')
a();a('| 파일 | 정상 반환 오답 | 자료형 불일치 표시 | 상태 불일치 표시 | Oracle 오답을 valid로 승인 |');a('|---|---:|---:|---:|---:|')
for f in files:
 a(f'| {ids[f["path"]]} | {f["stats"]["returned_wrong"]} | {f["wrong_flags"]["oracle_type_correct"]} | {f["wrong_flags"]["oracle_status_correct"]} | {f["approved_wrong"]} |')
a();a('일부 요청은 정확한 출력 라벨·등급 규칙이 모델에게 충분히 제시됐는지 검토가 필요하다. 현재 프롬프트·출력 계약 차이에서 발생한 오답을 모두 순수 계산 능력 부족이라고 단정하지 않는다. 개발에 노출된 문제도 포함되어 독립 일반화 성능으로 과장하지 않는다.')
a();a('## 7. 평균 및 P95 지연 산출과 해석 한계')
a();a('- 단위: `total_latency_ms / 1000`을 초로 환산. 각 표의 기록 건수와 동일한 지연 표본 수를 확인했다. 실행 오류도 포함하고 같은 키는 최신 시도만 채택했다.')
a('- 평균은 산술평균. P95는 프로젝트 `src/analysis.py:8`과 같은 `sorted(values)[ceil((n-1)*0.95)]`(0부터 시작하는 인덱스)로 계산했다. 실패·긴 대기·이상치를 임의 제거하지 않았다.')
a('- **이 지연은 순수 GPU/모델 추론 지연이 아니다.** `src/experiment_loop.py:26`부터 runner 반환 또는 오류 확정까지 측정하므로 초기 로드, 역할별 여러 호출, 형식 수정, rate-limit 대기, HTTP 재시도와 Oracle 채점이 포함될 수 있다. JSONL 쓰기는 측정 뒤 수행한다. 요청서의 Oracle 제외 지연 정의와 다르다.')
a('- Groq의 같은 run_id를 여러 날 재개하는 동안 요청 대기·429 정책 코드가 변경됐다. 현재 백엔드는 일반 요청 전 최소 4초 및 429가 요청한 대기를 사용한다. 과거 모든 행이 현재 코드·설정으로 생성됐다고 보증할 코드 커밋·유효 설정 전체 스냅샷이 각 행에 없다. 호스트/API 혼합 결과를 순수 모델 속도 순위로 사용하지 않는다.')
a();a('### 7.1 기록된 Groq 대기 시간의 규모')
a();a('아래는 `llm_calls`가 있는 행만 대상으로 역할별 telemetry를 합산한 뒤 평균낸 값이다. 오류 행에서는 중간 응답·telemetry가 보존되지 않을 수 있다. `_provider_latency_ms`는 HTTP 서비스 관측 시간이며 원격 내부 추론 시간 자체가 아니다.')
a();a('| Groq 그룹 | 서비스 관측 지연 평균 초 | 요청 간격 대기 평균 초 | 재시도 대기 평균 초 |');a('|---|---:|---:|---:|')
for f in files:
 if 'groq' not in f['path']:continue
 g=rows_by_file[f['path']][0]['experimental_group'];v=f['mean_telemetry_seconds']
 a(f'| {g} | {v["_provider_latency_ms"]:.3f} | {v["_rate_limit_wait_ms"]:.3f} | {v["_retry_wait_ms"]:.3f} |')
a();a('예를 들어 B의 총 지연 평균은 약 245초인 반면 재시도 대기 평균이 약 240초다. Groq B의 긴 총 지연을 Python 함수 계산이 느리기 때문이라고 해석할 수 없다. D는 tool 경로에서 상대 Executor LLM이 호출되지 않아 방향별 지연 차이가 크다.')
a();a('## 8. 7,200건 계획과 현재 실적의 관계')
a();a('### 8.1 요청서 기준 7,200건')
a();a(f'근거 {link("Experiment_1_Implementation_Request.md")}의 계획은 **3모델 × 4방식 × 20문항 × 30회 = 7,200 실행**이며 정상 경로 전체 LLM 호출은 9,000회다. 실행 건수와 LLM 호출 수를 혼동하지 않는다.')
a();a('| 항목 | 요청서 원계획에 대한 확인 결과 |');a('|---|---|')
a('| 12조건 × 조건당 600건 | 전용 설정·실행 완료 로그 확인되지 않음 |')
a('| 요청 A 직접 실행 | 단일 첫 응답 채점 조건에 부합하는 전용 결과 확인되지 않음 |')
a('| 요청 B 동일 모델 LLM 위임 | 별도 세션·2호출·무수정 첫 시도 조건의 전용 결과 확인되지 않음 |')
a('| 요청 C 함수명·인자 생성 | 기존 B의 결정론적 인자 바인딩과 달라 동일 실적으로 인정 불가 |')
a('| 요청 D 코드 생성·격리 실행 | 구현·스모크·전체 실행 결과 확인되지 않음 |')
a('| 확인된 원계획 완료 | **0/7,200건**. 전용 완료 근거를 확인하지 못함 |')
a('| 원계획 미확인 분량 | **7,200건 전부 이행 미확인**. 실제 미호출 여부의 단정과 구분 |')
a('| 원계획 중복 | 원계획 실행 로그 자체가 식별되지 않아 산정 불가 |')
a();a('`cases/test_cases.json`에 20문항이 있다는 사실만으로 30회 반복·새 A~D 실험이 실행됐다고 볼 수 없다. 현재 동결셋 manifest는 **Current A-D architecture; Experiment_1_Implementation_Request.md excluded**라고 명시한다.')
a();a('### 8.2 현재 코드의 본평가 목표를 별도 계산')
a();a('현재 실행 스크립트 기준 Qwen2.5-3B A/B 900건 + Qwen3-8B·Qwen3-14B·Groq·Gemini 각 2,700건 = **11,700건**으로 별도 정리할 수 있다. 이는 요청서의 단일 7,200건 계획을 대체하거나 달성했다고 주장하기 위한 수치가 아니다.')
a();a('| 범위 | 원시 행 | 고유 실행 키 | 미실행 키 | 최신 오류 키 | 상태 |');a('|---|---:|---:|---:|---:|---|')
for family,target in [('Qwen2.5-3B',900),('Qwen3-8B',2700),('Qwen3-14B',2700),('Groq GPT-OSS-120B',2700),('Gemini 3.5 Flash-Lite',2700)]:
 ff=[f for f in files if fam(f['path'])==family];n=sum(f['unique_keys'] for f in ff);raw=sum(f['raw_rows'] for f in ff);err=sum(sum(f['stats']['errors'].values()) for f in ff)
 a(f'| {family} | {raw} | {n} | {target-n} | {err} | {"전체 키 기록 완료" if n==target else "미완료"} |')
a('| **합계** | **9,342** | **9,328** | **2,372** | **17** | 정상 반환 9,311, 실행 오류 17 |')
a();a('Gemini 미실행 2,372건은 A 잔여 122 + B 450 + C 900 + D 900이다. 현재 정책으로 재개할 때 재시도 대상은 미실행 2,372건 외에 오류 키 17건도 있을 수 있다. 오답이지만 예외 없는 응답은 completed 키로 간주되어 자동 재개에서 보통 다시 실행되지 않는다.')
a();a('### 8.3 중복 행과 재시도')
a();a('본평가 중복은 **11개 실행 키에 추가 시도 14행**이다. 모든 추가 행은 이전 행이 실행 오류였던 키의 재시도다. 이전에 예외 없이 완료한 키를 다시 실행한 중복은 이 범위에서 확인되지 않았다. 모델 내부 JSON 수정 호출 및 HTTP 429 재시도는 한 JSONL 행 안의 추가 호출일 수 있으며 이 14행과 별개다.')
a();a('| 파일 | 중복 키 | 총 시도 | 행 번호 | 시도별 오류 유형 |');a('|---|---|---:|---|---|')
for d in s['duplicates']:
 a(f'| {ids[d["path"]]} | {d["key"][2]}, 반복 {d["key"][3]} | {d["attempts"]} | {", ".join(map(str,d["lines"]))} | {" → ".join(x or "없음" for x in d["error_types"])} |')
a();a('최초 저장 시도만 채택하면 Groq A는 **375/450(83.33%)**, 최신 시도는 **377/450(83.78%)**다. Gemini A는 최초 **271/328(82.62%)**, 최신 **273/328(83.23%)**다. 단, 최초 저장 행에도 내부 수정·HTTP 재시도가 이미 포함될 수 있으므로 이것도 요청서의 무재시도 첫 모델 호출 정확도는 아니다.')
a();a('전체 `results/**/*.jsonl`의 파일 내부 추가 행은 58개지만 본평가 외 개발·스모크·과거 설계까지 포함한다. 14행과 58행의 범위를 구분하고, 설정이 다른 파일 간 같은 문항·반복 번호를 무조건 중복으로 삭제하지 않는다.')
a();a('## 9. 실제 모델 실험과 모의 테스트 구분')
a();a('| 구분 | 확인된 근거 | 실험 실적으로 취급 |');a('|---|---|---|')
a('| 본평가 원시 JSONL | provider, model_id, planner/executor/validator 원시 응답, usage·지연, 오류 traceback, config 및 실행 스크립트가 연결됨 | 실제 모델 호출 경로의 저장 결과로 분류. 외부 API 청구·서버 측 실행 원장은 별도 검증하지 못함 |')
a('| C/D의 composite | Groq 또는 llama_cpp 모델과 Ollama 모델을 결합한 config, 역할별 llm_calls | 모의 모델이 아님. 두 방향별 결과 분리 |')
a('| 스모크 결과 | `results/raw/*smoke*.jsonl`, 실제 backend로 실행하는 CLI | smoke라는 이유만으로 mock이 아님. 본평가에 합산하지 않음 |')
a('| 모의 단위 테스트 | `tests/test_core.py`의 `MagicMock`, `patch(src.backend.urlopen)`, `FakeBackend`, `provider=fake`, `model=fake` | 실제 모델 품질·완료 건수에 합산 금지 |')
a('| telemetry 모의 로그 | `tests/test_core.py:347`의 FakeBackend와 TemporaryDirectory 내 `telemetry.jsonl` | 테스트 실행 중 임시 생성·제거되며 영속 본평가 로그가 아님 |')
a('| negative controls | `results/raw/hybrid-main-001-negative-controls.jsonl` 1,800행. `scripts/run_negative_controls.py`가 결과를 변조해 결정론적 validator 검사 | 추가 LLM 추론 1,800건이 아님. 정상 모델 평가로 합산 금지 |')
a('| 미설정 모델 과거 기록 | `model_id=REPLACE_WITH_ACTUAL_MODEL_ID`인 과거 로그 60행 | 실제 모델 성공 실험으로 인정 불가. 관련 provider 표기만으로 성공을 주장하지 않음 |')
a();a('현재 `tests/test_core.py`에는 `test_` 메서드 29개가 정의돼 있다. 코드만으로 2026-11-18에 29개가 실행·통과했다고 증명할 영속 테스트 결과물은 확인되지 않았다. 과거 대화의 “29개 통과”와 당일 실제 모델 133건을 합치지 않는다. 이번 점검에서는 재실행하지 않았다.')
a();a('본평가의 `provider=fake`/`model=fake` 표기 행은 없었다. 다만 이는 외부 서버가 실제 어떤 가중치를 사용했는지까지 독립 인증한 것은 아니다. 모델 식별은 원시 로그와 설정의 ID를 따른다. Groq/Gemini는 외부 API 비교군이고 로컬 모델은 Qwen 계열이다.')
a();a('## 10. 재현성과 논문 반영 전 확인 항목')
a();a('- 동결 평가셋: 90문항, 18개 기반 기능×5변형. 각 완전 프로필은 5회 반복. 기대 20문항×30회와 다르다.')
a('- 데이터 SHA256: `e3a8a2e522c25678953f3897737c5891222beb10d0ffa626e18f78d32d0da8fa`. 본평가 9,342행의 `case_hash`를 현재 문항 JSON의 정렬 직렬화 해시와 대조한 결과 누락 0, 불일치 0. 다만 문제 명세의 적절성·미공개성을 보장하는 검사는 아니다.')
a('- 8B·14B 현재 config는 `n_ctx=4096`, `n_gpu_layers=0`, `n_threads=10`, `n_batch=128`이다. 코드·설정에 의한 CPU 실행 구성이지 모든 실행 당시 하드웨어를 독립 측정한 기록은 아니다. 모델 가중치 파일 해시·엔진 버전·GPU 사용량이 각 행에 저장되지 않아 가중치 동일성·자원별 속도 비교에는 추가 증빙이 필요하다.')
a('- Validator 실패가 발생하면 이미 계산된 Executor 결과가 최종 오류 행에 보존되지 않을 수 있다. 따라서 “실행 오류=모델 계산 실패”라고 단정하지 말고 위 실패 단계를 보고한다.')
a('- 독립 Oracle을 유지하되, 정확한 대문자 라벨·상태·자료형을 요구하는 문항은 사용자 요청에 반환 계약이 충분히 공개됐는지 점검해야 한다.')
a('- `src/analysis.py`의 반복 일관성은 오류 없는 반환값만 집계하며 상태·처리 실패를 모두 포함하는 요청서 정의와 다르다. 반복 성공과 반복 정답을 구분해야 한다.')
a('- 보고서의 9,328건을 무수정 첫 시도 실험, 요청된 A/B/C/D, 산업안전 현장 실증 또는 ABISP 서비스 연동 완료로 바꾸어 인용하지 않는다. 현재는 범용 함수·문항 기반 실행 방식 검증 결과다.')
a();a('## 11. 근거 파일 색인')
a();a('### 11.1 본평가 원시 파일')
a();a('상대경로는 프로젝트 루트 기준이다. R01~R15는 위 표의 근거 식별자다.')
a();a('| ID | 파일 경로 | 원시 행 | 고유 키 | 추가 행 |');a('|---|---|---:|---:|---:|')
for f in files:a(f'| {ids[f["path"]]} | {link(f["path"])} | {f["raw_rows"]} | {f["unique_keys"]} | {f["extra_attempt_rows"]} |')
a();a('### 11.2 코드와 설정 근거')
a();a('| 확인 사항 | 근거 파일 |');a('|---|---|')
for label,paths in [
('7,200건 원계획과 새 A~D',['Experiment_1_Implementation_Request.md']),
('현재 CLI·작업 구성·저장',['main.py','src/experiment_loop.py','src/logging_store.py']),
('A/B/C/D 실동작',['src/runner.py','src/hybrid_runner.py','src/multi_llm_runner.py','src/adaptive_runner.py']),
('기존 함수와 채점',['src/tools.py','src/hybrid_validator.py','src/oracle.py','src/parser.py']),
('역할별 호출·형식 재시도',['src/planner.py','src/executor.py','src/validator.py']),
('모델 호출·HTTP 재시도',['src/backend.py']),
('집계·P95·최신 시도 채택',['src/analysis.py']),
('실제 모델과 모의 모델 구분',['tests/test_core.py','scripts/test_groq_connection.py','scripts/run_negative_controls.py']),
('동결 데이터와 범위',['cases/delegation_evaluation_v1.json','cases/delegation_evaluation_v1.manifest.json']),
('본평가 진입점',['scripts/run_paper_evaluation.sh','scripts/run_groq_paper_evaluation.sh','scripts/run_groq_experiment.py']),
('Qwen3·Gemini 실행',['scripts/run_qwen3_8b_experiment.py','scripts/run_qwen3_14b_experiment.py','scripts/run_gemini_experiment.py']),
('현재 모델별 구성',['config/groq_group_a_llm_only.json','config/groq_group_c_multi_llm.json','config/groq_group_d_adaptive.json','config/qwen3_8b_group_a_llm_only.json','config/qwen3_14b_group_a_llm_only.json','config/gemini_group_a_llm_only.json']),
('과거 파일럿 분리',['results/pilot/pilot-18cases-2026-11-08/README.md']),
('본 점검 산식·증거 스냅샷',['tmp/test_review/inspect_logs.py','tmp/test_review/audit_snapshot.json','tmp/test_review/write_report.py'])]:
 a(f'| {label} | '+', '.join(link(p) for p in paths)+' |')
a();a('### 11.3 전수 조사 파일별 보존 해시')
a();a('다음 표는 실험일·설계가 다른 파일까지 포함하는 재고 목록이며 본평가 성능 표가 아니다. SHA256 전체 값은 `tmp/test_review/audit_snapshot.json`에도 있다. negative controls의 키 구조는 본평가 키와 달라 그 unique 수를 모델 실행 건수로 해석하지 않는다.')
a();a('| 경로 | 유효 행 | 11월18일 시작 행 | SHA256 |');a('|---|---:|---:|---|')
for f in s['files']:a(f'| {link(f["path"])} | {f["raw_rows"]} | {f["day_rows"]} | `{f["sha256"]}` |')
a();a('## 12. 최종 판정')
a();a('**11월 18일에는 기존 적응형 D의 잔여 실제 모델 실험이 진행되어 Groq 누적 2,700키 기록이 끝났다. 요청된 직접 실행·동일 모델 위임·모델 생성 인자 함수 호출·Python 코드 생성 실행의 새 7,200건 실험이 완료됐다는 근거는 없다.** 논문에서는 본 보고서의 현재 실동작·데이터·반복 수·재시도 정책·실패 분모를 그대로 밝히고, 새 실험 1의 결과와 구분해야 한다.')
# Clean accidental mixed-language labels from draft scaffolding.
text='\n'.join(L)+'\n';text=text.replace('키数','키 수').replace('P95 秒','P95 초').replace('**全体**','**전체**').replace('。','.')
(ROOT/'today_test_review.md').write_text(text,encoding='utf-8')
print('Saved',ROOT/'today_test_review.md','lines',len(text.splitlines()),'bytes',len(text.encode()))
