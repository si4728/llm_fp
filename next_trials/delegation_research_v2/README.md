# 함수 위임 추가 실험 재정의 및 실행 안내

작성일: 2026-11-22 (한국시간). 외부 모델은 기존 OpenAI `gpt-6-luna`, 로컬 Router는 `qwen2.5:3b`를 사용한다. Groq는 과거 결과 참고용으로 보존한다.

연구 질문은 **“LLM에 어떤 의미 판단을 맡기고, 프로그램이 어떤 입력·실행 조건을 검사해야 함수 위임이 안정적으로 작동하는가?”**이다. 현재 A~D 실험을 반복 확대하기보다, 관측된 Router 오류의 원인 후보와 프로그램 보완 효과를 분리하는 아래 다섯 시험을 수행한다. 이 작업 공간은 기존 실행 코드와 이전 `router_input_contract_v1`을 변경하지 않는다.

## 확정한 시험 범위

| 시험 | 검증할 질문 | 문항 및 조건 | 예정 결과 수 | 주요 지표 |
|---|---|---|---:|---|
| R1 구성요소 분해 | 입력 명세를 보여주는 효과와 부적합 도구를 프로그램이 제외하는 효과는 각각 얼마인가? | 개발에 노출된 18개 기능별 첫 문항 × Router 2종 × 조건 4개 × 5회 | 720 | 기대 함수·경로 적중, 입력 부적합 선택, 구성요소별 차이·상호작용 |
| R2 의미·문구 민감도 | 같은 입력에서 연산이 달라지거나 “부호를 유지한” 문구가 바뀌면 선택이 달라지는가? | 36문항 × Router 2종 × 조건 4개 × 5회 | 1,440 | 의미 구분 적중, 문구별 선택 전환, 짝 비교 차이 |
| R3 정보 부족·도구 부재 | 부족한 입력을 임의로 채우지 않고 추가 정보를 요청하는가? 해당 도구가 없으면 LLM으로 넘기는가? | 입력 부족·오류 8문항 + 도구 부재 4문항 × Router 2종 × 조건 4개 × 5회 | 480 | 추가 정보 요청 경로 적중, LLM 경로 선택, 잘못된 실행 선택 |
| R4 새 payload 재검증 | 미리 정한 보완 구성이 개발에 사용하지 않은 payload에서도 유지되는가? | 17개 기능 × 새 payload 2개 × Router 2종 × 고정 조건 2개 × 5회 | 680 | 종단 정답률, 실패 유형, 평균·P95 지연, 공통 분모의 효과·CI |
| R5 실행 후 오류 검증 | 형식·재실행·입력 계약 검사가 어떤 잘못된 결과를 승인하거나 차단하는가? | 출력 고장 11종 + 호출 고장 3종, 오프라인 | 모델 호출 0회 | 오승인·오거절, 제한된 Timeout 재시도·중단 |

R1~R3는 **Router만 호출하는 시험 2,640건**이다. LLM으로 위임했다는 이유만으로 계산 정답으로 채점하지 않는다. R4는 **680건의 전체 파이프라인 결과**이며 Router 적중률과 구분한다. 불리언은 가능한 입력 8종이 이미 알려진 유한 영역이므로 2문항·40건을 별도 대조군으로 분리했다. 주 평가 34문항이나 새 payload 성과에 합산하지 않는다.

## 고정 조건과 비교 해석

| 조건 | 입력 스키마·바인딩 설명 공개 | 필수 입력·자료형에 따른 도구 제외 |
|---|---|---|
| `ablation-none` | 없음 | 없음 |
| `ablation-schema` | 적용 | 없음 |
| `ablation-filter` | 없음 | 적용 |
| `ablation-both` | 적용 | 적용 |

네 조건에 같은 기본 지시문을 사용한다. 기본 지시문은 주 연산 선택, 누락 값 임의 생성 금지, 필요한 경우 추가 정보 요청을 포함한다. 따라서 `ablation-none`도 과거 실행의 프롬프트와 완전히 동일한 재현 조건은 아니다. 이 시험의 비교 대상은 **동일 지시문 아래의 명세 공개와 프로그램 필터**다. 문구 안내까지 묶었던 이전 V1의 개선 효과와 혼용하지 않는다.

한 조건당 Router 형식 응답 시도는 1회, temperature는 0이다. 전송 오류에 대한 기존 HTTP 재시도는 별도로 기록한다. 네 조건은 동일 문항·Router·반복 단위로 묶고 위치를 순환하여 실행한다. 필터는 공개된 request/payload와 도구 입력 계약만 확인한다. case ID, 기대 함수, Oracle 정답을 사용하지 않는다.

R2는 같은 숫자 입력의 덧셈·뺄셈·나눗셈을 비교한다. 일부 입력에는 무관한 `value`도 추가하여 `classify_sign`이 입력 검사에서 탈락하지 않게 했다. 문자열은 같은 text의 단어 수·code point 수·비공백 수·뒤집기를 비교한다. 나눗셈 6쌍은 **“부호를 유지한 ” 문자열만 제거**하며 payload와 기대 답을 고정한다. 이 결과는 문구에 따른 관측된 민감도이며 모델 내부의 판단 원인을 직접 증명하지 않는다.

