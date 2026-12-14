# 새 평가 문항 v2 준비 현황

**2026-11-21 운영 변경:** Groq 탐색 실행을 중지하고 기본 외부 API를 OpenAI `gpt-6-luna`로 전환했다. 아래 새 문항과 검토 상태는 그대로 유지하며 실행 명령은 [OPENAI_EXPERIMENT_GUIDE.md](OPENAI_EXPERIMENT_GUIDE.md)를 참고한다.

2026-11-18 기준으로 **18개 기능 × 5문항 = 90문항**을 생성하고 기본 개선 실험 설정에 연결했다. 문항 ID는 `N2-C01-01` 형태이며, 기존 `E-*` 문항과 원시 실행 로그는 수정하지 않았다. 실제 모델 추론은 실행하지 않았다.

## 파일과 검증

| 파일 | 용도 |
|---|---|
| [새 문항](cases/delegation_evaluation_v2.json) | 모델에 제공할 요청·payload 및 숨겨진 Oracle 계약 |
| [동결 manifest](cases/delegation_evaluation_v2.manifest.json) | SHA256·구성·기존 입력 중복 검사·검토 상태 |
| [검토표 CSV](cases/delegation_evaluation_v2.review.csv) | 요청·입력·기대값·자료형·후보 함수·인자·자동 검증 결과 |
| [기대값 및 검토 메타데이터](cases/delegation_evaluation_v2.review.json) | 명시적으로 작성한 기대값 90개, 사람 검토 대기 상태 |
| [위임 명세 후보](configs/delegation_spec_v2.json) | 허용 함수·인자 연결 후보. `reviewed=false`이며 독립 정답으로 집계하지 않음 |
| [새 실험 설정](configs/improvement_unseen.yaml) | 새 문항 90개 전체를 사용하는 개선 전후 실험 |
| [기본 설정](configs/improvement.yaml) | 현재 새 실험 설정과 동일. 기존 개발 설정은 `improvement_development.yaml`로 보존 |

자동 검증에서 작성한 기대값과 Oracle 결과 **90/90건 일치**, 실제 Python 도구의 인자 연결·실행·자료형·상태 계약 **90/90건 통과**를 확인했다. 생성 스크립트는 기대값을 Oracle로 생성하지 않고, 명시된 기대값과 실행 결과를 대조한다. 결합 문자·ZWJ·Unicode 공백, 반올림 동률·binary64, 경계 점수·윤년 세기 예외, 빈 배열·오류 문자열을 포함한다.

```bash
# 동결 문항 및 기대값을 모델 호출 없이 재검증
python scripts/build_unseen_evaluation_cases.py
```

기존 문항 파일에 기록된 **요청+payload가 완전히 같은 문항은 0개**다. 함수별 payload만 비교하면 불리언 문항 3개(`N2-C17-02`, `N2-C17-04`, `N2-C17-05`)가 기존 값과 겹친다. 불리언 3개의 입력 조합은 총 8개라서 값 재사용을 숨기지 않는다. 새 문항 내부에서는 함수별 payload 중복이 없다. 과거 로그에 원 요청이 없는 경우까지 비중복을 증명한 것은 아니며, 학습 데이터에 없던 문제나 새로운 기능을 검증한다고 주장하지 않는다.

## 실행 계획

기준선은 형식 수정 1회 시도, 개선 버전은 최대 2회 시도다. A/B는 각 1프로필, C/D는 OpenAI↔Qwen2.5 양방향 각 2프로필이며, 두 버전에서 같은 문항을 사용한다.

| 범위 | 버전당 | 두 버전 전체 |
|---|---:|---:|
| A | 450 | 900 |
| B | 450 | 900 |
| C | 900 | 1,800 |
| D | 900 | 1,800 |
| 전체 | 2,700 | **5,400** |

이는 파이프라인 실행 건수이며 HTTP 요청 수가 아니다. dry-run은 역할별 호출과 HTTP 재시도를 고려한 예산도 출력한다. `study_id=format-repair-newcases-v2-openai-gpt-6-luna`로 기존 결과와 분리했다. 1문항·1회 반복의 smoke는 두 버전 합계 12건이다.

```bash
# 계획 확인만 수행: 실제 모델을 호출하지 않음
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --dry-run
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --smoke

# 아래 명령을 직접 실행하면 OpenAI와 로컬 Ollama를 실제 호출함
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --smoke --execute
```

