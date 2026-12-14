from pathlib import Path
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import json,csv,collections,statistics,math,hashlib,re
ROOT=Path(__file__).resolve().parents[2];TZ=ZoneInfo('Asia/Seoul')
s=json.loads((ROOT/'tmp/test_review/audit_snapshot.json').read_text())
for f in s['files']:
 assert hashlib.sha256((ROOT/f['path']).read_bytes()).hexdigest()==f['sha256'],f['path']
manifest=json.loads((ROOT/'results/pilot/pilot-18cases-2026-11-08/manifest.json').read_text())
pilotpaths={r['result'] for r in manifest['experiments']}
main=[f for f in s['files'] if f['path'].endswith('paper-eval-v1.jsonl')]
labels={f['path']:f'R{i:02d}' for i,f in enumerate(main,1)}
for r in manifest['experiments']:
 assert hashlib.sha256((ROOT/r['result']).read_bytes()).hexdigest()==r['result_sha256']
def link(p):return f'[{p}]({p})'
def rate(k,n):return f'{100*k/n:.2f}%' if n else '—'
def name(p):
 return 'Qwen2.5-3B' if 'qwen2-5-3b' in p else 'Qwen3-8B' if 'qwen3-8b' in p else 'Qwen3-14B' if 'qwen3-14b' in p else 'Groq GPT-OSS-120B' if 'groq' in p else 'Gemini 3.5 Flash-Lite'
def pretty(m):
 names={'qwen2.5:3b':'Qwen2.5-3B','llama3.2:3b':'Llama3.2-3B','qwen3-8b-q4-k-m':'Qwen3-8B Q4_K_M','qwen3-14b-q4-k-m':'Qwen3-14B Q4_K_M','openai/gpt-oss-120b':'GPT-OSS-120B','groq-openai-gpt-oss-120b':'GPT-OSS-120B','gemini-3.5-flash-lite':'Gemini 3.5 Flash-Lite'}
 return ' → '.join(names.get(x,x) for x in m.split('__to__'))
def records(p):return [json.loads(l) for l in (ROOT/p).read_text().splitlines() if l.strip()]
def group(f):return next(iter(f['stats']['modes']),None)
def timestamp(r):
 try:return datetime.fromisoformat(r['started_at']).astimezone(TZ)
 except (KeyError,TypeError,ValueError):return None
cache={f['path']:records(f['path']) for f in s['files']}
def dates(f):
 vals=[t for r in cache[f['path']] if (t:=timestamp(r))]
 return f'{min(vals).strftime("%m-%d")}~{max(vals).strftime("%m-%d")}' if vals else '시작시각 없음'
def cat(f):
 p=f['path'];b=Path(p).name
 if p in pilotpaths:return '18문항 동결 파일럿'
 if p.endswith('paper-eval-v1.jsonl'):return '90문항 본평가'
 if 'negative-controls' in b:return '변조 대조군'
 if b=='hybrid-main-001.jsonl':return '20문항 Hybrid 본실험'
 if re.fullmatch(r'(hybrid-)?pilot-\d+\.jsonl',b):return '초기 파일럿'
 if re.fullmatch(r'group-[abcd]-.+-001-qwen2-5-3b\.jsonl',b):return '20문항 과거 A~D'
 if b.endswith('qwen2-5-3b-structured-18-v3.jsonl'):return '18문항 과거 A~D'
 return '개발 및 스모크'
