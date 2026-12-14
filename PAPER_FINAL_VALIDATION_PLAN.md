# 논문 최종 검증 작업 계획

2026-11-22 KST 운영 방침: **외부 고속 LLM은 OpenAI API gpt-6-luna를 계속 사용한다. Groq는 참고 자료로만 보존한다.** 이전 Groq 중심 계획은 [이력 문서](PAPER_FINAL_VALIDATION_PLAN_GROQ_REFERENCE.md)로 보관했다. 현재 실행 절차는 [OpenAI 실행 안내](PAPER_FINAL_RUN_GUIDE.md)를 따른다.

사용자가 후속으로 AI 자체검토와 진행을 요청했다. 이에 현재 경로는 **AI 자체검토 자료를 사용하는 탐색 실험**이다. 아래 사람 검토 완료 기준은 향후 독립 사람 평가를 위한 조건으로 남기며 현재 실행의 선행 조건으로 요구하지 않는다. [AI 자체검토 결과](results/paper_preparation/openai_v3_ai_self_review/review.md)·별도 동결 설정을 사용하고 원래 검토표에 사람 서명을 대신 작성하지 않는다.

| 우선 작업 | 현재 상태 | 완료 기준 |
| --- | --- | --- |
| 문항·Oracle 검토 | v3 90문항 후보와 검토표 준비, 사람 검토 대기 | 규칙·기대값·자료형·상태·허용 함수/인자를 사람이 확인하고 이름·일시 기록 |
| 새 평가 입력 동결 | 자동 Oracle·도구 대조 90/90, 최종 동결 대기 | 검토·노출·payload 재사용 결정을 확정하고 데이터·설정·코드 해시 동결 |
| OpenAI 기반 최종 비교 | 전용 설정·실행기 준비, 실제 호출 전 | 같은 데이터·모델·역할·도구·샘플링에서 형식 시도 1회/최대 2회 비교 |
| 동일 분모 효과 분석 | 기존 탐색 결과 재분석 완료, 새 분석기 연결 | 정확도 차이와 구간을 동일 키 집합에서 계산하고 예정/실제/공통 분모 구분 |
| 누락 문항 처리 | OpenAI 7문항 결정표 준비, 사람 판단 대기 | 이전 거절 사유·입력·적용 공급자·범위를 기록하고 자동 재전송 방지 |

## 고정할 실험 범위

새 v3 후보 90문항 × 5반복 × A/B 각 1프로필·C/D 각 2프로필 × 2조건 = 5,400개 예정 결과다. HTTP 호출 수와는 다르다. A는 같은 OpenAI 모델의 역할 분리, B는 함수 선택과 Python 도구, C는 OpenAI↔Qwen 위임, D는 도구/LLM 적응형 경로다. 코드 생성 실험과 혼동하지 않는다. Validator는 Planner/Router와 같은 모델이고 C/D의 방향 차이를 Executor 하나의 인과 효과로 해석하지 않는다.

OpenAI는 기존 Responses API·gpt-6-luna·reasoning none·temperature 0·strict JSON Schema를 유지한다. Groq의 고정 4초 대기를 적용하지 않는다. 로컬 Qwen2.5:3b의 digest·버전·양자화·컨텍스트와 장비 정보를 기록한다. 두 조건의 공통 구현은 같고 형식 시도 예산만 달라진다. 순서 seed와 먼저 실행하는 조건을 균형 배정하며 중단·재개·실패 추가 시도는 로그로 보존한다.

## 검토 자료와 해석 범위

- [v3 문항 검토표](cases/delegation_evaluation_v3.review.csv), [기대값](cases/delegation_evaluation_v3.answers.json), [함수/인자 명세 후보](configs/delegation_spec_v3.json).
- [v3 후보 manifest](cases/delegation_evaluation_v3.manifest.json): 기존 요청+payload 중복 0건, payload 재사용 11건을 명시한다. 유한 불리언 공간과 경계값 때문에 모든 payload의 신규성을 주장하지 않는다. 해당 유지 사유는 실제 검토자가 기록한다.
- [OpenAI 이전 거절 처리표](results/paper_preparation/openai_prior_rejection_decisions_v3.csv): N2의 과거 7문항을 자동 재전송하거나 이름만 바꾸어 재실행하지 않는다. 새 v3의 입력은 별도 문항으로 검토한다.
- [기존 동일 분모 분석](results/evaluation/matched-denominators-2026-11-22/report.md): 조건별 2,490건에서 +0.843%p, 기능 묶음 bootstrap 95% 구간 [−0.159,+1.905]%p. 개선 효과를 확정하지 않는다.

기존 개발 문항으로 연결을 점검하고 새 입력을 프롬프트 조정에 사용하지 않는다. 동결 후 결과를 보고 수정하면 새 독립 평가 버전이 필요하다. 자동 일치나 AI 검토를 사람 검토로 표시하지 않는다. 예정 전체 결과와 실제 시도 공통 집합의 효과를 별도 보고하며 미호출을 성공으로 처리하지 않는다. 같은 문항 반복과 프로필을 독립 문항처럼 재표집하지 않는다.

## 현재 남은 단계

1. 실제 검토자가 v3의 문항·Oracle·자료형·상태·함수 명세와 재사용 근거를 검토·기록한다.
2. 이전 OpenAI 거절 7문항의 처리 사유와 범위를 기록한다.
3. 기존 OPENAI_API_KEY를 사용하는 환경 metadata 점검과 기존 개발 문항 smoke를 수행한다.
4. 검토 후 별도 OpenAI 동결 파일을 만들고 본실험을 실행한다.
5. 실행 흐름표, 정확도 차이·구간, 지연, 검증기 혼동행렬, 형식 회복·의미 오답, 원시 로그 provenance를 논문 자료로 정리한다.

이번 변경에서는 새 모델 호출을 하지 않았으며 기존 OpenAI와 Groq 실행 결과를 보존했다.
