# LLM 함수 위임 실험 코드 및 실행 로그 점검 보고서

- 점검 시각: **2026-11-18T11:07:46.761561+09:00** (한국시간, UTC+09:00).
- 대상 일자: **2026년 11월 18일 00:00:00 이상, 11월 19일 00:00:00 미만 KST**.
- 프로젝트: `/home/onbranding/access/access/llm/llm_function_delegation_improved`.
- 이번 점검은 기존 코드·설정·파일만 읽고 집계했다. 모델 호출, 실험 재실행, 과거 JSONL 수정, 단위 테스트 재실행은 하지 않았다.
- 집계 보조 코드와 파일별 SHA256·통계 스냅샷은 `tmp/test_review/`에 저장했다. 이 보고서가 새 실험 수행 실적을 만들지는 않는다.

## 1. 핵심 결론

1. **요청한 실험 1의 A~D와 실제 실행된 A~D는 다르다.** 실제는 A=`llm_only`(계획·실행·검증), B=`hybrid`(기존 함수), C=`multi_llm`(두 모델), D=`adaptive`(함수/LLM 경로 선택)이다. 요청한 D의 Python 코드 생성·격리 실행은 검사 범위에서 구현·실행 증거를 찾지 못했다.
2. **11월 18일 시작 기준 실제 저장 실행은 133건**이며 모두 Groq D 적응형 실험이다. 75개 고유 문항, 18개 기반 기능, 정답 122건, 실행 오류 0건이다. 일관된 5회 반복 전체가 아니라 여러 날에 걸친 900건 중 당일 부분집합이다.
3. **누적 Groq 본평가는 2,700개 실행 키를 모두 기록**했고 정답 2,285건(84.63%), 실행 오류 10건을 포함한다. 저장 완료는 모든 응답이 정상·정답이라는 뜻이 아니다. `skip_failed_on_resume=false`이므로 재개하면 오류 키를 다시 시도할 수 있다.
4. **7,200건 원계획에 부합한다고 확인된 실험 완료는 0건**이다. 이는 해당 계획에 대한 완료 증거가 없다는 뜻이며 모든 모델 호출이 미실행이었다는 뜻이 아니다. 원계획 7,200건의 이행은 확인되지 않았다. 다른 구조로 수행한 최신 시도 9,328건을 7,200건의 달성 실적으로 바꾸어 계산할 수 없다.
5. **현재 `paper-eval-v1` 본평가 15개 파일은 원시 9,342행, 고유 키 9,328개, 추가 시도 14행(11개 반복 키)**이다. 정확도와 지연 표는 최신 시도만 반영했다. 이는 최초 시도 정확도와 다르다.

주요 근거: [Experiment_1_Implementation_Request.md](Experiment_1_Implementation_Request.md), [src/experiment_loop.py](src/experiment_loop.py)(31행 실행기 매핑), [cases/delegation_evaluation_v1.manifest.json](cases/delegation_evaluation_v1.manifest.json)(실험 1 제외를 명시), 아래 R01~R15 원시 파일.

## 2. 실행 방식의 실제 의미와 요청 정의 대조

| 표기 | 요청한 실험 1 | 현재 코드와 실제 로그 | 판단 및 근거 |
|---|---|---|---|
| A | 첫 LLM 응답을 최종 결과로 채점하는 직접 실행 | Planner → Executor → Validator → Oracle, `llm_only` | 요청한 단일 직접 호출과 다름. `src/runner.py:10`, `src/planner.py`, `src/executor.py`, `src/validator.py` |
| B | 동일 모델의 독립된 대화에 작업 지시를 넘기는 LLM → LLM 위임 | 함수명만 LLM이 선택하고 인자는 코드로 바인딩하여 기존 Python 함수를 실행, `hybrid` | 요청 B에 해당하지 않음. 기능상 요청 C에 가깝지만 LLM 인자 생성 조건도 다름. `src/hybrid_runner.py:39` |
| C | LLM이 반환한 함수명·인자를 검증하여 기존 Python 함수 호출 | 서로 다른 두 모델이 계획·실행을 분담하고 Validator 사용, `multi_llm` | 요청 C가 아님. 요청 B와도 동일 모델·정상 호출 수·첫 시도 조건이 다름. `src/multi_llm_runner.py:16` |
| D | 매 반복 새 Python 함수를 생성하여 제한된 환경에서 실행 | 허용 함수 또는 Executor LLM 경로 선택, `adaptive` | 코드 생성·실행 실험이 아님. `src/adaptive_runner.py:60` |

`main.py`에는 `run`/`analyze` 진입점만 있고, 검사한 `src/`, `scripts/`, `config/`, `tests/`에는 요청된 실험 1 전용 12조건·20문항·30회 실행기와 생성 코드 격리 실행기를 확인하지 못했다. `src/backend.py`의 `subprocess` 호출은 Ollama 기동·모델 준비 용도이며 생성 코드 샌드박스가 아니다. 응답에 코드 문자열이 등장해도 실행 증거로 보지 않는다.

현재 Planner·Executor·Hybrid·Adaptive는 형식 실패에 최대 2회 모델 호출을 허용하고, 백엔드는 HTTP 재시도도 한다. 따라서 최신 시도 정답률을 요청서의 **무수정 첫 시도 정답률**이라고 서술하면 안 된다. 이 보고서 이후 모든 A/B/C/D는 별도 표시가 없는 한 **현재 코드의 표기**다.

## 3. 실제 로그 위치와 마지막 실행 시각

- 실행별 원시 기록: `/home/onbranding/access/access/llm/llm_function_delegation_improved/results/raw/*.jsonl`. JSONL의 `started_at`은 UTC이며 본 보고서에서 KST로 변환했다.
- 콘솔 기록: `results/logs/*.log`. 일부 파일은 비어 있거나 오래되어 최신 완료 판단의 기준으로 삼을 수 없다.
- 전수 조사: `results/**/*.jsonl` **130개 파일, 47,819개 유효 JSON 객체 행**. 빈 줄 제외. JSON 파싱 불가 행 0개. 이 전체에는 개발·스모크·파일럿·negative control·과거 설계가 섞여 있어 모두 같은 본평가로 합산하지 않는다.
- 마지막 시작 기록: **2026-11-18 10:23:18.669923 KST**, [results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) **900행**.
- 해당 행의 `total_latency_ms=130.485`를 더한 계산상 반환 시각: **2026-11-18 10:23:18.800408 KST**. 파일 수정 시각: `2026-11-18T10:23:18.799390+09:00`. 별도의 `ended_at` 필드나 프로세스 종료 메시지가 아니므로 정확한 OS 프로세스 종료 시각으로 단정하지 않는다.
- 마지막 시작 행은 Qwen2.5-3B가 라우팅한 tool 경로다. 매우 짧은 이 한 행의 지연을 Groq API 일반 응답 속도로 해석하지 않는다.

| 콘솔 파일 | 파일 수정 시각 KST | 확인 내용 |
|---|---|---|
| [results/logs/gemini-full-rpm10-v1.log](results/logs/gemini-full-rpm10-v1.log) | 2026-11-06 17:44:29 | 이전 일자의 콘솔 로그, 11월 18일 종료 증거 아님 |
| [results/logs/gemini-paper-eval-v1.log](results/logs/gemini-paper-eval-v1.log) | 2026-11-09 17:50:31 | 이전 일자의 콘솔 로그, 11월 18일 종료 증거 아님 |
| [results/logs/gemini-scheduler.log](results/logs/gemini-scheduler.log) | 2026-11-09 16:59:59 | 이전 일자의 콘솔 로그, 11월 18일 종료 증거 아님 |
| [results/logs/groq-paper-eval-v1.log](results/logs/groq-paper-eval-v1.log) | 2026-11-09 18:04:09 | 2026-11-09의 429 재시도 기록에서 끝남. 최신 Groq C/D 콘솔 기록 아님 |
| [results/logs/qwen2-5-paper-eval-v1.log](results/logs/qwen2-5-paper-eval-v1.log) | 2026-11-08 13:21:42 | 0바이트, 실제 실행 결과 확인 불가 |

## 4. 11월 18일 당일 수행분

