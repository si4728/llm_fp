# LLM 함수 위임 실험 전체 이력 및 완료 결과 종합

- 정리 기준일: **2026년 11월 18일 한국시간**. 문서 작성 시각: 2026-11-18 11:17:57 KST.
- 프로젝트: `/home/onbranding/access/access/llm/llm_function_delegation_improved`.
- 반영 범위: 로컬 프로젝트에 보존된 2026년 11월 3일~18일의 실험 관련 기록. Groq A~D 2,700건 기록 완료를 반영한다.
- 근거: 원시 JSONL 130개, 동결 파일럿 CSV·manifest, 데이터·설정·실행 코드, 당일 상세 점검 보고서. 사용자 확인 시각인 11월 18일 10:59와 원시 로그의 실행 시작·반환 추정 시각을 구분한다.
- 결과를 다시 생성하기 위한 모델 호출은 하지 않았으며 원시 로그를 수정하지 않았다. 과거 개발 단계·파일럿·본평가를 하나의 성능 실험으로 합치지 않는다.

## 1. 실험 목적

본 프로젝트의 목적은 **(주)온브랜딩 ABISP 산업안전플랫폼의 Report 자동화에서 Local LLM이 직접 처리할 작업과 기존 Python 함수 또는 다른 모델에 위임할 작업을 구분하고, 위임 결과를 검증하는 절차를 정립하는 것**이다.

현재 문항은 산술·문자열·조건 판정·자료 변환 등의 범용 기능을 검증한다. ABISP의 실제 보고서, 센서·이벤트 기록 또는 현장 데이터로 서비스 연동·안전 의사결정까지 검증한 결과는 아니다. 적용 목표와 완료한 검증 범위를 구분한다.

## 2. 실험 설계와 명칭

### 2.1 실제 실행한 A~D

| 현재 그룹 | 실행 구조 | 핵심 구성 |
|---|---|---|
| A | 동일 모델의 Planner → Executor → Validator | 역할별 독립 호출 후 Oracle 사후 채점. 단일 직접 호출이 아님 |
| B | Router LLM → 기존 Python 함수 → 결정론적 Validator | LLM은 함수명 선택, 인자는 payload에서 코드로 바인딩 |
| C | Router/Planner LLM → 별도 Executor LLM → Validator | 두 모델의 방향을 바꾸어 각각 평가 |
| D | Router LLM → 기존 Python 함수 또는 별도 Executor LLM | 적응형 경로 선택. 일부 도구를 제한해 LLM 분기도 평가 |

C/D의 표기 `X → Y`에서 X는 Router/Planner, Y는 Executor 모델이다. Validator는 프로필 설정을 따르며, D의 tool 경로에서는 Y를 호출하지 않을 수 있다. Planner·Executor·Router의 형식 수정 호출 및 HTTP 재시도가 존재한다.

근거: [src/runner.py](src/runner.py), [src/hybrid_runner.py](src/hybrid_runner.py), [src/multi_llm_runner.py](src/multi_llm_runner.py), [src/adaptive_runner.py](src/adaptive_runner.py), [src/experiment_loop.py](src/experiment_loop.py).

### 2.2 별도 요청서의 새 실험 1

`Experiment_1_Implementation_Request.md`는 A 직접 실행, B 동일 모델 LLM 위임, C 모델이 함수명·인자를 만드는 기존 함수 호출, D Python 코드 생성·격리 실행을 요구한다. 그 계획의 **3모델 × 4방식 × 20문항 × 30회 = 7,200건**은 현재 실행 A~D의 설계와 다르다. 코드 생성·실행 D 및 해당 7,200건의 완료 근거는 확인되지 않았다. 본 문서의 완료 실적을 새 실험 1 완료로 해석하지 않는다.

## 3. 자료와 실험 단계의 전체 구성

아래 분류는 파일명·동결 manifest·로그 구조를 이용한 **보존 자료의 분류**다. 동일 문항 ID라도 데이터·프롬프트·모델 조합이 다른 실험일 수 있다. 파일별 최신 키 합계는 파일 간 독립·미공개 문항 수 또는 하나의 논문 실험 실행 수가 아니다.

| 단계 | 파일 수 | 원시 행 | 파일별 고유 키 합계 | 문항 및 반복 구조 |
|---|---:|---:|---:|---|
| 초기 파일럿 | 9 | 880 | 880 | 20문항, 프로필별 대체로 5회; 초기 pilot-001은 일부·모델 미설정 포함 |
| 20문항 Hybrid 본실험 | 1 | 1,800 | 1,800 | 20문항 × 90회 × Llama3.2-3B 1프로필 |
| 변조 대조군 | 1 | 1,800 | 1,800 | 앞선 1,800개 결과를 변조하여 결정론적 검증, 추가 LLM 실험 아님 |
| 20문항 과거 A~D | 4 | 14,400 | 14,400 | 20문항 × 90회 × 2프로필 × 4그룹 |
| 18문항 과거 A~D | 4 | 12,960 | 12,960 | 18문항 × 90회 × 2프로필 × 4그룹 |
| 개발 및 스모크 | 88 | 5,557 | 5,513 | 요청 형식·C09 변형·구조화 입력·연결 진단 등 서로 다른 조건 |
| 18문항 동결 파일럿 | 8 | 1,080 | 1,080 | 18문항 × 5회, Gemini/8B 각 A~D 6프로필 |
| 90문항 본평가 | 15 | 9,342 | 9,328 | 18기능×5변형=90문항, 프로필당 5회; Gemini 일부 미완료 |
| **파일 재고 합계** | **130** | **47,819** | **47,761** | 연구 설계가 달라 통합 정답률은 제시하지 않음 |

동결 파일럿 폴더의 CSV는 기존 JSONL에서 파생한 요약이며 새로운 1,080건을 추가 생성한 것이 아니다. 별도 원시 JSONL과 중복 합산하지 않는다. 전체 파일 내부 추가 시도 행은 58개, 그중 90문항 본평가의 추가 시도는 14개다.

### 3.1 데이터셋 구분

| 자료 | 문항 수 | 역할 및 해석 |
|---|---:|---|
| [cases/test_cases.json](cases/test_cases.json) | 20 | 재구성된 초기 예시. 과거 원본 1,800회 실험과 동일 데이터라는 보증 없음 |
| [cases/delegation_improved_cases.json](cases/delegation_improved_cases.json) | 18 | 구조화 입력 및 동결 파일럿. 개발 과정에서 관측된 문항 |
| [cases/delegation_evaluation_v1.json](cases/delegation_evaluation_v1.json) | 90 | 18기능×5변형. 정상 36, 재표현 18, 경계값 18, 스트레스 18 |
| [cases/delegation_c09_cases.json](cases/delegation_c09_cases.json) | 10 | C09 위임·계산 오류 검토용 변형 |
| [cases/direct_c09_case.json](cases/direct_c09_case.json) | 1 | C09 직접 입력 개발용 |

