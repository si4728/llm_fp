# OpenAI API 실험 전환

**현재 버전:** [STRUCTURED_OUTPUT_FIX.md](STRUCTURED_OUTPUT_FIX.md)의 구조화 출력 조건을 우선 사용한다. 기본 설정은 별도 `structured-v1` ID로 변경했으며, 이 문서 아래의 기존 비구조화 실행 ID와 결과는 보관 기록이다. 이전 실험은 3,081건에서 중지했고 이번 개발에서 재시작하지 않았다.

2026-11-21의 593건 중단 원인과 오류 처리 복구 후 재개 명령은 [OPENAI_RUN_RECOVERY.md](OPENAI_RUN_RECOVERY.md)를 참고한다.

2026-11-21 사용자의 요청에 따라 Groq 탐색 실험을 중지하고 새 실행의 외부 공급자를 OpenAI로 전환했다. 기존 Groq 결과 565건은 `results/improvement/format-repair-newcases-v2-exploratory/`에 보존했다. 중단된 실행은 KeyboardInterrupt 행으로 기록했으며 실행 잠금 해제를 확인했다. 이 건수에는 중단·오류 결과가 포함된다.

## 적용 내용

| 항목 | 현재 설정 |
|---|---|
| 외부 API | OpenAI Responses API, `https://api.openai.com/v1/responses` |
| 모델 | `gpt-6-luna` |
| 추론 설정 | `reasoning.effort=none`, `text.verbosity=low` |
| 인증 | 실행 터미널의 `OPENAI_API_KEY`만 읽음 |
| 새 문항 | `cases/delegation_evaluation_v2.json`, 18개 기능 × 5문항 |
| 실행 수 | 기준선·개선 버전 × 90문항 × 5회 × 6프로필 = 5,400건 |
| A/B | OpenAI 동일 모델 역할 실행 / OpenAI Router → Python 도구 |
| C/D | OpenAI ↔ 로컬 Ollama `qwen2.5:3b` 양방향 |
| 모드 | `--exploratory`, 사람 검토 상태는 그대로 유지 |
| 새 결과 | `results/improvement/format-repair-newcases-v2-openai-gpt-6-luna-exploratory/` |