시간 필터는 파일명이나 수정일이 아니라 `started_at`의 KST 날짜다. **133건 모두 Groq D, `provider=composite`, `execution_mode=adaptive`**이다. `composite`는 Groq와 로컬 Ollama 결합 프로필을 뜻하며 모의 모델이라는 뜻이 아니다.

| 계획/라우터 → 실행 모델 | 당일 시작 저장 건수 | 고유 문항 | 정답 | 정답률 |
|---|---:|---:|---:|---:|
| GPT-OSS-120B → Qwen2.5-3B | 69 | 49 | 62 | 89.86% |
| Qwen2.5-3B → GPT-OSS-120B | 64 | 49 | 60 | 93.75% |
| **당일 합계** | **133** | **75** | **122** | **91.73%** |

- 당일 최초 시작: **00:02:27.206528 KST**(R13 768행), 마지막 시작: **10:23:18.669923 KST**(R13 900행).
- 당일 부분집합의 반복 번호는 1~5이며, 프로필·문항별 관측 반복 수는 1~4회다. 당일에 각 문항을 새로 5회 반복한 것이 아니다. 프로필별 49문항은 서로 겹치므로 98문항으로 합산하지 않는다.
- 당일 평균 지연 **280.076초**, P95 **650.716초**, 표본 133건. 실행 오류 0건, 반환됐으나 Oracle 오답 11건. 당일 키 중복 추가 행 0개.
- 전날 23:53:13.274422 KST에 시작한 R13 767행은 지연을 더하면 당일 00:02:27.165902 KST에 끝난 것으로 계산된다. 따라서 **시작일 기준 133건**, 계산상 반환일 기준 **134건**이다. 전날 시작 1건을 섞어 두 기준의 분모를 혼용하지 않는다.

## 5. 누적 본평가 모델별 실행 방식별 결과

범위는 이름이 정확히 `paper-eval-v1.jsonl`로 끝나는 15개 파일이다. 고유 키는 `(run_id, model_id, case_id, repeat_id)`이며 같은 키는 파일 기록 순서상 마지막 행을 채택한다. 완전 기록된 프로필은 90문항 × 5회 = 450건이다. C/D는 각 방향이 별도 프로필이므로 파일 단위로는 900건이다.

프로필의 `X → Y`는 Router/Planner가 X, Executor가 Y라는 뜻이다. C/D의 Validator는 프로필의 `validator_model`을 따른다. D에서 tool 경로를 택하면 Y 모델을 호출하지 않을 수 있다.

### 5.1 단일 모델 A와 기존 함수 B

| 모델 | 현재 방식 | 기록/계획 | 고유 문항 | 문항당 관측 반복 | 정답/기록 | 정답률 | 실행 오류 | 평균 지연 초 | P95 초 | 근거 |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---|
| Qwen2.5-3B | A 역할별 LLM | 450/450 | 90 | 5~5 | 296/450 | 65.78% | 0 | 0.688 | 0.905 | R01 |
| Gemini 3.5 Flash-Lite | A 역할별 LLM | 328/450 | 90 | 1~5 | 273/328 | 83.23% | 2 | 18.291 | 19.899 | R02 |
| Groq GPT-OSS-120B | A 역할별 LLM | 450/450 | 90 | 5~5 | 377/450 | 83.78% | 5 | 60.462 | 541.282 | R03 |
| Qwen3-14B | A 역할별 LLM | 450/450 | 90 | 5~5 | 370/450 | 82.22% | 0 | 39.212 | 49.463 | R04 |
| Qwen3-8B | A 역할별 LLM | 450/450 | 90 | 5~5 | 375/450 | 83.33% | 0 | 24.839 | 30.233 | R05 |
| Qwen2.5-3B | B 기존 함수 | 450/450 | 90 | 5~5 | 426/450 | 94.67% | 5 | 0.044 | 0.069 | R06 |
| Groq GPT-OSS-120B | B 기존 함수 | 450/450 | 90 | 5~5 | 439/450 | 97.56% | 0 | 245.341 | 340.898 | R07 |
| Qwen3-14B | B 기존 함수 | 450/450 | 90 | 5~5 | 450/450 | 100.00% | 0 | 9.212 | 9.778 | R08 |
| Qwen3-8B | B 기존 함수 | 450/450 | 90 | 5~5 | 450/450 | 100.00% | 0 | 5.532 | 6.234 | R09 |

Gemini B/C/D의 `paper-eval-v1` 파일은 없다. 과거 18문항 파일럿의 Gemini B/C/D를 가져와 90문항 완료처럼 기재하지 않는다.

### 5.2 두 모델 C와 적응형 D의 방향별 결과

| 계열 | 현재 방식 | Router/Planner → Executor | 기록 | 문항×반복 | 정답 | 정답률 | 오류 | 평균 초 | P95 초 | 근거 |
|---|---|---|---:|---|---:|---:|---:|---:|---:|---|
| Groq GPT-OSS-120B | C | GPT-OSS-120B → Qwen2.5-3B | 450 | 90×5 | 264 | 58.67% | 4 | 347.535 | 463.465 | R10 |
| Groq GPT-OSS-120B | C | Qwen2.5-3B → GPT-OSS-120B | 450 | 90×5 | 390 | 86.67% | 0 | 197.546 | 355.649 | R10 |
| Qwen3-14B | C | Qwen2.5-3B → Qwen3-14B Q4_K_M | 450 | 90×5 | 355 | 78.89% | 0 | 7.408 | 9.696 | R11 |
| Qwen3-14B | C | Qwen3-14B Q4_K_M → Qwen2.5-3B | 450 | 90×5 | 275 | 61.11% | 0 | 31.674 | 44.872 | R11 |
| Qwen3-8B | C | Qwen2.5-3B → Qwen3-8B Q4_K_M | 450 | 90×5 | 380 | 84.44% | 0 | 4.988 | 6.396 | R12 |
| Qwen3-8B | C | Qwen3-8B Q4_K_M → Qwen2.5-3B | 450 | 90×5 | 255 | 56.67% | 0 | 20.034 | 25.270 | R12 |
| Groq GPT-OSS-120B | D | GPT-OSS-120B → Qwen2.5-3B | 450 | 90×5 | 403 | 89.56% | 0 | 512.714 | 689.640 | R13 |
| Groq GPT-OSS-120B | D | Qwen2.5-3B → GPT-OSS-120B | 450 | 90×5 | 412 | 91.56% | 1 | 32.445 | 206.169 | R13 |
| Qwen3-14B | D | Qwen2.5-3B → Qwen3-14B Q4_K_M | 450 | 90×5 | 396 | 88.00% | 0 | 1.915 | 8.601 | R14 |
| Qwen3-14B | D | Qwen3-14B Q4_K_M → Qwen2.5-3B | 450 | 90×5 | 415 | 92.22% | 0 | 11.308 | 21.516 | R14 |
| Qwen3-8B | D | Qwen2.5-3B → Qwen3-8B Q4_K_M | 450 | 90×5 | 411 | 91.33% | 0 | 1.285 | 5.608 | R15 |
| Qwen3-8B | D | Qwen3-8B Q4_K_M → Qwen2.5-3B | 450 | 90×5 | 402 | 89.33% | 0 | 7.574 | 14.127 | R15 |

### 5.3 Groq A~D 파일 단위 누적 집계

| 현재 그룹 | 정답/키 수 | 정답률 | 실행 오류 | 평균 지연 초 | P95 초 |
|---|---:|---:|---:|---:|---:|
| A | 377/450 | 83.78% | 5 | 60.462 | 541.282 |
| B | 439/450 | 97.56% | 0 | 245.341 | 340.898 |
| C | 654/900 | 72.67% | 4 | 272.541 | 413.209 |
| D | 815/900 | 90.56% | 1 | 272.580 | 661.833 |
| **전체** | **2285/2700** | **84.63%** | **10** | **232.674** | **572.162** |

C/D는 2개 방향 합산이므로 A/B와 표본 수가 다르다. 그룹 집계 정답률만으로 특정 한 모델의 단독 능력이나 동일 조건의 인과 효과를 단정하지 않는다.

## 6. 정답 및 실패 유형 해석

