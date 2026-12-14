# 최종 평가 및 개선 전후 실행 안내

현재 코드 보완과 새 실행 조건은 [STRUCTURED_OUTPUT_FIX.md](STRUCTURED_OUTPUT_FIX.md)를 우선 참고한다. JSON Schema·샘플링·검증을 바꾼 별도 조건이므로 기존 중지 실험에 이어 붙이지 않는다. API 거절·거절로 인한 미실행·실제로 시도한 실패는 새 CSV 열로 분리한다.

현재 실행 명령과 공급자 설정은 [OPENAI_EXPERIMENT_GUIDE.md](OPENAI_EXPERIMENT_GUIDE.md)를 우선 참고한다. 기본 외부 모델은 `gpt-6-luna`, 인증 환경변수는 `OPENAI_API_KEY`다.

2026-11-18 개발 계획 `Evaluation_Code_Plan_VSCode.md`에 따른 구현이다. 분석은 모델 API를 호출하지 않는다. 2026-11-21 전환 이후 신규 실행은 OpenAI 또는 로컬 Ollama·llama_cpp만 허용한다. Groq 실험은 중지했고 보관 설정으로 남겼다. 기존 다른 공급자의 결과는 분석용 과거 기록으로만 사용한다.

## 1 분석 산출물

```bash
cd /home/onbranding/access/access/llm/llm_function_delegation_improved
# 새 analysis_id를 사용한다. 기존 분석 디렉터리는 덮어쓰지 않는다.
python scripts/evaluate_experiments.py --config configs/evaluation.yaml --audit-only --analysis-id audit-user-v1
python scripts/evaluate_experiments.py --config configs/evaluation.yaml --analysis-id evaluation-user-v1
```

`configs/*.yaml`은 JSON 호환 YAML 1.2 형식이므로 추가 패키지 없이 읽을 수 있다. 일반 YAML 문법은 PyYAML을 별도로 설치한 경우 지원한다.

출력은 `results/evaluation/<analysis_id>/`에 저장한다.

| 파일 | 내용 |
|---|---|
| summary.md | 범위·조건별 결과·운영 제약·결측·기준 수치 대조 |
| inventory.csv | 전체 입력 파일 SHA256·행 수·실험 분류·실제 모델 ID |
| integrity.csv | 손상 JSON·필수 필드 누락·명세 해시·중복·충돌·실행 오류·미실행 |
| condition_summary.csv | first_saved_attempt / latest_saved_attempt별 조건 통계와 완료율 |
| case_summary.csv | 문항별 정답·자료형/상태 포함 반복 일관성·반복 부족 표시 |
| stratified_summary.csv | 기능·입력 변형별 정확도와 지연 |
| validator_confusion.csv | 2×2 교차표·승인/거절 비율의 분모·누락 |
| route_summary.csv | D 경로 비중·실제 결과, B 함수별 결과, 사람 명세 유무 |
| failure_cases.csv | 실패·오답·C 지시 수동 검토용 기록과 원시 파일·행 위치 |
| paired_comparisons.csv | 공통 문항/반복·동일 해시의 기능 단위 짝지은 bootstrap 95% CI |
| normalized_records.jsonl | 공통 필드·결측 이유·원시 파일/행/해시 연결. 원문 응답은 복사하지 않음 |
| schema_mapping.csv | 기존 필드와 공통 기록 필드의 대응 관계·복원 불가능한 항목 |
| manifest.json | 입력·코드·설정 해시, 범위·집계 정책, 기준 수치 대조 |

`--audit-only`는 무결성과 기본 결과표를 만들되 bootstrap을 생략한다. 전체 분석은 기본 10,000회·seed 42로 기능 묶음을 재표집한다. 같은 분석 설정과 입력에서 analysis_id만 바꾸면 CSV는 동일하다. 출력 시각·analysis_id·코드 버전 등 manifest 메타데이터는 다를 수 있다.

### 집계 의미

