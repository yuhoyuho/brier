# 검증 로그 (개발 기획서 §12)

실호출·문서·실행 결과로 확인한 사실만 `확인`으로 적는다. 실제 시세 값, 응답 원문, API 키는 여기에 적지 않는다(원문은 로컬 `data/real/`에만 둔다).

| ID | 항목 | 상태 | 근거 / 재현 |
|---|---|---|---|
| V-01 | 오퍼레이션 경로 | 미확인 | 수집기 기본값 `…/GetStockSecuritiesInfoService_V2/getStockPriceInfo`, `FSC_ENDPOINT`로 변경 가능. `brier fsc probe` 실호출 필요 |
| V-02 | 응답 필드명·타입 | 미확인 | 수집기는 `basDt, srtnCd, itmsNm, mkp, hipr, lopr, clpr, trqu, lstgStCnt`가 없으면 실패한다. probe 출력의 `fields`로 확인 |
| V-03 | 가장 오래된 `basDt` | 미확인 | probe를 연도별로 호출 |
| V-04 | 일일 호출 한도 | 미확인 | 공공데이터포털 마이페이지 활용신청 화면 |
| V-05 | 수정주가 제공 여부 | 미확인 | 액면분할 종목 분할 전후 종가 비교 |
| V-06 | 실제 갱신 시각 분포 | 미확인 | 라이브 운영(범위 밖). 백필 봉은 `rule_assumed`(다음 거래일 13:00)로 기록 |
| V-07 | `endBasDt` 미만 조건·`numOfRows` 상한·페이지네이션 | 미확인 | 수집기는 `endBasDt = to + 1일`, `numOfRows=1000`, `totalCount`까지 `pageNo` 증가. probe의 `total_count`·`items`로 확인 |
| V-08 | 2026~2027 KRX 휴장일 | 미확인 | 수집기는 캘린더상 휴장일 데이터가 오면 실패한다 |
| V-09 | 실제 데이터 기반 집계치 공개 가능 여부 | 미확인 | 공공누리 제4유형·제3자 재배포 금지. 확인 전 비공개 |
| V-10 | 모델 성능 | 확인(합성) | 합성 실행 `verify-v1#6c642fbb`: 공통 표본 421건, Brier 기준 0.2577 · 로지스틱 0.2567 · LightGBM 0.2571, 차이는 0과 구별되지 않음. [분석](analysis/2024-05-syn001-logreg.md) |
| V-11 | LightGBM 플랫폼 간 결정성 | 일부 확인(합성) | 같은 설정에서 macOS 로컬과 Linux Docker 이미지의 예측 건수·생략 건수·공통 표본 Brier가 같음(2395·935, 기준 0.257734·로지스틱 0.256740·LightGBM 0.257059). 로컬 2회 실행 스냅샷 동일. 예측값 전체 해시 비교는 미실시 |

## FSC 백필 실행 기록

키가 있는 로컬 환경에서 아래 순서로 실행하고 결과를 이 표에 추가한다.

```bash
cp .env.example .env            # FSC_API_KEY=<디코딩 키>, DATASET=fsc, PUBLIC_DEMO=0
cd backend
uv run --env-file ../.env --no-sync alembic upgrade head
uv run --env-file ../.env --no-sync brier calendar sync
uv run --env-file ../.env --no-sync brier fsc probe --ticker 005930 --from 2024-01-02 --to 2024-01-31
uv run --env-file ../.env --no-sync brier ingest --source fsc --ticker 005930 --from 2024-01-02 --to 2024-01-31
uv run --env-file ../.env --no-sync brier ingest --source fsc --ticker 005930 --from 2024-01-02 --to 2024-01-31  # 재실행: inserted=0, unchanged=N
```

| 일시 (KST) | 명령 | 결과 | 비고 |
|---|---|---|---|
| — | — | 미실행: 개발 환경에 `FSC_API_KEY`가 없음 | 키 발급 후 위 순서로 실행 |
