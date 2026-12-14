# LLM Function Delegation — 개선 실험 코드

외부 NVIDIA GPU 서버 이전: [SSH·GitHub·CUDA 설치 및 실행 단계](GPU_SERVER_GUIDE.md). 기존 GitHub 버전은 `legacy_original/`에 보존합니다.

2026-11-22 운영 방침: 외부 고속 LLM은 기존 **OpenAI API `gpt-6-luna`**를 계속 사용합니다. **Groq는 참고 자료로 보존하며 새 실행은 차단합니다.** [OpenAI 기반 논문 최종 비교 실행 안내](PAPER_FINAL_RUN_GUIDE.md)에 v3 후보 90문항, 사람 검토·동결, 개발 smoke, 동일 분모 분석 절차를 정리했습니다. 새 본실험은 아직 실행하지 않았습니다.

사용자 요청에 따라 v3를 **AI 자체검토 탐색 실험**으로 진행하는 별도 경로를 추가했습니다. 검토 결과와 코드/입력 해시를 동결하고 사람 검토와 구분합니다. `bash scripts/run_paper_final_openai.sh run`은 자체검토 동결 설정이 있으면 그 설정을 사용합니다. 사람 검토 CSV 기록을 요구하지 않습니다.

## 최종 평가와 개선 전후 실험

현재 출력 계약 보완 버전은 [STRUCTURED_OUTPUT_FIX.md](STRUCTURED_OUTPUT_FIX.md)에 정리했습니다. 엄격한 JSON Schema·경로/도구 검증·temperature 0을 적용한 별도 실험이며, 이전 결과는 보존하고 실험은 중지 상태로 유지합니다.

2026-11-21부터 신규 외부 API는 **OpenAI `gpt-6-luna`**를 사용합니다. Groq 탐색 실행은 중지했으며 기존 결과를 보존했습니다. [OpenAI 실험 실행 안내](OPENAI_EXPERIMENT_GUIDE.md)를 참고하세요.

기존 로그의 무결성, 최초·최신 시도, 정확도·일관성·Validator·경로·지연·호출 수와
기능 단위 짝지은 bootstrap을 분석하는 실행기를 추가했습니다. 분석은 모델을 호출하지 않습니다.

```bash
python scripts/evaluate_experiments.py --config configs/evaluation.yaml --analysis-id evaluation-user-v1
python scripts/run_improvement_evaluation.py --config configs/improvement.yaml --dry-run
```

산출물·필드 매핑·실제 실행·새 미공개 문항 준비·중단 및 재개는
[EVALUATION_GUIDE.md](EVALUATION_GUIDE.md)를 참고하세요. 실제 모델 smoke는
`--smoke --execute`를 명시해야 시작합니다. 새 후보 90문항을 기본 설정에 연결했으며,
문항별 기대값·Oracle·Python 도구 90건의 대조 검증을 마쳤습니다.
사람 검토는 대기 상태여서 일반 `--execute` 확정 평가는 차단됩니다.
`--exploratory --execute`로 검토 상태를 유지한 전체 탐색 실행이 가능합니다.
[새 문항과 검토 절차](NEW_CASES_REVIEW.md)를 참고하세요.
기존 입력의 개발용 설정은 `configs/improvement_development.yaml`로 보존했습니다.

이 패키지는 기존 코드의 rule-based Planner/Validator를 **실제 Local LLM 호출**로 교체하고, Oracle 사후 판정과 원시 로그를 분리한 연구용 코드입니다.

## Linux 실행

```bash
cd /home/onbranding/access/access/llm
# 압축파일을 이 위치에 풀고 폴더로 이동
cd llm_function_delegation_improved
python3 -m venv .venv
source .venv/bin/activate
python -m unittest discover -s tests -v
```

LM Studio 사용 시 `config/experiment.json`의 모델 ID를 실제 `/v1/models` 결과로 바꾸세요.

```bash
curl -s http://127.0.0.1:1234/v1/models
python main.py run --config config/experiment.json
python main.py analyze --config config/experiment.json --input results/raw/hybrid-pilot-004.jsonl
```