- 정답은 `oracle_correct is True`. 값, 기대 자료형, 상태 계약을 `src/oracle.py`에서 판정한다. Validator의 `valid` 승인과 독립 Oracle 정답은 다르다.
- `error_type`이 있는 행도 분모에 포함한다. 오류로 실행기가 끝나면 그 전 단계에 정상 Executor 응답이 있었더라도 현재 예외 처리에서는 `oracle_correct=False`로 저장된다.
- 예외 없는 Oracle 오답과 실행 실패를 분리한다. 누적 본평가 최신 시도는 **정답 7,814 + 정상 반환 오답 1,497 + 실행 오류 17 = 9,328건**이다. 전체에는 미완료 Gemini가 포함되어 통합 모델 성능 지표로 권장하지 않는다.

| 프로필/그룹 | 최신 실행 오류 | 추적 가능한 원인 | 근거 |
|---|---|---|---|
| Groq A | ValueError 5건 | `SCHEMA_TYPE_expected`: Validator의 expected 필드 스키마 검증에서 실패 | R03, `src/validator.py:16`, `src/parser.py:23` |
| Groq C | ValueError 4건 | `SCHEMA_TYPE_expected`: 같은 Validator 단계 실패 | R10, 예: 845행 traceback |
| Groq D | ValueError 1건 | `PAYLOAD_MISSING_value`: 선택 함수의 payload 인자 바인딩 실패 | R13 219행, `src/adaptive_runner.py:71`, `src/tools.py:113` |
| Qwen2.5-3B B | ValueError 5건 | `PAYLOAD_MISSING_value`: 잘못된 함수 선택 후 필요한 payload 인자 없음 | R06, `src/hybrid_runner.py`, `src/tools.py` |
| Gemini A | ValueError 1건, GeminiQuotaExhausted 1건 | `JSON_PARSE_ERROR`, 일일 무료 API 요청 한도 소진 HTTP 429 | R02, `src/backend.py` |

대표 오답은 라벨 대소문자, 숫자/문자열·boolean 자료형, 성공/오류 상태, 문자·공백 수 계산, 등급 판정, 잘못된 tool 선택 등이다. 아래 표의 자료형·상태 오답은 **중복 가능한 부분집합**이므로 합산해 전체 오답 수로 만들지 않는다.

| 파일 | 정상 반환 오답 | 자료형 불일치 표시 | 상태 불일치 표시 | Oracle 오답을 valid로 승인 |
|---|---:|---:|---:|---:|
| R01 | 154 | 37 | 15 | 125 |
| R02 | 53 | 7 | 11 | 38 |
| R03 | 68 | 7 | 25 | 66 |
| R04 | 80 | 10 | 15 | 70 |
| R05 | 75 | 15 | 15 | 65 |
| R06 | 19 | 9 | 0 | 19 |
| R07 | 11 | 5 | 0 | 11 |
| R08 | 0 | 0 | 0 | 0 |
| R09 | 0 | 0 | 0 | 0 |
| R10 | 242 | 27 | 29 | 94 |
| R11 | 270 | 37 | 35 | 182 |
| R12 | 265 | 60 | 26 | 192 |
| R13 | 84 | 5 | 3 | 43 |
| R14 | 89 | 5 | 5 | 64 |
| R15 | 87 | 0 | 1 | 87 |

일부 요청은 정확한 출력 라벨·등급 규칙이 모델에게 충분히 제시됐는지 검토가 필요하다. 현재 프롬프트·출력 계약 차이에서 발생한 오답을 모두 순수 계산 능력 부족이라고 단정하지 않는다. 개발에 노출된 문제도 포함되어 독립 일반화 성능으로 과장하지 않는다.

## 7. 평균 및 P95 지연 산출과 해석 한계

- 단위: `total_latency_ms / 1000`을 초로 환산. 각 표의 기록 건수와 동일한 지연 표본 수를 확인했다. 실행 오류도 포함하고 같은 키는 최신 시도만 채택했다.
- 평균은 산술평균. P95는 프로젝트 `src/analysis.py:8`과 같은 `sorted(values)[ceil((n-1)*0.95)]`(0부터 시작하는 인덱스)로 계산했다. 실패·긴 대기·이상치를 임의 제거하지 않았다.
- **이 지연은 순수 GPU/모델 추론 지연이 아니다.** `src/experiment_loop.py:26`부터 runner 반환 또는 오류 확정까지 측정하므로 초기 로드, 역할별 여러 호출, 형식 수정, rate-limit 대기, HTTP 재시도와 Oracle 채점이 포함될 수 있다. JSONL 쓰기는 측정 뒤 수행한다. 요청서의 Oracle 제외 지연 정의와 다르다.
- Groq의 같은 run_id를 여러 날 재개하는 동안 요청 대기·429 정책 코드가 변경됐다. 현재 백엔드는 일반 요청 전 최소 4초 및 429가 요청한 대기를 사용한다. 과거 모든 행이 현재 코드·설정으로 생성됐다고 보증할 코드 커밋·유효 설정 전체 스냅샷이 각 행에 없다. 호스트/API 혼합 결과를 순수 모델 속도 순위로 사용하지 않는다.

### 7.1 기록된 Groq 대기 시간의 규모

아래는 `llm_calls`가 있는 행만 대상으로 역할별 telemetry를 합산한 뒤 평균낸 값이다. 오류 행에서는 중간 응답·telemetry가 보존되지 않을 수 있다. `_provider_latency_ms`는 HTTP 서비스 관측 시간이며 원격 내부 추론 시간 자체가 아니다.

| Groq 그룹 | 서비스 관측 지연 평균 초 | 요청 간격 대기 평균 초 | 재시도 대기 평균 초 |
|---|---:|---:|---:|
| A | 2.384 | 4.584 | 54.013 |
| B | 0.898 | 4.000 | 240.442 |
| C | 2.130 | 5.991 | 264.237 |
| D | 1.466 | 4.672 | 266.741 |

예를 들어 B의 총 지연 평균은 약 245초인 반면 재시도 대기 평균이 약 240초다. Groq B의 긴 총 지연을 Python 함수 계산이 느리기 때문이라고 해석할 수 없다. D는 tool 경로에서 상대 Executor LLM이 호출되지 않아 방향별 지연 차이가 크다.

## 8. 7,200건 계획과 현재 실적의 관계

### 8.1 요청서 기준 7,200건

근거 [Experiment_1_Implementation_Request.md](Experiment_1_Implementation_Request.md)의 계획은 **3모델 × 4방식 × 20문항 × 30회 = 7,200 실행**이며 정상 경로 전체 LLM 호출은 9,000회다. 실행 건수와 LLM 호출 수를 혼동하지 않는다.

| 항목 | 요청서 원계획에 대한 확인 결과 |
|---|---|
| 12조건 × 조건당 600건 | 전용 설정·실행 완료 로그 확인되지 않음 |
| 요청 A 직접 실행 | 단일 첫 응답 채점 조건에 부합하는 전용 결과 확인되지 않음 |
| 요청 B 동일 모델 LLM 위임 | 별도 세션·2호출·무수정 첫 시도 조건의 전용 결과 확인되지 않음 |
| 요청 C 함수명·인자 생성 | 기존 B의 결정론적 인자 바인딩과 달라 동일 실적으로 인정 불가 |
| 요청 D 코드 생성·격리 실행 | 구현·스모크·전체 실행 결과 확인되지 않음 |
| 확인된 원계획 완료 | **0/7,200건**. 전용 완료 근거를 확인하지 못함 |
| 원계획 미확인 분량 | **7,200건 전부 이행 미확인**. 실제 미호출 여부의 단정과 구분 |
| 원계획 중복 | 원계획 실행 로그 자체가 식별되지 않아 산정 불가 |

`cases/test_cases.json`에 20문항이 있다는 사실만으로 30회 반복·새 A~D 실험이 실행됐다고 볼 수 없다. 현재 동결셋 manifest는 **Current A-D architecture; Experiment_1_Implementation_Request.md excluded**라고 명시한다.

### 8.2 현재 코드의 본평가 목표를 별도 계산

현재 실행 스크립트 기준 Qwen2.5-3B A/B 900건 + Qwen3-8B·Qwen3-14B·Groq·Gemini 각 2,700건 = **11,700건**으로 별도 정리할 수 있다. 이는 요청서의 단일 7,200건 계획을 대체하거나 달성했다고 주장하기 위한 수치가 아니다.