실제 smoke에는 `OPENAI_API_KEY` 환경변수와 로컬 Ollama `qwen2.5:3b`가 필요하다. 결과는 `results/improvement/format-repair-newcases-v2-openai-gpt-6-luna-smoke/`로 분리된다. 이 1개 smoke 문항은 개발에 노출된 것으로 기록하고 최종 독립 평가에서 제외하거나, smoke를 OpenAI용 기존 개발 문항 설정(`improvement_openai_development.yaml`)으로 진행한다. 본실험의 나머지 문항도 개선안을 조정하는 데 사용하면 노출 상태를 갱신해야 한다.

## 사람 검토와 본실험 확정

현재 상태는 **동결된 후보·자동 검증 완료·사람 검토 대기**다. 자동 검증을 사람 검토로 표시하지 않았으며, 일반 `--execute`의 확정 평가 실행은 차단한다. 탐색 실행은 아래 별도 옵션으로 가능하다. 기존 계획서가 요구하는 사람의 문항·기대값·허용 함수 대안 검토를 마친 뒤 아래 메타데이터를 실제 검토 내용에 맞게 기록한다.

1. `review.json`의 문항별 기대값·자료형·상태와 요청의 의미가 일치하는지 검토하고 문항별 `review_status`, 최상위 `review_status`, 실제 `reviewed_by`를 기록한다. 기대값·입력 계약 자체를 수정해야 하면 v2를 덮어쓰지 말고 새 데이터 버전과 SHA256을 생성한다.
2. `manifest.json`에 `human_reviewed=true`, 실제 `reviewed_by`, 검토 일시와 검토 범위를 기록한다. 입력 JSON의 SHA256은 유지한다.
3. 함수/인자 정답을 확정한 경우에만 `delegation_spec_v2.json`의 `reviewed=true`, 실제 `reviewed_by`를 기록한다. 다른 올바른 구현이 있으면 허용 대안을 추가한다. D의 도구/LLM 경로에 임의의 정답 라벨을 부여하지 않는다. C 의미 보존 전체는 수동 검토가 남는다.
4. `configs/improvement_unseen.yaml`과 동일한 기본 설정 `configs/improvement.yaml`에서 `dataset_status=reviewed_frozen_unseen`, 실제 `reviewed_by`를 기록한다. 이 상태는 해당 평가 모델로 개선안을 조정하는 데 문항을 사용하지 않았을 때만 사용한다. 먼저 수행한 smoke 문항은 최종 독립 평가에서 제외하도록 별도 동결 버전을 준비한다.

검토를 마친 새 설정의 본실험 명령은 다음과 같다. **현재 후보 상태에서는 전체 실행되지 않는다.**

```bash
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --execute
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --resume
```

신규 분석 설정 `results/improvement/<study_id>/evaluation_config.json`은 실행 시 생성된다. 위임 정답 명세를 확정한 본실험에서는 이 분석 설정에 `delegation_spec=configs/delegation_spec_v2.json`을 추가해 독립 함수·인자 정확도를 산출할 수 있다. 데이터 SHA256이 일치하는 전체 문항 분석에만 사용한다. 부분집합 분석에는 해당 부분집합과 동일 SHA256으로 연결한 별도의 검토 명세가 필요하다.

## 검토 대기 문항의 탐색 실행

문항을 실제 모델로 시험하려면 `--exploratory`를 명시한다. 90문항·두 버전·5회 반복의 5,400건 전체 실행이 가능하며, 검토자와 검토 상태를 변경하거나 사람 검토 완료로 기록하지 않는다. 이 결과를 보고 개선안을 조정하면 해당 문항은 개발 노출 데이터로 취급한다.

```bash
# 계획 확인: 모델 호출 없음
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --exploratory --dry-run
# 실제 5,400건 탐색 실행
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --exploratory --execute
# 같은 탐색 실험 재개: --exploratory를 유지해야 함
python scripts/run_improvement_evaluation.py --config configs/improvement_unseen.yaml --exploratory --resume
```

결과 디렉터리는 `results/improvement/format-repair-newcases-v2-openai-gpt-6-luna-exploratory/`다. 각 실행 ID에도 `-exploratory`를 붙여 확정 평가와 구분하고, manifest·각 결과 행의 `evaluation_use=exploratory`, 원 데이터 검토 상태·검토자를 보존한다. 재분석 보고서에도 탐색 실험임을 표시한다. SHA256 검증·공급자 제한·환경변수 키 사용·동시 실행 잠금·동일 설정 재개 검사는 유지한다. 터미널에는 시작·종료·정답 여부·오류·남은 건수가 출력된다.

OpenAI 전환 검증을 포함한 73개 단위 테스트가 통과했으며, 모의 응답으로 탐색 실행·재개·재분석 표기와 검토 상태 미변경을 검증했다. 실제 OpenAI 모델 호출은 개발 작업 중 실행하지 않았다. 기존 Groq 탐색 결과 565건은 보존했다.