category=collections.defaultdict(list)
for f in s['files']:category[cat(f)].append(f)
L=[]
def a(t=''):L.append(t)
a('# LLM 함수 위임 실험 전체 이력 및 완료 결과 종합')
a();a(f'- 정리 기준일: **2026년 11월 18일 한국시간**. 문서 작성 시각: {datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S KST")}.')
a(f'- 프로젝트: `{ROOT}`.')
a('- 반영 범위: 로컬 프로젝트에 보존된 2026년 11월 3일~18일의 실험 관련 기록. Groq A~D 2,700건 기록 완료를 반영한다.')
a('- 근거: 원시 JSONL 130개, 동결 파일럿 CSV·manifest, 데이터·설정·실행 코드, 당일 상세 점검 보고서. 사용자 확인 시각인 11월 18일 10:59와 원시 로그의 실행 시작·반환 추정 시각을 구분한다.')
a('- 결과를 다시 생성하기 위한 모델 호출은 하지 않았으며 원시 로그를 수정하지 않았다. 과거 개발 단계·파일럿·본평가를 하나의 성능 실험으로 합치지 않는다.')
a();a('## 1. 실험 목적')
a();a('본 프로젝트의 목적은 **(주)온브랜딩 ABISP 산업안전플랫폼의 Report 자동화에서 Local LLM이 직접 처리할 작업과 기존 Python 함수 또는 다른 모델에 위임할 작업을 구분하고, 위임 결과를 검증하는 절차를 정립하는 것**이다.')
a();a('현재 문항은 산술·문자열·조건 판정·자료 변환 등의 범용 기능을 검증한다. ABISP의 실제 보고서, 센서·이벤트 기록 또는 현장 데이터로 서비스 연동·안전 의사결정까지 검증한 결과는 아니다. 적용 목표와 완료한 검증 범위를 구분한다.')
a();a('## 2. 실험 설계와 명칭')
a();a('### 2.1 실제 실행한 A~D')
a();a('| 현재 그룹 | 실행 구조 | 핵심 구성 |');a('|---|---|---|')
a('| A | 동일 모델의 Planner → Executor → Validator | 역할별 독립 호출 후 Oracle 사후 채점. 단일 직접 호출이 아님 |')
a('| B | Router LLM → 기존 Python 함수 → 결정론적 Validator | LLM은 함수명 선택, 인자는 payload에서 코드로 바인딩 |')
a('| C | Router/Planner LLM → 별도 Executor LLM → Validator | 두 모델의 방향을 바꾸어 각각 평가 |')
a('| D | Router LLM → 기존 Python 함수 또는 별도 Executor LLM | 적응형 경로 선택. 일부 도구를 제한해 LLM 분기도 평가 |')
a();a('C/D의 표기 `X → Y`에서 X는 Router/Planner, Y는 Executor 모델이다. Validator는 프로필 설정을 따르며, D의 tool 경로에서는 Y를 호출하지 않을 수 있다. Planner·Executor·Router의 형식 수정 호출 및 HTTP 재시도가 존재한다.')
a();a(f'근거: {link("src/runner.py")}, {link("src/hybrid_runner.py")}, {link("src/multi_llm_runner.py")}, {link("src/adaptive_runner.py")}, {link("src/experiment_loop.py")}.')
a();a('### 2.2 별도 요청서의 새 실험 1')
a();a('`Experiment_1_Implementation_Request.md`는 A 직접 실행, B 동일 모델 LLM 위임, C 모델이 함수명·인자를 만드는 기존 함수 호출, D Python 코드 생성·격리 실행을 요구한다. 그 계획의 **3모델 × 4방식 × 20문항 × 30회 = 7,200건**은 현재 실행 A~D의 설계와 다르다. 코드 생성·실행 D 및 해당 7,200건의 완료 근거는 확인되지 않았다. 본 문서의 완료 실적을 새 실험 1 완료로 해석하지 않는다.')
a();a('## 3. 자료와 실험 단계의 전체 구성')
a();a('아래 분류는 파일명·동결 manifest·로그 구조를 이용한 **보존 자료의 분류**다. 동일 문항 ID라도 데이터·프롬프트·모델 조합이 다른 실험일 수 있다. 파일별 최신 키 합계는 파일 간 독립·미공개 문항 수 또는 하나의 논문 실험 실행 수가 아니다.')
a();a('| 단계 | 파일 수 | 원시 행 | 파일별 고유 키 합계 | 문항 및 반복 구조 |');a('|---|---:|---:|---:|---|')
order=['초기 파일럿','20문항 Hybrid 본실험','변조 대조군','20문항 과거 A~D','18문항 과거 A~D','개발 및 스모크','18문항 동결 파일럿','90문항 본평가']
descriptions={'초기 파일럿':'20문항, 프로필별 대체로 5회; 초기 pilot-001은 일부·모델 미설정 포함','20문항 Hybrid 본실험':'20문항 × 90회 × Llama3.2-3B 1프로필','변조 대조군':'앞선 1,800개 결과를 변조하여 결정론적 검증, 추가 LLM 실험 아님','20문항 과거 A~D':'20문항 × 90회 × 2프로필 × 4그룹','18문항 과거 A~D':'18문항 × 90회 × 2프로필 × 4그룹','개발 및 스모크':'요청 형식·C09 변형·구조화 입력·연결 진단 등 서로 다른 조건','18문항 동결 파일럿':'18문항 × 5회, Gemini/8B 각 A~D 6프로필','90문항 본평가':'18기능×5변형=90문항, 프로필당 5회; Gemini 일부 미완료'}
for c in order:
 fs=category[c];a(f'| {c} | {len(fs)} | {sum(f["raw_rows"] for f in fs):,} | {sum(f["unique_keys"] for f in fs):,} | {descriptions[c]} |')
