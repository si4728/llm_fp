# 논문 최종 OpenAI 비교 실행 안내

2026-11-22 KST. 사용자 지시에 따라 외부 고속 LLM은 기존 **OpenAI API gpt-6-luna**를 유지한다. Groq 결과·설정은 참고 자료로 보존하고 신규 실행 경로는 차단했다. [이전 Groq 준비 문서](PAPER_FINAL_GROQ_REFERENCE.md)와 [이전 검증 계획](PAPER_FINAL_VALIDATION_PLAN_GROQ_REFERENCE.md)은 이력용이다. 본 문서가 현재 실행 안내다.

## 현재 실행 경로: 사용자 요청에 따른 AI 자체검토

사용자가 “자체검토를 하고 진행”하도록 명시하여 **AI 자체검토 탐색 실험** 경로를 추가했다. [검토 결과](results/paper_preparation/openai_v3_ai_self_review/review.md)에 90문항의 의미·별도 기대값 계산·Oracle·도구 대조와 재사용 입력 11건, 이전 거절 7문항의 처리 근거를 보존한다. 사람 검토 완료로 표시하지 않으며 원래 사람 검토 CSV는 그대로 둔다.

현재 `run`·`resume`은 `configs/paper_self_review_openai_frozen.yaml`이 있으면 이 탐색 설정을 사용한다. 사람 검토 CSV를 내려받거나 승인 필드를 일괄 채울 필요가 없다. 외부 모델·문항·기본/개선 조건·5,400건 계획은 유지한다.

```bash
bash scripts/run_paper_final_openai.sh check
bash scripts/run_paper_final_openai.sh run

# 중단 후에는 같은 동결 상태로 재개
bash scripts/run_paper_final_openai.sh resume
bash scripts/run_paper_final_openai.sh status
bash scripts/run_paper_final_openai.sh analyze
```

결과 경로는 `results/improvement/paper-self-reviewed-openai-gpt-6-luna-v3-structured-v1-exploratory/`다. 설정·동결·manifest·각 결과에 `review_authority=ai_self_review`, `human_reviewed=false`, `evaluation_use=exploratory`를 기록한다. 후보 함수 명세는 사람 정답으로 승격하지 않으며 독립 함수/인자 정확도 산출에 사용하지 않는다. 모든 변경은 별도 실험으로 보존한다. 전체 테스트 104개가 통과했다.

초기 AI 자체검토 생성 명령은 `self-review`이며 현재는 이미 생성·동결한 자료를 보존한다. AI 경로에서 `freeze`는 기존 자체검토 동결의 무결성만 재확인한다. 이후 코드·데이터를 바꾸면 새 실험 버전이 필요하다. 아래 사람 검토 절차는 향후 독립 사람 검토 평가를 준비할 때의 별도 절차다.

## 현재 준비 상태

| 항목 | 상태/파일 |
| --- | --- |
| 외부 모델 | OpenAI `gpt-6-luna`, 기존 Responses API 구현 재사용 |
| 새 입력 | [v3 90문항](cases/delegation_evaluation_v3.json), [기대값](cases/delegation_evaluation_v3.answers.json), [후보 manifest](cases/delegation_evaluation_v3.manifest.json) 유지 |
| 현재 검토 | AI 자체검토 완료. [사람 검토표](cases/delegation_evaluation_v3.review.csv)는 선택한 AI 탐색 경로에서 요구하지 않음 |
| 최종 비교 설정 | [OpenAI 후보 설정](configs/paper_final_openai_candidate.yaml), [개발 smoke 설정](configs/paper_final_openai_development.yaml) |
| 이전 거절 처리 | [OpenAI 7문항 결정표](results/paper_preparation/openai_prior_rejection_decisions_v3.csv), 미완료 |
| 실행기 | [OpenAI 셸 스크립트](scripts/run_paper_final_openai.sh), [Python 실행기](scripts/run_paper_final_openai.py) |
| 실행 경로 | AI 자체검토 탐색 실험으로 동결. 실제 진행 건수는 status와 원시 로그로 확인 |

