# Brier

국내 주식의 다음 거래일 상승 확률을 예측하고, 시점 누수 없이 검증한 결과를 보여주는 대시보드다. 백엔드는 Python·uv·FastAPI·PostgreSQL·Alembic, 모델은 기준 모델·로지스틱 회귀·LightGBM, 화면은 React·TypeScript·Vite를 사용한다.

- 작업을 시작하기 전에 [작업 목록](docs/tasks.md)에서 해당 작업의 완료 기준을 확인한다. 제품 범위와 세부 설계는 [프로젝트 명세](docs/project-spec.md)에서 찾는다.
- 예측 라벨, 데이터 도착 시각, 평가 표본의 정의는 [예측 타임라인](docs/prediction-timeline.md)을 따른다. 정의를 바꿀 때는 문서와 검증 테스트를 함께 갱신한다.
- 대시보드는 선택된 평가 실행과 필터에 해당하는 API 지표를 표시한다. 미확정 라벨은 집계에서 제외하고 모델 간 비교에는 공통 표본을 사용한다.
- 공개 데모는 합성 데이터로 수집부터 평가까지 실행해 만들고, 화면에 출처를 표시한다.
- 작업 후 `./scripts/verify.sh quick`을 실행한다. 모델 비교 화면, API 계약, 마이그레이션, 합성 배치를 바꿨거나 배포를 검증할 때는 `./scripts/verify.sh full`을 실행한다.
- 실행한 검증 명령, 결과, 미검증 항목을 작업 목록과 최종 보고에 남긴다. 실패하면 재현 명령과 로그 경로를 기록하고 수정 후 다시 실행한다.

Claude Code 명령은 `/implement-task [작업 ID]`와 `/verify-release`다.