a(f'| **파일 재고 합계** | **130** | **47,819** | **{sum(f["unique_keys"] for f in s["files"]):,}** | 연구 설계가 달라 통합 정답률은 제시하지 않음 |')
a();a('동결 파일럿 폴더의 CSV는 기존 JSONL에서 파생한 요약이며 새로운 1,080건을 추가 생성한 것이 아니다. 별도 원시 JSONL과 중복 합산하지 않는다. 전체 파일 내부 추가 시도 행은 58개, 그중 90문항 본평가의 추가 시도는 14개다.')
a();a('### 3.1 데이터셋 구분')
a();a('| 자료 | 문항 수 | 역할 및 해석 |');a('|---|---:|---|')
a(f'| {link("cases/test_cases.json")} | 20 | 재구성된 초기 예시. 과거 원본 1,800회 실험과 동일 데이터라는 보증 없음 |')
a(f'| {link("cases/delegation_improved_cases.json")} | 18 | 구조화 입력 및 동결 파일럿. 개발 과정에서 관측된 문항 |')
a(f'| {link("cases/delegation_evaluation_v1.json")} | 90 | 18기능×5변형. 정상 36, 재표현 18, 경계값 18, 스트레스 18 |')
a(f'| {link("cases/delegation_c09_cases.json")} | 10 | C09 위임·계산 오류 검토용 변형 |')
a(f'| {link("cases/direct_c09_case.json")} | 1 | C09 직접 입력 개발용 |')
a();a('90문항 데이터 SHA256: `e3a8a2e522c25678953f3897737c5891222beb10d0ffa626e18f78d32d0da8fa`. 본평가 9,342행의 case_hash는 현재 90문항 데이터와 불일치·누락 0개다. 이는 문항 명세의 적정성이나 미공개성을 보증하는 검사는 아니다.')
a();a('## 4. 초기 및 개발 단계 결과')
a();a('### 4.1 초기 파일럿과 기존 함수 Hybrid')
a();a('| 원시 파일 | 기록 키 | 정답 | 정답률 | 실행 오류 | 해석 |');a('|---|---:|---:|---:|---|---|')
for f in category['초기 파일럿']+category['20문항 Hybrid 본실험']:
 st=f['stats'];err=', '.join(f'{k} {v}' for k,v in st['errors'].items()) or '0'
 note='개발·파싱·함수 경로 검증용'
 if Path(f['path']).name=='pilot-001.jsonl':note='미설정 모델 60개 URLError 포함, 실제 모델 성공 80건이라는 의미 아님'
 if Path(f['path']).name=='hybrid-main-001.jsonl':note='Llama3.2-3B, 20문항×90회. 별도 설계 결과'
 a(f'| {link(f["path"])} | {st["runs"]} | {st["correct"]} | {rate(st["correct"],st["runs"])} | {err} | {note} |')
a();a('Hybrid negative control은 원래 1,800개 결과를 자료형에 따라 변조한 뒤 전부 `validator_decision=invalid`로 거부했다. `oracle_correct=False` 1,800개는 의도적으로 만든 오답을 뜻하며 모델 정확도 0% 실험이 아니다. 도구 재실행 검증의 한정된 오류 검출 근거로만 사용한다.')
a();a(f'근거: {link("results/raw/hybrid-main-001-negative-controls.jsonl")}, {link("scripts/run_negative_controls.py")}, {link("src/hybrid_validator.py")}.')
a();a('### 4.2 과거 20문항 및 18문항 A~D 대규모 기록')
a();a('해당 파일명에 qwen2-5-3b가 있어도 실제로는 **Llama3.2-3B와 Qwen2.5-3B의 2개 프로필**이 포함돼 있다. A/B는 단독 모델 2개, C/D는 양방향 조합으로 해석한다. 90문항 본평가와 데이터·반복·개발 노출이 달라 직접적인 개선율 비교에 사용하지 않는다.')
a();a('| 자료 | 그룹 | 문항 수 | 프로필 수 | 프로필당 반복 | 정답/기록 | 정답률 | 실행 오류 |');a('|---|---|---:|---:|---:|---:|---:|---:|')
for c in ['20문항 과거 A~D','18문항 과거 A~D']:
 for f in sorted(category[c],key=lambda f:f['path']):
  st=f['stats'];g=cache[f['path']][0]['experimental_group'];models={r['model_id'] for r in cache[f['path']]}
  a(f'| {c} | {g} | {st["cases"]} | {len(models)} | {st["repeats_min"]} | {st["correct"]}/{st["runs"]} | {rate(st["correct"],st["runs"])} | {sum(st["errors"].values())} |')
