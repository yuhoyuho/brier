# 작업과 완료 조건

작업 하나를 `/implement-task [ID]`로 시작한다. 작업 전에 완료 조건을 읽고, 끝날 때 명령·결과·로그·미검증 항목을 기록한다.

| ID | 작업 | 선행 | 상태 |
|---|---|---|---|
| H00 | Claude Code 하네스와 인수 테스트 계약 | — | 완료 |
| P01 | 예측 계약과 시점 검증 | H00 | 완료 |
| P02 | 합성 기준 모델에서 첫 화면까지 | P01 | 완료 |
| P03 | 세 모델 비교와 월·종목 상세 | P02 | 완료 |
| P04 | 시세 백필과 포트폴리오 데모 | P03 | 진행 중 |

## P01 예측 계약과 시점 검증

- [x] [예측 타임라인](prediction-timeline.md)의 라벨 식, 기준 가격, 거래일 및 갱신 가정을 운영 코드와 캘린더에 반영한다.
- [x] Python 3.12·uv 백엔드와 Node.js 24·npm 프론트 스캐폴딩, 잠금 파일, pytest와 Vitest 진입점을 만든다.
- [x] `test_point_in_time.py`로 13:00에는 목요일 일봉, 13:10부터 금요일 일봉을 쓰는지 확인한다. 추정 백필의 컷오프와 운영 예측의 기본 16:00도 검증한다.
- [x] `test_walk_forward.py`로 목표일이 지났어도 도착·확정이 컷오프보다 늦은 관측 라벨이 학습에서 제외되는지 확인한다. fit과 보정이 실제로 같은 시점 제약을 적용하는지 테스트한다.
- [x] FSC의 공개 문서와 백테스트 가정을 타임라인에 유지한다. 인증이 필요한 확인 항목은 P04에서 닫는다. `quick`을 통과한다.

## P02 합성 기준 모델에서 첫 화면까지

- [x] 빈 PostgreSQL에서 Alembic 마이그레이션, 합성 데이터 생성·수집, 라벨링, 기준 모델 백테스트가 실 CLI로 실행된다.
- [x] 같은 합성 배치를 두 번 실행해서 실행 ID, 예측 키·확률, 평가 키·라벨, Brier와 n이 바뀌지 않는다. 중복 키가 생기면 검증에 실패한다.
- [x] FastAPI 지표 응답이 고정 픽스처의 전체 `0.3375 (n=4)`, 1월 `0.25 (n=1)`, 2월 `0.3666666667 (n=3)`과 일치한다. 평가 컷오프에 미확정인 행은 집계에서 제외하고 예측 이력에는 남긴다.
- [x] 브라우저 카드·표가 합성 배치의 API 값 및 손계산 실행의 `0.3375 (n=4)`를 각각 표시한다. 화면에 합성 데이터 출처가 보인다. `baseline` 프로필로 `full`을 통과한다.

## P03 세 모델 비교와 월·종목 상세

- [x] 로지스틱 회귀와 LightGBM 워크포워드·보정을 추가한다. 한 모델이 빠진 행은 공통 표본에서 빠지고 응답이 각 그룹의 실제 n을 표시한다. 모델 열만 바꿔도 표본이 유지되고 기간·종목 필터는 표본을 좁힌다.
- [x] 1행·2행인 서로 다른 두 월의 손계산 점수 및 전체·필터 점수를 pytest로 검증한다.
- [x] Playwright로 모델·종목을 바꿔 같은 실행·필터의 API와 카드·표·차트를 비교한다. 기준 모델에 진 월의 실제 차트 점을 클릭해 해당 월의 예측 내역과 요약을 확인한다. 종목 이력에서 미확정 표시를 확인한다.
- [x] `scripts/verify-profile`을 `comparison`으로 올리고 로컬과 수동 GitHub Actions에서 `full`을 통과한다. PR에서 자동화할 때 저장소 Actions 변수 `BRIER_FULL_CI=1`을 설정한다. PR에서는 `comparison`을 강제한다.

## P04 시세 백필과 포트폴리오 데모

- [ ] 사용자 키가 있는 로컬 환경에서 FSC 1종목·1개월을 백필하고 재실행한다. 관측 사실과 미확인 항목은 `docs/verification-log.md` 및 예측 타임라인에 기록한다. 키와 실데이터는 로컬에 둔다.
- [ ] 키 없는 합성 데모에서 전체 배치가 재현되고, 공개 설정이 실제 데이터셋의 기동을 거부하는지 확인한다. 공개 URL에서도 합성 출처와 주요 경로를 확인한다.
- [ ] README에 재현 명령, 화면 데모, 기준 모델에 진 실제 합성 실행의 분석 링크를 기록한다. `/verify-release`에서 `comparison` 프로필의 `full`과 미검증 항목을 기록한다.