GGUF 직접 실행 시 `models` 항목에 `{"model":"local-gguf","provider":"llama_cpp","model_path":"/absolute/path/model.gguf","n_ctx":8192,"n_gpu_layers":0}`를 사용하고 `pip install llama-cpp-python`을 설치하세요. 같은 GGUF 모델은 호출 사이에 메모리에 유지합니다.

Qwen3-14B Q4_K_M GGUF 실험은 CPU 메모리 안정성을 위해 4K 컨텍스트, batch 128, 10스레드로 구성되어 있습니다.

```bash
python scripts/run_qwen3_14b_experiment.py --groups A --smoke --case C01
python scripts/run_qwen3_14b_experiment.py --groups A --smoke --case C01 --execute --run-suffix check-v1
```

메모리 사용량을 낮춘 Qwen3-8B Q4_K_M 실험은 다음 스크립트를 사용합니다. 14B 설정과 결과는 비교를 위해 그대로 유지됩니다.

동결 평가 데이터(`delegation_evaluation_v1`, 90문항)로 Qwen3-14B A~D를
실행하거나 재개하려면 다음 명령을 사용합니다. A/B는 각각 450건,
C/D는 Qwen2.5-3B와 양방향으로 각각 900건, 총 2,700건입니다.
C/D 실행 시 Ollama의 `qwen2.5:3b`가 필요합니다. CPU 설정은 컨텍스트
4,096, batch 128, 10스레드이며 다른 로컬 모델과의 동시 실행은 피하세요.

```bash
# 계획 확인: 모델을 로드하거나 추론하지 않음
python scripts/run_qwen3_14b_experiment.py --case-file cases/delegation_evaluation_v1.json --repeats 5 --run-suffix paper-eval-v1
# A~D 순차 실행 / 같은 명령으로 중단 후 재개
bash scripts/run_paper_evaluation.sh qwen14
```

`run_paper_evaluation.sh plan`, `status`, `all`에도 14B가 포함됩니다.
결과는 8B와 구분되는 `qwen3-14b-q4-k-m` 파일에 저장됩니다.

```bash
python scripts/run_qwen3_8b_experiment.py --groups A --smoke --case C01
python scripts/run_qwen3_8b_experiment.py --groups A --smoke --case C01 --execute --run-suffix check-v1
```

**중요**: 기존 20개 테스트의 실제 `test_cases.json`이 제공되지 않았습니다. 이 패키지의 테스트 입력은 재구성된 예시이며 **이전 1,800회 실험과 동일한 데이터로 간주할 수 없습니다**. 실제 본실험 전에 원래 입력과 정답 기준을 검증·고정하세요. 특히 C06의 단어 수/공백 제외 문자 수 정의를 확인해야 합니다.

**검증 범위**: Python 단위 테스트는 실행했지만, 사용자의 Linux Local LLM 모델에 대한 실추론은 이 환경에서 검증할 수 없습니다. 파일럿을 통과한 뒤 본실험 설정으로 변경하세요.

**실험 기록**: raw output, planner/executor/validator 단계별 지연, 독립 oracle_correct, 오류, 재시도 내역을 기록합니다. 실패한 실행도 기록하며 자동 재개 시 중복 실행을 건너뜁니다. 오류가 발생한 실행은 무단으로 제외하지 마세요.

**품질 게이트**: 기본 기준은 Oracle 정확도 0.85 이상, Validator 정확도 0.85 이상, Validator false-positive rate 0.10 이하, 오류율 0.05 이하, 반복 일관성 0.90 이상, 케이스별 최소 5회입니다. `analyze` 결과의 `quality_gate.passed`가 `true`일 때만 전체 실험으로 확대하세요. 실패 기록은 원시 JSONL에 보존되지만 기본 재개 동작에서는 다시 실행하며, 분석은 동일 실행 키의 최신 시도만 집계합니다.

**Hybrid 모드**: `execution_mode`가 `hybrid`이면 Local LLM은 허용된 함수 선택만 담당합니다. 인자는 선택된 Tool 스키마에 따라 payload에서 결정론적으로 바인딩하고, 실제 계산은 `src/tools.py`의 allowlist 함수가 수행합니다. 정확한 인자 집합과 실행 결과를 코드로 검증하며 기존 LLM-only 결과와 혼합하지 말고 별도 `run_id`로 비교하세요.

## 전체 하이브리드 본실험

