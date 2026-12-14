# Gemma 모델을 config로 실행하기

저장소 루트에서 실행합니다. 모델은 GitHub에 올리지 않고 서버의
`./model/gemma-4-E4B-it-GGUF/` 아래에 둡니다.

1. `find ./model -type f -name '*.gguf'`로 실제 파일명을 확인합니다.
2. `config/gemma_gpu_smoke.json`의 `model_path`에 실제 GGUF 파일 경로를 적습니다.
   `REPLACE_WITH_MODEL_FILENAME.gguf`는 반드시 바꿔야 합니다.
3. CUDA 지원 llama-cpp-python을 설치한 가상환경에서 아래 명령을 실행합니다.

```bash
python main.py run --config config/gemma_gpu_smoke.json
```

환경변수 export는 필요하지 않습니다. B 그룹 C01을 1회 실행하는 smoke 설정이며,
5회 반복 품질 기준을 충족하는 본실험으로 간주하지 않습니다.
Gemma 지원 여부는 설치한 llama.cpp/llama-cpp-python 버전에 따라 확인해야 합니다.
모델 경로는 현재 작업 디렉터리 기준이고 GPU 전체 레이어 사용은 `n_gpu_layers: -1`입니다.
실제 GPU 추론은 대상 서버에서 확인해야 합니다.

---

아래는 Qwen3-14B를 사용하는 경우의 별도 이전 안내입니다.

# 외부 NVIDIA GPU 서버로 이전하기

GitHub 대상: https://github.com/si4728/llm_fp
원본 코드(src, scripts, tests, llm_fp, next_trials), 설정과 케이스를 함께 보존합니다.
모델 가중치, 비밀키, 캐시, 생성 로그는 업로드하지 않습니다. 기존 결과 파일이 필요한
분석·재개·동결 실험은 해당 결과를 별도로 옮겨야 합니다. 새 GPU 실행은 새 suffix를 사용하세요.

## 1. 내 컴퓨터에서 SSH 접속

아래 USER, GPU_HOST, PORT, 키 경로를 서버 제공 정보로 바꾸세요.

```bash
ssh -i ~/.ssh/gpu_server_key -p PORT USER@GPU_HOST
```

## 2. 서버 준비 (Ubuntu, NVIDIA)

```bash
nvidia-smi
nvcc --version
sudo apt-get update
sudo apt-get install -y git python3-venv python3-dev build-essential cmake curl util-linux tmux
```

NVIDIA 드라이버와 CUDA Toolkit(nvcc)이 필요합니다. nvcc가 없다면 서버 관리자의
GPU/CUDA 이미지 또는 설치 안내를 따르세요. nvidia-smi의 CUDA 표시는 Toolkit 설치 확인이 아닙니다.
디스크에는 모델 약 9GB 외에 빌드·캐시·로그 공간을 확보하세요. GPU 메모리는 모델과
컨텍스트에 따라 달라지므로 아래 smoke로 확인하세요.

## 3. GitHub 코드 받기

```bash
git clone https://github.com/si4728/llm_fp.git
cd llm_fp
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
CMAKE_ARGS="-DGGML_CUDA=on" python -m pip install --no-cache-dir --no-binary=llama-cpp-python llama-cpp-python
```

비공개 저장소는 GitHub 인증이 필요합니다. 서버의 GitHub CLI로 `gh auth login` 후
`gh auth setup-git`을 실행하거나 저장소 읽기 권한이 있는 SSH 키를 등록하세요.
토큰을 clone URL에 직접 적지 마세요.
CUDA 빌드 방법 출처: https://github.com/abetlen/llama-cpp-python
성공한 환경은 `python -m pip freeze > requirements-server.lock.txt`로 기록하세요.

## 4. 모델은 서버에서 별도 다운로드

```bash
bash scripts/download_qwen3_14b.sh "$HOME/models"
export MODEL_PATH="$HOME/models/Qwen3-14B-Q4_K_M.gguf"
```

기존 다운로드 스크립트는 SHA256을 확인하고 중단된 다운로드를 재개합니다.
기존 모델을 복사하려면 내 컴퓨터에서 다음을 실행하고 서버에서 다운로드 스크립트로 검증하세요.

```bash
scp -i ~/.ssh/gpu_server_key -P PORT /LOCAL/PATH/Qwen3-14B-Q4_K_M.gguf USER@GPU_HOST:~/models/
```

서버의 ~/models 디렉터리를 먼저 만들어야 합니다.

## 5. 테스트와 실행 계획

```bash
python -m unittest discover -s tests -v
python -c 'from llama_cpp import llama_cpp; print("GPU offload:", bool(llama_cpp.llama_supports_gpu_offload()))'
python scripts/run_qwen3_14b_experiment.py --groups A B --model-path "$MODEL_PATH" --n-gpu-layers -1 --smoke --case C01 --run-suffix gpu-check-v1
```

GPU offload가 True인지 확인하세요. 계획 출력에서 모델 경로와 n_gpu_layers=-1을 확인합니다.
계획 확인도 모델 파일이 있어야 하며 추론은 하지 않습니다.

## 6. GPU 실제 smoke 실행

```bash
python scripts/run_qwen3_14b_experiment.py --groups A B --model-path "$MODEL_PATH" --n-gpu-layers -1 --smoke --case C01 --run-suffix gpu-check-v1 --execute
```

다른 SSH 터미널에서 `watch -n 1 nvidia-smi`로 GPU 메모리와 사용률을 확인하세요.
JSONL 결과 및 오류는 results/raw에 기록됩니다. GPU 메모리가 부족하면
`--n-gpu-layers 20`처럼 일부 레이어만 GPU에 올리세요.

## 7. SSH가 끊겨도 계속 실행

```bash
tmux new -s llm-exp
source .venv/bin/activate
export MODEL_PATH="$HOME/models/Qwen3-14B-Q4_K_M.gguf"
python scripts/run_qwen3_14b_experiment.py --groups A B --model-path "$MODEL_PATH" --n-gpu-layers -1 --case-file cases/delegation_evaluation_v1.json --repeats 5 --run-suffix gpu-eval-v1 --execute
```

smoke 결과와 품질을 확인한 후 실행하세요. Ctrl+b 다음 d로 분리하고
`tmux attach -t llm-exp`로 복귀합니다. 같은 명령·suffix로 재실행하면 성공한 항목을
건너뛰며 실패한 항목은 재시도합니다. 새 실험에는 새 suffix를 사용하세요.

## 8. C/D 전체 비교 (추가 모델 필요)

C/D는 Ollama의 qwen2.5:3b 모델과 로컬 Ollama 서비스가 추가로 필요합니다.
서버 운영 방식에 맞게 Ollama를 설치하고 `ollama pull qwen2.5:3b`를 실행한 뒤
위 명령의 `--groups A B`를 `--groups A B C D`로 바꾸세요.
두 모델을 함께 사용하는 데 필요한 GPU 메모리도 확인해야 합니다.
외부 API를 쓰는 다른 실행 경로와 동결 연구 실험은 각 기존 README/가이드를 따르세요.
이번 절차는 루트 scripts/run_qwen3_14b_experiment.py 경로입니다.

## 9. 결과 가져오기 및 코드 갱신

내 컴퓨터에서:

```bash
scp -i ~/.ssh/gpu_server_key -P PORT -r USER@GPU_HOST:~/llm_fp/results/raw ./gpu-results
```

서버에서 실험을 멈춘 후 `git pull --ff-only`로 갱신하세요. 다른 디렉터리에 clone했다면
결과 복사 경로를 수정하세요. 모델과 결과는 GitHub에 포함되지 않습니다.
