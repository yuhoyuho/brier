---
paths:
  - "backend/src/brier/api/**/*"
  - "backend/src/brier/validation/metrics.py"
  - "backend/src/brier/db/**/*"
  - "backend/alembic/**/*"
  - "backend/tests/test_evaluation_api.py"
  - "frontend/src/api/**/*"
---

# FastAPI 응답 계약

- `/api/v1` 계약은 `docs/project-spec.md`와 `docs/development-plan.md` §6을 따른다. 응답 스키마를 바꾸면 OpenAPI, 프론트 타입, 계약 테스트를 함께 갱신한다.
- 지표에는 실행 ID, 요청·적용 필터, 컷오프, 평가 정의, 공통 표본 수와 제외 사유별 개수를 포함한다. 모델 필터는 표시할 열을 선택한다. 평가 실행에 정의된 모델들의 공통 표본을 유지한다.
- 원본 평가 행에서 Brier와 표본 수를 집계한다. 빈 결과는 200, 빈 그룹 배열, `n_eligible: 0`으로 응답한다. 오류는 `application/problem+json` 계약을 따른다.
- 시각은 오프셋 있는 ISO 8601로, 날짜는 `YYYY-MM-DD`로 보낸다. 컷오프에 미확정인 예측을 이력에 남기고 라벨 상태를 표시한다.
- 집계 테스트는 손계산한 상수를 DB를 사용하는 실제 API 응답과 비교한다.