기존 OpenAI v2 탐색 결과와 기본 설정은 보존한다. 새 90문항을 이미 개발에 노출된 v2 결과와 합산하지 않는다. 기존 Groq의 원시 결과와 설정도 삭제하거나 OpenAI 결과로 이름을 바꾸지 않았다.

## 계획 확인: 모델 호출 없음

```bash
bash scripts/run_paper_final_openai.sh check
bash scripts/run_paper_final_openai.sh plan
```

예정 결과는 90문항 × 5반복 × 6프로필 × 2조건 = **5,400건**이다. A/B는 각 1프로필, C/D는 OpenAI↔Qwen 양방향이다. 키·실제 모델 접근 권한·할당량은 dry-run에서 확인하지 않는다. 사람 검토 전 `ready_for_final_execution=false`가 정상이다.

## 모델·역할·출력 계약

- OpenAI 모델과 설정은 기존 `gpt-6-luna`, Responses API, reasoning_effort=none, temperature=0 실제 전송, strict JSON Schema를 유지한다. 응답 verbosity=low, 최소 출력 한도 512, timeout 180초, HTTP 재시도 최대 5회를 사용한다.
- Groq의 고정 4초 지연은 OpenAI에 적용하지 않는다. OpenAI의 기존 Retry-After·지터·할당량/인증 오류 중단 처리를 재사용한다. 실제 요청과 서버 응답에 기록된 설정은 구분한다.
- 로컬 모델은 Ollama `qwen2.5:3b`, temperature=0, top_p=1, num_ctx=4096, seed=42다. preflight에서 정확한 digest·버전·장비 정보를 기록하고 본실험 직전 digest를 재확인한다.
- A는 OpenAI Planner→Executor→Validator, B는 OpenAI의 함수 선택→Python 도구→결정적 재실행 검증이다. C는 OpenAI↔Qwen의 Planner→Executor 두 방향이며 Validator는 Planner와 같은 모델이다.
- D는 같은 두 방향에서 도구/LLM을 선택한다. count_unicode·count_non_space·sorted_unique는 비활성화한다. D는 Python 코드 생성 실험이 아니다.
- 기본 조건은 형식 시도 1회, 개선 조건은 최대 2회다. Validator는 항상 1회다. 같은 문항·반복·방향을 짝지어 순서를 섞고 먼저 실행하는 조건을 번갈아 배치한다. 다른 코드 개선을 이 비교에 섞지 않는다.