90문항 데이터 SHA256: `e3a8a2e522c25678953f3897737c5891222beb10d0ffa626e18f78d32d0da8fa`. 본평가 9,342행의 case_hash는 현재 90문항 데이터와 불일치·누락 0개다. 이는 문항 명세의 적정성이나 미공개성을 보증하는 검사는 아니다.

## 4. 초기 및 개발 단계 결과

### 4.1 초기 파일럿과 기존 함수 Hybrid

| 원시 파일 | 기록 키 | 정답 | 정답률 | 실행 오류 | 해석 |
|---|---:|---:|---:|---|---|
| [results/raw/hybrid-pilot-001.jsonl](results/raw/hybrid-pilot-001.jsonl) | 100 | 28 | 28.00% | ValueError 67 | 개발·파싱·함수 경로 검증용 |
| [results/raw/hybrid-pilot-002.jsonl](results/raw/hybrid-pilot-002.jsonl) | 100 | 90 | 90.00% | 0 | 개발·파싱·함수 경로 검증용 |
| [results/raw/hybrid-pilot-003.jsonl](results/raw/hybrid-pilot-003.jsonl) | 100 | 95 | 95.00% | ValueError 5 | 개발·파싱·함수 경로 검증용 |
| [results/raw/hybrid-pilot-004.jsonl](results/raw/hybrid-pilot-004.jsonl) | 100 | 100 | 100.00% | 0 | 개발·파싱·함수 경로 검증용 |
| [results/raw/pilot-001.jsonl](results/raw/pilot-001.jsonl) | 80 | 15 | 18.75% | URLError 60 | 미설정 모델 60개 URLError 포함, 실제 모델 성공 80건이라는 의미 아님 |
| [results/raw/pilot-002.jsonl](results/raw/pilot-002.jsonl) | 100 | 61 | 61.00% | ValueError 5 | 개발·파싱·함수 경로 검증용 |
| [results/raw/pilot-003.jsonl](results/raw/pilot-003.jsonl) | 100 | 70 | 70.00% | 0 | 개발·파싱·함수 경로 검증용 |
| [results/raw/pilot-004.jsonl](results/raw/pilot-004.jsonl) | 100 | 71 | 71.00% | 0 | 개발·파싱·함수 경로 검증용 |
| [results/raw/pilot-005.jsonl](results/raw/pilot-005.jsonl) | 100 | 71 | 71.00% | 0 | 개발·파싱·함수 경로 검증용 |
| [results/raw/hybrid-main-001.jsonl](results/raw/hybrid-main-001.jsonl) | 1800 | 1800 | 100.00% | 0 | Llama3.2-3B, 20문항×90회. 별도 설계 결과 |

Hybrid negative control은 원래 1,800개 결과를 자료형에 따라 변조한 뒤 전부 `validator_decision=invalid`로 거부했다. `oracle_correct=False` 1,800개는 의도적으로 만든 오답을 뜻하며 모델 정확도 0% 실험이 아니다. 도구 재실행 검증의 한정된 오류 검출 근거로만 사용한다.

근거: [results/raw/hybrid-main-001-negative-controls.jsonl](results/raw/hybrid-main-001-negative-controls.jsonl), [scripts/run_negative_controls.py](scripts/run_negative_controls.py), [src/hybrid_validator.py](src/hybrid_validator.py).

### 4.2 과거 20문항 및 18문항 A~D 대규모 기록

해당 파일명에 qwen2-5-3b가 있어도 실제로는 **Llama3.2-3B와 Qwen2.5-3B의 2개 프로필**이 포함돼 있다. A/B는 단독 모델 2개, C/D는 양방향 조합으로 해석한다. 90문항 본평가와 데이터·반복·개발 노출이 달라 직접적인 개선율 비교에 사용하지 않는다.

| 자료 | 그룹 | 문항 수 | 프로필 수 | 프로필당 반복 | 정답/기록 | 정답률 | 실행 오류 |
|---|---|---:|---:|---:|---:|---:|---:|
| 20문항 과거 A~D | A | 20 | 2 | 90 | 2736/3600 | 76.00% | 0 |
| 20문항 과거 A~D | B | 20 | 2 | 90 | 3600/3600 | 100.00% | 0 |
| 20문항 과거 A~D | C | 20 | 2 | 90 | 2709/3600 | 75.25% | 0 |
| 20문항 과거 A~D | D | 20 | 2 | 90 | 2790/3600 | 77.50% | 0 |
| 18문항 과거 A~D | A | 18 | 2 | 90 | 2198/3240 | 67.84% | 47 |
| 18문항 과거 A~D | B | 18 | 2 | 90 | 3240/3240 | 100.00% | 0 |
| 18문항 과거 A~D | C | 18 | 2 | 90 | 2262/3240 | 69.81% | 67 |
| 18문항 과거 A~D | D | 18 | 2 | 90 | 2520/3240 | 77.78% | 0 |

과거 파일명만으로 당시 코드와 현재 코드가 동일했다고 판단하지 않는다.

### 4.3 기타 개발 스모크 및 연결 진단

`natural-v*`, `request-only-*`, `delegation-all-v1`, `delegation-c09-v1`, `direct-c09-v1`, `structured-18-*`, `smoke-*` 등이 있다. 입력 방식과 요청 해석, Unicode·공백 처리, 함수 선택, 모델 연결을 단계적으로 검토한 기록이다.
일부 Gemini 2.5 Flash-Lite 시도에는 HTTPError, AttributeError, GeminiAPIError가 다수 있다. API 연결·응답 처리 실패와 계산 오답을 구분하고 정답 0건을 곧바로 모델 능력 평가로 해석하지 않는다. Groq·Qwen의 smoke는 실제 backend 호출 경로이며 명칭만으로 mock으로 분류하지 않는다. 모든 파일의 개별 결과는 부록에 수록했다.

## 5. 18문항 동결 파일럿

2026-11-08에 동결한 12조건, 총 1,080건의 개발 파일럿이다. 모델 계열별로 540건이며 A/B는 각 90건, C/D는 방향당 90건이다. 후속 90문항 평가와 구분한다. 아래는 저장 CSV와 manifest의 원시 파일 해시를 대조한 결과다.