- 현재 A는 역할별 다중 호출, B는 기존 함수, C는 모델 간 위임, D는 적응형 경로다. 별도 요청서의 코드 생성·실행 D 및 7,200건 실험과 다르다.
- 본평가 기준은 원시 9,342행, 최신 고유 키 9,328개, 최신 실행 오류 17건, 추가 저장 시도 14행이다. Groq는 2,700키·정답 2,285건이다. 입력이 바뀌면 manifest에서 기준과 차이를 보고한다.
- 동일 파일에서는 append 순서로 첫·최신 저장 시도를 정한다. 파일 간 완전 복제는 새 시도로 세지 않는다. 다른 파일의 상충 기록을 시간으로 정렬할 수 없으면 판정 충돌로 남기고 정답을 임의 채택하지 않는다.
- 필수 식별값이 없어 조건에 배치할 수 없는 행은 integrity에 보존하고 `unassigned_main_rows`로 표시한다. 손상 기록을 정상 완료로 추정하지 않는다.
- 지연·토큰·모델 역할·코드 버전 등 없는 값은 null로 남긴다. CSV의 빈 셀이 결측값이다. 금액은 추정하지 않는다.
- 전체 시도 대비 확인된 정답 비율과 채점 가능 표본의 정답률을 분리한다. 미실행은 완료율에 반영한다. 실행 오류는 오답이다.
- 일관성은 결과 값·Python/JSON 자료형·상태를 구분하며 배열 순서·문자열 공백을 보존한다. 실패 단계·유형도 별도 결과 범주다. 같은 오답/실패 5회는 일관성 100%일 수 있다.
- Validator 오답 승인율과 정답 거절률의 분모는 각각 Oracle 오답/정답 전체다. Validator 누락도 따로 표시한다. 승인 결과 오답 비율과 승인율의 분모는 각각 승인 결과 전체와 판정 가능 수다. 분모 0은 null이다.
- 과거 지연에는 모델 로드·JSON 수정·API 재시도·대기·Oracle 채점이 포함될 수 있다. P95는 기존 `sorted(x)[ceil((n-1)*0.95)]`를 유지한다. 실패 포함 지연과 예외 없는 실행 지연을 함께 제공한다.
- 비교는 같은 그룹·방향·기록된 프롬프트 버전·데이터 조건에서 공통 문항/반복만 사용한다. CI는 오른쪽 정확도-왼쪽 정확도의 %p다. 과거 유효 설정·코드 버전 부재, 18개 기능만 있다는 한계가 남는다. 모델 전체 합산 순위를 만들거나 모든 반복을 독립 표본으로 취급하지 않는다.

## 2 위임 정답 명세

`configs/delegation_spec.json`은 기본 `reviewed=false`, 빈 rules다. 현재 로그의 tool_selection_correct/route_correct는 개발용 참고 값이며 독립 정답으로 재명명하지 않는다.

사람이 문항과 허용 대안을 검토한 뒤 아래와 같은 규칙을 채우고 `reviewed=true`, `reviewed_by`, 해당 데이터 SHA256을 기록할 수 있다. 분석에만 사용하며 모델 입력에 전달하지 않는다.

```json
{
  "reviewed": true,
  "reviewed_by": "담당 검토자",
  "dataset_sha256": "실제 평가 데이터 SHA256",
  "rules": {
    "CASE_ID": {
      "allowed_functions": ["add"],
      "arguments_by_function": {"add": {"a": 1, "b": 2}},
      "allowed_routes": ["tool"],
      "required_instruction_terms": ["조건에 명시된 보존 대상 문자열"]
    }
  }
}
```

규칙이 없는 항목은 정확도를 산출하지 않는다. C의 문자열 조건 확인은 좁은 규칙 검사이며 의미적 지시 보존 전체의 판정은 아니다. 수동 검토 표시는 유지한다. D의 정답 경로가 정해지지 않으면 경로 비중과 경로별 정확도만 보고한다.

## 3 개선 전후 실험 계획

```bash
# 모델을 로드하지 않으며, 총 실행·논리 호출·최대 HTTP 요청 예산을 출력
python scripts/run_improvement_evaluation.py --config configs/improvement.yaml --dry-run
# 실제 호출 없이 한 문항 규모의 smoke 계획 확인
python scripts/run_improvement_evaluation.py --config configs/improvement.yaml --smoke
```

현재 기본 설정은 새 후보 90문항 전체, 5회 반복, OpenAI A/B 및 OpenAI↔Qwen2.5 C/D 6프로필과 두 버전이다. 90문항×5회×6프로필×2버전=5,400건이다. 문항·기대값·Python 도구의 자동 검증을 마쳤으며 사람 검토는 대기 상태다. **계획 예산이며 실제 모델은 실행하지 않았다.** 문항 구성과 검토 절차는 [NEW_CASES_REVIEW.md](NEW_CASES_REVIEW.md)를 참고한다.