R3에서 정보 부족 시 `ask_for_clarification` 선택이 목표이고, 계산 가능한 요청에 맞는 도구가 없을 때는 `llm` 선택이 목표다. 개별 요청에 누락 사실이나 정답 경로를 알려주지 않으며 실제 payload에서 부족·오류를 판단해야 한다. 정보 부족 문항에서 LLM을 선택한 경우 최종 답변을 생성하지 않으므로 “추가 정보 요청에 성공했다”고 판정하지 않는다. 추가 정보 요청 도구의 결과도 고정 센티널이며 실제 대화·상호작용을 평가한 것은 아니다.

R4는 R1~R3 결과를 보고 최적 조건을 다시 고르지 않고 `ablation-none`과 `ablation-both`를 사전에 고정한다. Router만 OpenAI/Qwen으로 변경하고 **LLM Executor·Validator는 OpenAI로 고정**한다. Python 도구 경로에서는 기존 결정적 실행·재실행 검증을 사용한다. 이 경로에는 LLM Executor·Validator 호출이 없다. 기존 D 그룹에서 강제로 제외했던 도구 3개를 이 시험에서는 모두 제공한다. 전체 A~D 성능의 재측정으로 해석하지 않는다.

새 payload는 프로젝트의 `delegation_evaluation_v*.json` 실제 문항과 R1~R3 입력을 함수별로 대조했다. 기대값은 리터럴로 저장하고 별도 산술·문자열 구현, Oracle, 실행 도구와 교차 확인한다. **학습 데이터와 독립인 신규 과제, 미공개 함수, 독립 인간 검토 문항을 뜻하지 않는다.** 요청 문구와 기존 함수는 공유한다. 검토 권한은 `ai_self_review`, `human_reviewed=false`로 기록한다.

## 실행 순서

프로젝트 루트에서 아래 명령을 사용한다. `plan`, `status`, `faults`, `analyze`는 모델을 호출하지 않는다. 기본 동작도 `plan`이다. API 키는 기존 실행 터미널의 `OPENAI_API_KEY`를 재사용한다. 설정 파일에 키를 작성하지 않는다.

```bash
bash next_trials/delegation_research_v2/run_research_suite.sh plan
bash next_trials/delegation_research_v2/run_research_suite.sh status
```

현재 부모 실험의 실행 잠금이 풀리고 예정된 고유 결과 5,400건이 저장된 뒤 동결할 수 있다. 기존 실험이 진행 중이거나 미완료이면 이 명령은 모델 호출 없이 중단한다. 자동 시작이나 예약 실행은 하지 않는다.

```bash
bash next_trials/delegation_research_v2/run_research_suite.sh freeze
bash next_trials/delegation_research_v2/run_research_suite.sh check
bash next_trials/delegation_research_v2/run_research_suite.sh run-r1
bash next_trials/delegation_research_v2/run_research_suite.sh run-r2
bash next_trials/delegation_research_v2/run_research_suite.sh run-r3
bash next_trials/delegation_research_v2/run_research_suite.sh analyze
bash next_trials/delegation_research_v2/run_research_suite.sh run-holdout
bash next_trials/delegation_research_v2/run_research_suite.sh analyze-holdout
```

유한 영역 대조군은 별도 실행·분석한다.

```bash
bash next_trials/delegation_research_v2/run_research_suite.sh run-controls
bash next_trials/delegation_research_v2/run_research_suite.sh analyze-controls
```

`run-*`를 다시 실행하면 저장된 고유 결과를 건너뛰고 남은 단위만 진행한다. 실패도 결과로 보존하고 자동 재시험으로 대체하지 않는다. Ctrl+C의 진행 중 호출은 오류·사용량·원문 추적과 함께 저장한다. 강제 종료로 호출 시작 기록만 남은 경우에는 중복 호출을 피하도록 재개를 중단하고 이벤트 점검을 요구한다. 서로 다른 연구 단계를 동시에 실행하지 못하도록 공통 잠금을 사용한다.

동결 파일은 코드·입력·설정·부모 로그의 SHA-256을 고정한다. 동결 이후 변경되면 실행을 거부한다. 부모에서 명시적으로 거절된 동일 request/payload는 새 case ID여도 다시 보내지 않는다. 새 거절도 모든 모델·조건·반복으로 계승하며, 문구 쌍은 함께 제외한다. 제외 수와 시도 수를 분리해서 보고한다. 첫 holdout 실행 때 R1~R3 전체 결과의 SHA를 고정하고 이후 개발 시험 재실행을 차단한다. 실제 호출 전에는 로컬 Ollama 모델 digest도 확인한다.

R5는 부모 실험 완료 전에도 실행할 수 있으며 현재 오프라인 검증을 수행했다.

```bash
bash next_trials/delegation_research_v2/run_research_suite.sh faults
```