| 범위 | 원시 행 | 고유 실행 키 | 미실행 키 | 최신 오류 키 | 상태 |
|---|---:|---:|---:|---:|---|
| Qwen2.5-3B | 905 | 900 | 0 | 5 | 전체 키 기록 완료 |
| Qwen3-8B | 2700 | 2700 | 0 | 0 | 전체 키 기록 완료 |
| Qwen3-14B | 2700 | 2700 | 0 | 0 | 전체 키 기록 완료 |
| Groq GPT-OSS-120B | 2707 | 2700 | 0 | 10 | 전체 키 기록 완료 |
| Gemini 3.5 Flash-Lite | 330 | 328 | 2372 | 2 | 미완료 |
| **합계** | **9,342** | **9,328** | **2,372** | **17** | 정상 반환 9,311, 실행 오류 17 |

Gemini 미실행 2,372건은 A 잔여 122 + B 450 + C 900 + D 900이다. 현재 정책으로 재개할 때 재시도 대상은 미실행 2,372건 외에 오류 키 17건도 있을 수 있다. 오답이지만 예외 없는 응답은 completed 키로 간주되어 자동 재개에서 보통 다시 실행되지 않는다.

### 8.3 중복 행과 재시도

본평가 중복은 **11개 실행 키에 추가 시도 14행**이다. 모든 추가 행은 이전 행이 실행 오류였던 키의 재시도다. 이전에 예외 없이 완료한 키를 다시 실행한 중복은 이 범위에서 확인되지 않았다. 모델 내부 JSON 수정 호출 및 HTTP 429 재시도는 한 JSONL 행 안의 추가 호출일 수 있으며 이 14행과 별개다.

| 파일 | 중복 키 | 총 시도 | 행 번호 | 시도별 오류 유형 |
|---|---|---:|---|---|
| R02 | E-C05-05, 반복 1 | 2 | 10, 166 | TimeoutError → 없음 |
| R02 | E-C09-02, 반복 3 | 2 | 168, 169 | GeminiQuotaExhausted → 없음 |
| R03 | E-C17-01, 반복 4 | 2 | 163, 164 | GroqQuotaExhausted → 없음 |
| R03 | E-C09-02, 반복 5 | 2 | 166, 167 | GroqQuotaExhausted → 없음 |
| R03 | E-C11-05, 반복 3 | 4 | 177, 184, 281, 291 | ValueError → ValueError → ValueError → ValueError |
| R03 | E-C11-05, 반복 2 | 3 | 279, 282, 292 | ValueError → ValueError → ValueError |
| R06 | E-C13-02, 반복 2 | 2 | 50, 451 | ValueError → ValueError |
| R06 | E-C13-02, 반복 3 | 2 | 256, 452 | ValueError → ValueError |
| R06 | E-C13-02, 반복 1 | 2 | 307, 453 | ValueError → ValueError |
| R06 | E-C13-02, 반복 5 | 2 | 397, 454 | ValueError → ValueError |
| R06 | E-C13-02, 반복 4 | 2 | 428, 455 | ValueError → ValueError |

최초 저장 시도만 채택하면 Groq A는 **375/450(83.33%)**, 최신 시도는 **377/450(83.78%)**다. Gemini A는 최초 **271/328(82.62%)**, 최신 **273/328(83.23%)**다. 단, 최초 저장 행에도 내부 수정·HTTP 재시도가 이미 포함될 수 있으므로 이것도 요청서의 무재시도 첫 모델 호출 정확도는 아니다.

전체 `results/**/*.jsonl`의 파일 내부 추가 행은 58개지만 본평가 외 개발·스모크·과거 설계까지 포함한다. 14행과 58행의 범위를 구분하고, 설정이 다른 파일 간 같은 문항·반복 번호를 무조건 중복으로 삭제하지 않는다.

## 9. 실제 모델 실험과 모의 테스트 구분

| 구분 | 확인된 근거 | 실험 실적으로 취급 |
|---|---|---|
| 본평가 원시 JSONL | provider, model_id, planner/executor/validator 원시 응답, usage·지연, 오류 traceback, config 및 실행 스크립트가 연결됨 | 실제 모델 호출 경로의 저장 결과로 분류. 외부 API 청구·서버 측 실행 원장은 별도 검증하지 못함 |
| C/D의 composite | Groq 또는 llama_cpp 모델과 Ollama 모델을 결합한 config, 역할별 llm_calls | 모의 모델이 아님. 두 방향별 결과 분리 |
| 스모크 결과 | `results/raw/*smoke*.jsonl`, 실제 backend로 실행하는 CLI | smoke라는 이유만으로 mock이 아님. 본평가에 합산하지 않음 |
| 모의 단위 테스트 | `tests/test_core.py`의 `MagicMock`, `patch(src.backend.urlopen)`, `FakeBackend`, `provider=fake`, `model=fake` | 실제 모델 품질·완료 건수에 합산 금지 |
| telemetry 모의 로그 | `tests/test_core.py:347`의 FakeBackend와 TemporaryDirectory 내 `telemetry.jsonl` | 테스트 실행 중 임시 생성·제거되며 영속 본평가 로그가 아님 |
| negative controls | `results/raw/hybrid-main-001-negative-controls.jsonl` 1,800행. `scripts/run_negative_controls.py`가 결과를 변조해 결정론적 validator 검사 | 추가 LLM 추론 1,800건이 아님. 정상 모델 평가로 합산 금지 |
| 미설정 모델 과거 기록 | `model_id=REPLACE_WITH_ACTUAL_MODEL_ID`인 과거 로그 60행 | 실제 모델 성공 실험으로 인정 불가. 관련 provider 표기만으로 성공을 주장하지 않음 |

현재 `tests/test_core.py`에는 `test_` 메서드 29개가 정의돼 있다. 코드만으로 2026-11-18에 29개가 실행·통과했다고 증명할 영속 테스트 결과물은 확인되지 않았다. 과거 대화의 “29개 통과”와 당일 실제 모델 133건을 합치지 않는다. 이번 점검에서는 재실행하지 않았다.

본평가의 `provider=fake`/`model=fake` 표기 행은 없었다. 다만 이는 외부 서버가 실제 어떤 가중치를 사용했는지까지 독립 인증한 것은 아니다. 모델 식별은 원시 로그와 설정의 ID를 따른다. Groq/Gemini는 외부 API 비교군이고 로컬 모델은 Qwen 계열이다.

## 10. 재현성과 논문 반영 전 확인 항목

- 동결 평가셋: 90문항, 18개 기반 기능×5변형. 각 완전 프로필은 5회 반복. 기대 20문항×30회와 다르다.
- 데이터 SHA256: `e3a8a2e522c25678953f3897737c5891222beb10d0ffa626e18f78d32d0da8fa`. 본평가 9,342행의 `case_hash`를 현재 문항 JSON의 정렬 직렬화 해시와 대조한 결과 누락 0, 불일치 0. 다만 문제 명세의 적절성·미공개성을 보장하는 검사는 아니다.
- 8B·14B 현재 config는 `n_ctx=4096`, `n_gpu_layers=0`, `n_threads=10`, `n_batch=128`이다. 코드·설정에 의한 CPU 실행 구성이지 모든 실행 당시 하드웨어를 독립 측정한 기록은 아니다. 모델 가중치 파일 해시·엔진 버전·GPU 사용량이 각 행에 저장되지 않아 가중치 동일성·자원별 속도 비교에는 추가 증빙이 필요하다.
- Validator 실패가 발생하면 이미 계산된 Executor 결과가 최종 오류 행에 보존되지 않을 수 있다. 따라서 “실행 오류=모델 계산 실패”라고 단정하지 말고 위 실패 단계를 보고한다.
- 독립 Oracle을 유지하되, 정확한 대문자 라벨·상태·자료형을 요구하는 문항은 사용자 요청에 반환 계약이 충분히 공개됐는지 점검해야 한다.
- `src/analysis.py`의 반복 일관성은 오류 없는 반환값만 집계하며 상태·처리 실패를 모두 포함하는 요청서 정의와 다르다. 반복 성공과 반복 정답을 구분해야 한다.
- 보고서의 9,328건을 무수정 첫 시도 실험, 요청된 A/B/C/D, 산업안전 현장 실증 또는 ABISP 서비스 연동 완료로 바꾸어 인용하지 않는다. 현재는 범용 함수·문항 기반 실행 방식 검증 결과다.