a();a('過去の資料名だけで現行コードの構成が同一と判断しない。')
a();a('### 4.3 その他の開発・スモーク・接続診断')
a();a('`natural-v*`、`request-only-*`、`delegation-all-v1`、`delegation-c09-v1`、`direct-c09-v1`、`structured-18-*`、`smoke-*`等がある。入力方法と依頼の解釈、Unicode・空白の扱い、ツール選択、モデル接続を段階的に検証した記録である。')
a('一部Gemini 2.5 Flash-Lite試行ではHTTPError、AttributeError、GeminiAPIErrorが多発している。API接続・応答処理失敗と計算誤答を区別し、ゼロ正答をそのままモデル能力評価としない。Groq・Qwenのsmokeは実backendを使う経路であり、smokeという名称だけでmockとは判定しない。全ファイルの個別結果は末尾の索引に掲載した。')
a();a('## 5. 18文항 동결 파일럿')
a();a('2026-11-08に凍結した12条件、合計1,080件の開発パイロットである。モデル族ごとに540件。A/Bは90件、C/Dは各方向90件であり、後続90文항評価とは区別する。以下は保存CSVとmanifestのsource hashを照合した結果である。')
a();a('| 계열 | 그룹 | 모델 또는 Router → Executor | 정답/실행 | 정답률 | 실행 오류 | 평균 초 | P95 초 |');a('|---|---|---|---:|---:|---:|---:|---:|')
with (ROOT/'results/pilot/pilot-18cases-2026-11-08/condition_summary.csv').open(newline='') as h:
 pilot=list(csv.DictReader(h))
for r in pilot:
 a(f'| {r["model_family"]} | {r["group"]} | {pretty(r["model_id"])} | {r["correct"]}/{r["runs"]} | {float(r["oracle_accuracy"])*100:.2f}% | {r["error_count"]} | {float(r["latency_mean_ms"])/1000:.3f} | {float(r["latency_p95_ms"])/1000:.3f} |')
a();a('**측정 주의:** Gemini B에는 16,043,827.055ms(약 4시간 27분)의 한 행이 존재한다. 중단·정지된 프로세스의 영향과 일치하나 정확한 원인은 확정되지 않았다. 이 관측으로 평균이 184.331초까지 증가했다. 원시 관측을 임의 삭제하거나 90문항 본평가 지연으로 재사용하지 않는다.')
a();a('파일럿 문항·요청은 개발 중 정리됐기 때문에 일반화 성능의 독립 추정치가 아니다. 8B A/B 100%와 후속90문항의 결과 차이를 단순 성능퇴보라고 해석하지 않는다.')
a();a(f'근거: {link("results/pilot/pilot-18cases-2026-11-08/README.md")}, {link("results/pilot/pilot-18cases-2026-11-08/condition_summary.csv")}, {link("results/pilot/pilot-18cases-2026-11-08/manifest.json")}.')
a();a('## 6. 90문항 본평가 최종 및 중간 결과')
a();a('### 6.1 집계 원칙')
a();a('- `paper-eval-v1.jsonl`로 끝나는 15개 파일을 대상으로 한다. `(run_id, model_id, case_id, repeat_id)`의 최신 시도만 집계한다.')
a('- 완전한 단일 프로필은90문항×5회=450건. A/B는파일당450건, C/D는두방향합쳐파일당900건이다. Gemini A만328건으로 미완료다.')
a('- 정답은독립Oracle의 값·자료형·상태 판정이다. 오류를 분모에 포함한다. 정상 반환 오류와 예외 발생은별도로 보고한다.')
a('- 평균과P95는 total_latency_ms를초로환산하며실행오류와대기시간을포함한다. P95는프로젝트식 `sorted(x)[ceil((n-1)*0.95)]`를사용한다.')
a('- 기록 완료는모든예정키에행이있다는뜻이며 오류없는완료와다르다. 재개 시 오류키를 다시시도할수있다.')
a();a('### 6.2 모델 계열별 완료 현황')
a();a('| 모델 계열 | 기록/현재 계획 | 정답 | 정답률 | 실행 오류 | 상태 |');a('|---|---:|---:|---:|---:|---|')
for family,target in [('Qwen2.5-3B',900),('Qwen3-8B',2700),('Qwen3-14B',2700),('Groq GPT-OSS-120B',2700),('Gemini 3.5 Flash-Lite',2700)]:
 fs=[f for f in main if name(f['path'])==family];n=sum(f['unique_keys'] for f in fs);k=sum(f['stats']['correct'] for f in fs);err=sum(sum(f['stats']['errors'].values()) for f in fs)
 a(f'| {family} | {n:,}/{target:,} | {k:,} | {rate(k,n)} | {err} | {"대상 키 기록 완료" if n==target else "A만 일부 저장"} |')