OpenAI 공식 문서에서 해당 모델의 Responses API·구조화 출력 지원을 확인했다. 실제 계정의 모델 접근과 요청 조합은 개발용 smoke에서 확인해야 한다. 모델을 다른 이름으로 자동 대체하지 않는다. [OpenAI 공식 모델 문서](https://developers.openai.com/api/docs/models/gpt-6-luna), [구조화 출력 문서](https://developers.openai.com/api/docs/guides/structured-outputs).

## 사람 검토와 기존 거절 처리

[v3 검토표](cases/delegation_evaluation_v3.review.csv)의 rule_review·value_review·type_review·status_review·functions_review를 실제 확인 후 approved로 작성한다. 문항별 review_status=approved, 실제 reviewed_by·reviewed_at_kst를 기록한다. 자동 Oracle·도구 일치 90/90건을 사람 검토로 대신 표시하지 않는다.

기존 문항 파일과 요청+payload가 완전히 같은 문항은 0건이다. payload만 재사용한 문항 11개는 표에 표시했다. 해당 문항을 유지하려면 reuse_decision=retain_with_disclosure와 review_notes에 실제 이유를 기록해야 한다. 불리언 같은 유한 입력 공간과 경계값의 재사용을 숨기거나 모든 payload가 독립 미공개라고 주장하지 않는다. 함수별 요청 문구를 공유하므로 paraphrase 효과 평가도 아니다. 모호성·기대값·허용 함수 대안의 수정이 필요하면 새 데이터 버전으로 관리한다.

기존 거절된 N2 문항 7개는 이전 OpenAI 실행의 이력이다. 새 v3에는 같은 요청+payload를 자동 재전송하지 않는다. [새 OpenAI 결정표](results/paper_preparation/openai_prior_rejection_decisions_v3.csv)에 historical_only 또는 exclude_previous_input_in_openai, 실제 사유·검토자·일시를 기록한다. 이전 Groq 검토 결정란을 OpenAI 승인으로 옮기지 않았다. 기존 420건의 미실행 기록도 그대로 유지한다.

## 환경 점검과 개발 smoke

기존 터미널에 설정한 `OPENAI_API_KEY`를 그대로 사용한다. 키를 코드나 설정 파일에 쓰지 않는다. 이번 준비에서 키를 생성·변경하거나 실제 모델을 호출하지 않았다.

```bash
# 공식 모델 metadata 및 Ollama 모델 목록/버전 조회. 추론 요청 없음.
bash scripts/run_paper_final_openai.sh preflight

# 아래부터는 기존 개발 문항으로 실제 OpenAI/Ollama를 호출함.
bash scripts/run_paper_final_openai.sh smoke

# 중단한 개발 smoke를 재개
bash scripts/run_paper_final_openai.sh smoke-resume
```

preflight는 `results/paper_preparation/openai-preflight-v3.json`에 모델 ID·로컬 digest·엔진 버전·장비 정보를 저장한다. 개발 smoke는 기존 v1 한 문항의 12개 파이프라인이며 새 90문항을 사용하지 않는다. 결과 경로는 `results/improvement/paper-final-openai-gpt-6-luna-development-v1-smoke/`다. 실행기는 파이프라인 하나씩 처리하며 서버 병렬 설정·다른 작업 부하는 별도 운영 기록이 필요하다.

## 검토 후 동결·본실험·분석

```bash
bash scripts/run_paper_final_openai.sh freeze
bash scripts/run_paper_final_openai.sh run
bash scripts/run_paper_final_openai.sh resume
bash scripts/run_paper_final_openai.sh status
bash scripts/run_paper_final_openai.sh analyze
```

freeze는 실제 검토 서명·이전 거절 결정·환경 정보를 확인한 뒤 아래 파일을 새로 생성한다. 원래 후보 문항·기대값·검토 대기 manifest는 소급 수정하지 않는다.

- `configs/paper_final_openai_frozen.yaml`
- `configs/delegation_spec_v3.openai.reviewed.json`
- `cases/delegation_evaluation_v3.openai.freeze.json`

본실험 경로는 `results/improvement/paper-final-openai-gpt-6-luna-v3-structured-v1/`다. 검토 전 실행, 새 입력의 smoke/탐색 우회, 동결 뒤 데이터·설정·코드 변경, 로컬 모델 digest 변경을 차단한다. 중복 실행 잠금과 시도 이력을 유지한다. 기존 OpenAI/Groq 결과 폴더에 이어 쓰지 않는다. 실패의 선택 재실행 결과를 최초 결과와 구분 없이 주 결과로 선택하지 않는다.

분석은 동일 실제 시도 공통 키에서 정확도와 차이·구간을 함께 계산한다. paired_n, left/right_common_correct, left/right_common_accuracy를 확인하며 예정 전체 분모 지표와 미실행·거절·추가 시도를 별도로 보고한다. 기본→개선 비교 방향은 실행 순서와 무관하게 고정한다. 기능 단위 bootstrap은 10,000회·seed 42이고 반복을 독립 문항으로 취급하지 않는다.

[기존 OpenAI 동일 분모 분석](results/evaluation/matched-denominators-2026-11-22/report.md)은 탐색 결과로 유지한다. 새 본실험의 결과가 이미 확보됐다는 뜻은 아니다.

## 변경 검증

전체 **101개 테스트가 통과**했다. OpenAI만 포함한 5,400건 계획, 사람 검토 전 실행 차단, 개발 문항의 모의 A-D 실행·재개·분석, 동결 후 변경 탐지, OpenAI metadata 조회 경로, Groq CLI의 호출 전 차단을 검증했다. 실제 계정의 연결 점검이나 새 모델 추론은 수행하지 않았다.
