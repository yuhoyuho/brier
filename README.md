# Brier

국내 주식의 **다음 거래일 상승 확률**을 예측하고, **시점 누수 없이** 검증한 결과를 보여주는 대시보드입니다. 기준 모델·로지스틱 회귀·LightGBM을 같은 평가 행(공통 표본)의 Brier score로 비교합니다.

> 공개 데모와 저장소의 모든 시세는 **합성 데이터**입니다. 실제 종목·시세가 아니며 투자 권유가 아닙니다. 실제 시세(금융위원회 주식시세정보)는 사용자 키로 로컬에서만 수집합니다(공공누리 제4유형, 제3자 재배포 금지).

![모델 비교 화면](docs/images/dashboard.png)

| 월별 예측 내역 | 종목별 예측 상세 |
|---|---|
| ![월 상세](docs/images/month-detail.png) | ![종목 상세](docs/images/ticker.png) |

## 무엇을 검증하나

- **예측 시점**: 거래일 D 16:00 KST에 그 시각까지 공개·적재된 일봉만으로 예측합니다. 라벨은 `close(next(D)) > close(prev(D))`입니다. 정의는 [예측 타임라인](docs/prediction-timeline.md)에 있습니다.
- **워크포워드**: 매월 첫 예측일 16:00에 재학습하고, 그 시각에 확정된 라벨만 학습·보정에 씁니다(보정 60거래일, purge 2일). 튜닝 구간과 최종 평가 구간을 나눕니다.
- **공통 표본**: 실행에 등록된 모든 모델의 예측이 있고 컷오프 전에 확정된 행만 비교합니다. 미확정 라벨은 집계에서 빠지고 화면에 `미확정`으로 표시됩니다.
- **재현성**: 실행 ID는 설정·데이터(컷오프에 알려진 라벨 포함)·코드 해시에서 결정됩니다. 같은 입력으로 다시 돌리면 같은 실행을 재사용합니다.

## 분석

- [기준 모델에 진 달: SYN001 · 로지스틱 회귀 · 2024-05](docs/analysis/2024-05-syn001-logreg.md) — 18/20일 상승한 달에 로지스틱 회귀가 평균 0.45를 내 기준 모델보다 Brier가 0.069 나빴습니다. 전체 421행에서는 두 학습 모델 모두 기준 모델과 구별되지 않습니다(합성 수익률은 서로 독립이라 예측할 정보가 없음).

## 빠른 시작 (합성 데이터, 키 불필요)

필요: Python 3.12 + [uv](https://docs.astral.sh/uv/), Node.js 24, Docker. macOS에서 LightGBM을 쓰려면 `brew install libomp`.

```bash
# 전체 검증: 임시 PostgreSQL 16, 마이그레이션, 합성 배치 2회 재현 비교, API 계약 pytest, Playwright
./scripts/verify.sh full

# 빠른 검증: DB 없는 pytest, 타입 검사, Vitest
./scripts/verify.sh quick
```

로컬에서 화면을 직접 띄우려면:

```bash
docker run -d --name brier-dev-pg -e POSTGRES_USER=dev -e POSTGRES_PASSWORD=dev -e POSTGRES_DB=brier_dev -p 55432:5432 postgres:16-alpine
export DATABASE_URL=postgresql+psycopg://dev:dev@127.0.0.1:55432/brier_dev DATASET=synthetic
(cd backend && uv sync) && ./scripts/demo-batch.sh       # 마이그레이션 → 합성 생성 → 적재 → 라벨 → 3모델 백테스트
(cd backend && uv run --no-sync uvicorn brier.api.main:app --port 8000) &
(cd frontend && npm ci && npm run dev)                   # http://localhost:5173
```

## 공개 데모 배포 (단일 호스트, Docker Compose)

```bash
git status --short                                       # 깨끗한 커밋에서 빌드
BRIER_CODE_SHA=$(git rev-parse HEAD) POSTGRES_PASSWORD=<비밀번호> BRIER_SITE=<도메인 또는 :80> \
  docker compose -f docker-compose.prod.yml up -d --build
```

- `demo-batch`가 합성 실행을 만들고 끝나면 `api`(FastAPI)와 `web`(Caddy: 정적 파일 + `/api` 프록시, 도메인이면 자동 HTTPS)이 뜹니다.
- 공개 프로필(`PUBLIC_DEMO=1`)에서는 API가 `DATASET=synthetic`이 아니면 기동을 거부하고, FSC 명령은 실행되지 않으며, 깨끗한 커밋이 아닌 코드로 만든 실행은 공개하지 않습니다.

## 실제 시세 백필 (로컬 전용)

[공공데이터포털 금융위원회_주식시세정보](https://www.data.go.kr/data/15094808/openapi.do) 활용신청 후 디코딩 키를 `.env`에 넣습니다. 키와 받은 데이터(`data/real/`)는 커밋되지 않습니다.

```bash
cp .env.example .env    # FSC_API_KEY=..., DATASET=fsc, PUBLIC_DEMO=0
cd backend
uv run --env-file ../.env --no-sync brier fsc probe --ticker 005930 --from 2024-01-02 --to 2024-01-31
uv run --env-file ../.env --no-sync brier ingest --source fsc --ticker 005930 --from 2024-01-02 --to 2024-01-31
```

백필한 봉은 실제 공개 시각을 알 수 없으므로 `rule_assumed`(다음 거래일 13:00 KST)로 기록됩니다. 실호출로 확인할 항목은 [검증 로그](docs/verification-log.md)에 있습니다.

## 구성

| 영역 | 기술 |
|---|---|
| 백엔드 | Python 3.12, uv, FastAPI, PostgreSQL 16, Alembic, Typer CLI |
| 모델 | 기준 모델(최근 60거래일 상승 비율), 로지스틱 회귀(scikit-learn), LightGBM, Platt 보정 |
| 화면 | React, TypeScript, Vite, ECharts |
| 검증 | pytest, Vitest, Playwright, GitHub Actions(`Verify`) |

문서: [작업과 완료 조건](docs/tasks.md) · [프로젝트 명세](docs/project-spec.md) · [예측 타임라인](docs/prediction-timeline.md) · [개발 기획서](docs/development-plan.md) · [검증 로그](docs/verification-log.md)