a();a('上記の合計正答率はA/B/C/Dの標本構成が異なるため、モデル単独の順位を確定する指標ではない。Qwen2.5単独はA/Bのみ、C/Dの同モデルは他モデル族の相手として現れる。')
a();a('### 6.3 모델별 A~D 결과와 지연')
a();a('| 계열 | 현재 그룹 | 정답/기록 | 정답률 | 실행 오류 | 평균 초 | P95 초 | 근거 |');a('|---|---|---:|---:|---:|---:|---:|---|')
for family in ['Qwen2.5-3B','Qwen3-8B','Qwen3-14B','Groq GPT-OSS-120B','Gemini 3.5 Flash-Lite']:
 for f in main:
  if name(f['path'])!=family:continue
  st=f['stats'];g=cache[f['path']][0]['experimental_group']
  a(f'| {family} | {g} | {st["correct"]}/{st["runs"]} | {rate(st["correct"],st["runs"])} | {sum(st["errors"].values())} | {st["mean_seconds"]:.3f} | {st["p95_seconds"]:.3f} | {labels[f["path"]]} |')
a();a('Geminiの90文항B/C/Dは記録なし。18文항で完了したGeminiのB/C/Dをこの表の空欄補完に使わない。')
a();a('### 6.4 C/D 方向別結果')
a();a('| 계열 | 그룹 | Router/Planner → Executor | 정답/450 | 정답률 | 실행 오류 | 평균 초 | P95 초 |');a('|---|---|---|---:|---:|---:|---:|---:|')
for f in main:
 g=cache[f['path']][0]['experimental_group']
 if g not in 'CD':continue
 for m,st in f['profile_stats'].items():
  a(f'| {name(f["path"])} | {g} | {pretty(m)} | {st["correct"]}/450 | {rate(st["correct"],st["runs"])} | {sum(st["errors"].values())} | {st["mean_seconds"]:.3f} | {st["p95_seconds"]:.3f} |')
