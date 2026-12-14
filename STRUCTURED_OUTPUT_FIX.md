# OpenAI 출력 계약 보완

2026-11-21 요청에 따라 출력 형식·라우팅 오류와 집계 혼선을 보완했다. 중지된 기존 실험의 고유 결과 3,081건, 저장 시도 3,134건과 manifest는 그대로 보존한다. 기존 결과를 새 조건에 복사하거나 고쳐 채점하지 않는다. 실제 모델 호출 및 실험 재시작은 수행하지 않았다.

## 변경한 동작

| 확인된 문제 | 새 동작 |
|---|---|
| JSON 앞뒤 설명, JSON 여러 개 출력 | OpenAI Responses의 `text.format=json_schema`, `strict=true` 사용. 필수 필드·추가 필드·자료형을 명시 |
| `executor_type=divide` 등 함수명을 경로로 반환 | 경로 값은 `tool` 또는 `llm`만 허용. 도구 값은 실제 활성 도구 목록과 null만 허용 |
| 비활성화한 도구 선택, LLM 경로에 도구명을 함께 반환 | 비활성 도구는 전송 스키마에서 제외. LLM 경로의 tool은 null인지 로컬에서도 검사 |
| 로컬 검증기가 enum·배열 항목·추가 필드를 검사하지 않음 | 중첩 자료형·enum·anyOf·배열 items·additionalProperties를 재귀적으로 검증 |
| 설명·중복 JSON을 성공처럼 복구할 위험 | 첫 JSON만 추출하지 않음. 설명/중복 JSON 및 NaN·Infinity를 실패로 유지 |
| 이전 Groq와 다른 샘플링 설정 | `reasoning=none`, `temperature=0`을 명시해 전송. 실제 요청 설정과 서버가 반환한 설정을 구분해 기록 |
| Planner가 임의의 output_schema 객체를 생성 | 모델은 task_type과 execution_steps만 생성. 결과 스키마는 애플리케이션이 주입 |
| 출력 한도 초과가 형식 수정 횟수와 분리되어 실패 | 새 구조화 모드의 Planner·Executor·Router는 기존 역할별 1/2회 예산 안에서만 짧은 JSON으로 수정 시도. incomplete 응답을 정답으로 받지 않고 사용량 보존 |
| 공급자 거절과 API를 호출하지 않은 결과가 같은 오류 합계로만 표시됨 | 보고서에 실제 거절, 미실행, 미실행을 제외한 실패를 별도 열로 제공. 전체 결과 대비 정답률 분모는 유지 |

모든 역할의 엄격한 스키마는 필드 전체를 required로 지정하고 객체의 additionalProperties=false, 배열 items를 정의한다. 현재 평가셋의 배열 결과는 숫자 배열이므로 해당 계약으로 제한했다. 새로운 기능에서 다른 배열 원소 유형이 필요하면 계약을 먼저 확장해야 한다.

문항·Oracle 정답·기대 함수 ID를 스키마나 모델 입력에 제공하지 않는다. JSON이 유효해도 함수 선택이나 값이 틀리면 Oracle에서 오답으로 남는다. 형식 준수 보완이 정답률 100%를 보장하지는 않는다.

