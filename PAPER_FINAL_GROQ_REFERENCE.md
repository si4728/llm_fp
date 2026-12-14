# 논문 최종 Groq 비교 실행 준비

2026-11-22 KST 기준. [최종 검증 계획](PAPER_FINAL_VALIDATION_PLAN.md)의 후속 구현이다. v3 문항 후보·검토표·전용 실행기·동결 검증을 준비했다. 사람 검토·환경 사전 점검·실제 모델 smoke·본실험은 아직 수행하지 않았다. 준비 작업 중 모델 호출은 0건이다. 테스트의 응답은 모의 응답이며 실험 결과로 사용하지 않는다.

## 준비한 파일

| 자료 | 파일 | 상태 |
| --- | --- | --- |
| 새 입력 후보 | [v3 90문항](cases/delegation_evaluation_v3.json) | 18개 기능 × 5문항, 대상 모델 미실행 |
| 명시한 기대값 | [기대값](cases/delegation_evaluation_v3.answers.json) | 작성한 리터럴과 Oracle·도구 90/90건 자동 대조 |
| 검토표 | [사람 검토 CSV](cases/delegation_evaluation_v3.review.csv) | 판단·검토자·일시 미기입 |
| 입력 대조·후보 상태 | [후보 manifest](cases/delegation_evaluation_v3.manifest.json) | 원시 입력 해시, 기존 파일 대조, 한계 기록 |
| 허용 함수 명세 후보 | [위임 명세](configs/delegation_spec_v3.json) | reviewed=false |
| 본실험 후보 설정 | [Groq 후보 설정](configs/paper_final_groq_candidate.yaml) | 사람 검토/동결 전 실행 차단 |
| 개발용 설정 | [개발 smoke 설정](configs/paper_final_groq_development.yaml) | 기존 v1 문항만 사용, 본실험 입력과 분리 |
| 실행 명령 | [셸 스크립트](scripts/run_paper_final_groq.sh), [Python 실행기](scripts/run_paper_final_groq.py) | 기본 동작은 계획 출력 |
| 기존 거절 처리 | [7문항 처리 결정표](results/paper_preparation/2026-11-22/prior_rejection_decisions.csv) | 공급자별 사유·검토자 확인 대기 |

기존 OpenAI 기본 설정과 중지 당시 Groq 설정을 이 실행기로 대체하지 않았다. 새 프로토콜을 명시한 전용 설정에서만 Groq를 허용한다. 과거 중지 설정을 실수로 재개하는 경로는 계속 차단된다. 완료된 기존 실험은 새 코드로 이어 쓰지 않고 기존 원시 로그로 보존한다.

## 1. 모델 호출 없이 계획 확인

프로젝트 루트에서 실행한다.

```bash
bash scripts/run_paper_final_groq.sh check
bash scripts/run_paper_final_groq.sh plan
```

예정 결과는 **5,400건**이다. A/B 각 1프로필, C/D 양방향 각 2프로필, 90문항 × 5반복 × 6프로필 × 2조건이다. HTTP 호출 수는 역할·재시도·도구 경로에 따라 달라지므로 계획에 논리 호출과 보수적인 요청 상한을 별도로 출력한다. 가격·완료 시각은 추정하지 않는다.

지금은 `ready_for_final_execution=false`가 정상이다. 이 값은 검토/동결 준비 여부이며, dry-run에서는 키 유효성이나 실제 모델 가용성을 확인하지 않는다.

## 2. 새 입력의 신규성 검토

기록된 기존 문항 파일과 요청+payload가 완전히 같은 문항은 0건이다. 함수별 payload만 비교하면 **11문항이 재사용**이다: N3-C03-04, N3-C11-04, N3-C11-05, N3-C12-04, N3-C16-05, N3-C17-01~05, N3-C19-04. 불리언 조합과 0·빈 배열 같은 경계값은 유한하거나 의도적으로 반복된다.

따라서 “모든 payload가 개발에서 사용되지 않았다”거나 “새로운 기능에 일반화했다”고 주장하지 않는다. 같은 기능의 새로운 요청+입력 후보이며, 함수별 요청 문구를 공유하므로 paraphrase 효과 실험도 아니다. 원시 로그가 공개 입력을 보존하지 않은 과거 실행 전체나 모델 학습 데이터와의 비중복을 증명한 것은 아니다.

11문항을 유지하려면 검토자가 `reuse_decision=retain_with_disclosure`와 `review_notes`에 이유를 실제로 작성해야 동결된다. payload까지 완전히 미사용이어야 한다는 기준을 채택하면 후보를 수정한 새 데이터 버전을 준비해야 한다. C17처럼 기존에 8개 불리언 조합이 모두 노출된 기능은 payload 수준 완전 분리를 달성할 수 없으므로 별도 범위로 보고하거나 평가 설계를 바꿔야 한다. 이번 준비에서 이러한 검토 결정을 대신 승인하지 않았다.