## 검증 명령

| 명령 | 검사 |
|---|---|
| `./scripts/verify.sh quick` | 잠긴 의존성 설치, DB 없이 실행하는 pytest, 프론트 타입 검사와 Vitest |
| `./scripts/verify.sh full` | quick 검사, 격리된 PostgreSQL 16 마이그레이션, 합성 배치 2회와 스냅샷 비교, PostgreSQL을 사용하는 FastAPI pytest, 실제 서버와 Chromium Playwright |

검증 로그는 `artifacts/verify/<mode>.<실행 ID>/`에 기록된다. `baseline`은 첫 화면까지 검증하며 pytest의 `comparison` 마커와 Playwright의 `@comparison` 태그를 제외한다. `comparison`은 두 검사까지 모두 실행한다. Playwright 보고서·트레이스는 해당 실행 폴더에 저장된다. 애플리케이션이 없는 초기 체크아웃에서는 전제 조건 검사에서 종료한다.

## 테스트 연결 계약

### P01

- 백엔드 프로젝트는 `backend/`의 `pyproject.toml`과 `uv.lock`을 사용한다. 앱 모듈은 `backend/src/brier`에 둔다. 프론트는 `frontend/`의 npm 잠금 파일과 `typecheck`, `test:unit`, `dev` 스크립트를 사용한다. `test:unit`은 Vitest의 단발 실행이다.
- `brier.features.select_base_bar(bars, *, prediction_at)`를 실제 피처·기준일 산출 경로에 연결한다. 단일 종목의 행을 받아 해당 컷오프에 사용 가능한 최신 행 또는 `None`을 반환한다. 필드는 `test_point_in_time.py` 픽스처를 따른다.
- `brier.validation.walkforward.select_training_rows(rows, *, fit_at)`를 실제 fit 후보 선택에 연결한다. 라벨 상태와 컷오프로 거른 행을 반환한다. 필드는 `test_walk_forward.py` 픽스처를 따른다. 앱에 행 타입이 생기면 테스트 준비 코드에서 그 타입으로 변환한다.

### P02

- `backend/alembic.ini`, `brier` CLI 진입점, `configs/validation/verify.yaml`을 제공한다. 검증 설정은 seed 42로 생성한 3종목에 대해 2023-01-02~2024-07-31 원천 범위와 2024-08-01 16:00 KST 컷오프를 사용한다. 테스트 설정에 최종 평가 기간과 한 개의 기준 모델을 등록한다.
- `DATABASE_URL`은 runner가 생성한 DB를 가리킨다. `DATASET=synthetic`, `BRIER_DATA_DIR`, `BRIER_ARTIFACT_DIR`로 배치와 API를 같은 실행에 묶는다. 데이터·산출물 경로는 실행마다 새로 만들어진다. `scripts/verify-replay.sql`은 마이그레이션으로 생성된 `runs`, `predictions`, `v_eval_rows`를 읽는다.
- `backend/tests/conftest.py`에 실제 FastAPI 앱을 마이그레이션된 PostgreSQL에 연결하는 `evaluation_client`와 `seed_evaluation(case, *, models, retain=False)` 픽스처를 붙인다. `seed_evaluation`은 고유한 합성 평가 실행, 종목, 라벨, 모델 예측을 저장하고 실행 ID를 반환한다. 데이터는 `fixtures/evaluation.json`을 사용한다. 시점이 생략된 확정 행은 평가 컷오프 전에 확정된 관측 행이고, `p`에 키가 없으면 해당 모델 예측 행을 만들지 않는다. 기본으로 테스트 뒤 생성한 행을 정리하고, `retain=True`인 손계산 실행은 같은 임시 DB의 브라우저 검증에 남긴다.
- `brier.api.main:app`은 `/api/v1/healthz`를 제공한다. Vite는 `BRIER_API_ORIGIN`으로 `/api`를 프록시한다. Playwright는 API와 Vite 서버를 로컬에서 기동하며, 기본 포트가 사용 중이면 `BRIER_VERIFY_API_PORT`, `BRIER_VERIFY_WEB_PORT`로 지정한다.
- 대시보드의 `runId` 쿼리로 합성 배치와 손계산 검증 실행을 각각 선택할 수 있다. 화면 URL은 모델·종목 선택을 `model`, `tickers`에 저장한다. `dataset-badge`, `model-card-<model>`, `model-row-<model>`과 카드·행 안의 `brier`, `sample-count` 테스트 ID를 사용한다. Brier 값은 소수점 넷째 자리까지 표시한다.