| 계열 | 그룹 | 모델 또는 Router → Executor | 정답/실행 | 정답률 | 실행 오류 | 평균 초 | P95 초 |
|---|---|---|---:|---:|---:|---:|---:|
| gemini | A | Gemini 3.5 Flash-Lite | 86/90 | 95.56% | 1 | 18.338 | 23.722 |
| gemini | B | Gemini 3.5 Flash-Lite | 90/90 | 100.00% | 0 | 184.331 | 6.723 |
| gemini | C | Gemini 3.5 Flash-Lite → Qwen2.5-3B | 61/90 | 67.78% | 0 | 12.099 | 12.628 |
| gemini | C | Qwen2.5-3B → Gemini 3.5 Flash-Lite | 85/90 | 94.44% | 0 | 6.207 | 6.527 |
| gemini | D | Gemini 3.5 Flash-Lite → Qwen2.5-3B | 80/90 | 88.89% | 0 | 9.352 | 12.264 |
| gemini | D | Qwen2.5-3B → Gemini 3.5 Flash-Lite | 85/90 | 94.44% | 0 | 1.420 | 6.357 |
| qwen3-8b | A | Qwen3-8B Q4_K_M | 90/90 | 100.00% | 0 | 24.463 | 29.755 |
| qwen3-8b | B | Qwen3-8B Q4_K_M | 90/90 | 100.00% | 0 | 5.220 | 5.898 |
| qwen3-8b | C | Qwen2.5-3B → Qwen3-8B Q4_K_M | 90/90 | 100.00% | 0 | 4.944 | 6.332 |
| qwen3-8b | C | Qwen3-8B Q4_K_M → Qwen2.5-3B | 50/90 | 55.56% | 2 | 21.232 | 32.633 |
| qwen3-8b | D | Qwen2.5-3B → Qwen3-8B Q4_K_M | 90/90 | 100.00% | 0 | 1.107 | 5.520 |
| qwen3-8b | D | Qwen3-8B Q4_K_M → Qwen2.5-3B | 80/90 | 88.89% | 5 | 8.217 | 37.767 |

**측정 주의:** Gemini B에는 16,043,827.055ms(약 4시간 27분)의 한 행이 존재한다. 중단·정지된 프로세스의 영향과 일치하나 정확한 원인은 확정되지 않았다. 이 관측으로 평균이 184.331초까지 증가했다. 원시 관측을 임의 삭제하거나 90문항 본평가 지연으로 재사용하지 않는다.

파일럿 문항·요청은 개발 중 정리됐기 때문에 일반화 성능의 독립 추정치가 아니다. 8B A/B 100%와 후속 90문항의 결과 차이를 단순 성능 저하라고 해석하지 않는다.

근거: [results/pilot/pilot-18cases-2026-11-08/README.md](results/pilot/pilot-18cases-2026-11-08/README.md), [results/pilot/pilot-18cases-2026-11-08/condition_summary.csv](results/pilot/pilot-18cases-2026-11-08/condition_summary.csv), [results/pilot/pilot-18cases-2026-11-08/manifest.json](results/pilot/pilot-18cases-2026-11-08/manifest.json).

## 6. 90문항 본평가 최종 및 중간 결과

### 6.1 집계 원칙

- `paper-eval-v1.jsonl`로 끝나는 15개 파일을 대상으로 한다. `(run_id, model_id, case_id, repeat_id)`의 최신 시도만 집계한다.
- 완전한 단일 프로필은 90문항×5회=450건이다. A/B는 파일당 450건, C/D는 두 방향을 합쳐 파일당 900건이다. Gemini A만 328건으로 미완료다.
- 정답은 독립 Oracle의 값·자료형·상태 판정이다. 실행 오류를 분모에 포함하고, 정상 반환 오답과 예외 발생을 별도로 보고한다.
- 평균과 P95는 total_latency_ms를 초로 환산하며 실행 오류와 대기시간을 포함한다. P95는 프로젝트 산식 `sorted(x)[ceil((n-1)*0.95)]`를 사용한다.
- 기록 완료는 모든 예정 키에 행이 있다는 뜻이다. 정상 반환 완료와 구분하며 재개 시 오류 키를 다시 시도할 수 있다.

### 6.2 모델 계열별 완료 현황

| 모델 계열 | 기록/현재 계획 | 정답 | 정답률 | 실행 오류 | 상태 |
|---|---:|---:|---:|---:|---|
| Qwen2.5-3B | 900/900 | 722 | 80.22% | 5 | 대상 키 기록 완료 |
| Qwen3-8B | 2,700/2,700 | 2,273 | 84.19% | 0 | 대상 키 기록 완료 |
| Qwen3-14B | 2,700/2,700 | 2,261 | 83.74% | 0 | 대상 키 기록 완료 |
| Groq GPT-OSS-120B | 2,700/2,700 | 2,285 | 84.63% | 10 | 대상 키 기록 완료 |
| Gemini 3.5 Flash-Lite | 328/2,700 | 273 | 83.23% | 2 | A만 일부 저장 |

위 합계 정답률은 A/B/C/D의 표본 구성이 달라 모델 단독 순위를 확정하는 지표가 아니다. Qwen2.5-3B 단독 결과는 A/B만 있고, C/D에서는 다른 계열의 상대 모델로 참여한다.

### 6.3 모델별 A~D 결과와 지연

| 계열 | 현재 그룹 | 정답/기록 | 정답률 | 실행 오류 | 평균 초 | P95 초 | 근거 |
|---|---|---:|---:|---:|---:|---:|---|
| Qwen2.5-3B | A | 296/450 | 65.78% | 0 | 0.688 | 0.905 | R01 |
| Qwen2.5-3B | B | 426/450 | 94.67% | 5 | 0.044 | 0.069 | R06 |
| Qwen3-8B | A | 375/450 | 83.33% | 0 | 24.839 | 30.233 | R05 |
| Qwen3-8B | B | 450/450 | 100.00% | 0 | 5.532 | 6.234 | R09 |
| Qwen3-8B | C | 635/900 | 70.56% | 0 | 12.511 | 24.491 | R12 |
| Qwen3-8B | D | 813/900 | 90.33% | 0 | 4.429 | 12.959 | R15 |
| Qwen3-14B | A | 370/450 | 82.22% | 0 | 39.212 | 49.463 | R04 |
| Qwen3-14B | B | 450/450 | 100.00% | 0 | 9.212 | 9.778 | R08 |
| Qwen3-14B | C | 630/900 | 70.00% | 0 | 19.541 | 38.399 | R11 |
| Qwen3-14B | D | 811/900 | 90.11% | 0 | 6.611 | 19.461 | R14 |
| Groq GPT-OSS-120B | A | 377/450 | 83.78% | 5 | 60.462 | 541.282 | R03 |
| Groq GPT-OSS-120B | B | 439/450 | 97.56% | 0 | 245.341 | 340.898 | R07 |
| Groq GPT-OSS-120B | C | 654/900 | 72.67% | 4 | 272.541 | 413.209 | R10 |
| Groq GPT-OSS-120B | D | 815/900 | 90.56% | 1 | 272.580 | 661.833 | R13 |
| Gemini 3.5 Flash-Lite | A | 273/328 | 83.23% | 2 | 18.291 | 19.899 | R02 |

Gemini의 90문항 B/C/D는 기록이 없다. 18문항에서 완료한 Gemini B/C/D를 이 표의 누락 결과로 채우지 않는다.

### 6.4 C/D 방향별 결과