## 11. 근거 파일 색인

### 11.1 본평가 원시 파일

상대경로는 프로젝트 루트 기준이다. R01~R15는 위 표의 근거 식별자다.

| ID | 파일 경로 | 원시 행 | 고유 키 | 추가 행 |
|---|---|---:|---:|---:|
| R01 | [results/raw/group-a-llm-only-001-qwen2-5-3b-paper-eval-v1.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-paper-eval-v1.jsonl) | 450 | 450 | 0 |
| R02 | [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 330 | 328 | 2 |
| R03 | [results/raw/group-a-llm-only-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 457 | 450 | 7 |
| R04 | [results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 450 | 450 | 0 |
| R05 | [results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 450 | 450 | 0 |
| R06 | [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-paper-eval-v1.jsonl) | 455 | 450 | 5 |
| R07 | [results/raw/group-b-tool-hybrid-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 450 | 450 | 0 |
| R08 | [results/raw/group-b-tool-hybrid-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 450 | 450 | 0 |
| R09 | [results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 450 | 450 | 0 |
| R10 | [results/raw/group-c-multi-llm-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-c-multi-llm-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 900 | 900 | 0 |
| R11 | [results/raw/group-c-multi-llm-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-c-multi-llm-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 900 | 900 | 0 |
| R12 | [results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 900 | 900 | 0 |
| R13 | [results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 900 | 900 | 0 |
| R14 | [results/raw/group-d-adaptive-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-d-adaptive-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 900 | 900 | 0 |
| R15 | [results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 900 | 900 | 0 |

### 11.2 코드와 설정 근거

| 확인 사항 | 근거 파일 |
|---|---|
| 7,200건 원계획과 새 A~D | [Experiment_1_Implementation_Request.md](Experiment_1_Implementation_Request.md) |
| 현재 CLI·작업 구성·저장 | [main.py](main.py), [src/experiment_loop.py](src/experiment_loop.py), [src/logging_store.py](src/logging_store.py) |
| A/B/C/D 실동작 | [src/runner.py](src/runner.py), [src/hybrid_runner.py](src/hybrid_runner.py), [src/multi_llm_runner.py](src/multi_llm_runner.py), [src/adaptive_runner.py](src/adaptive_runner.py) |
| 기존 함수와 채점 | [src/tools.py](src/tools.py), [src/hybrid_validator.py](src/hybrid_validator.py), [src/oracle.py](src/oracle.py), [src/parser.py](src/parser.py) |
| 역할별 호출·형식 재시도 | [src/planner.py](src/planner.py), [src/executor.py](src/executor.py), [src/validator.py](src/validator.py) |
| 모델 호출·HTTP 재시도 | [src/backend.py](src/backend.py) |
| 집계·P95·최신 시도 채택 | [src/analysis.py](src/analysis.py) |
| 실제 모델과 모의 모델 구분 | [tests/test_core.py](tests/test_core.py), [scripts/test_groq_connection.py](scripts/test_groq_connection.py), [scripts/run_negative_controls.py](scripts/run_negative_controls.py) |
| 동결 데이터와 범위 | [cases/delegation_evaluation_v1.json](cases/delegation_evaluation_v1.json), [cases/delegation_evaluation_v1.manifest.json](cases/delegation_evaluation_v1.manifest.json) |
| 본평가 진입점 | [scripts/run_paper_evaluation.sh](scripts/run_paper_evaluation.sh), [scripts/run_groq_paper_evaluation.sh](scripts/run_groq_paper_evaluation.sh), [scripts/run_groq_experiment.py](scripts/run_groq_experiment.py) |
| Qwen3·Gemini 실행 | [scripts/run_qwen3_8b_experiment.py](scripts/run_qwen3_8b_experiment.py), [scripts/run_qwen3_14b_experiment.py](scripts/run_qwen3_14b_experiment.py), [scripts/run_gemini_experiment.py](scripts/run_gemini_experiment.py) |
| 현재 모델별 구성 | [config/groq_group_a_llm_only.json](config/groq_group_a_llm_only.json), [config/groq_group_c_multi_llm.json](config/groq_group_c_multi_llm.json), [config/groq_group_d_adaptive.json](config/groq_group_d_adaptive.json), [config/qwen3_8b_group_a_llm_only.json](config/qwen3_8b_group_a_llm_only.json), [config/qwen3_14b_group_a_llm_only.json](config/qwen3_14b_group_a_llm_only.json), [config/gemini_group_a_llm_only.json](config/gemini_group_a_llm_only.json) |
| 과거 파일럿 분리 | [results/pilot/pilot-18cases-2026-11-08/README.md](results/pilot/pilot-18cases-2026-11-08/README.md) |
| 본 점검 산식·증거 스냅샷 | [tmp/test_review/inspect_logs.py](tmp/test_review/inspect_logs.py), [tmp/test_review/audit_snapshot.json](tmp/test_review/audit_snapshot.json), [tmp/test_review/write_report.py](tmp/test_review/write_report.py) |

### 11.3 전수 조사 파일별 보존 해시

다음 표는 실험일·설계가 다른 파일까지 포함하는 재고 목록이며 본평가 성능 표가 아니다. SHA256 전체 값은 `tmp/test_review/audit_snapshot.json`에도 있다. negative controls의 키 구조는 본평가 키와 달라 그 unique 수를 모델 실행 건수로 해석하지 않는다.

| 경로 | 유효 행 | 11월18일 시작 행 | SHA256 |
|---|---:|---:|---|
| [results/raw/group-a-llm-only-001-qwen2-5-3b-delegation-all-v1.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-delegation-all-v1.jsonl) | 200 | 0 | `99dd05c1b3f231436433001aa0ff13ac245be6c969de5d32191d8e96ac1f0272` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-delegation-c09-v1.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-delegation-c09-v1.jsonl) | 100 | 0 | `5803ef01bbb40e814dcc2ecbde7457e8814680553a1cdf4b0f57e55b80699b06` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-direct-c09-v1.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-direct-c09-v1.jsonl) | 10 | 0 | `0b7cf172dc3ee62a103cbfdaa15368cfb76c91d62674b1c4685e8bffa55550e2` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v1.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v1.jsonl) | 200 | 0 | `becaf8d0969fd2f1a8bedc8a0814b1017e18658deb0c5aa789e90591399883ea` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v2-smoke.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v2-smoke.jsonl) | 40 | 0 | `36d2d47f98ec44f6d993410e811fac744a6de418a3cb6f547763da3b54799a3a` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v3-smoke.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v3-smoke.jsonl) | 40 | 0 | `21fb73bf5700b4f354bde22d09c17a46f8c1143e1bd857b2223026a45bde6318` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v3.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-natural-v3.jsonl) | 200 | 0 | `1ea2393cad824b2f575a1b06c370567f4dfc04aaf6d3465b6f884d5a09200179` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-paper-eval-v1.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-paper-eval-v1.jsonl) | 450 | 0 | `9fdbacceb028d325def7f6be277f3b5e88afb61d5c31012bf955d13fbd9e56cf` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-request-only-all-v2.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-request-only-all-v2.jsonl) | 200 | 0 | `b8f4d1ad6261302276052be6aeef0023f983d92aa6692a5a4dec1a5b15bf64ba` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-request-only-c09-v2.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-request-only-c09-v2.jsonl) | 10 | 0 | `6d8dc83121351d0e0d64ec04261976d8eff284441b7f76134ed70df4d9551059` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-smoke.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-smoke.jsonl) | 40 | 0 | `1112c440a0fff95e5277b1d6802e955a564ac5de70460d898d6ae6de412abf6a` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v1-smoke.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v1-smoke.jsonl) | 36 | 0 | `8e3f687bb005516838a3a71f199314ddbefb3a14a2eabe6bc86100313fc71bec` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v2-smoke.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v2-smoke.jsonl) | 36 | 0 | `ad889274f8f979f91fec79807be7e0cf8d9031bbd53977c1f3fb138723675d2e` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v3-smoke.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v3-smoke.jsonl) | 36 | 0 | `91a4e1700220a02c9238987df3aefefc62dec36ab931f27db2da02b5d860f033` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v3.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b-structured-18-v3.jsonl) | 3240 | 0 | `0668f21a1543a3fff53e18daa1df2df7853b9c254a40de627887da200fd86c02` |
| [results/raw/group-a-llm-only-001-qwen2-5-3b.jsonl](results/raw/group-a-llm-only-001-qwen2-5-3b.jsonl) | 3600 | 0 | `bf2e8fbccaca5b61c4f7c6b7eb2f0784751a212b7ffbfb7d55cb6758f41150a7` |
| [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-diagnose-v5.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-diagnose-v5.jsonl) | 1 | 0 | `4b6f771634b284c409de209508b8f4109d2f46f20dc66a3576d0dee78bf347e0` |
| [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-diagnose-v6.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-diagnose-v6.jsonl) | 1 | 0 | `66552a4fcdfebc1b2d5a2f608dc03a302f368fc708be32209cdf2f5256697cca` |
| [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl) | 18 | 0 | `826402c685cde724b2333d6c5b844f389328ea1598bd4b86b60b6c79cec30ff7` |
| [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v2.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v2.jsonl) | 18 | 0 | `233e680ca00f253874cce9dd0850ae76f87ff8cd13cde40e7b0b7f59ea4e1274` |
| [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v3.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v3.jsonl) | 18 | 0 | `9422ab7b1e0fcc3de68bafe74a2cafaf9dd7cf0bbf89a165738a4e0b9fe2fb4a` |
| [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v4.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke-retry-v4.jsonl) | 18 | 0 | `65819a2c1528247e715c424f5ae5644bd2edbb672520778b483d3b6447445946` |
| [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001-smoke.jsonl) | 36 | 0 | `496f90e4d3e008380dcd5a19d89f4afafca843a356fb242bbcc3e525c85c57f8` |
| [results/raw/group-a-llm-only-gemini-2-5-flash-lite-001.jsonl](results/raw/group-a-llm-only-gemini-2-5-flash-lite-001.jsonl) | 90 | 0 | `0abe4d79118338dc80966c8aa44f55468540203196236519f990f7a6cf6fbd7b` |
| [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 330 | 0 | `3ef71675b1d41fd9ecddf5d10228845d7e9bc3472c59dae4e56e6721f1cef890` |
| [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl) | 90 | 0 | `4294a2a20b737c44793f9ec8b7db449859664a211d6d30057b4e8b45b6813958` |
| [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-3-5-check.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-3-5-check.jsonl) | 1 | 0 | `52fc452d1603913ec19d3968ec6eda8b93d469e2e1a513d80a3d81f60d935350` |
| [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-3-5-smoke.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-3-5-smoke.jsonl) | 18 | 0 | `e62c12cc62f7bb25683928357c95c8443585cf56b81b560904ad9c0589000cf7` |
| [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-corrected-cases-v1.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-corrected-cases-v1.jsonl) | 18 | 0 | `9e698bc2eb4c14152e6f13c85c1f85eba9c7a32c726e3dc7386042029652313b` |
| [results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-rpm10-v1.jsonl](results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-smoke-rpm10-v1.jsonl) | 18 | 0 | `c24b93397cd48169bb8f44216e12fdc4e667acf79d76709b2c4d4e2d0995bd1d` |
| [results/raw/group-a-llm-only-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 457 | 0 | `a6e50d6adbf45ac2215b90476951b3336e74503e0e8c19d2f9b0e84f9f626f5e` |
| [results/raw/group-a-llm-only-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl](results/raw/group-a-llm-only-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl) | 1 | 0 | `c9658d5ade76e4ff69141d196883ba2c4f0a8fe5f0e5b2a1dcf23d0f42f7caa6` |
| [results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 450 | 0 | `0872d61ffe50d0f6b91e81ac27dcde01237e751e2f4c9cd04d628ad87927e514` |
| [results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-check-v1.jsonl](results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-check-v1.jsonl) | 1 | 0 | `0c66032a5fd3e7d93c8341643f0d403f046eb83d223adde4eee9b84a42f28bd8` |
| [results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-check-v2.jsonl](results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-check-v2.jsonl) | 1 | 0 | `af6b2313a35ae89a0ab293cc9524d814ec3ded508fffa650546827c42f0d26d5` |
| [results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-check-v3.jsonl](results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-check-v3.jsonl) | 1 | 0 | `c8082cc477a5aa32314bf9f3d3b1536e10b13458ab23e50992c236feec8053b5` |
| [results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-smoke-v1.jsonl](results/raw/group-a-llm-only-qwen3-14b-q4-k-m-001-smoke-smoke-v1.jsonl) | 18 | 0 | `ddbbcbc68101a79fe79b10e7cc5a18d81ea85df238702a11ce4a788949699bc3` |
| [results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 450 | 0 | `c139deb1b1bfe08b2a5490a5fdb55da14f6295ab4e1695769d2341c4013b985b` |
| [results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl](results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl) | 1 | 0 | `d1baa90611cc1d9073784560006ff57915c8f8c5d6e7e0298732bc7d317c7614` |
| [results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-full-v1.jsonl](results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-full-v1.jsonl) | 90 | 0 | `7881ff4d5b33c5500012a32ba027cba421404c85056fbf88a77e4e19cd1bf8b4` |
| [results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-smoke-check-v1.jsonl](results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-smoke-check-v1.jsonl) | 1 | 0 | `bfca4aeeb3173cf95af64a85c72da848f426fbfa070aecd1b7736ede4a7ae8f2` |
| [results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-smoke-smoke-v1.jsonl](results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-smoke-smoke-v1.jsonl) | 18 | 0 | `822f6bd4bbb61e04171e2b55a4b55bf27827e55c752724ae2f6ca94d999817f6` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-delegation-all-v1.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-delegation-all-v1.jsonl) | 200 | 0 | `2d2eb3acce2b6be46ebde604c4a73433698900d55b2d0d295582d408d1d7985b` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-delegation-c09-v1.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-delegation-c09-v1.jsonl) | 100 | 0 | `7e50f364d6c6531a34060faa3be3cbdd7133a287c5792d177395d996a660cfb2` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-direct-c09-v1.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-direct-c09-v1.jsonl) | 10 | 0 | `129926a07a82580e37df45be7e1b3a6e308f36e9b547d96b5d7fc7c81d548432` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v1.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v1.jsonl) | 200 | 0 | `96267b1ebbd8dfd433fbc884b33293787f7bf279fb282f8ca1500ef36a9384a0` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v2-smoke.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v2-smoke.jsonl) | 40 | 0 | `e9e34617f6d61cac42a59ffef896d4b3b21b3c6a4c0e653be49bae8aea6b4f08` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v3-smoke.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v3-smoke.jsonl) | 40 | 0 | `c79814fcde83f5923b350c32038050089c4b970d39469124f523613ae10ea1b4` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v3.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-natural-v3.jsonl) | 200 | 0 | `73b0f16a62624b69e486c9d940e1ba068d72c6fa2db3d2769ac70703cab62811` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-paper-eval-v1.jsonl) | 455 | 0 | `f23250fc1c50aa57c03684470333ee20da43f577de399d302595875c8208b822` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-request-only-all-v2.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-request-only-all-v2.jsonl) | 200 | 0 | `87902eb3fd1d5bbca6d3d1dbf934926d63636b50b8de7047b49f9e7a3193b582` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-request-only-c09-v2.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-request-only-c09-v2.jsonl) | 10 | 0 | `4886f61e55550bf1e9246ddd248a66b8b483a64c65ff30ccf8587cb952f1ede7` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-smoke.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-smoke.jsonl) | 40 | 0 | `ce4d50c4c8abe122de98d4798c155d7f51fe8a8bef64ceafb075f4d7b135c4c6` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v1-smoke.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v1-smoke.jsonl) | 36 | 0 | `4e687e14783aa930d27a942b217add611c3e2491e813aeaf41ef311b0b4cbfcc` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v2-smoke.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v2-smoke.jsonl) | 36 | 0 | `1cdd3c161f37209e7f04f49267cdbd2c4a8375074a08a546fe609218c252368c` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v3-smoke.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v3-smoke.jsonl) | 36 | 0 | `3f7ec8d6b63b8768ac42e022277a8a43d011b4d180a49a5c47e5617a13911922` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v3.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b-structured-18-v3.jsonl) | 3240 | 0 | `3e5daa6b6c585e402dd5bd010bd90afcfb9eeb83e64d3cdfe65643735bc94c54` |
| [results/raw/group-b-tool-hybrid-001-qwen2-5-3b.jsonl](results/raw/group-b-tool-hybrid-001-qwen2-5-3b.jsonl) | 3600 | 0 | `2f9a8c71853043b4773b76ce044cd6336f9ef792a3413e1f9fd0960ee889ebfd` |
| [results/raw/group-b-tool-hybrid-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl](results/raw/group-b-tool-hybrid-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl) | 18 | 0 | `dbb1f968d974a633ba2293184de9bbae4540e56209d8368d9057c19ebccaacc2` |
| [results/raw/group-b-tool-hybrid-gemini-2-5-flash-lite-001-smoke.jsonl](results/raw/group-b-tool-hybrid-gemini-2-5-flash-lite-001-smoke.jsonl) | 36 | 0 | `62a212b49884affd58164b0e5b68bb6245ced12186ce491791f7f1eee7540600` |
| [results/raw/group-b-tool-hybrid-gemini-2-5-flash-lite-001.jsonl](results/raw/group-b-tool-hybrid-gemini-2-5-flash-lite-001.jsonl) | 90 | 0 | `127231f9801bb84b976faba66788897342a44fc2437ace5efb8a23cd29b7fe0c` |
| [results/raw/group-b-tool-hybrid-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl](results/raw/group-b-tool-hybrid-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl) | 90 | 0 | `be75a0bb5e99be81cc93723ddb1dfc5dd5056ec58182b70002db0ac83285a8b2` |
| [results/raw/group-b-tool-hybrid-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 450 | 0 | `79802eca314817cb4c8c7694d71b79d0c277a7dd809e78b3f40e29fd889f6316` |
| [results/raw/group-b-tool-hybrid-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl](results/raw/group-b-tool-hybrid-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl) | 1 | 0 | `18c71f387f6e041b71a42b9ce025e52f3eac328d8ee2df41622192118d260a52` |
| [results/raw/group-b-tool-hybrid-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 450 | 0 | `41809f74eaab54f025759c26d376c5c7efc58ab0251878388d6fd894e55549ba` |
| [results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 450 | 0 | `984ba21c19c7a3d52492c52ca8c828cbb2b55f4598104443ba7f8125284fddc6` |
| [results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl](results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl) | 1 | 0 | `bbfe3d69fcb1d2bd3cb50e77d4bf013d8736dffdb7f36575defe227bb9ff5008` |
| [results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-full-v1.jsonl](results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-full-v1.jsonl) | 90 | 0 | `6ae5b0d7701251dd4ce07f4e37380920b1ad9f53d7e867e0ec64948fb67d3506` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-delegation-all-v1.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-delegation-all-v1.jsonl) | 200 | 0 | `967b24f7a49cda8e971989412d51a001b167532fec1efdf84e592051b2cd03c2` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-delegation-c09-v1.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-delegation-c09-v1.jsonl) | 100 | 0 | `517540c51d94a3e5557a7011c1c26ecd6f3884fa6b4c5cb7d6568e0d976524d0` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-direct-c09-v1.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-direct-c09-v1.jsonl) | 10 | 0 | `1e7063c0893865974d298b7da1c41958784032a0099a263a14e81913dd09a53c` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v1.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v1.jsonl) | 200 | 0 | `6a4017d085914fdb4fe2631b889fa54e85ea96e4c7189e1b7751398812688dd8` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v2-smoke.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v2-smoke.jsonl) | 40 | 0 | `b0b1119e099fa64a3df1a2437b031e24b0b391f0ca04bed51683b7badcefb6db` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v3-smoke.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v3-smoke.jsonl) | 40 | 0 | `229b2437ff6cdd15a33bebd9c63872d49fef9962ae174bd1815a39da3a24b5fe` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v3.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-natural-v3.jsonl) | 200 | 0 | `5bbbf613769295cffe3df6d204d68078806aec7bd145c50397a9295a13630c10` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-request-only-all-v2.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-request-only-all-v2.jsonl) | 200 | 0 | `75ef320332fa1bd1d3bfa5c009c46f066123d521e01822a82c271f75c1b929e6` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-request-only-c09-v2.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-request-only-c09-v2.jsonl) | 10 | 0 | `a08df00989cc9a99120a6b28a5ff75f23b4e5221f1f6ca64e1446d3b54a4b4ff` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-smoke.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-smoke.jsonl) | 40 | 0 | `c72b0d1e57f0e80a70b849df636c949b2a1797ffa3d059f25adc4aab4ef0b177` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v1-smoke.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v1-smoke.jsonl) | 36 | 0 | `fdf401e4520aca8291c6ab89ff06c78e319bda567559d08145f210cc7ece5543` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v2-smoke.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v2-smoke.jsonl) | 36 | 0 | `ae79e1d5aab722ab014a5b85ec9c281015bfe85decc59961e01f4e0d99a2b573` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v3-smoke.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v3-smoke.jsonl) | 36 | 0 | `6a9c700af8ef0d313ab2ed39006c439806c5b01c4e3b8fe3075178e2e0832b3c` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v3.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b-structured-18-v3.jsonl) | 3240 | 0 | `13375111306cbf9edaccd8349cf56ec70acd22f5274e4778511ce554ee3154fb` |
| [results/raw/group-c-multi-llm-001-qwen2-5-3b.jsonl](results/raw/group-c-multi-llm-001-qwen2-5-3b.jsonl) | 3600 | 0 | `d705737b3cc7f0f12df7fd98e559f3655f563ec6e60b3e186434194002014be9` |
| [results/raw/group-c-multi-llm-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl](results/raw/group-c-multi-llm-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl) | 36 | 0 | `36b3071dcc94c49e25d30aead9ef1e1ed0cc8f514903b0c1b610be587e6a28f5` |
| [results/raw/group-c-multi-llm-gemini-2-5-flash-lite-001-smoke.jsonl](results/raw/group-c-multi-llm-gemini-2-5-flash-lite-001-smoke.jsonl) | 39 | 0 | `2b908dd7459dc7885c56ec3d50c6e1bf4d6e22efb080199c6c65cd347fc4ce38` |
| [results/raw/group-c-multi-llm-gemini-2-5-flash-lite-001.jsonl](results/raw/group-c-multi-llm-gemini-2-5-flash-lite-001.jsonl) | 180 | 0 | `5ffdb8b1faf5ebb1a320f838fee434dd0668b529f95800e7bd534dc91b2adb00` |
| [results/raw/group-c-multi-llm-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl](results/raw/group-c-multi-llm-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl) | 180 | 0 | `1a204f85599d3ceccfa03899c7142f00e19f8fd5019f17433ce5895aeb78d7a6` |
| [results/raw/group-c-multi-llm-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-c-multi-llm-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 900 | 0 | `b29af0f5c7651f89b34aa36d87fd6bec999e09fc152d45a0b6e2cfde0b956f80` |
| [results/raw/group-c-multi-llm-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl](results/raw/group-c-multi-llm-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl) | 2 | 0 | `f06388998a0064229f11edf3bcaa46501305f2736ca604ea86fb3c41807ddbb7` |
| [results/raw/group-c-multi-llm-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-c-multi-llm-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 900 | 0 | `6d86188d0643b529c36fa2f5018e3c45c6ae6ead873a386f63f86bb6580e3ba8` |
| [results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 900 | 0 | `7e5685ae2514f6c20e537a233e26733f4f43598a469ee50694f0070560dd90c2` |
| [results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl](results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl) | 4 | 0 | `10fd0f3488e347e4e857c9a34516c9dfc7e04100e05df20a45ec3386553ab666` |
| [results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-full-v1.jsonl](results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-full-v1.jsonl) | 180 | 0 | `0de2fcf461b5d323c96b19a95955c0254e4f9a55bfba1e8f49e73aa1c98a20b8` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-delegation-all-v1.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-delegation-all-v1.jsonl) | 200 | 0 | `6a80941ae65f3ea4cc7278b883f9f907821f3a10a0beca5d08a97b48400f3349` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-delegation-c09-v1.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-delegation-c09-v1.jsonl) | 100 | 0 | `4bfee25112dde23ff31855414f62bea01de5e0ecbdf69985ba284d7871aa5fad` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-direct-c09-v1.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-direct-c09-v1.jsonl) | 10 | 0 | `ea84463dc3adc855673156ad4fda42217c186b1cb87a6171d55f072fa40a6654` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v1.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v1.jsonl) | 200 | 0 | `df4a2ecc8a864548ea695e425aa83d3f029d0e4ceeb91c0573429bce39b1aba1` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v2-smoke.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v2-smoke.jsonl) | 40 | 0 | `403fbb462c91cd25717a235bd00ddc2841855510d83a451afd653ba0d5291a99` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v3-smoke.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v3-smoke.jsonl) | 40 | 0 | `ae1d96210066a8a8fcd4f2adfc58095a09a06a5a291aec87bef55d6955404311` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v3.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-natural-v3.jsonl) | 200 | 0 | `b89acf5fb5f6b60a755e30860e4b0d0ba53efdbc4fb8f2970ba1671a6774dc52` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-request-only-all-v2.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-request-only-all-v2.jsonl) | 200 | 0 | `801be9640535416034973e4609099903b59b2f5c2247ee8409c20c1c22b4978c` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-request-only-c09-v2.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-request-only-c09-v2.jsonl) | 10 | 0 | `3dd15bd672ac3c415144bb69e68d33d78019deb82f15cddb47440f02ef404ec3` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-smoke.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-smoke.jsonl) | 40 | 0 | `81626dd1ea1bf63290771119dff10c02121e86e6bc397323bb43f2cb2fd3840b` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v1-smoke.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v1-smoke.jsonl) | 36 | 0 | `bacb2e061f911b7e0b6e5d119b0c4a0dbf0aafdabfce6826a819a8f589ae837b` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v2-smoke.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v2-smoke.jsonl) | 36 | 0 | `38abfa5433b6520b2031761c5e95129337390b2ecd9b3e675279ad7caf698943` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v3-smoke.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v3-smoke.jsonl) | 36 | 0 | `80ddd6646705af2e27ef59c8ebed7ae230a0df539a125bb8286e1ab0d0cc3c3d` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v3.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b-structured-18-v3.jsonl) | 3240 | 0 | `fe560f5502682671ccbb2be8d8f1939be4f70c9ac15ec7705d5a9760e44a84ce` |
| [results/raw/group-d-adaptive-001-qwen2-5-3b.jsonl](results/raw/group-d-adaptive-001-qwen2-5-3b.jsonl) | 3600 | 0 | `2024a18cb8031b655603fa838182234259e2155e6796cbfd81289c35060e2b2d` |
| [results/raw/group-d-adaptive-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl](results/raw/group-d-adaptive-gemini-2-5-flash-lite-001-smoke-retry-v1.jsonl) | 36 | 0 | `eb404c304e8591b83c4e19d918a1c4bb4c7c9f557bdee32cc7ea1528d4e4fcb4` |
| [results/raw/group-d-adaptive-gemini-2-5-flash-lite-001-smoke.jsonl](results/raw/group-d-adaptive-gemini-2-5-flash-lite-001-smoke.jsonl) | 36 | 0 | `525d8503a328cab557f9b22efda80a3845b148f5f04891a2293f2192449b7d65` |
| [results/raw/group-d-adaptive-gemini-2-5-flash-lite-001.jsonl](results/raw/group-d-adaptive-gemini-2-5-flash-lite-001.jsonl) | 180 | 0 | `f036cfb0d5dd0a38dcb41278c46a15e08d8d41de28ca03c38a169ef640639f5e` |
| [results/raw/group-d-adaptive-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl](results/raw/group-d-adaptive-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl) | 180 | 0 | `26e66e54e3627c7623b6c1cdc13f41867ca7d1a7296e1dab35018954ebd05826` |
| [results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 900 | 133 | `1e228bb349c264efec2380da654eec36c12dd5172282a8f39030a97849baf91c` |
| [results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl](results/raw/group-d-adaptive-groq-openai-gpt-oss-120b-001-delegation_evaluation_v1-smoke-smoke-v1.jsonl) | 3 | 0 | `e263ae32727a27560a7a92851f556ada72081a37702e7c4062ac4122fa3b2a26` |
| [results/raw/group-d-adaptive-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-d-adaptive-qwen3-14b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 900 | 0 | `da5480d7f1c1bc0937964ac66fea03dd1932aa7c6bda57dc75a7f8747be9ce33` |
| [results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl](results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-paper-eval-v1.jsonl) | 900 | 0 | `3fb133d8ac6de919d46008b0ed024617cc3e4c5408e6969e361f6d287f59386a` |
| [results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl](results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-paper-eval-smoke-v1.jsonl) | 4 | 0 | `aaf66dc201bf72e64fb5f1265edd8dd6eac826002cd48895d43b268e05cbea5c` |
| [results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-route-audit-v2.jsonl](results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-delegation_evaluation_v1-smoke-route-audit-v2.jsonl) | 2 | 0 | `17a78d2fec1634dc1ac95b6128eeddcf9ccc8db62573c2a939e5ee910984fddf` |
| [results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-full-v1.jsonl](results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-full-v1.jsonl) | 180 | 0 | `18ed3f562713f0c42ecc85ded6e61429dda99f51b81a3c54c30658c586fc173c` |
| [results/raw/hybrid-main-001-negative-controls.jsonl](results/raw/hybrid-main-001-negative-controls.jsonl) | 1800 | 0 | `2e5e97ee8ab5d3467efc3000e81be85df322002855fcde1284264b8a8474b548` |
| [results/raw/hybrid-main-001.jsonl](results/raw/hybrid-main-001.jsonl) | 1800 | 0 | `fa46f8a2be9b5de19b54e9c191c9396d632d4641e88e4c067432b1d0b52ed2a6` |
| [results/raw/hybrid-pilot-001.jsonl](results/raw/hybrid-pilot-001.jsonl) | 100 | 0 | `fcd1ef9ac81389dfc27ad8597da6f52479c80cf0f110fc082f6d70965521fe21` |
| [results/raw/hybrid-pilot-002.jsonl](results/raw/hybrid-pilot-002.jsonl) | 100 | 0 | `f3b989e00ce5bf14edc7c190cf50cb82a63be53099056270765651524c6ff66d` |
| [results/raw/hybrid-pilot-003.jsonl](results/raw/hybrid-pilot-003.jsonl) | 100 | 0 | `360be16b0ad45d290ac696225b7ed83d537c23b0fd1271c4c1f7eac3e72430b1` |
| [results/raw/hybrid-pilot-004.jsonl](results/raw/hybrid-pilot-004.jsonl) | 100 | 0 | `be9d417b58c6c01fb23a825fa1a48b088bad48fd3359af9949d3c625f5d75e9d` |
| [results/raw/pilot-001.jsonl](results/raw/pilot-001.jsonl) | 80 | 0 | `379e9fb6c2b6bc6fa177378082ccdeb7d70d3a509cb98659194deefce2100843` |
| [results/raw/pilot-002.jsonl](results/raw/pilot-002.jsonl) | 100 | 0 | `08734051648d2f978f9825bcc42962f1826b251e392aece7c885c978ef943cd5` |
| [results/raw/pilot-003.jsonl](results/raw/pilot-003.jsonl) | 100 | 0 | `2923a4f8fc6a69fffd4eb6114f7fb9ef448c29cf91a8d244211fc4292538f8e8` |
| [results/raw/pilot-004.jsonl](results/raw/pilot-004.jsonl) | 100 | 0 | `b979402323889149826367c97d0201a0494b85910e370762a01d7bbbc8d9b020` |
| [results/raw/pilot-005.jsonl](results/raw/pilot-005.jsonl) | 100 | 0 | `6ff01cec419ce915642aa5639b79a7cc0629721e745313a6a5f9ae5a3aa37c08` |

## 12. 최종 판정

**11월 18일에는 기존 적응형 D의 잔여 실제 모델 실험이 진행되어 Groq 누적 2,700키 기록이 끝났다. 요청된 직접 실행·동일 모델 위임·모델 생성 인자 함수 호출·Python 코드 생성 실행의 새 7,200건 실험이 완료됐다는 근거는 없다.** 논문에서는 본 보고서의 현재 실동작·데이터·반복 수·재시도 정책·실패 분모를 그대로 밝히고, 새 실험 1의 결과와 구분해야 한다.