### P03

- 검증 설정은 세 모델과 충분한 최종 평가 표본을 포함한다. 합성 실행에는 `SYN001`의 기준 모델 대비 로지스틱 회귀가 진 월과 컷오프에 미확정인 이력이 있어야 한다. 고정 seed·합성 생성 규칙으로 이 사례를 재현한다.
- 모델·종목 선택은 `model-filter`, `ticker-filter` 테스트 ID를 사용한다. 월별 값은 `month-row-<YYYY-MM>-<model>` 내의 `brier`와 `sample-count`로 검증한다.
- `VITE_BRIER_E2E=1`일 때만 월별 ECharts 인스턴스를 `window.__brier_charts.monthly`에 노출한다. `monthly-chart` 컨테이너, 모델 키를 쓴 시리즈 ID와 `[월, 점수]` 데이터로 실제 클릭 위치를 구한다.
- 월 상세의 `month-summary` 내에 `brier`, `sample-count`를 두고, 종목 이력은 `prediction-row-<YYYY-MM-DD>`로 검증한다. 월 상세 응답은 `summary.brier`와 `summary.n`을 반환한다.

### P04

- `brier fsc probe`와 `brier ingest --source fsc --ticker`는 `DATASET=fsc`, `PUBLIC_DEMO=0`, `FSC_API_KEY`가 있을 때만 실행된다. 원문 페이지는 `data/real/fsc/<코드>/`에 저장하고 키는 오류 메시지에서 가린다. 수집기 단위 테스트는 네트워크 없이 `httpx.MockTransport`로 페이지네이션·재시도·오류 코드·접두 일치 제거·`rule_assumed` 시각을 검증한다.
- 공개 프로필은 `PUBLIC_DEMO=1`이다. API는 `DATASET=synthetic`이 아니면 기동하지 않고, 백테스트는 깨끗한 40자 커밋 SHA(컨테이너는 `BRIER_CODE_SHA`)에서만 실행을 만든다.
- `docker-compose.prod.yml`은 `db` → `demo-batch`(`scripts/demo-batch.sh`, `verify.sh full`과 같은 입력) → `api` → `web`(Caddy, `/api` 프록시와 SPA 경로 대체) 순서로 기동한다.

## 검증 기록