| 계열 | 그룹 | Router/Planner → Executor | 정답/450 | 정답률 | 실행 오류 | 평균 초 | P95 초 |
|---|---|---|---:|---:|---:|---:|---:|
| Groq GPT-OSS-120B | C | GPT-OSS-120B → Qwen2.5-3B | 264/450 | 58.67% | 4 | 347.535 | 463.465 |
| Groq GPT-OSS-120B | C | Qwen2.5-3B → GPT-OSS-120B | 390/450 | 86.67% | 0 | 197.546 | 355.649 |
| Qwen3-14B | C | Qwen2.5-3B → Qwen3-14B Q4_K_M | 355/450 | 78.89% | 0 | 7.408 | 9.696 |
| Qwen3-14B | C | Qwen3-14B Q4_K_M → Qwen2.5-3B | 275/450 | 61.11% | 0 | 31.674 | 44.872 |
| Qwen3-8B | C | Qwen2.5-3B → Qwen3-8B Q4_K_M | 380/450 | 84.44% | 0 | 4.988 | 6.396 |
| Qwen3-8B | C | Qwen3-8B Q4_K_M → Qwen2.5-3B | 255/450 | 56.67% | 0 | 20.034 | 25.270 |
| Groq GPT-OSS-120B | D | GPT-OSS-120B → Qwen2.5-3B | 403/450 | 89.56% | 0 | 512.714 | 689.640 |
| Groq GPT-OSS-120B | D | Qwen2.5-3B → GPT-OSS-120B | 412/450 | 91.56% | 1 | 32.445 | 206.169 |
| Qwen3-14B | D | Qwen2.5-3B → Qwen3-14B Q4_K_M | 396/450 | 88.00% | 0 | 1.915 | 8.601 |
| Qwen3-14B | D | Qwen3-14B Q4_K_M → Qwen2.5-3B | 415/450 | 92.22% | 0 | 11.308 | 21.516 |
| Qwen3-8B | D | Qwen2.5-3B → Qwen3-8B Q4_K_M | 411/450 | 91.33% | 0 | 1.285 | 5.608 |
| Qwen3-8B | D | Qwen3-8B Q4_K_M → Qwen2.5-3B | 402/450 | 89.33% | 0 | 7.574 | 14.127 |

### 6.5 2026년 11월 18일 Groq 기록 완료

| 그룹 | 정답/전체 | 정답률 한 자리 반올림 | 실행 오류 |
|---|---:|---:|---:|
| A | 377/450 | 83.8% | 5 |
| B | 439/450 | 97.6% | 0 |
| C | 654/900 | 72.7% | 4 |
| D | 815/900 | 90.6% | 1 |
| 전체 | 2,285/2,700 | 84.6% | 10 |

- Groq 전체 비율은 2,285/2,700=84.6296…%이며, 사용자 확인 표의 84.6%와 일치한다.
- 사용자가 완료를 확인한 기준 시각은 2026-11-18 10:59다. 원시 로그 마지막 실행 시작은 10:23:18.669923 KST, duration을 더한 계산상 반환은 10:23:18.800408 KST다. 별도 프로세스 종료 타임스탬프는 없다.
- 11월 18일 시작분은 D 133건으로 정답 122, 정상 반환 오답 11, 실행 오류 0건이다. 누적 900건 중 당일 부분집합이며 전날 시작 후 당일 반환 1건까지 포함하면 계산상 반환일 기준 134건이다.
- Groq 원시 행은 2,707개이며 고유 키는 2,700개다. A의 오류 키 재시도 추가 7행을 중복 완료로 집계하지 않는다.

## 7. 실패 유형과 검증기의 한계

| 관측 | 내용 |
|---|---|
| Groq A 5건 및 C 4건 | `SCHEMA_TYPE_expected`, Validator의 expected 필드 형식 검증 실패. Executor의 계산 실패로 단정할 수 없음 |
| Groq D 1건, Qwen2.5 B 5건 | `PAYLOAD_MISSING_value`, 선택 함수의 인자 바인딩 실패 |
| Gemini A 2건 | `JSON_PARSE_ERROR` 1건, `GeminiQuotaExhausted` 1건 |
| 정상 응답 오답 | 라벨 대소문자, 숫자와 문자열, boolean, 성공·오류 상태, 계산·문자 수·규칙 판정·함수 선택 불일치 |
| 오답 승인 | LLM Validator 또는 도구재실행 검증이일부 독립 Oracle 오답을 valid로 승인 |

예를 들어 `NEGATIVE` 대신 `negative`, 숫자 `1.2` 대신 문자열 `"1.20"`, 값은 `DIVISION_BY_ZERO`지만 상태는 `error`, 문자 수 요청에 단어 세기 함수를 선택한 사례가 있다. 기대 라벨과 등급 기준이 요청에 충분히 명시됐는지도 재점검해야 한다.

B의 결정론적 Validator는 선택된 함수와 결과의 일치를 검사한다. 선택 함수 자체가 사용자 요청과 맞는지까지 항상 보장하지 않는다. 따라서 B에서 valid여도 독립 Oracle에서는 오답이 될 수 있다.

## 8. 처리시간과 운영 경과

Groq는 2026-11-09 이후 429 제한과 재개를 거치며 B/C/D를 여러 날 기록했다. 최종 파일 수정 시각은 B가 11-12 18:06:09, C가 11-15 14:14:27, D가 11-18 10:23:18 KST다. 수정 시각은 반환의 보조 관측이며 OS 프로세스 종료 증거는 아니다.

Groq 백엔드에는 요청 전 2초 대기, 이후 4초 대기, 그리고 429의 서버 지정 대기를 60초로 줄이지 않는 변경을 적용했다. 같은 run_id에 서로 다른 시기의 운영 설정이 혼재하므로 모든 행이 동일한 대기 조건에서 생성됐다고 보지 않는다.

| Groq 현재 그룹 | API 서비스 관측 평균 초 | 요청 간격 대기 평균 초 | 재시도 대기 평균 초 |
|---|---:|---:|---:|
| A | 2.384 | 4.584 | 54.013 |
| B | 0.898 | 4.000 | 240.442 |
| C | 2.130 | 5.991 | 264.237 |
| D | 1.466 | 4.672 | 266.741 |

위 표는 llm_calls가 남은 행만의 평균이며 실패 행에서 누락된 중간 telemetry는 포함하지 못한다. B 총 지연 평균 245.341초의 대부분은 재시도 대기 약 240.442초이며 Python 계산 시간이 아니다. API 서비스 관측 시간도 원격 모델 내부의 순수 추론 시간은 아니다.

본평가의 total_latency_ms는 runner 시작부터 반환 또는 실패 확정까지 측정한다. 모델 로드, 여러 역할 호출, JSON 수정, API 대기 및 Oracle 채점이 포함될 수 있고 로그 쓰기는 측정 후 수행한다. 순수 추론 속도, 첫 호출 지연, GPU 단독 속도와 동일시하지 않는다.

## 9. 중복 실행과 완료 건수의 의미

