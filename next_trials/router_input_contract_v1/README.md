# 다음 시험: Router 입력 계약 개선 v1

2026-11-22 KST. 사용자 요청에 따라 D 그룹의 `PAYLOAD_MISSING_value` 분석을 다음 시험에 반영했다. 이 폴더는 실행 중인 부모 프로젝트와 분리된 코드 스냅샷이다. 부모 `src/`·`scripts/`·문항·실험 설정을 수정하지 않는다. 새 모델 호출은 아직 하지 않았다. 외부 모델은 기존 OpenAI `gpt-6-luna`, 로컬 모델은 Qwen2.5:3b를 유지한다.

## 반영 내용

1. **도구별 입력 명세:** 필수 필드·JSON 자료형·배열 원소와 최소 길이를 카탈로그에 제공한다. bool과 number를 구분하고 비유한 실수, 숫자 문자열의 묵시적 변환을 허용하지 않는다.
2. **공개 입력 적합성 필터:** 기존 인자 연결 규칙으로 입력을 연결한 뒤 계약을 확인한다. `a,b`만 있으면 `classify_sign(value)`를 제외하며, add/subtract/divide 같은 호환 후보는 유지한다. 기대값·문항 ID·Oracle 라벨로 정답 도구를 지정하지 않는다.
3. **주 연산 우선 지시:** 부호 유지 같은 부가 조건이 요청의 주 연산을 바꾸지 않도록 명시한다. JSON enum도 실제 후보 목록과 같게 제한한다.
4. **실행 직전 검사와 추적:** 선택 도구의 인자 계약을 다시 확인하며, 후보 목록·제외 사유·정책 이름을 이벤트와 결과에 저장한다.

`digits=2`, 요청의 `DIVISION_BY_ZERO` 표시, add의 x/y 별칭, 기존 요청 전용 `(a+b)*c` 파서는 그대로 지원한다. D에서 의도적으로 비활성화한 count_unicode·count_non_space·sorted_unique를 다시 제공하지 않는다. 기존 경로는 `legacy`, 개선 경로는 `input-contracts-v1`이다. 기본 경로의 카탈로그/프롬프트 모양은 기존과 같다.

이 계약은 새 버전의 명시적인 입력 제한이다. 기존 Python 함수가 암묵적으로 문자열·bool 등으로 변환하던 일부 입력도 제외된다. 필터는 함수를 미리 실행하지 않으며 요청의 의미를 독립 판정하지 않는다. 예를 들어 value가 있는 문항에서 부호 함수를 잘못 선택하거나, 같은 a/b로 덧셈·뺄셈을 고르는 오류까지 방지하지는 않는다. 실제 정답률 개선은 다음 실행으로 측정해야 한다.

## 주 비교: D 그룹 1,800건

| 조건 | 카탈로그/지시 | 형식 시도 예산 | 예정 결과 |
| --- | --- | --- | --- |
| catalog-baseline | 기존 이름·설명 | 1회 | 900 |
| catalog-contracts-v1 | 입력 명세 + 후보 필터 + 주 연산 지시 | 1회 | 900 |

같은 개발 노출 v3 90문항 × 5반복 × OpenAI↔Qwen 두 방향을 두 조건에서 사용한다. 같은 문항·반복·프로필을 짝지어 순서를 섞고 먼저 실행하는 조건을 번갈아 배치한다. 입력·모델·역할·도구 비활성 범위·샘플링·토큰 예산은 같고 재시도 횟수도 같다. 형식 1회/2회 비교와 카탈로그 개선 효과를 섞지 않는다.

개선 조건은 **명세·필터·프롬프트의 묶음**이다. 결과를 필터 하나의 독립 효과로 주장하지 않는다. B에도 동일 유틸리티를 연결했지만 이번 주 비교는 D만 포함한다. v3 입력은 이미 사용한 자료이므로 독립 미공개/사람 검토 평가로 표시하지 않는다. 함수 명세를 독립 사람 정답으로 승격하지 않는다.

## 부가 비교: ‘부호 유지’ 문구 2×2 탐색