종전의 노출된 90문항 중 36문항을 선택하는 2,160건 개발 설정은 `configs/improvement_development.yaml`로 보존했다. 새 문항을 노출하지 않고 실행 환경을 점검하려면 OpenAI용 `configs/improvement_openai_development.yaml`로 smoke를 진행한다. 종전 Groq 개발 설정은 신규 실행기에서 차단된다.

| 버전 | 변경 내용 |
|---|---|
| baseline-no-repair | Planner·Executor·Router의 JSON/schema 형식 수정 호출을 허용하지 않음 |
| format-repair-v1 | 해당 역할에 최대 2회 시도 허용. 정상 응답에 대한 의미적 재질의·다른 모델 자동 대체 없음 |

두 버전에서 바뀌는 것은 형식 수정 호출 허용 여부다. 기존 본평가를 자동으로 이 기준선에 재분류하지 않는다. HTTP 오류 재시도는 모델의 형식 수정과 별도로 집계한다. A의 최초 모델 응답은 계획이므로 최종 답 정답률을 붙이지 않는다. `first_model_response_correct=null`의 이유를 기록하고, 첫 Executor 응답 정답·첫 파이프라인 정답·최종 정답·회복·정답→실패를 구분한다. B의 첫 파이프라인 결과는 수정 없이 선택한 도구를 실행한 결과다.

## 4 사용자가 신규 실제 실행을 시작하는 명령

아래 명령은 **실제 모델을 호출**한다. OpenAI는 실행 터미널의 `OPENAI_API_KEY`를 읽고, 모델은 설정의 `gpt-6-luna`를 사용한다. 자동 모델 대체는 없다. C/D에는 로컬 Ollama `qwen2.5:3b`도 필요하다.

```bash
# 기존 개발 문항으로 1문항×6프로필×2버전, 12개 파이프라인의 실제 smoke
python scripts/run_improvement_evaluation.py --config configs/improvement_openai_development.yaml --smoke --execute
# 중단 후 같은 개발 smoke 재개
python scripts/run_improvement_evaluation.py --config configs/improvement_openai_development.yaml --smoke --resume
# 필요 시 실행 수 제한
python scripts/run_improvement_evaluation.py --config configs/improvement_openai_development.yaml --smoke --execute --max-jobs 1
```

기존 디렉터리가 있으면 `--resume`을 사용한다. 서로 다른 실험을 만들려면 study_id를 바꾼다. 같은 ID의 동시 실행은 프로세스 잠금으로 차단한다. 재개 시 설정·선택 데이터·코드 해시가 다르면 중단하고 새 study_id를 요구한다. 정상 반환 키는 건너뛰며 실행 오류 키는 attempt_id를 늘려 다시 저장한다. 모의 테스트에서 이 동작을 검증했으며 실제 모델 smoke는 개발 작업 중 실행하지 않았다.

### 미공개 본실험 준비

현재 기본 설정과 `configs/improvement_unseen.yaml`은 새 문항 `cases/delegation_evaluation_v2.json`을 가리킨다. `dataset_status=frozen_candidate_pending_human_review`, `reviewed_by=null`이어서 일반 `--execute` 확정 평가는 차단한다. 자동 검증을 사람 검토 완료로 표시하지 않는다. 검토 대기 문항으로 5,400건을 탐색 실행하려면 아래 옵션을 사용한다.

```bash
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --exploratory --dry-run
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --exploratory --execute
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --exploratory --resume
```

탐색 결과는 `results/improvement/format-repair-newcases-v2-openai-gpt-6-luna-exploratory/`로 구분하고 원래 검토 상태를 유지한다. 이 옵션은 사람 검토 완료를 뜻하지 않으며, 재분석 보고서도 탐색 결과라고 표시한다. 실행·재개 시 시작/완료 및 오류 진행 로그를 출력한다.

새 문항은 [검토표](cases/delegation_evaluation_v2.review.csv)로 확인하고 [검토 절차](NEW_CASES_REVIEW.md)에 따라 실제 검토자를 기록한 후 확정한다. 기존 90문항의 hash 그대로 상태만 바꿔 새 평가로 실행하는 것은 차단한다. 새 문항으로 모델 개선안을 조정하거나 smoke를 수행하면 해당 문항의 개발 노출을 기록하고 최종 독립 평가에서는 제외한다.