기본 본실험은 20개 케이스를 90회씩 실행하여 총 1,800회입니다. 먼저 dry run으로 pilot 게이트, 모델, 실행 수, 출력 경로를 확인하세요.

```bash
python scripts/run_full_experiment.py
python scripts/run_full_experiment.py --execute
```

스크립트는 `hybrid-pilot-004.jsonl`의 품질 게이트가 통과한 경우에만 실행하며, 중단 후 같은 명령을 다시 실행하면 성공 기록은 건너뛰고 실패 기록만 재시도합니다. 새 본실험을 시작할 때는 `config/full_experiment.json`의 `run_id`를 새 값으로 변경하세요.

본실험 게이트 통과 후 정상 결과를 자료형별로 변조한 negative control을 자동 생성하고 Validator가 전부 거부하는지 검사합니다. 기존 본실험에 대해서만 다시 검사하려면 다음을 실행하세요.

```bash
python scripts/run_negative_controls.py
```

## A–D 비교 실험

- A: 단일 모델의 Planner → Executor → Validator
- B: Router LLM → Python Tool → deterministic Validator
- C: Router LLM → 별도 Executor LLM → Validator
- D: Router LLM이 Python Tool 또는 별도 Executor LLM을 선택

D는 두 실행 분기를 모두 측정하기 위해 `adaptive_disabled_tools`에 지정된 작업을 LLM fallback으로 보냅니다. 이 정책은 모든 그룹의 입력 케이스와 실행 수는 동일하게 유지하면서 Tool 경로와 LLM 경로를 함께 검증합니다.

실행 전 C/D 설정의 `REPLACE_WITH_EXECUTOR_MODEL`을 실제 설치된 두 번째 Ollama 모델 ID로 변경하세요. dry run은 각 그룹의 모델, 케이스, 반복 수와 차단 사유를 출력합니다.

```bash
python scripts/run_experiment_matrix.py
python scripts/run_experiment_matrix.py --groups A B
python scripts/run_experiment_matrix.py --groups A B C D --secondary-model ACTUAL_MODEL_ID
python scripts/run_experiment_matrix.py --groups A B C D --secondary-model ACTUAL_MODEL_ID --smoke --execute
python scripts/run_experiment_matrix.py --groups A B C D --secondary-model ACTUAL_MODEL_ID --execute
```

`--secondary-model`을 지정하면 A/B는 각 모델을 독립 실행하고, C/D는 Router와 Executor 방향을 서로 바꾼 두 프로필을 실행합니다. 따라서 모든 실험군은 20개 케이스 × 90회 × 2개 프로필 = 3,600회로 균형을 이룹니다. A–D 결과는 서로 다른 `run_id`와 JSONL 파일에 저장되며, 실행 전 Ollama 설치 모델을 검사합니다.

**논문 서술**: 동일한 모델이 세 역할을 수행한다면 `three role-based LLM calls`라고 기술하고, 서로 다른 모델을 쓰는 multi-model 구조로 오인시키지 마세요.

## Gemini 3.5 Flash-Lite 비교

Gemini API 키는 설정 파일에 저장하지 말고 `GOOGLE_API_KEY` 또는 `GEMINI_API_KEY` 환경변수로 전달하세요. 먼저 dry run과 smoke test를 수행합니다.

안정적인 무료 등급 실행을 위해 Gemini 요청은 분당 10회, 기본 6초 간격으로 실행됩니다. HTTP 429의 `retryDelay`와 일시적인 HTTP 503은 자동 재시도합니다.

```bash
python scripts/run_gemini_experiment.py
python scripts/run_gemini_experiment.py --smoke --execute
python scripts/run_gemini_experiment.py --repeats 5 --execute
```

분당 10회 제한을 적용한 A~D 전체 실험은 다음 스크립트로 순차 실행합니다. 같은 suffix로 다시 실행하면 완료된 항목은 건너뛰고 실패한 항목을 재시도합니다.

```bash
scripts/run_gemini_full_experiment.sh full-rpm10-v1 5
```

A/B는 Gemini 단독 프로필이며, C/D는 `Gemini → Qwen`과 `Qwen → Gemini` 두 방향을 별도로 측정합니다. 무료 API 할당량을 확인한 뒤 반복 수를 늘리세요.