[문구 비교 입력](cases/router_wording_probe.json)은 기존 C02 다섯 문항에서 `부호를 유지한 `만 뺀 요청과 원 요청을 비교한다. 각 문구에서 기존/개선 카탈로그를 적용한다. **5입력 × 2문구 × 2정책 = 최대 20회의 로컬 Qwen Router 호출**이며 Executor·Validator·OpenAI를 호출하지 않는다.

원시 선택·실제 프롬프트 해시·요청 설정·후보·제외 사유를 남긴다. `divide` 선택 여부는 개발용 사후 지표이며 모델 입력에 정답 라벨을 넣지 않는다. 문구가 원인이라는 현재 가설을 탐색하는 소규모 시험으로, 모델 전체의 우열이나 유의성을 입증하는 시험은 아니다. 과거 공급자 거절이 있었던 입력은 이 비교에서도 자동 재전송하지 않는다.

## 실행 순서

부모 프로젝트 루트에서 아래처럼 호출한다. 첫 두 명령은 **모델 호출 없이 계획만 확인**한다.

```bash
bash next_trials/router_input_contract_v1/run_next_trial.sh plan
bash next_trials/router_input_contract_v1/run_next_trial.sh probe-plan
```

현재 부모 실험이 실행 중이거나 결과가 5,400건에 미달하면 다음 준비·실행을 차단한다. 완료 후 `prepare`가 부모 원시 로그 SHA-256·환경 metadata·로컬 모델 digest와 이 폴더의 코드/설정/입력을 동결한다. 부모 로그에 기록된 공급자 거절을 SHA 고정 출처로 계승한다. 실패를 성공으로 바꾸거나 이미 거절된 입력을 재전송하지 않는다.

```bash
# 부모 실험이 완료된 다음 동결
bash next_trials/router_input_contract_v1/run_next_trial.sh prepare

# 아래부터는 실제 모델 호출. 기존 터미널의 OPENAI_API_KEY를 사용.
bash next_trials/router_input_contract_v1/run_next_trial.sh smoke
bash next_trials/router_input_contract_v1/run_next_trial.sh probe
bash next_trials/router_input_contract_v1/run_next_trial.sh run

# 중단한 주 비교 재개 / 진행 확인 / 분석
bash next_trials/router_input_contract_v1/run_next_trial.sh resume
bash next_trials/router_input_contract_v1/run_next_trial.sh status
bash next_trials/router_input_contract_v1/run_next_trial.sh analyze
```

smoke는 기존 v1 한 문항을 두 방향·두 조건에서 실행하는 4건이다. probe는 로컬 Router만 사용한다. run은 D 주 비교 1,800건이다. 실제 호출을 수행하는 명령은 순서대로 사용하고 서로 병렬 실행하지 않는다. 일반 개선 실행기를 직접 사용해도 다음 시험의 완료/동결 검사를 거치도록 연결했다.

결과는 **이 폴더 안의** `results/improvement/router-input-contracts-d-openai-qwen-v1-exploratory/`와 `results/probes/router-wording-v1.jsonl`에 저장된다. 부모의 결과 경로와 섞이지 않는다. `analyze`는 공통 실제 시도 집합의 정확도·차이·구간을 같은 분모로 계산하며 기본→개선의 비교 방향을 고정한다. 입력 부적합 오류 감소와 정상 반환 오답·전체 정답률을 별도로 확인한다.

## 검증

이 폴더에서 다음 명령으로 새 회귀 검증을 수행한다. 모든 모델 응답은 모의 응답이다.

```bash
cd next_trials/router_input_contract_v1
python -m unittest discover -s tests -q
```

원래 missing-value 오류 재현, 필터의 사전 차단, 정상 나눗셈, bool/문자열/비유한 실수, 빈 배열, 별칭·주입 상수·요청 전용 입력, 비활성 도구, 90개 기존 유효 연결, 균형 배정, 후보 추적, 문구 비교, 부모 실행 차단·동결 후 변경 탐지를 포함한다. 실제 모델의 성능 개선은 아직 측정하지 않았다.
