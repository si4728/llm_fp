# 추가 실험 확정안

기존 실험의 정답률을 반복 측정하는 대신 **의미 판단과 프로그램 검사 각각의 역할·효과·한계**를 검증한다.

1. 명세 공개 × 입력 필터의 2×2 구성요소 비교: Router-only 720건.
2. 동일 입력의 함수 간 구분과 문구 민감도 비교: Router-only 1,440건.
3. 정보 부족과 사용 가능한 도구 부재의 처리: Router-only 480건.
4. 새 payload 34문항 재검증: 전체 파이프라인 680건. 유한 영역 불리언 40건은 별도 대조군.
5. 실행 후 오류와 검사기의 오승인 검증: 오프라인 출력 고장 11종·호출 고장 3종, 모델 호출 0회.

외부 모델은 OpenAI를 유지한다. Router는 OpenAI/Qwen을 비교하고, 재검증의 LLM Executor·Validator는 OpenAI로 고정한다. 기존 부모 실험이 완료되기 전에는 새 모델 실험을 시작하지 않는다. 새로운 실제 모델 호출·예약 실행은 수행하지 않았다.

상세 정의·조건·분모·통계·결과 위치·검증 한계와 실행 명령은 [실행 안내](next_trials/delegation_research_v2/README.md)에 정리했다. 실제 실행 진입점은 [run_research_suite.sh](next_trials/delegation_research_v2/run_research_suite.sh)이다.

```bash
bash next_trials/delegation_research_v2/run_research_suite.sh plan
```

AI 자체 검토 결과이며 독립 인간 검토로 표시하지 않는다. 오프라인 검증과 기존 회귀를 포함한 39개 테스트가 통과했다.