a();a('### 6.5 2026년 11월18일 Groq 기록 완료')
a();a('| 그룹 | 정답/전체 | 정답률 한 자리 반올림 | 실행 오류 |');a('|---|---:|---:|---:|')
for g,k,n,e in [('A',377,450,5),('B',439,450,0),('C',654,900,4),('D',815,900,1),('전체',2285,2700,10)]:a(f'| {g} | {k:,}/{n:,} | {100*k/n:.1f}% | {e} |')
a();a('- Groq 전체 정답률의 원래 비율은2,285/2,700=84.6296…%이며, 사용자 확인 표의84.6%와 일치한다.')
a('- 사용자가 완료를 확인한 기준시각은2026-11-18 10:59이다. 원시로그 마지막 실행 시작은10:23:18.669923 KST, duration을 더한 계산상 반환은10:23:18.800408 KST이다. 별도프로세스종료타임스탬프는없다.')
a('- 11월18일 시작분은D133건: 정답122, 정상반환오답11, 실행오류0이다. 누적900건중당일부분집합이며, 전날시작후당일반환1건까지포함하면 계산상반환일기준134건이다.')
a('- Groq의원시행은2,707개이며고유키는2,700개다. A의오류키재시도추가7행을중복완료로집계하지않는다.')
a();a('## 7. 실패 유형과 검증기의 한계')
a();a('| 관측 | 내용 |');a('|---|---|')
a('| Groq A 5건 및C 4건 | `SCHEMA_TYPE_expected`, Validator의expected필드형식검증실패. Executor계산자체실패로단정불가 |')
a('| Groq D 1건, Qwen2.5 B 5건 | `PAYLOAD_MISSING_value`, 선택함수인자바인딩실패 |')
a('| Gemini A 2건 | `JSON_PARSE_ERROR` 1건, `GeminiQuotaExhausted` 1건 |')
a('| 정상응답오답 | 라벨대소문자, 숫자와문자열, boolean, 성공/오류상태, 계산·문자수·규칙판정·함수선택불일치 |')
a('| 오답승인 | LLM Validator 또는 도구재실행 검증이일부독립Oracle오답을valid로승인 |')
a();a('例: `NEGATIVE`の代わりに`negative`、数値`1.2`の代わりに文字列`"1.20"`、`DIVISION_BY_ZERO`値は正しいがstatusがerror、文字数要求に単語カウント関数を選ぶ、など。期待ラベルや等級基準が依頼文に十分明示されたかも再点検する必要がある。')
a();a('Bの決定論的Validatorは、選ばれた関数と結果の整合を確認する。選択された関数そのものが利用者要求と合っているかを常に保証するものではない。したがってBでvalidでも独立Oracleでは誤答になり得る。')
a();a('## 8. 処理時間と運用経過')
a();a('Groqは2026-11-09以降の429制限と再開を挟み、B・C・Dを複数日にわたり記録した。最終ファイルのmtimeはBが11-12 18:06:09、Cが11-15 14:14:27、Dが11-18 10:23:18 KSTである。mtimeは実行完了の補助観測であってOSプロセス終了の証明ではない。')
a();a('Groq backendには初期待機2秒、その後4秒、さらに429のサーバ指定待機を60秒で切らず尊重する変更を加えた。同じrun_idに異なる時期の待機設定が混在するため、全行が同一運用条件で生成されたとみなさない。')
a();a('| Groq現グループ | APIサービス観測平均秒 | 間隔待機平均秒 | 再試行待機平均秒 |');a('|---|---:|---:|---:|')
for f in main:
 if 'groq' not in f['path']:continue
 g=cache[f['path']][0]['experimental_group'];v=f['mean_telemetry_seconds'];a(f'| {g} | {v["_provider_latency_ms"]:.3f} | {v["_rate_limit_wait_ms"]:.3f} | {v["_retry_wait_ms"]:.3f} |')