- 90문항 본평가: 원시 9,342행 → 최신 고유 키 9,328개. 중복 키 11개, 추가 시도 14행.
- 추가 14행은 Gemini A 2행, Groq A 7행, Qwen2.5 B 5행이다. 앞선 행이 실행 오류였던 키의 재시도이며 정상 완료 키의 중복 실행은 확인되지 않았다.
- 최신 시도 정확도와 최초 저장 시도 정확도는 구분한다. Groq A는 최신 377/450, 최초 375/450이고 Gemini A는 최신 273/328, 최초 271/328이다. 최초 저장 행도 내부 JSON·HTTP 재시도를 포함할 수 있다.
- 현재 설계의 11,700개 키 목표 기준 미실행은 Gemini 2,372건(A 122+B 450+C 900+D 900)이다. 별도로 최신 실행 오류 17개 키가 있으며 정상 반환은 9,311개다.
- 과거 설계까지 포함한 47,819행을 동일 실험 완료로 표시하거나 요청서의 7,200건을 초과 달성했다고 주장하지 않는다.

## 10. 실제 모델 모의 테스트 및 대조군 구분

- 실제 호출 경로는 Ollama·llama_cpp·Groq·Gemini에 연결되는 원시 응답·usage·지연·traceback를 근거로 분류한다. Groq와 Gemini는 외부 API이며 전체가 Local LLM 실행은 아니다.
- `provider=composite`는 두 모델 프로필이며 mock이 아니다. 파일명이 smoke여도 실제 API 호출 시험일 수 있다.
- `tests/test_core.py`의 MagicMock·patch·FakeBackend는 단위 검증이다. test_ 메서드 29개가 정의돼 있지만 이번 정리에서 재실행하지 않았으며 당일 29개 통과의 영속 기록은 확인하지 못했다.
- `hybrid-main-001-negative-controls.jsonl` 1,800행은 변조 검증이며 추가 LLM 추론 1,800건이 아니다.
- `pilot-001.jsonl`의 REPLACE_WITH_ACTUAL_MODEL_ID 60행은 URLError이며 모델 실험 성공으로 집계하지 않는다.

## 11. 결과 해석

1. **기존 함수 경로 B의 정답률이 높았다.** 90문항에서 Qwen3-8B/14B는 100%, Groq는 97.56%, Qwen2.5-3B는 94.67%였다. 제한된 입력 집합의 관측 결과이며 무조건적인 무오류 보장은 아니다.
2. **모델 간 위임 C는 역할 조합에 따라 차이가 컸다.** Groq → Qwen2.5-3B는 58.67%, 반대 방향은 86.67%였다. 계획·실행·검증 모델을 명확히 밝혀 보고해야 한다.
3. **D는 현재 설계에서 함수와 LLM을 함께 쓰는 선택지다.** Qwen3-8B 90.33%, 14B 90.11%, Groq 90.56%였다. C보다 합산 정답률은 높지만 호출 구조와 함수 사용이 달라 동일 조건의 인과 비교나 통계적 유의성을 주장하지 않는다.
4. **14B로 크기를 키우는 것만으로 정확도 향상은 확인되지 않았다.** 8B 전체 84.19%, 14B 83.74%이며 차이는 약 0.44%p다. 문항·반복 간 상관과 출력 계약의 영향이 있고 통계적 유의차는 검정하지 않았다.

## 12. 남은 실험과 보완 사항

- Gemini 90문항 평가의 A 잔여 122건과 B/C/D 미실행 2,250건이 남아 있다. 최신 오류 2개 키도 재시도 대상이 될 수 있다.
- 새 실험 1 요청서의 20문항×30회, 동일 모델 위임, 모델 생성 인자 함수 호출, 생성 Python 격리 실행은 기존 로그와 다른 run_id로 구현·검증해야 한다.
- 전체 호출 및 실패 중간 출력 보존, 최초·수정 후 결과 분리, 유효 설정·코드·모델 해시·엔진 버전·하드웨어 측정, 대기와 처리시간 분리가 필요하다.

## 13. 주요 근거 자료

| 자료 | 내용 |
|---|---|
| [today_test_review.md](today_test_review.md) | 11월 18일 상세 점검과 실패 유형·중복·코드 대조 |
| [README.md](README.md) | 실행 안내와 현재 A~D 및 과거 데이터 주의사항 |
| [Experiment_1_Implementation_Request.md](Experiment_1_Implementation_Request.md) | 별도 설계인 새 실험 1 요청서 |
| [cases/delegation_evaluation_v1.manifest.json](cases/delegation_evaluation_v1.manifest.json) | 90문항 구성·데이터 해시·실험 1 제외 범위 |
| [src/analysis.py](src/analysis.py) | 최신 시도 집계와 평균·P95 |
| [src/logging_store.py](src/logging_store.py) | JSONL 저장과 완료 키 확인 |
| [src/experiment_loop.py](src/experiment_loop.py) | 역할별 기록·실패·재개 |
| [src/backend.py](src/backend.py) | 모델 연결과 HTTP 429 재시도 |
| [src/oracle.py](src/oracle.py) | 독립 정답 판정 |
| [scripts/run_paper_evaluation.sh](scripts/run_paper_evaluation.sh) | 모델별 본평가 실행 |
| [scripts/run_groq_paper_evaluation.sh](scripts/run_groq_paper_evaluation.sh) | Groq 본평가와 재개 |
| [tmp/test_review/audit_snapshot.json](tmp/test_review/audit_snapshot.json) | 원시 130개 파일의 SHA256과 통계 스냅샷 |

### 13.1 본평가 원시 로그

| ID | 경로 |
|---|---|
| R01 | [results/raw/group-a-llm-only-001-qwen2-5-3b-paper-eval-v1.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-paper-eval-v1.jsonl) |
| R02 | [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-delegation_evaluation_v1-paper-eval-v1.jsonl) |
| R03 | [results/raw/group-a-llm-only-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) |
| R04 | [results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) |
| R05 | [results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) |
| R06 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-paper-eval-v1.jsonl) |
| R07 | [results/raw/group-b-tool-hybrid-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) |
| R08 | [results/raw/group-b-tool-hybrid-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) |
| R09 | [results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) |
| R10 | [results/raw/group-c-multi-llm-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-c-multi-llm-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) |
| R11 | [results/raw/group-c-multi-llm-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-c-multi-llm-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) |
| R12 | [results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) |
| R13 | [results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) |
| R14 | [results/raw/group-d-adaptive-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-d-adaptive-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) |
| R15 | [results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) |

## 부록 전체 130개 파일의 개별 실험 색인

정답 수는 파일 안에서 최신 시도만 남긴 키의 Oracle 정답이다. JSON 파싱 불가 행은 0개다. negative controls는 일반 정확도를 표시하지 않는다. 기간은 started_at이 있는 행의 KST 시작일 범위이며 없는 경우는 미상으로 표시했다. 파일명보다 실제 model_id를 확인해야 한다.