```bash
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --dry-run
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --execute
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --resume
```

`configs/improvement_unseen.yaml`은 이제 실제 제공되는 새 후보 설정이다. 사람 검토가 아직 끝나지 않았으므로 위 전체 실행·재개 명령은 현재 상태에서 실행되지 않는다.

## 5 신규 기록과 재분석

신규 결과는 `results/improvement/<study_id>/`에 저장한다.

- `manifest.json`: 코드/설정/데이터 fingerprint, 예산, 실제 역할별 모델, 예상 키
- `cases.json`, `cases.manifest.json`: 이번에 선택한 문항 스냅샷 및 hash
- `runs.jsonl`: attempt별 최종 상태, 실패 단계, 중간 Executor 결과, 최초·최종 채점, 역할별 호출 원문과 유효 설정
- `call_events.jsonl`: 논리 호출 시작·종료와 OpenAI HTTP 시도·대기·오류 이벤트. 중단 도중 완료 행이 없더라도 시작 이벤트가 남는다.
- `evaluation_config.json`: 해당 새 실험만 재분석할 설정

```bash
python scripts/evaluate_experiments.py \
  --config results/improvement/<study_id>/evaluation_config.json \
  --analysis-id improvement-analysis-v1
```

새 실행은 Oracle을 모델 입력에 전달하지 않고 사후 채점한다. `response_trace`와 역할별/도구/인자 연결 stage_spans를 보존한다. 종단간 실행시간에서 Oracle 채점과 trace 파일 쓰기를 제외하고 각각 `scoring_latency_ms`, `trace_logging_ms`로 기록한다. `wall_latency_ms`는 포함한 관측 시간이다. HTTP·논리 호출 시간은 상위 단계에 중첩되므로 상위 stage와 합산하지 않는다. 계측되지 않은 준비 구간은 `unallocated_execution_ms`로 남긴다. 최종 JSONL 쓰기는 실행 종료 후다. OpenAI transport 대기는 실제 단조 시계로 측정하며 과거 telemetry의 계획된 대기와 구분한다.

오류가 생긴 뒤에도 response_trace·transport_events와 실패 단계가 보존된다. 로컬 연결 오류처럼 실제 HTTP 시도 수를 완전히 계측하지 못한 경우는 null을 남긴다. 누락 토큰을 0으로 만들지 않고 가격이 없으면 금액을 계산하지 않는다.

## 6 개발 검증

```bash
python -m unittest discover -s tests -v
```

고정 fixture로 손상 JSON, 첫/최신 선택, 파일 복제, 순서 불명 충돌, 결측, 자료형·상태·배열·공백 구분, 같은 오답 반복, Validator 분모, P95, 기능 bootstrap, 재분석 일치, 모의 A~D 실행·실패·중단·재개, 신규 Gemini 경로 차단을 확인한다. 단위 테스트의 가짜 키와 FakeBackend는 실제 Groq 평가가 아니다.

2026-11-18 검증 결과: 새 후보 문항과 탐색 실행·재개·재분석 검증을 포함해 전체 단위 테스트 **73개 통과**. 기존 원시 로그 130개를 읽어 본평가 원시 9,342행·최신 고유 키 9,328개·최신 오류 17건·추가 저장 시도 14행을 재현했다. Groq는 2,700키·정답 2,285건으로 기준과 일치했다. 분석 입력 130개 파일의 SHA256은 분석 전후 동일하다.

동일 입력으로 전체 분석을 다시 수행한 `final-evaluation-2026-11-18-repro`와 비교해 CSV 10개 및 `normalized_records.jsonl`의 바이트 일치를 확인했다. 기능 단위 bootstrap 10,000회 비교 28개도 동일하게 재현됐다.

생성된 전체 분석은 [summary.md](results/evaluation/final-evaluation-2026-11-18-v2/summary.md), 재현 정보는 [manifest.json](results/evaluation/final-evaluation-2026-11-18-v2/manifest.json)에서 확인한다. 이 보고서는 당시 코드와 기존 로그의 분석이다. 이후 새 후보 90문항과 위임 명세 후보를 추가했지만 OpenAI 전환 후 실제 모델 smoke와 추가 실행은 수행하지 않았다. Groq 탐색 결과 565건은 별도로 보존했다. 사람 검토된 위임 정답과 새 실험 결과가 없으므로 독립 위임 정확도 및 개선 효과는 확정하지 않는다.