새 입력으로 프롬프트나 구현을 조정하지 않는다. 입력·정답·규칙을 수정해야 하면 v3를 조용히 덮어쓰지 않고 새 버전·해시로 관리한다. 후보 생성 스크립트의 `--write`는 기존 파일을 덮어쓰지 않는다.

## 3. 사람이 작성할 검토 기록

검토자가 [v3 검토 CSV](cases/delegation_evaluation_v3.review.csv)의 문항마다 다음을 기록한다.

- 규칙, 기대값, JSON 자료형, 성공/오류 상태, 허용 함수·인자를 확인한 뒤 `rule_review`, `value_review`, `type_review`, `status_review`, `functions_review`를 각각 `approved`로 기록한다.
- 최종 판단은 `review_status=approved`, 실제 이름은 `reviewed_by`, 실제 검토 일시는 `reviewed_at_kst`에 기록한다. 일시는 `2026-11-22T14:30:00+09:00` 같은 ISO 형식을 권장한다. 예시 이름·일시를 실제 검토처럼 사용하지 않는다.
- payload 재사용 문항은 위의 별도 결정과 근거를 남긴다. 오탈자·모호성·다른 유효 함수/인자를 발견하면 검토를 보류하고 새 버전으로 수정한다. 자동 검증 통과만으로 승인하지 않는다.

[기존 거절 7문항 결정표](results/paper_preparation/2026-11-22/prior_rejection_decisions.csv)도 사유·적용 범위·검토자·일시를 기록한다. 이 최종 입력은 과거 N2 입력을 자동 재전송하지 않는다. 현재 실행기가 수용하는 결정은 `historical_only`(기존 입력의 이력으로 유지) 또는 `exclude_previous_input_in_groq`(이전 입력은 Groq에서도 제외)다. 두 경우 모두 과거 거절 회피를 위한 재전송을 하지 않는다. Groq에서 이전 N2 입력 자체를 실행할 수 있는지 검토하는 별도 작업은 본실험과 합치지 않는다.

## 4. 환경 사전 점검과 개발용 smoke

이미 설정한 `GROQ_API_KEY`를 실행 터미널의 환경변수로 사용한다. 키를 코드·설정 파일·검토표에 넣지 않는다. Ollama에서 `qwen2.5:3b`를 사용할 수 있어야 한다. 이번 준비에서는 실제 키·권한·할당량을 확인하지 않았다.

```bash
# Groq 모델 metadata와 로컬 모델 목록/버전만 조회. 추론 요청은 없음.
bash scripts/run_paper_final_groq.sh preflight

# 아래 명령부터는 기존 개발 문항으로 실제 Groq/Ollama 모델을 호출함.
bash scripts/run_paper_final_groq.sh smoke

# 중단한 개발 smoke를 같은 설정·코드로 재개할 때
bash scripts/run_paper_final_groq.sh smoke-resume
```

preflight는 `results/paper_preparation/groq-preflight-v3.json`에 모델 가용성·Ollama digest/버전·CPU/RAM/GPU 메타데이터를 기록한다. 기존 환경 보고서를 덮어쓰지 않는다. 장비나 모델이 바뀌면 새 프로토콜/환경 보고서를 만든다. smoke는 기존 v1의 한 문항을 두 조건·6프로필에서 실행하는 12개 개발 결과이며 새 90문항을 제공하지 않는다. 개발 smoke 결과는 `results/improvement/paper-final-groq-development-v1-smoke/`에 저장된다.

현재 설정은 Groq `openai/gpt-oss-120b`, Ollama `qwen2.5:3b`다. Groq는 strict JSON Schema, temperature=0, top_p=1, reasoning_effort=low, include_reasoning=false, 최소 출력 한도 512, timeout 180초, HTTP 재시도 최대 5회다. 호출 전 최소 4초를 기다리고 429의 공급자 대기시간을 60초로 잘라 재시도하지 않는다. 일일 할당량 소진·인증/설정 오류·HTTP 재시도 소진·연결 장애는 결과를 기록한 뒤 실험을 멈춘다.

Ollama는 temperature=0, top_p=1, num_ctx=4096, seed=42를 명시한다. 역할별 출력 토큰 예산은 기존 Planner·Executor·Validator·Router 코드가 지정한다. 두 조건의 설정은 같으며 형식 시도 예산만 1회/최대 2회로 다르다. Validator는 항상 1회다. seed나 temperature=0이 완전한 결정성을 보장한다고 주장하지 않는다.

두 조건은 같은 문항·반복·프로필을 인접 배치하고 seed 42로 순서를 섞어 먼저 실행하는 조건을 번갈아 배정한다. 실행기는 한 번에 파이프라인 하나를 처리한다. 서버의 병렬 설정·다른 작업의 부하는 사전 점검만으로 완전히 관측되지 않으므로 실제 운영 기록에 남긴다. A/B는 Groq 한 프로필, C/D는 Groq↔Qwen의 두 방향이며 Validator는 Planner/Router와 같은 모델이다. D의 비활성화 도구는 count_unicode·count_non_space·sorted_unique다. D는 Python 코드 생성 실험이 아니다.