| 분류 | 원시 파일 | 시작일 범위 2026년 KST | 원시 행/최신 키 | 문항 수 | 프로필 문항당 반복 | 정답/최신 키 | 정답률 | 실행 오류 |
|---|---|---|---:|---:|---|---:|---:|---|
| 초기 파일럿 | [results/raw/hybrid-pilot-001.jsonl](results/raw/hybrid-pilot-001.jsonl) | 11-03~11-03 | 100/100 | 20 | 5~5 | 28/100 | 28.00% | ValueError:67 |
| 초기 파일럿 | [results/raw/hybrid-pilot-002.jsonl](results/raw/hybrid-pilot-002.jsonl) | 11-03~11-03 | 100/100 | 20 | 5~5 | 90/100 | 90.00% | 0 |
| 초기 파일럿 | [results/raw/hybrid-pilot-003.jsonl](results/raw/hybrid-pilot-003.jsonl) | 11-03~11-03 | 100/100 | 20 | 5~5 | 95/100 | 95.00% | ValueError:5 |
| 초기 파일럿 | [results/raw/hybrid-pilot-004.jsonl](results/raw/hybrid-pilot-004.jsonl) | 11-03~11-03 | 100/100 | 20 | 5~5 | 100/100 | 100.00% | 0 |
| 초기 파일럿 | [results/raw/pilot-001.jsonl](results/raw/pilot-001.jsonl) | 시작시각 없음 | 80/80 | 20 | 1~3 | 15/80 | 18.75% | URLError:60 |
| 초기 파일럿 | [results/raw/pilot-002.jsonl](results/raw/pilot-002.jsonl) | 11-03~11-03 | 100/100 | 20 | 5~5 | 61/100 | 61.00% | ValueError:5 |
| 초기 파일럿 | [results/raw/pilot-003.jsonl](results/raw/pilot-003.jsonl) | 11-03~11-03 | 100/100 | 20 | 5~5 | 70/100 | 70.00% | 0 |
| 초기 파일럿 | [results/raw/pilot-004.jsonl](results/raw/pilot-004.jsonl) | 11-03~11-03 | 100/100 | 20 | 5~5 | 71/100 | 71.00% | 0 |
| 초기 파일럿 | [results/raw/pilot-005.jsonl](results/raw/pilot-005.jsonl) | 11-03~11-03 | 100/100 | 20 | 5~5 | 71/100 | 71.00% | 0 |
| 20문항 Hybrid 본실험 | [results/raw/hybrid-main-001.jsonl](results/raw/hybrid-main-001.jsonl) | 11-03~11-03 | 1800/1800 | 20 | 90~90 | 1800/1800 | 100.00% | 0 |
| 변조 대조군 | [results/raw/hybrid-main-001-negative-controls.jsonl](results/raw/hybrid-main-001-negative-controls.jsonl) | 시작시각 없음 | 1800/1800 | 20 | 90~90 | 거부 1,800/1,800 | 해당 없음 | 모델 실행 아님 |
| 20문항 과거 A~D | [results/raw/group-a-llm-only-001-qwen2-5-3b.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b.jsonl) | 11-03~11-03 | 3600/3600 | 20 | 90~90 | 2736/3600 | 76.00% | 0 |
| 20문항 과거 A~D | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b.jsonl) | 11-03~11-03 | 3600/3600 | 20 | 90~90 | 3600/3600 | 100.00% | 0 |
| 20문항 과거 A~D | [results/raw/group-c-multi-llm-001-qwen2-5-3b.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b.jsonl) | 11-03~11-03 | 3600/3600 | 20 | 90~90 | 2709/3600 | 75.25% | 0 |
| 20문항 과거 A~D | [results/raw/group-d-adaptive-001-qwen2-5-3b.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b.jsonl) | 11-03~11-03 | 3600/3600 | 20 | 90~90 | 2790/3600 | 77.50% | 0 |
| 18문항 과거 A~D | [results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v3.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v3.jsonl) | 11-04~11-04 | 3240/3240 | 18 | 90~90 | 2198/3240 | 67.84% | ValueError:47 |
| 18문항 과거 A~D | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v3.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v3.jsonl) | 11-04~11-04 | 3240/3240 | 18 | 90~90 | 3240/3240 | 100.00% | 0 |
| 18문항 과거 A~D | [results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v3.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v3.jsonl) | 11-04~11-04 | 3240/3240 | 18 | 90~90 | 2262/3240 | 69.81% | ValueError:67 |
| 18문항 과거 A~D | [results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v3.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v3.jsonl) | 11-04~11-04 | 3240/3240 | 18 | 90~90 | 2520/3240 | 77.78% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-001-qwen2-5-3b-delegation-all-v1.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-delegation-all-v1.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 150/200 | 75.00% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-001-qwen2-5-3b-delegation-c09-v1.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-delegation-c09-v1.jsonl) | 11-03~11-03 | 100/100 | 10 | 5~5 | 45/100 | 45.00% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-001-qwen2-5-3b-direct-c09-v1.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-direct-c09-v1.jsonl) | 11-03~11-03 | 10/10 | 1 | 5~5 | 5/10 | 50.00% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v1.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v1.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 101/200 | 50.50% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v2-smoke.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v2-smoke.jsonl) | 11-03~11-03 | 40/40 | 20 | 1~1 | 30/40 | 75.00% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v3-smoke.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v3-smoke.jsonl) | 11-03~11-03 | 40/40 | 20 | 1~1 | 31/40 | 77.50% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v3.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v3.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 153/200 | 76.50% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-001-qwen2-5-3b-request-only-all-v2.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-request-only-all-v2.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 161/200 | 80.50% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-001-qwen2-5-3b-request-only-c09-v2.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-request-only-c09-v2.jsonl) | 11-03~11-03 | 10/10 | 1 | 5~5 | 10/10 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-001-qwen2-5-3b-smoke.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-smoke.jsonl) | 11-03~11-03 | 40/40 | 20 | 1~1 | 30/40 | 75.00% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v1-smoke.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v1-smoke.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 24/36 | 66.67% | ValueError:1 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v2-smoke.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v2-smoke.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 24/36 | 66.67% | ValueError:1 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v3-smoke.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v3-smoke.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 25/36 | 69.44% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-diagnose-v5.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-diagnose-v5.jsonl) | 11-06~11-06 | 1/1 | 1 | 1~1 | 0/1 | 0.00% | AttributeError:1 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-diagnose-v6.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-diagnose-v6.jsonl) | 11-06~11-06 | 1/1 | 1 | 1~1 | 0/1 | 0.00% | GeminiAPIError:1 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl) | 11-04~11-04 | 18/18 | 18 | 1~1 | 0/18 | 0.00% | HTTPError:18 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v2.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v2.jsonl) | 11-04~11-04 | 18/18 | 18 | 1~1 | 0/18 | 0.00% | HTTPError:18 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v3.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v3.jsonl) | 11-06~11-06 | 18/18 | 18 | 1~1 | 0/18 | 0.00% | AttributeError:18 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v4.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v4.jsonl) | 11-06~11-06 | 18/18 | 18 | 1~1 | 0/18 | 0.00% | AttributeError:18 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke.jsonl) | 11-04~11-04 | 36/18 | 18 | 1~1 | 0/18 | 0.00% | HTTPError:18 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001.jsonl) | 11-04~11-04 | 90/90 | 18 | 5~5 | 0/90 | 0.00% | HTTPError:90 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-3-5-check.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-3-5-check.jsonl) | 11-06~11-06 | 1/1 | 1 | 1~1 | 1/1 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-3-5-smoke.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-3-5-smoke.jsonl) | 11-06~11-06 | 18/18 | 18 | 1~1 | 3/18 | 16.67% | GeminiAPIError:15 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-corrected-cases-v1.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-corrected-cases-v1.jsonl) | 11-06~11-06 | 18/18 | 18 | 1~1 | 17/18 | 94.44% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-rpm10-v1.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-rpm10-v1.jsonl) | 11-06~11-06 | 18/18 | 18 | 1~1 | 17/18 | 94.44% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl](results/raw/group-a-llm-only-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl) | 11-09~11-09 | 1/1 | 1 | 1~1 | 1/1 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-check-v1.jsonl](results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-check-v1.jsonl) | 11-07~11-07 | 1/1 | 1 | 1~1 | 1/1 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-check-v2.jsonl](results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-check-v2.jsonl) | 11-07~11-07 | 1/1 | 1 | 1~1 | 1/1 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-check-v3.jsonl](results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-check-v3.jsonl) | 11-07~11-07 | 1/1 | 1 | 1~1 | 1/1 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-smoke-v1.jsonl](results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-smoke-v1.jsonl) | 11-07~11-07 | 18/18 | 18 | 1~1 | 17/18 | 94.44% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl](results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl) | 11-08~11-08 | 1/1 | 1 | 1~1 | 1/1 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-smoke-check-v1.jsonl](results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-smoke-check-v1.jsonl) | 11-08~11-08 | 1/1 | 1 | 1~1 | 1/1 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-smoke-smoke-v1.jsonl](results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-smoke-smoke-v1.jsonl) | 11-08~11-08 | 18/18 | 18 | 1~1 | 18/18 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-delegation-all-v1.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-delegation-all-v1.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 200/200 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-delegation-c09-v1.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-delegation-c09-v1.jsonl) | 11-03~11-03 | 100/100 | 10 | 5~5 | 100/100 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-direct-c09-v1.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-direct-c09-v1.jsonl) | 11-03~11-03 | 10/10 | 1 | 5~5 | 10/10 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v1.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v1.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 160/200 | 80.00% | ZeroDivisionError:10, ValueError:5 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v2-smoke.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v2-smoke.jsonl) | 11-03~11-03 | 40/40 | 20 | 1~1 | 32/40 | 80.00% | ValueError:3 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v3-smoke.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v3-smoke.jsonl) | 11-03~11-03 | 40/40 | 20 | 1~1 | 40/40 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v3.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v3.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 200/200 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-request-only-all-v2.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-request-only-all-v2.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 200/200 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-request-only-c09-v2.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-request-only-c09-v2.jsonl) | 11-03~11-03 | 10/10 | 1 | 5~5 | 10/10 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-smoke.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-smoke.jsonl) | 11-03~11-03 | 40/40 | 20 | 1~1 | 40/40 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v1-smoke.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v1-smoke.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 35/36 | 97.22% | 0 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v2-smoke.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v2-smoke.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 36/36 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v3-smoke.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v3-smoke.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 36/36 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl](results/raw/group-b-tool-hybrid-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl) | 11-04~11-04 | 18/18 | 18 | 1~1 | 0/18 | 0.00% | HTTPError:18 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-gemini-2-5-flash-lite-001-smoke.jsonl](results/raw/group-b-tool-hybrid-gemini-2-5-flash-lite-001-smoke.jsonl) | 11-04~11-04 | 36/18 | 18 | 1~1 | 0/18 | 0.00% | HTTPError:18 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-gemini-2-5-flash-lite-001.jsonl](results/raw/group-b-tool-hybrid-gemini-2-5-flash-lite-001.jsonl) | 11-04~11-04 | 90/90 | 18 | 5~5 | 0/90 | 0.00% | HTTPError:90 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl](results/raw/group-b-tool-hybrid-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl) | 11-09~11-09 | 1/1 | 1 | 1~1 | 1/1 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl](results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl) | 11-08~11-08 | 1/1 | 1 | 1~1 | 1/1 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-001-qwen2-5-3b-delegation-all-v1.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-delegation-all-v1.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 158/200 | 79.00% | 0 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-001-qwen2-5-3b-delegation-c09-v1.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-delegation-c09-v1.jsonl) | 11-03~11-03 | 100/100 | 10 | 5~5 | 30/100 | 30.00% | 0 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-001-qwen2-5-3b-direct-c09-v1.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-direct-c09-v1.jsonl) | 11-03~11-03 | 10/10 | 1 | 5~5 | 5/10 | 50.00% | 0 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v1.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v1.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 101/200 | 50.50% | 0 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v2-smoke.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v2-smoke.jsonl) | 11-03~11-03 | 40/40 | 20 | 1~1 | 31/40 | 77.50% | 0 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v3-smoke.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v3-smoke.jsonl) | 11-03~11-03 | 40/40 | 20 | 1~1 | 30/40 | 75.00% | 0 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v3.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v3.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 156/200 | 78.00% | 0 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-001-qwen2-5-3b-request-only-all-v2.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-request-only-all-v2.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 165/200 | 82.50% | 0 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-001-qwen2-5-3b-request-only-c09-v2.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-request-only-c09-v2.jsonl) | 11-03~11-03 | 10/10 | 1 | 5~5 | 10/10 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-001-qwen2-5-3b-smoke.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-smoke.jsonl) | 11-03~11-03 | 40/40 | 20 | 1~1 | 31/40 | 77.50% | 0 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v1-smoke.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v1-smoke.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 25/36 | 69.44% | ValueError:1 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v2-smoke.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v2-smoke.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 25/36 | 69.44% | ValueError:1 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v3-smoke.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v3-smoke.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 26/36 | 72.22% | 0 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl](results/raw/group-c-multi-llm-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 0/36 | 0.00% | HTTPError:36 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-gemini-2-5-flash-lite-001-smoke.jsonl](results/raw/group-c-multi-llm-gemini-2-5-flash-lite-001-smoke.jsonl) | 11-04~11-04 | 39/36 | 18 | 1~1 | 0/36 | 0.00% | HTTPError:36 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-gemini-2-5-flash-lite-001.jsonl](results/raw/group-c-multi-llm-gemini-2-5-flash-lite-001.jsonl) | 11-04~11-04 | 180/180 | 18 | 5~5 | 0/180 | 0.00% | HTTPError:180 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl](results/raw/group-c-multi-llm-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl) | 11-09~11-09 | 2/2 | 1 | 1~1 | 2/2 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl](results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl) | 11-08~11-08 | 4/2 | 1 | 1~1 | 2/2 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-001-qwen2-5-3b-delegation-all-v1.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-delegation-all-v1.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 153/200 | 76.50% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-001-qwen2-5-3b-delegation-c09-v1.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-delegation-c09-v1.jsonl) | 11-03~11-03 | 100/100 | 10 | 5~5 | 55/100 | 55.00% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-001-qwen2-5-3b-direct-c09-v1.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-direct-c09-v1.jsonl) | 11-03~11-03 | 10/10 | 1 | 5~5 | 10/10 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v1.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v1.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 115/200 | 57.50% | ZeroDivisionError:5 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v2-smoke.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v2-smoke.jsonl) | 11-03~11-03 | 40/40 | 20 | 1~1 | 29/40 | 72.50% | ValueError:1 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v3-smoke.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v3-smoke.jsonl) | 11-03~11-03 | 40/40 | 20 | 1~1 | 31/40 | 77.50% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v3.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v3.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 156/200 | 78.00% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-001-qwen2-5-3b-request-only-all-v2.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-request-only-all-v2.jsonl) | 11-03~11-03 | 200/200 | 20 | 5~5 | 159/200 | 79.50% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-001-qwen2-5-3b-request-only-c09-v2.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-request-only-c09-v2.jsonl) | 11-03~11-03 | 10/10 | 1 | 5~5 | 10/10 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-001-qwen2-5-3b-smoke.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-smoke.jsonl) | 11-03~11-03 | 40/40 | 20 | 1~1 | 31/40 | 77.50% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v1-smoke.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v1-smoke.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 27/36 | 75.00% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v2-smoke.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v2-smoke.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 27/36 | 75.00% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v3-smoke.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v3-smoke.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 28/36 | 77.78% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl](results/raw/group-d-adaptive-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 14/36 | 38.89% | HTTPError:22 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-gemini-2-5-flash-lite-001-smoke.jsonl](results/raw/group-d-adaptive-gemini-2-5-flash-lite-001-smoke.jsonl) | 11-04~11-04 | 36/36 | 18 | 1~1 | 14/36 | 38.89% | HTTPError:22 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-gemini-2-5-flash-lite-001.jsonl](results/raw/group-d-adaptive-gemini-2-5-flash-lite-001.jsonl) | 11-04~11-04 | 180/180 | 18 | 5~5 | 70/180 | 38.89% | HTTPError:110 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl](results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl) | 11-09~11-09 | 3/2 | 1 | 1~1 | 2/2 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl](results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl) | 11-08~11-08 | 4/2 | 1 | 1~1 | 2/2 | 100.00% | 0 |
| 개발 및 스모크 | [results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-route-audit-v2.jsonl](results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-route-audit-v2.jsonl) | 11-08~11-08 | 2/2 | 1 | 1~1 | 2/2 | 100.00% | 0 |
| 18문항 동결 파일럿 | [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl) | 11-06~11-06 | 90/90 | 18 | 5~5 | 86/90 | 95.56% | ValueError:1 |
| 18문항 동결 파일럿 | [results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-full-v1.jsonl](results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-full-v1.jsonl) | 11-08~11-08 | 90/90 | 18 | 5~5 | 90/90 | 100.00% | 0 |
| 18문항 동결 파일럿 | [results/raw/group-b-tool-hybrid-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl](results/raw/group-b-tool-hybrid-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl) | 11-06~11-06 | 90/90 | 18 | 5~5 | 90/90 | 100.00% | 0 |
| 18문항 동결 파일럿 | [results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-full-v1.jsonl](results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-full-v1.jsonl) | 11-08~11-08 | 90/90 | 18 | 5~5 | 90/90 | 100.00% | 0 |
| 18문항 동결 파일럿 | [results/raw/group-c-multi-llm-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl](results/raw/group-c-multi-llm-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl) | 11-06~11-06 | 180/180 | 18 | 5~5 | 146/180 | 81.11% | 0 |
| 18문항 동결 파일럿 | [results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-full-v1.jsonl](results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-full-v1.jsonl) | 11-08~11-08 | 180/180 | 18 | 5~5 | 140/180 | 77.78% | ValueError:2 |
| 18문항 동결 파일럿 | [results/raw/group-d-adaptive-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl](results/raw/group-d-adaptive-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl) | 11-06~11-06 | 180/180 | 18 | 5~5 | 165/180 | 91.67% | 0 |
| 18문항 동결 파일럿 | [results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-full-v1.jsonl](results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-full-v1.jsonl) | 11-08~11-08 | 180/180 | 18 | 5~5 | 170/180 | 94.44% | ValueError:5 |
| 90문항 본평가 | [results/raw/group-a-llm-only-001-qwen2-5-3b-paper-eval-v1.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-paper-eval-v1.jsonl) | 11-08~11-08 | 450/450 | 90 | 5~5 | 296/450 | 65.78% | 0 |
| 90문항 본평가 | [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 11-08~11-09 | 330/328 | 90 | 1~5 | 273/328 | 83.23% | ValueError:1, GeminiQuotaExhausted:1 |
| 90문항 본평가 | [results/raw/group-a-llm-only-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 11-09~11-11 | 457/450 | 90 | 5~5 | 377/450 | 83.78% | ValueError:5 |
| 90문항 본평가 | [results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 11-10~11-10 | 450/450 | 90 | 5~5 | 370/450 | 82.22% | 0 |
| 90문항 본평가 | [results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 11-08~11-08 | 450/450 | 90 | 5~5 | 375/450 | 83.33% | 0 |
| 90문항 본평가 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-paper-eval-v1.jsonl) | 11-08~11-08 | 455/450 | 90 | 5~5 | 426/450 | 94.67% | ValueError:5 |
| 90문항 본평가 | [results/raw/group-b-tool-hybrid-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 11-11~11-12 | 450/450 | 90 | 5~5 | 439/450 | 97.56% | 0 |
| 90문항 본평가 | [results/raw/group-b-tool-hybrid-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 11-10~11-10 | 450/450 | 90 | 5~5 | 450/450 | 100.00% | 0 |
| 90문항 본평가 | [results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 11-08~11-08 | 450/450 | 90 | 5~5 | 450/450 | 100.00% | 0 |
| 90문항 본평가 | [results/raw/group-c-multi-llm-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-c-multi-llm-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 11-12~11-15 | 900/900 | 90 | 5~5 | 654/900 | 72.67% | ValueError:4 |
| 90문항 본평가 | [results/raw/group-c-multi-llm-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-c-multi-llm-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 11-10~11-10 | 900/900 | 90 | 5~5 | 630/900 | 70.00% | 0 |
| 90문항 본평가 | [results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 11-08~11-08 | 900/900 | 90 | 5~5 | 635/900 | 70.56% | 0 |
| 90문항 본평가 | [results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 11-15~11-18 | 900/900 | 90 | 5~5 | 815/900 | 90.56% | ValueError:1 |
| 90문항 본평가 | [results/raw/group-d-adaptive-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-d-adaptive-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 11-10~11-10 | 900/900 | 90 | 5~5 | 811/900 | 90.11% | 0 |
| 90문항 본평가 | [results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 11-08~11-08 | 900/900 | 90 | 5~5 | 813/900 | 90.33% | 0 |