선택한 모델은 [공식 모델 문서](https://developers.openai.com/api/docs/models/gpt-6-luna)에 명시된 집중적 대량 작업용 모델이며 `none` 추론 설정과 Responses API를 지원한다. 모델별 계정 접근 가능 여부와 실제 지연은 이 환경에서 실호출로 확인하지 않았다. 모델을 자동으로 대체하지 않으며, 접근이 불가능하면 오류를 저장하고 멈춘다.

신규 전송 코드는 [공식 Responses 전환 안내](https://developers.openai.com/api/docs/guides/migrate-to-responses)에 따라 `input`, `max_output_tokens`, typed `output` 배열을 사용한다. 요청은 `store=false`이며, 프롬프트·입력의 Oracle 분리는 유지한다. Groq 전용 4초 대기를 OpenAI에 적용하지 않는다. OpenAI의 [사용량 제한](https://developers.openai.com/api/docs/guides/rate-limits)에 도달하면 서버의 Retry-After를 최소 대기 시간으로 지킨다.

두 버전의 기존 프롬프트와 형식 수정 시도 수는 유지한다. 기본 설정은 JSON 출력을 프롬프트로 요청하며 API JSON/schema 강제를 추가하지 않았다. 최신 모델과 호환되지 않을 수 있는 temperature는 기본 요청에서 제외하고, 실제 전송한 설정을 `applied_request_settings`에 기록한다. 기존 함수 위임 구조를 OpenAI의 네이티브 함수 호출로 재설계한 것은 아니며, 동일 A~D 구조에서 공급자와 모델을 바꾼 별도 실험이다.

## 실행 명령

키를 설정한 **같은 터미널**에서 실행한다. 사용자가 터미널에 export한 키는 이미 실행 중인 Codex 도구 프로세스에 자동 전달되지 않을 수 있다. 키를 채팅·설정 JSON·로그에 복사하지 않는다.

```bash
cd /home/onbranding/access/access/llm/llm_function_delegation_improved

# 키 값은 출력하지 않고 설정 여부만 확인
python -c 'import os; print("설정됨" if os.getenv("OPENAI_API_KEY") else "미설정")'

# 모델 호출 없는 계획 확인
python scripts/run_improvement_evaluation.py --config configs/improvement_openai.yaml --exploratory --dry-run

# 실제 모델로 우선 1건 실행: 5,400건 전체 manifest를 만들되 이번 호출은 1건만 수행
python scripts/run_improvement_evaluation.py --config configs/improvement_openai.yaml --exploratory --execute --max-jobs 1

# 위 1건의 결과를 확인한 뒤 나머지 전체를 재개
python scripts/run_improvement_evaluation.py --config configs/improvement_openai.yaml --exploratory --resume
```

바로 전체를 시작하려면 새 디렉터리에서 `--execute`를 사용한다. 디렉터리가 이미 생성됐다면 동일 설정·코드로 `--resume`을 사용한다. API 키를 교체해도 코드·실험 설정이 같으면 일반 오류 키는 새 attempt로 다시 실행할 수 있다. 공급자가 거절한 문항은 다시 보내지 않고 미실행 상태로 기록한다. 모델·생성 설정·코드를 변경한 경우에는 새 study_id가 필요하며, 정확한 이전·이후 해시로 고정하고 이력을 남기는 오류 처리 전용 호환 패치만 예외다.

기존 개발 문항의 소규모 A~D 검증은 아래 명령으로 수행할 수 있다. 이는 별도 12건 smoke이며 위 본 탐색 실험의 완료 건수에 합치지 않는다.

```bash
python scripts/run_improvement_evaluation.py --config configs/improvement_openai_development.yaml --smoke --execute
```

C/D 실행 전에는 로컬 Ollama의 `qwen2.5:3b`를 사용할 수 있어야 한다. A/B는 로컬 모델을 호출하지 않는다.

## 파일과 결과 구분

- `src/openai_backend.py`: 인증·Responses 요청·출력 파싱·재시도·사용량·오류 처리
- `src/backend.py`: `provider=openai` 연결
- `src/improvement.py`: 신규 외부 호출은 OpenAI만 허용, Groq 재실행 차단, 호출 계측 및 치명적 오류 저장 후 종료
- `config/openai_group_*.json`: A~D 역할별 명시적 모델·공급자 설정
- `configs/improvement_openai.yaml`: 새 OpenAI 실험의 기준 설정
- `configs/improvement.yaml`, `configs/improvement_unseen.yaml`: 현재 OpenAI 기준 설정과 동일한 실행 별칭
- `configs/improvement_groq_stopped.yaml`: 중단 당시 Groq 설정의 보관본. 신규 실행기는 이 공급자를 거절한다.

중단된 Groq 565건을 OpenAI 완료 건수로 가져오지 않는다. 새 OpenAI 실험은 0/5,400건에서 시작한다. 기존 원시 로그와 데이터 JSON은 변경하지 않았다. 분석 명령은 새 실험이 만든 설정을 사용한다.

```bash
python scripts/evaluate_experiments.py \
  --config results/improvement/format-repair-newcases-v2-openai-gpt-6-luna-exploratory/evaluation_config.json \
  --analysis-id openai-exploratory-analysis-v1
```

## 오류와 검증 범위

401/403, 모델 접근 불가, 잘못된 요청 설정 및 비일시적 결제·quota 오류는 첫 실패 결과를 저장하고 전체 실행을 중지한다. 일시적인 429/5xx·연결 오류는 설정된 횟수만 재시도한다. 재시도 대기 시작 이벤트를 먼저 기록하므로 장시간 대기 중에도 이유를 확인할 수 있다. 불완전·거절 응답은 정상 정답으로 채점하지 않으며, 서버가 반환한 토큰 사용량은 실패 결과에도 보존한다.

`HTTP 400 / invalid_prompt`는 문항별 공급자 거절로 기록한 뒤 다른 문항을 계속한다. 거절된 문항의 남은 반복/조건은 다시 호출하지 않고 명시적 미실행 결과로 저장한다. 사용자 입력을 바꾸거나 필터를 우회하는 재시도는 수행하지 않는다.

각 호출의 실제 HTTP 시도 수·토큰·실제 전송 설정·응답 모델 ID·요청 ID·대기 시간을 기록한다. 원시 응답과 오류에서 인증키를 가리고, 없는 토큰은 null로 남긴다. 가격이 입력되지 않았으므로 금액을 추정하지 않는다.

개발 검증은 네트워크를 모의 처리했다. 실제 OpenAI 키 인증·계정 모델 접근·처리 속도는 사용자 터미널의 위 1건 실행으로 확인해야 한다. 본 개발 작업에서 유료 API 요청이나 5,400건 전체 실행을 시작하지 않았다.