설계 근거: [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs), [GPT-6 설정 안내](https://developers.openai.com/api/docs/guides/latest-model/gpt-6-astra.md). 이 모델은 reasoning=none 조건에서 샘플링 설정을 사용하도록 구성했으며, 실제 계정에서의 API 승인·정확도·속도는 아래 소규모 실행으로 확인해야 한다. 거절·불완전 응답·API 오류는 별도로 처리한다.

## 별도 실험으로 저장

- 기준 설정: `configs/improvement_openai_structured.yaml`
- study_id: `format-repair-newcases-v2-openai-gpt-6-luna-structured-v1`
- 각 그룹의 prompt_version에 `structured-v1`을 추가했다.
- 결과: `results/improvement/format-repair-newcases-v2-openai-gpt-6-luna-structured-v1-exploratory/`
- 현재 기본 별칭 `improvement.yaml`, `improvement_openai.yaml`, `improvement_unseen.yaml`도 새 설정을 가리킨다. 파일 이름과 달리 데이터 상태는 `development_exposed`이며 새 미공개 평가셋이라고 표시하지 않는다.
- 이전 설정은 `configs/improvement_openai_unstructured.yaml`, 이전 그룹 설정은 `config/openai_group_*.json`에 보존했다. 이번 변경은 이전의 오류 처리 전용 호환 패치 범위를 넘으므로 옛 ID로 재개하지 않는다.

새 조건은 JSON 제약, Planner 응답 계약, 검증 강화, 샘플링 변경을 함께 적용한 조합이다. 기존 자유 텍스트 조건과 비교할 때 JSON 제약 하나만의 효과라고 주장하지 않는다. 새 조건 안의 기준선과 개선 버전은 같은 스키마·모델·샘플링 설정을 사용하며, 형식 수정 허용 횟수만 1회/2회로 구분한다. Validator는 기존대로 한 번 호출한다.

## 이미 거절된 문항 처리

이전 원시 로그의 SHA256과 문항별 case_hash를 고정해 거절 이력을 상속한다. 이전에 거절된 7문항은 새 조건에서도 다시 전송하지 않는다. 거절 이력 파일이 바뀌거나 문항 내용이 달라지면 실행 전 중지한다. 사용자 입력을 고쳐 필터를 우회하거나 거절을 형식 수정 재시도로 처리하지 않는다.

90문항 × 5반복 × 6프로필 × 2버전의 예정 결과는 **5,400건**이다. 이 중 기존 거절 7문항에 해당하는 **420건은 API 호출 없는 미실행 기록**으로 남으며, 나머지 최대 4,980건이 일반 파이프라인 대상이다. 새 거절이나 추가 실패가 있으면 그 상태를 그대로 기록한다. 로컬 도구 경로는 OpenAI 요청 수와 파이프라인 건수가 다르다.

## 실행 명령

키를 설정한 같은 터미널에서 사용한다. 현재 실험은 중지 상태로 유지한다.

```bash
# 계획 확인: 모델 호출 없음
python scripts/run_improvement_evaluation.py --config configs/improvement_openai_structured.yaml --exploratory --dry-run

# 새 디렉터리에서 우선 1건만 실제 실행
python scripts/run_improvement_evaluation.py --config configs/improvement_openai_structured.yaml --exploratory --execute --max-jobs 1

# 위 1건을 확인한 뒤 같은 새 실험의 나머지 실행
python scripts/run_improvement_evaluation.py --config configs/improvement_openai_structured.yaml --exploratory --resume
```

재분석은 새 실험에서 생성한 evaluation_config.json과 새로운 analysis_id를 사용한다. condition_summary.csv의 `execution_failures`는 기존 호환성을 위해 기록된 실패 전체다. `provider_skipped_cases`, `provider_rejected_requests`, `execution_failures_excluding_provider_skips` 및 각 플래그 관측 수를 함께 읽는다. 없는 과거 상태를 임의로 복원하지 않는다.

## 검증 범위

전체 단위 테스트 **91개가 통과**했다. 새 설정의 dry-run도 5,400개 예정 결과와 상속된 거절 문항 7개를 확인했다. 실제 API 요청은 수행하지 않았으며, 중지된 기존 실험과 새 실험 모두 실행 중이 아니다.

실제 네트워크를 모의 처리해 A~D 양방향의 12개 smoke 파이프라인, D의 LLM fallback, 잘못된 경로·도구·교차 필드, 중첩 스키마, 온도 0 전송 및 서버 설정 기록, 출력 한도 수정 예산, 거절 재시도 금지, 재개, 토큰 보존을 검증했다. 잘못 선택한 유효 함수가 여전히 Oracle 오답으로 남는지도 확인했다. 기존 로그와 manifest의 SHA256은 변경 전후 일치한다.