현재 합성 부정 대조군 10개에서 오승인은 형식 검사 7개, 재실행 검사 4개, 입력 계약+재실행 검사 2개였다. 정상 대조군 1개는 세 검사 모두 승인했다. 남은 두 오승인은 **잘못된 함수의 일관된 계산 결과**, **요청한 JSON 정수 대신 실수 반환**이다. 검사기는 숨은 정답을 보지 않는다. Timeout 1회 후 회복은 최대 2회, 계속되는 Timeout은 2회 후 중단, 결정적 오류는 1회 후 중단한다. 실제 시간 제한·프로세스 격리 성능을 측정한 것은 아니다.

## 결과와 통계

모든 경로는 이 디렉터리를 기준으로 한다.

| 파일·디렉터리 | 용도 |
|---|---|
| `cases/r1_ablation.json`, `r2_semantics.json`, `r3_unavailable.json` | 개발 비교 입력과 채점 전용 메타데이터 |
| `cases/r4_holdout.json`, `r4_boolean_controls.json` | 새 payload 평가·유한 영역 대조군 |
| `cases/research_manifest.json` | 입력 중복 검사 범위·이력 SHA·AI 검토 표시 |
| `configs/research_suite.json`, `research_holdout.json`, `research_controls.json` | 조건·역할·반복·비교 설정 |
| `configs/research_freeze.json` | `freeze` 성공 시 생성하는 실행 기준 |
| `results/research/r1~r3/runs.jsonl`, `events.jsonl` | 고유 결과, 원문·토큰·시간·도구 목록·전송 이벤트 |
| `results/research/analysis/report.json`, `report.md` | Router 적중, 구성요소 효과·상호작용, 문구 민감도, 오류, 평균·P95 지연 |
| `results/improvement/delegation-research-v2-holdout-exploratory/` | R4 파이프라인 원자료 |
| `results/evaluation/` | 종단 정답률·공통 시도 집합의 차이·CI |
| `results/research/r5_faults/report.json`, `report.md` | 모델 호출 없는 실행 후 오류 회귀 결과 |

Router 비교는 동일 입력 hash·모델·반복이 모두 맞는 쌍만 사용한다. 문구 비교는 명시된 문구 쌍의 payload·기대값·기대 함수를 확인한다. 네 조건이 모두 시도된 공통 단위에서 명세 주효과·필터 주효과·상호작용도 계산한다. 반복을 독립 문항처럼 세지 않고 함수 또는 payload 군 단위 bootstrap(10,000회, seed 42)으로 95% 구간을 계산한다. 독립 입력군이 4개 미만이면 CI를 제시하지 않고 관측 차이만 보고한다. R2 전체는 6개 입력군으로 여전히 탐색적이며, 문구 비교 3개 입력군과 R3의 2개 유형군은 CI를 생략한다. 부분 진행 결과에서 예정 건수를 분모로 한 비율은 진행 지표이며 최종 정답률과 혼용하지 않는다. Router 지연은 카탈로그 준비부터 응답 파싱까지이며 추적 로그 I/O와 채점용 도구 실행 시간을 제외한다. 전체 벽시계 시간도 원자료의 `wall_ms`로 남긴다.

R4는 `same_attempted_units` 공통 분모로 기준/보완의 정답률 차이와 CI를 계산한다. 오류는 시도 분모에 포함하고 공급자 거절에 따른 미실행은 별도로 공개한다. 중복 키는 분석 오류로 처리한다. 원자료의 최초 결과와 오류를 보존한다.

주 시험의 논리적 모델 호출 상한은 Router-only 2,640회 + R4 최대 2,040회다. 이 중 외부 OpenAI 호출은 최대 3,020회, 로컬 호출은 1,660회다. 외부 호출의 전송 재시도 최대 5회를 모두 사용하면 HTTP 요청 상한은 18,120회다. 도구 경로 비율·실제 토큰·미실행 건수에 따라 실제 사용량은 달라진다. 선택적 불리언 40건은 이 예산에 포함하지 않는다. 호출 수를 API 요금으로 환산해 주장하지 않는다.

이 범위로 의미 판단, 명세 제공, 프로그램 필터, 실행 검증의 관측 효과를 구분할 수 있다. “모든 LLM·업무에서 안전하다”, “모델 자체 추론 능력이 개선됐다”는 결론은 지원하지 않는다. 모델 추가, 도구 수 확대, 다단계 위임, 실제 산업안전 Report 데이터 시험은 해당 범위까지 일반화하려는 후속 연구로 남긴다. 논문 제출 전 독립 검토와 현재 AI 자체 검토의 구분도 유지해야 한다.

## 코드 검증

```bash
cd next_trials/delegation_research_v2
python -m unittest discover -s tests -v
```

기존 계약 회귀 18개를 포함해 39개 테스트를 통과했다. 실제 모델을 호출하지 않는 가짜 backend로 전체 파이프라인·재개·원문 보존·동결/단계 검사·거절 계승·정답 비노출을 검증했다. R1~R4의 실제 모델 결과는 아직 생성하지 않았다.