| 작업 | 명령 | 결과 / 로그 | 미검증 |
|---|---|---|---|
| H00 | `bash -n scripts/verify.sh`, YAML 검사, TypeScript `--noEmit`, pytest `--collect-only`, Playwright `--list` | 셸·설정·타입 검사 통과, pytest 10건과 Playwright 2건 수집 | 실제 제품과 브라우저를 사용한 인수 테스트 |
| H00 | `./scripts/verify.sh quick`, `./scripts/verify.sh full` | 앱 구성과 로컬 `uv`가 없어 전제 조건에서 종료. `artifacts/verify/quick.r7sNjZ/prerequisites.log`, `artifacts/verify/full.Onv5jz/prerequisites.log` | P01~P02에서 앱을 연결한 뒤 재실행 |
| H00 | 임시 CLI·프론트 진입점을 둔 작업 복제본에서 `./scripts/verify.sh full` | PostgreSQL 스냅샷 2회 일치 확인. 두 번째 예측값을 바꾸면 `replay` 단계에서 실패. 두 경우 모두 컨테이너 정리 확인 | 실제 배치 재현은 P02에서 검증 |
| P01 | `cd backend && uv run --no-sync pytest -m "not postgres and not comparison"` (구현 직후) | H00의 기존 시점 계약 테스트 8건 통과 확인 후 운영 16:00·지연 적재 생략·fit/보정 동일 컷오프·캘린더·라벨 테스트 추가 | — |
| P01 | `ecc:python-reviewer` 코드 리뷰 | `split_fit_calibration`이 이력이 짧을 때 음수 슬라이스로 보정·purge 창을 줄이는 버그 지적 → 시작 인덱스를 0으로 고정, 회귀 테스트 3건 추가 | 같은 거래일 정정 버전이 여러 개인 입력: `daily_prices`가 키당 1행(정정은 `daily_price_revisions`)이라는 P02 스키마 전제로 처리하지 않음 |
| P01 | `./scripts/verify.sh quick` | 통과. pytest 30건(2건 postgres 제외), typecheck, Vitest 5건. `artifacts/verify/quick.clQJED/` | KRX 휴장일 YAML의 공지 대조(특히 2026년), FSC 인증 실호출(P04) |
| P02 | 개발용 PostgreSQL 16 컨테이너에서 `alembic upgrade head` → `downgrade base` → `upgrade head`, 합성 배치 2회 + `verify-replay.sql` 비교, `pytest`(전체, comparison 포함) | 마이그레이션 왕복 성공. 스냅샷 동일(2회차 inserted=0·unchanged=1167, backtest `reused: true`). pytest 43건 통과, 3모델 픽스처 `test_common_sample_and_filtered_brier` 포함 | comparison 프로필 `full`은 P03(로지스틱·LightGBM 배치) 이후 |
| P02 | `ecc:fastapi-reviewer`, `ecc:database-reviewer` 코드 리뷰 | 반영: 실행 조회를 서비스 데이터셋으로 한정(픽스처는 `synthetic` 소속), 예상 밖 제외 사유·500도 problem+json, `from > to`는 422, `applied.tickers`에 실제 종목 목록, `latest`가 페이지와 무관, 점수 집계에 `run_models` 조인. 실행 식별에 컷오프에 알려진 라벨과 컷오프 시각 추가, dirty 트리는 diff·미추적 파일 해시를 접미사로 사용, 데이터셋별 advisory lock과 재사용 시 재공개, 예측→`tickers`·`runs(id, dataset)` 복합 FK, 확정 라벨이 종가와 일치하고 관측 라벨은 적재 시각을 갖는 CHECK, 모델 간 기준·목표일이 다르면 공통 표본에서 제외되는 뷰 그룹화, 같은 키의 원천 행 중복 시 수집 실패. 회귀 테스트 `test_api_guards.py` 5건 | `ingest_runs`는 재수집마다 감사 행을 남김(스냅샷 비교 대상 아님). 동시 수집 경합은 단일 배치 실행 전제로 다루지 않음 |
| P02 | `./scripts/verify.sh quick` | 통과. pytest 37건(6건 postgres 제외), typecheck, Vitest 8건. `artifacts/verify/quick.EZdwqD/` | — |
| P02 | `./scripts/verify.sh full` (baseline) | 통과. 마이그레이션, 합성 배치 2회 스냅샷 동일(예측 1081건, 평가 표본 421건, 기준 모델 Brier 0.257734, 실행 ID 2회 동일), API 계약 pytest 5건, Playwright 1건(배치 실행 카드·표와 손계산 실행 `0.3375 (n=4)`, `합성 데이터` 배지). `artifacts/verify/full.BKex8b/` | API 계약 로그의 경고 1건은 `fastapi.testclient`의 httpx 사용 중단 안내(제3자, 결과 무관). 실행 ID는 코드 상태(커밋·dirty 지문)에 따라 바뀜 |
| P03 | `cd backend && uv run --no-sync pytest tests/test_learned.py`, 임시 PostgreSQL에서 `pytest tests/test_evaluation_api.py -m postgres` | 학습 모델 7건(피처가 컷오프에 쓸 수 있는 봉만 사용, 재학습 시각에 알려진 라벨만 학습·보정, purge 경계, 학습 표본 부족 생략, 튜닝은 선택 시각에 알려진 라벨만 채점, 다른 목표일 라벨 미사용, LightGBM 결정성) 통과. 월 상세 API 요약이 2월 손계산 그룹(logreg 0.15625, 기준 0.145, n=2)과 일치 | — |
| P03 | `ecc:mle-reviewer`, `ecc:react-reviewer` 코드 리뷰 | 반영: 학습·튜닝 라벨을 (종목, 기준일, 목표일)로 매칭(라이브 관측 봉에서 기준일이 같고 목표일이 다른 라벨로 학습하는 결함, 회귀 테스트 추가). 월 상세의 정렬·제외 행 컨트롤과 제목을 로딩 상태 밖에 두어 포커스 유지, 페이지 오류 경계(헤더·합성 배지 유지), 화면 이동 시 스크롤·제목 포커스·문서 제목, 로딩 `role="status"`, URL의 종목 값이 목록에 없을 때도 선택 상자에 표시, 종목 경로 인코딩, `target`·`download` 링크는 라우터가 가로채지 않음 | 피처 창 안쪽 봉이 늦게 적재되면 이전 사용 가능 봉으로 창을 채움(시점 누수는 아님, 연속 거래일 요구는 후속). 기본 실행 ID를 URL에 기록하지 않음. 월 상세의 정렬·제외 행 상태는 URL 밖 |
| P03 | `./scripts/verify.sh quick` | 통과. pytest 44건(7건 postgres 제외), typecheck, Vitest 14건. `artifacts/verify/quick.PH7HaI/` | — |
| P03 | `./scripts/verify.sh full` (comparison) | 통과. 마이그레이션 0002, 3모델 합성 배치 2회 스냅샷 동일(예측 2395건·생략 935건, 2회차 `reused: true`), API 계약 pytest 7건, Playwright 2건(모델·종목 필터 → 카드·표·월 행과 API 일치, 기준 모델에 진 2024-02 차트 점 클릭 → 월 상세 요약 n·Brier 일치, SYN001 이력 `미확정`, 합성 배지). `artifacts/verify/full.kKBrdS/` | 보정 그래프·`/calibration`, 캔들 차트·`/prices`, 모델 파일 디스크 저장, 기간 필터 UI는 후속. macOS 로컬은 `brew install libomp` 필요 |
| P03 | GitHub Actions `Verify` 수동 실행(`workflow_dispatch`, mode=full, 커밋 `eef7b98`) | 통과(약 2분). https://github.com/yuhoyuho/brier/actions/runs/48744983943 (로그는 실행 산출물 `Upload verification logs`) | 사용자 확인 후 `gh variable set BRIER_FULL_CI --body 1`로 저장소 변수 설정(2026-12-11). PR에서의 첫 자동 실행은 아직 없음 |
| P04 | `cd backend && uv run --no-sync pytest tests/test_fsc.py` | FSC 수집기·공개 가드 8건 통과(네트워크 없이 `httpx.MockTransport`): 페이지네이션과 `endBasDt` 미포함, 5xx 재시도, 키 오류·결과 코드 오류에서 원문·퍼센트 인코딩 키 가림, 접두 일치 행 제거, `rule_assumed` 공개 시각, 6자리 코드 검증, `PUBLIC_DEMO=1`에서 API·FSC 명령 거부, 깨끗한 커밋만 공개 | FSC 인증 실호출(키 없음) |
| P04 | `BRIER_CODE_SHA=$(git rev-parse HEAD) POSTGRES_PASSWORD=… BRIER_HTTP_PORT=8088 docker compose -f docker-compose.prod.yml up -d --build` (로컬) | 데모 배치: 예측 2395·생략 935, 공통 표본 Brier 기준 0.257734·로지스틱 0.256740·LightGBM 0.257059(로컬 검증과 동일). 배치 재실행 `reused: true`. Caddy 경유 `/`, `/runs/<id>/eval-rows?...`, `/tickers/SYN001` 200, 월 상세 API 요약 일치, CSP 적용 후 차트·합성 배지 렌더링(콘솔 오류 없음). `DATASET=fsc`로 `api` 실행 시 `RuntimeError: PUBLIC_DEMO=1 requires DATASET=synthetic`(종료 1), `demo-batch`는 종료 2 | 공개 URL 배포(대상 호스트 미정) |
| P04 | `ecc:security-reviewer` 코드 리뷰 | 치명·높음 없음. 반영: `.dockerignore`를 모든 깊이에 적용(`**/.env*`, `**/data`), 키를 원문·퍼센트 인코딩 형태 모두 가리고 결과 코드 오류도 가림, httpx 요청 로그를 WARNING으로, `--ticker` 6자리 검증(경로 이탈 방지), CSP 헤더, `.env.example`의 DB 비밀번호를 빈 값으로 | `web`(Caddy) 컨테이너는 root로 실행. HSTS는 도메인 확정 후 추가 |
| P04 | `./scripts/verify.sh quick` | 통과. pytest 52건(7건 postgres 제외), typecheck, Vitest 14건. `artifacts/verify/quick.6fheXn/` | — |
| P04 | `BRIER_REQUIRE_COMPARISON=1 ./scripts/verify.sh full` (`/verify-release`, comparison) | 통과. 합성 배치 2회 스냅샷 동일(예측 2395·생략 935, 2회차 `reused: true`), API 계약 7건, Playwright 2건. `artifacts/verify/full.c6S2ZC/` (보안 리뷰 반영 전 실행. 이후 변경은 수집기·배포 파일만이며 `quick`으로 재확인) | FSC 실호출, 공개 URL |