a();a('上表はllm_callsが残る行のみの平均で、失敗行の中間telemetry欠落を含まない。Bの総遅延平均245.341秒の大半は再試行待機約240.442秒でありPython関数の計算時間ではない。APIサービス観測時間も遠隔モデル内部の純推論時間ではない。')
a();a('本評価のtotal_latency_msはrunner開始から戻り/失敗確定までであり、モデルロード、複数役割呼出し、JSON修正、API待機、Oracle採点等が入り得る。ログ書込みは計測後。純推論速度、初回呼出し遅延、GPU単体速度と同一視しない。')
a();a('## 9. 중복 실행과 완료 건수의 의미')
a();a('- 90문항본평가: 원시9,342행 → 최신고유키9,328개。중복된키11개, 추가시도14행。')
a('- 추가14행은Gemini A 2행, Groq A 7행, Qwen2.5 B 5행이다. 앞선행이실행오류였던키의재시도이며정상완료키의무단중복실행은확인되지않았다.')
a('- 최신시도정확도와최초저장시도정확도는구분한다. Groq A 최신377/450, 최초375/450. Gemini A 최신273/328, 최초271/328. 최초저장행도내부JSON·HTTP재시도를포함할수있다.')
a('- 현재설계의11,700개키목표기준미실행은Gemini의2,372건(A122+B450+C900+D900)이다. 별도로최신실행오류17개키가있으며정상반환은9,311개다.')
a('- 과거설계까지포함한47,819행을동일실험완료로표시하거나요청서7,200건을초과달성했다고주장하지않는다.')
a();a('## 10. 실제모델·모의테스트·대조군 구분')
a();a('- 실제호출경로: backend의Ollama·llama_cpp·Groq·Gemini와연결되는원시응답·usage·지연·traceback를근거로분류한다. Groq와Gemini는외부API이며전부Local LLM환경에서실행한것은아니다.')
a('- `provider=composite`는두모델프로필이며mock이아니다. 파일명이smoke여도실제API호출시험일수있다.')
a('- `tests/test_core.py`의MagicMock·patch·FakeBackend는단위검증이다. 현재test_메서드29개가정의되어있으나이번정리는테스트재실행을하지않았고당일29개통과의영속기록도확인하지않았다.')
a('- `hybrid-main-001-negative-controls.jsonl` 1,800행은변조검증이며추가LLM추론1,800건이아니다。')
a('- `pilot-001.jsonl`의REPLACE_WITH_ACTUAL_MODEL_ID 60행은URLError이며모델실험성공으로계상하지않는다.')
a();a('## 11. 결과 해석 및 ABISP 적용 방향')
a();a('1. **既存関数経路Bは高い正答率を示した。** 90文항でQwen3-8B/14Bは100%、Groq97.56%、Qwen2.5-3B94.67%。この有限の入力集合に対する結果であり無条件の無誤差保証ではない。')
a('2. **モデル間委任Cは実行側の組合せで大きく変わった。** Groq→Qwen2.5は58.67%、逆方向は86.67%。計画モデルと実行モデル、検証モデルの役割を明示して報告する必要がある。')
a('3. **Dは現行設計で関数とLLMを併用する選択肢になった。** Qwen3-8B90.33%、14B90.11%、Groq90.56%。Cより高い合算率だが呼出構造と関数利用が異なり、純粋な同条件比較や有意差を主張しない。')
a('4. **14Bへの拡大だけでは精度改善は確認されなかった。** 8B全体84.19%、14B83.74%、差は約0.44ポイント。文항・反復内相関と出力契約の影響があり統計的有意差は検定していない。')
a('5. **ABISPには入力契約・登録関数・結果検証・レビュー状態を含むプロセスとして適用する。** Data Hubの構造化イベントを入力に、件数集計・期間/区域フィルタ・明示ルール判定を登録関数に委任し、Report欄との整合を確認する開発方針が考えられる。これらのABISP専用関数・連動・現場評価が完了したという意味ではない。')
a();a('## 12. 論文に使用できる結果記述案')
a();a('> 本研究では、自然言語要求に対するLLMの役割別実行、決定論的関数への委任、モデル間委任、適応的経路選択を比較した。18種類の機能から構成した90文항を各5回反復し、A/Bは各450件、C/Dはモデル役割の両方向を含む各900件として記録した。Groq上のGPT-OSS-120BとローカルQwen2.5-3Bを組み合わせた評価では、A83.78%、B97.56%、C72.67%、D90.56%を得た。累積2,700件中2,285件が独立Oracleと一致し、実行エラー10件も分母に含めた。これらは再開後の最新試行に基づく値であり、JSON修正およびAPI再試行を禁止した初回呼出し評価ではない。')
a();a('上記記述は方法・結果の素材であり、文献レビューやABISP現場実証を加えた完成論文ではない。旧18文항/20文항結果と混ぜず、モデル版・実行方向・再試行・待機条件・出力契約の限界を併記する。')
a();a('## 13. 今後の未完了項目')
a();a('- Gemini90文항のA残122件とB/C/D未実施2,250件。最終エラー2件も再開対象になり得る。')
a('- 要求書の新実験1: 20文항×30反復、同一モデル委任、モデル生成引数の関数呼出し、生成Pythonの隔離実行。現在のログと別run_idで実装・検証が必要。')
a('- 全呼出し・失敗途中出力の保存、初回/修正後結果の分離、実効設定・コード/モデルハッシュ・エンジン版・ハードウェア計測、待機と純処理時間の分離。')
a('- ABISPのReportスキーマ、実データ利用権、正答規則、未公開評価データ、入出力コネクタと担当者レビューの検証。')
a();a('## 14. 主要根拠資料')
a();a('| 資料 | 内容 |');a('|---|---|')
for p,d in [('today_test_review.md','11月18日の詳細点検、失敗型、重複、コード対照'),('README.md','実行案内、現A~Dと過去データに関する注意'),('Experiment_1_Implementation_Request.md','別設計の新実験1要求'),('cases/delegation_evaluation_v1.manifest.json','90文항構成・データhash・実験1除外'),('src/analysis.py','最新試行集計、平均とP95'),('src/logging_store.py','JSONL保存・既完了キー'),('src/experiment_loop.py','役割別記録、失敗・再開'),('src/backend.py','モデル接続・429再試行'),('src/oracle.py','独立正答判定'),('scripts/run_paper_evaluation.sh','モデル別本評価'),('scripts/run_groq_paper_evaluation.sh','Groq本評価と再開'),('tmp/test_review/audit_snapshot.json','130原始ファイルのSHA256・集計スナップショット')]:a(f'| {link(p)} | {d} |')
a();a('### 14.1 本評価の原始ログ')
a();a('| ID | パス |');a('|---|---|')
for f in main:a(f'| {labels[f["path"]]} | {link(f["path"])} |')
a();a('## 附録 全130ファイルの個別実験索引')
a();a('列の正答は各ファイル内最新キーのOracle正答。復号・データ構造に問題のある行は今回0件。negative controlsには通常精度を表示しない。期間はstarted_atがある行のKST開始日であり、ない場合は不明とした。ファイル名のモデル名ではなくmodel_idを確認する必要がある。')
a();a('| 分類 | 原始ファイル | 開始日範囲2026年KST | 原始行/最新キー | 文항数 | プロフィル文항当反復 | 正答/最新キー | 正答率 | 実行エラー |');a('|---|---|---|---:|---:|---|---:|---:|---|')
for c in order:
 for f in sorted(category[c],key=lambda f:f['path']):
  st=f['stats'];error=', '.join(f'{k}:{v}' for k,v in st['errors'].items()) or '0';acc=rate(st['correct'],st['runs']);correct=f'{st["correct"]}/{st["runs"]}'
  if c=='변조 대조군':acc='해당 없음';correct='거부1,800/1,800';error='모델실행아님'
  a(f'| {c} | {link(f["path"])} | {dates(f)} | {f["raw_rows"]}/{f["unique_keys"]} | {st["cases"]} | {st["repeats_min"]}~{st["repeats_max"]} | {correct} | {acc} | {error} |')