Groq 공식 문서에서 해당 모델의 strict JSON Schema 지원과 low reasoning 설정을 확인했다. 실제 계정에서 조합이 허용되는지는 개발 smoke에서 검증해야 한다. 요청한 설정과 서버가 응답으로 확인한 설정은 구분하여 기록한다. Groq가 temperature/format을 응답에 그대로 돌려주지 않으면 확인값을 null로 두고 요청값으로 메우지 않는다. [Groq Structured Outputs](https://console.groq.com/docs/structured-outputs), [Groq reasoning](https://console.groq.com/docs/reasoning), [Ollama 공식 API](https://github.com/ollama/ollama/blob/main/docs/api.md).

## 5. 검토 후 동결과 본실험

사람 검토·거절 처리 결정·환경 점검을 마친 뒤 실행한다.

```bash
bash scripts/run_paper_final_groq.sh freeze
bash scripts/run_paper_final_groq.sh run

# 중단 뒤 같은 설정·문항·코드·모델 digest로 재개
bash scripts/run_paper_final_groq.sh resume
```

freeze는 모든 검토 판단·이름·일시와 재사용 근거를 읽고 새 파일 3개를 생성한다: `configs/paper_final_groq_frozen.yaml`, `configs/delegation_spec_v3.reviewed.json`, `cases/delegation_evaluation_v3.freeze.json`. 원래 후보 manifest의 검토 대기 상태를 소급 수정하지 않는다. 별도 동결 파일이 최종 서명·일시·데이터/검토표/환경/조건 설정/코드 해시를 기록한다.

최종 실행은 동결 전, 검토표 누락, 입력·설정·코드 변경, 로컬 모델 digest 변경에서 차단된다. 후보 입력으로 `--smoke`나 `--exploratory`를 사용해 검토를 우회하는 경로도 차단한다. 검토자 기록은 사람이 실제로 수행한 검토의 증거여야 하며 이 도구가 신원을 독립 인증하는 것은 아니다.

본실험 출력은 `results/improvement/paper-final-groq-v3-structured-v1/`다. 중복 실행은 프로세스 잠금으로 막는다. 재개 시 성공·명시적 거절·의도적 미실행은 다시 호출하지 않고, 실패의 추가 시도는 별도 행으로 보존한다. 코드/설정/데이터가 달라지면 새 study_id와 동결 버전이 필요하다. 실패만 재실행한 최신 결과를 최초 결과와 구분하지 않고 주 결과로 선택하지 않는다.

```bash
bash scripts/run_paper_final_groq.sh status
bash scripts/run_paper_final_groq.sh analyze
```

## 6. 분석과 검증 범위

자동 분석은 예정 결과·저장 행·고유 키·추가 시도·실제 시도·공급자 거절·미실행을 구분한다. 조건별 `actually_attempted`, `accuracy_actually_attempted`를 추가했고, `paired_population=same_attempted_units`로 두 조건 모두 실제 시도한 정확히 같은 키에서 정확도와 차이·구간을 계산한다. 실제 예외는 오답으로 유지한다. 한쪽만 실행된 키는 조건부 짝 비교에서 제외되고 전체 예정 지표에는 남는다.

`paired_comparisons.csv`의 `left_common_correct`, `right_common_correct`, `paired_n`, `left_common_accuracy`, `right_common_accuracy`가 차이·구간과 같은 집합을 가리킨다. 실행 순서와 별개로 실제 조건명도 CSV에서 확인한다. 이전 OpenAI 분석에 대해서는 [동일 분모 재분석](results/evaluation/matched-denominators-2026-11-22/report.md)을 이미 보존했다. 새 최종 결과와 합산하지 않는다.

기능 단위 짝지은 bootstrap은 10,000회·seed 42이며 같은 문항 반복을 독립 표본으로 취급하지 않는다. 고정된 같은 18개 기능에서 얻은 탐색적/확증적 해석 범위와 공급자 거절의 선택 편향을 함께 명시한다. 추가 형식 호출의 회복과 두 조건 간 정답 차이는 별도로 집계한다.

준비 검증은 자동 Oracle·도구 대조, 실행 전 검토 차단, 노출 방지, 균형 순서, 모의 A-D 실행·재개, 엄격한 Groq 요청/불완전 출력/거절 처리, 동결 후 변조·모델 변경 차단, 동일 분모 분석을 포함한다. 실제 모델 결과는 아직 없다.

전체 단위 테스트 **99개 통과**를 확인했다. 기존 실제 로그를 읽어 새 분석 코드가 6개 프로필의 415건 기준 차이·신뢰구간을 이전 동일 분모 분석과 똑같이 재현하는 것도 확인했다. 기존 구조화 실험의 원시 로그·문항 스냅샷·manifest 해시는 유지됐다.