# Text below is localized before writing; source model labels and numbers are preserved.
text='\n'.join(L)+'\n'
translations={
'過去の資料名だけで現行コードの構成が同一と判断しない。':'과거 파일명만으로 당시 코드와 현재 코드가 동일했다고 판단하지 않는다.',
'`natural-v*`、`request-only-*`、`delegation-all-v1`、`delegation-c09-v1`、`direct-c09-v1`、`structured-18-*`、`smoke-*`等がある。入力方法と依頼の解釈、Unicode・空白の扱い、ツール選択、モデル接続を段階的に検証した記録である。':'`natural-v*`, `request-only-*`, `delegation-all-v1`, `delegation-c09-v1`, `direct-c09-v1`, `structured-18-*`, `smoke-*` 등이 있다. 입력 방식과 요청 해석, Unicode·공백 처리, 함수 선택, 모델 연결을 단계적으로 검토한 기록이다.',
'一部Gemini 2.5 Flash-Lite試行ではHTTPError、AttributeError、GeminiAPIErrorが多発している。API接続・応答処理失敗と計算誤答を区別し、ゼロ正答をそのままモデル能力評価としない。Groq・Qwenのsmokeは実backendを使う経路であり、smokeという名称だけでmockとは判定しない。全ファイルの個別結果は末尾の索引に掲載した。':'일부 Gemini 2.5 Flash-Lite 시도에는 HTTPError, AttributeError, GeminiAPIError가 다수 있다. API 연결·응답 처리 실패와 계산 오답을 구분하고 정답 0건을 곧바로 모델 능력 평가로 해석하지 않는다. Groq·Qwen의 smoke는 실제 backend 호출 경로이며 명칭만으로 mock으로 분류하지 않는다. 모든 파일의 개별 결과는 부록에 수록했다.',
'18文항':'18문항','90文항':'90문항','20文항':'20문항',
}
for old,new in translations.items():text=text.replace(old,new)
(ROOT/'experiment_history_summary.md').write_text(text,encoding='utf-8')
print('Saved draft',len(text),'chars')
