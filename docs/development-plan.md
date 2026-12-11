# 국내 주식 상승 확률 예측·검증 대시보드 — 개발 기획서

| 항목 | 내용 |
|---|---|
| 문서 버전 | v0.1 (기획 승인 전 초안) |
| 작성일 | 2026-12-07 |
| 대상 | 1인 개발, 3~4주 (20 작업일 + 버퍼) |
| 가칭 | `brier` (저장소명 사용, CLI 이름도 `brier`) |
| 표기 규칙 | **[가정]** = 구현 착수 시 그대로 쓰되 바꿀 수 있는 결정, **[검증]** = 실호출·문서 확인 전까지 사실로 취급하지 않는 항목, **[측정 전]** = 실행해야 알 수 있는 값 |

> 이 문서에는 모델 성능 수치가 없습니다. 응답 예시의 숫자는 형식을 보여주는 **예시 값**이고 측정값이 아닙니다. 실제 값은 배치 실행 결과로만 채웁니다.

---

## 0. 핵심 결정 요약

| # | 결정 | 근거 |
|---|---|---|
| D1 | **상승 라벨** `y = 1[ close(target_date) > close(base_date) ]`. base_date는 예측 시점에 공개된 최신 거래일이고, target_date는 예측일의 다음 거래일 | 기준 가격은 예측 시점에 이미 공개된 값이어야 함 |
| D2 | 예측 실행 시각은 **거래일 D 16:00 KST** (장 마감 15:30 이후). 수집 cron은 13:30, 14:30, 15:30 KST | 공식 안내의 "기준일 다음 영업일 오후 1시 이후" 갱신 조건과, 목표일 장이 아직 열리지 않은 시점을 함께 만족 |
| D3 | 과거 데이터의 도착 시각은 **규칙으로 추정** (`available_at = 다음 거래일 13:00 KST`). 화면에 "추정 시점"으로 표기 | 백필 데이터는 실제 도착 시각을 복원할 수 없음 |
| D4 | 평가 지표는 **Brier score**. 모든 집계는 **원본 예측 행에서 SQL로 다시 계산** | 필터를 바꿔도 평가 정의가 같고, 평균의 평균 오류가 생기지 않음 |
| D5 | 세 모델은 **공통 평가 집합**(세 모델이 모두 예측했고 라벨이 확정된 행)에서만 비교 | 모델 간 표본 차이로 생기는 착시를 제거 |
| D6 | 공개 데모는 **합성 데이터 전용**. 실제 시세는 사용자 API 키로 로컬에서만 수집하고 저장소·데모·스크린샷에 포함하지 않음 | 이용허락범위가 공공누리 제4유형이고 제3자 재배포가 금지됨 (§2.7) |
| D7 | 배포는 **단일 VM과 Docker Compose**: Caddy(정적 파일 + `/api` 리버스 프록시), FastAPI, PostgreSQL, batch(supercronic) | 프론트와 API가 같은 오리진이 되어 CORS가 필요 없음 |

---

## 1. 프로젝트 요약

### 1.1 한 줄 설명
국내 상장 주식 약 10종목의 일봉으로 "다음 거래일 종가가 기준 종가보다 높을 확률"을 매일 정해진 시각에 계산합니다. 단순 기준 모델, 로지스틱 회귀, LightGBM을 **같은 평가 표본**에서 시계열 워크포워드로 검증하고, 그 결과와 **각 예측이 사용한 데이터 시점**을 웹 화면에서 확인하게 합니다.

### 1.2 예상 사용자

| 사용자 | 목적 | 핵심 화면 |
|---|---|---|
| 채용 담당자·면접관 (포트폴리오 열람자) | 2분 안에 "누수 없는 검증, 정직한 비교, 동작하는 서비스"를 확인 | 모델 비교 → 월 클릭 → 예측 내역 |
| 개발자 본인 (모델 실험자) | 기준 모델에 진 구간 분석, 피처·설정 버전 비교 | 모델 비교, 검증 실행 상세 |
| 로컬 사용자 (본인 API 키 보유) | 실제 시세로 같은 파이프라인 실행 | CLI, 종목별 예측 상세 |

투자 조언 서비스가 아닙니다. 모든 화면 하단에 "투자 권유 아님, 검증 목적" 문구를 둡니다.

### 1.3 범위

| 구분 | 항목 |
|---|---|
| **MVP (P0)** | 합성 데이터 생성기, FSC API 수집기와 백필, 거래일 캘린더, 라벨, 피처 `fs_v1`, 기준·로지스틱·LightGBM 워크포워드 검증, 일일 배치 예측과 라벨 확정, PostgreSQL, REST API, 모델 비교 화면(필수), 월별 예측 내역 화면, 종목별 예측 상세 화면, Docker Compose 배포, 인수 테스트, README |
| **P1 (시간이 남으면)** | 거래량 서브차트, 두 차트의 dataZoom 동기화, Brier 차이의 쌍체 표준오차, 종목별 그룹 지표 표, 검증 실행 간 비교, CSV 내보내기 |
| **후속 (MVP 제외)** | 실시간 시세, 자동매매, 투자 추천, 공시·뉴스 활용, 사용자 계정, 종목 확대(10종목 초과), 분 단위 데이터 |

### 1.4 MVP 완료 기준 (Definition of Done)

1. `make demo` 한 번으로 합성 데이터 생성, 수집, 워크포워드 검증, API·웹 기동까지 끝나고, 브라우저에서 모델 비교 화면이 실제 실행 결과로 그려진다.
2. 공개 URL에서 같은 화면이 동작하고 모든 페이지에 "합성 데이터" 배지가 보인다.
3. 같은 필터에서 카드·표·차트·API·배치 산출물(`metrics.json`)의 Brier score와 표본 수가 일치한다 (AT-01~03).
4. 미확정 라벨이 평가에 포함되지 않는 것을 자동 테스트로 증명한다 (AT-05).
5. 피처 누수 테스트를 통과한다. 예측 시점 이후에 공개되는 데이터를 바꿔도 피처와 예측이 변하지 않는다 (AT-07).
6. 실제 API 키로 `brier ingest --source fsc`를 실행해 최소 1종목·1개월을 수집하고, §12의 검증 항목을 문서에 기록한다.
7. CI에서 pytest, Vitest, Playwright가 통과한다.

---

## 2. 데이터, 라벨, 시점 정의

### 2.1 데이터 출처

- 금융위원회 주식시세정보 (data.go.kr 15094808), 주식시세 오퍼레이션
- 공식 페이지에서 확인한 기본 주소: `https://apis.data.go.kr/1160100/GetStockSecuritiesInfoService_V2` (JSON/XML, REST, 무료)
- 공식 페이지에서 확인한 요청 변수: `serviceKey`, `numOfRows`, `pageNo`, `resultType`, `basDt`, `beginBasDt`(이상), `endBasDt`(미만), `likeSrtnCd`, `isinCd`, `itmsNm`, `mrktCls`
- 공식 안내: "데이터 갱신은 기준일자로부터 영업일 하루 뒤 오후 1시 이후" (금요일분은 차주 월요일 제공, 월요일 공휴일이면 다음 영업일)
- **[검증]** 오퍼레이션 경로(`/getStockPriceInfo` 여부)와 응답 필드명. 공식 페이지에는 오퍼레이션 영문명과 응답 하위 필드 정의가 없습니다. 일반적으로 알려진 필드(`basDt, srtnCd, isinCd, itmsNm, mrktCtg, clpr, vs, fltRt, mkp, hipr, lopr, trqu, trPrc, lstgStCnt, mrktTotAmt`)는 **가정**으로 두고, 첫 실호출 응답으로 확정합니다.

### 2.2 시점 필드의 역할

| 필드 | 타입 | 의미 | 누가 정하나 |
|---|---|---|---|
| `trade_date` | DATE (KST) | 시세가 발생한 거래일 | 원천 데이터 (`basDt`) |
| `available_at` | TIMESTAMPTZ | 이 행을 **공개적으로 얻을 수 있게 된 시각**. 규칙: `next_trading_day(trade_date) 13:00 KST` | 캘린더 규칙으로 계산 |
| `ingested_at` | TIMESTAMPTZ | 우리 수집기가 DB에 **실제로 저장한 시각** | 수집 시 DB `now()` |
| `availability_basis` | ENUM | `rule_assumed`(백필, 규칙 추정) 또는 `observed`(실시간 수집 중 처음 관측) | 수집기 |
| `prediction_at` | TIMESTAMPTZ | 예측 생성의 **기준 컷오프 시각** (거래일 D 16:00 KST). 실제 계산 완료 시각은 `created_at`에 별도 저장 | 스케줄 |
| `base_date` | DATE | `prediction_at` 시점에 사용 가능한 **최신 거래일**. 기준 가격 = 이 날 종가 | 계산 |
| `target_date` | DATE | 라벨 판정에 쓰는 거래일 = `next_trading_day(prediction_date)` | 캘린더 |
| `label_available_at` | TIMESTAMPTZ | `target_date` 시세의 `available_at` | 계산 |
| `confirmed_at` | TIMESTAMPTZ | 라벨 확정 배치가 실제로 라벨을 기록한 시각 | 배치 |

**피처에 쓸 수 있는 행 (누수 방지 규칙)**

```
usable(row, prediction_at) :=
    row.available_at <= prediction_at
    AND (row.availability_basis = 'rule_assumed' OR row.ingested_at <= prediction_at)
```

실운영(live)에서는 `ingested_at`이 실제 도착을 반영하고, 백테스트에서는 규칙 추정값 `available_at`만 사용합니다.

### 2.3 라벨 정의

```
prediction_date  D  : 예측을 실행하는 거래일 (prediction_at = D 16:00 KST)
base_date        t  : max{ trade_date | usable(row, prediction_at) }   (보통 D의 직전 거래일)
target_date      T  : next_trading_day(D)

y = 1  if  close(T) > close(t)     (보합은 0)
y = 0  otherwise
라벨 확정 시각: label_available_at = next_trading_day(T) 13:00 KST
              실제 확정은 그날 16:00 배치의 confirm-labels 단계
```

- 예측 시점에는 D일 종가도 아직 공개되지 않았습니다 (D+1 13:00 공개). 그래서 라벨은 t→T, **2거래일 수익률의 부호**가 됩니다. "예측 시점에 확인 가능한 마지막 가격과, 아직 장이 열리지 않은 다음 거래일 종가의 비교"입니다.
- 지평(horizon)은 `label_spec` 설정(`label_spec_version = "up_t2_close_v1"`)으로 관리합니다. 바꾸면 새 버전이 됩니다.
- 보합(`close(T) == close(t)`)은 0입니다. 보합 비율은 run 상세에 기록합니다.

### 2.4 타임라인 예시 — 금요일 일봉이 월요일 오후에 들어오는 경우

종목 A, 2026-12-04(금) 일봉:

| 시각 (KST) | 사건 | 관련 필드 |
|---|---|---|
| 12-04(금) 15:30 | 장 마감. 금요일 일봉 발생 | `trade_date = 2026-12-04` |
| 12-04(금) 16:00 | 금요일 예측 실행. 금요일 일봉은 아직 없음, 목요일(12-03)까지 사용 | `prediction_at = 12-04 16:00`, `base_date = 12-03`, `target_date = 12-07` |
| 12-05~06 | 주말. 수집과 예측 없음 | — |
| 12-07(월) 13:00 | 금요일 일봉 공개 (규칙) | `available_at = 2026-12-07 13:00` |
| 12-07(월) 13:30 | 1차 수집. 응답에 12-04 행이 있으면 저장 | `ingested_at = 2026-12-07 13:30:41` (예시) |
| 12-07(월) 14:30, 15:30 | 재시도 수집 (누락 종목만) | 미수집 종목은 `ingest_runs.status = partial` |
| 12-07(월) 16:00 | 월요일 예측: 금요일 종가가 기준 가격 | `prediction_at = 12-07 16:00`, `base_date = 12-04`, `target_date = 12-08` |
| 12-07(월) 16:00 | 같은 배치에서 금요일 예측(목표 12-07)의 라벨은 **아직 미확정** (월요일 종가는 12-08 13:00 공개) | `label status = pending` |
| 12-08(화) 13:00 | 월요일 일봉 공개 → 금요일 예측의 라벨 확정 가능 | `label_available_at = 12-08 13:00` |
| 12-08(화) 16:00 | 라벨 확정 배치: `y = 1[close(12-07) > close(12-03)]` | `confirmed_at = 12-08 16:00:xx` |
| 12-09(수) 13:00 | 화요일 일봉 공개 → 월요일 예측(목표 12-08)의 라벨 확정 | — |

**휴장 예시** (**[검증]** 2026년 KRX 휴장일): 12-24(목) 일봉은 12-25(금, 성탄절) 휴장 때문에 `available_at = 12-28(월) 13:00`. 12-24(목) 16:00 예측의 `target_date = 12-28(월)`. 12-25에는 예측을 실행하지 않습니다. 연말 휴장일(12-31)도 캘린더에 반영합니다.

### 2.5 과거 도착 시각을 복원할 수 없을 때의 가정

| 상황 | 백테스트 처리 | 화면 표기 |
|---|---|---|
| 백필 행 (도착 시각 미상) | `available_at = 다음 거래일 13:00 KST`, `availability_basis = rule_assumed`. 피처는 `available_at <= prediction_at` 행만 사용 | 툴팁: "공개 시각 13:00 (규칙 추정, 실측 아님)". 검증 실행 헤더에 "과거 데이터 도착 시각은 공식 갱신 규칙으로 추정" 고정 안내 |
| 실시간 수집 행 | 실제 `ingested_at`을 함께 확인 | 툴팁: "수집 2026-12-07 13:30 (실측)" |
| 규칙보다 늦게 도착 (실운영) | 그날 16:00 예측에는 사용하지 않음 (해당 종목 skip) | 예측 상세에 "데이터 미도착으로 예측 생략" 행 |
| 보수 가정 민감도 (P1) | `available_at` 지연을 +1거래일로 늘린 run을 별도로 실행해 비교 | run 목록의 설정 차이로 표시 |

### 2.6 휴장, 결측, 액면분할

| 케이스 | 탐지 | 처리 |
|---|---|---|
| 휴장 | `config/krx_calendar.yaml`(연도별 휴장일, **[검증]**) + 주말 규칙. 백필 후 "10종목 중 한 종목도 시세가 없는 평일"과 대조해 불일치를 경고 | 비거래일에는 예측하지 않음. 예상 밖 휴장으로 `target_date`가 비거래일이 되면 라벨 `void_non_trading` (평가 제외) |
| 개별 종목 결측 (거래정지 등) | 거래일인데 해당 종목 행이 없음 | 피처 윈도 안에 결측이 있으면 해당 (종목, 예측일)은 `prediction_skips(reason='missing_window')`. target 결측이면 라벨 `void_missing` |
| 부분 수집 | 예측 컷오프에 일부 종목의 `base_date`가 기대값보다 오래됨 | 기대 `base_date`를 가진 종목만 예측하고 나머지는 skip(reason=`data_not_available`). API에 `coverage.status = "partial"` |
| 액면분할·병합 | (1) 상장주식수 `lstgStCnt` 변화율 > 20% 그리고 (2) 일간 종가 변화율이 가격제한폭 ±30%를 벗어남. 둘 중 하나면 `corporate_events`에 `suspected` 기록 | **[가정]** 수정주가가 제공되지 않는다고 가정. 이벤트일을 포함하는 피처 윈도와 라벨(t→T)은 제외(`void_corporate_action`). 합성 데이터에 분할 이벤트 1건을 넣어 이 경로를 테스트 |
| 원천 정정 (같은 키, 다른 값) | `payload_hash` 비교 | `daily_price_revisions`에 이전 값을 보관하고 최신 값으로 갱신. run은 `data_hash`로 어느 버전을 썼는지 추적 |

### 2.7 이용 조건과 공개 범위

공식 페이지에서 확인한 내용 (2026-12-07 조회, 페이지 수정일 2026-10-28):

- 이용허락범위: **공공누리 제4유형** (출처표시, 상업적 이용금지, 변경금지). 제3자 권리 포함.
- "본 데이터는 상업적 목적 여부와 상관 없이 **제3자 무단 제공 및 재배포가 엄격히 금지**됩니다." 상업적 이용은 KRX Data Marketplace 유료 구매로 안내되어 있습니다.

따라서 다음 원칙을 적용합니다.

| 대상 | 원칙 |
|---|---|
| 저장소 | 실제 시세 파일, DB 덤프, 픽스처를 커밋하지 않음. `.gitignore`에 `data/real/` 추가. 테스트 픽스처는 합성 데이터만 사용 |
| 공개 데모 | 합성 데이터만 사용. `dataset = synthetic`이 아니면 공개 프로필에서 API가 기동을 거부 (`PUBLIC_DEMO=1`일 때 가드) |
| 포트폴리오 스크린샷·영상 | 합성 데이터 화면만 사용. 실제 데이터 화면은 공개하지 않음 |
| 로컬 사용 | 사용자 본인의 키로 본인 PC에서만 수집하고 조회 |
| **[검증]** | 실제 데이터로 계산한 **집계 지표**(Brier score 등)만 공개하는 것이 "변경금지·재배포 금지"에 해당하는지. 확인 전에는 공개하지 않음. 문의처: 한국거래소 데이터사업부 |

---

## 3. 시계열 검증 설계

### 3.1 기간 구분 (합성 데이터 기준, `configs/validation/wf_v1.yaml`)

| 구간 | 예측일 범위 | 용도 | 최종 지표 포함 여부 |
|---|---|---|---|
| 데이터 | 2021-01-04 ~ 2026-11-27 (거래일) | 합성 일봉 10종목 | — |
| 워밍업 | 처음 60거래일 | 피처 롤링 윈도 채우기 | 아니오 |
| 튜닝 | 2022-01-03 ~ 2023-12-28 | 하이퍼파라미터·보정 방식 선택 (내부 워크포워드) | 아니오 (`period_role = tuning`) |
| **최종 평가** | **2024-01-02 ~ 2026-11-30** | 설정을 고정한 워크포워드. 화면의 기본 범위 | 예 (`period_role = evaluation`) |
| 데모 기준 시각 `as_of` | 2026-11-30(월) 16:00 KST | 이 시각까지 공개된 라벨만 확정으로 간주 | — |

실제 데이터는 조회 가능한 시작일이 확인되면(**[검증]**) 같은 비율로 다시 정합니다.

### 3.2 워크포워드 절차

- **재학습 주기**: 매월 첫 거래일 `R` (`prediction_at = R 16:00`). 그 달의 모든 예측일은 이 fit을 사용합니다.
- **학습 가능 행**: `brier.validation.walkforward.select_training_rows(rows, fit_at=R 16:00)`가 고른 행만 씁니다. 라벨이 `confirmed`이고 `label_available_at <= R 16:00`이어야 하며, `observed` 행은 목표 일봉의 최초 적재(`target_ingested_at`)와 라벨 기록(`confirmed_at`)도 R 16:00 이전이어야 합니다. `rule_assumed` 행은 추정 공개 시각만 봅니다 ([예측 타임라인](prediction-timeline.md), 설계 결정 D-a). 규칙대로 도착하면 예측일 `D <= R - 2거래일`입니다. 학습 시점에 미확정인 라벨은 자동으로 빠집니다.
- **보정 구간도 같은 선택 결과에서 나눕니다** (`split_fit_calibration`). 보정 구간 직전 2거래일은 fit에서 제외(purge)해 2거래일 라벨이 보정 구간과 겹치지 않게 합니다.
- **R 시점의 학습 가능 행 분할**:

| 부분 | 범위 | 용도 |
|---|---|---|
| 학습 (fit) | 워밍업 이후 ~ 보정 구간 직전 (expanding) | 전처리 통계(윈저라이즈 1/99 분위, 표준화) 적합과 모델 학습 |
| 보정 (calibration) | 학습 가능 행 중 최근 60거래일 | Platt(sigmoid) 보정 적합. 보정 사용 여부는 튜닝 구간에서 모델별로 결정 |
| 예측 | R ~ 다음 재학습 전날 | 고정된 fit으로 예측. 최종 평가 지표의 대상 |

- **튜닝**: 튜닝 구간에서 같은 워크포워드를 그리드별로 돌리고 Brier가 가장 낮은 설정을 고릅니다. 고른 설정은 run 설정에 고정되고, 최종 평가 구간의 정보는 선택에 쓰지 않습니다.
  - 로지스틱: `C ∈ {0.01, 0.1, 1}`, L2, 보정 `{none, sigmoid}`
  - LightGBM: `num_leaves ∈ {7, 15}`, `n_estimators ∈ {100, 300}`, `min_child_samples ∈ {50, 100}`, `learning_rate = 0.03`, `subsample = 0.8`, `colsample_bytree = 0.8`, `seed` 고정, 보정 `{none, sigmoid}`
- **기준 모델** (`baseline-rolling60`): 예측일 D에 같은 종목의 **확정 라벨 중 최근 60개**의 상승 빈도를 씁니다. `p = (k + 1) / (n + 2)` (라플라스 평활). `n < 20`이면 예측하지 않습니다. 재학습이 없고 매일 계산합니다.
- **모델 구조**: 10종목을 합친(pooled) 단일 모델. 종목 ID는 피처에 넣지 않습니다 (**[가정]**. P1 실험 후보).

### 3.3 워크포워드 예시 — 2025년 3월 재학습

2025-03-03은 삼일절 대체공휴일이라 3월 첫 거래일은 03-04입니다 (**[검증]** 캘린더).

| 항목 | 값 |
|---|---|
| 재학습 시각 R | 2025-03-04(화) 16:00 KST |
| 사용 가능한 최신 거래일 | 2025-02-28(금) (공개 03-04 13:00) |
| 학습 가능 행 (예측일 기준) | ≤ 2025-02-27 (목표일 ≤ 02-28, 라벨 공개 ≤ 03-04 13:00) |
| 보정 구간 | 학습 가능 행 중 마지막 60거래일 (약 2024-11-28 ~ 2025-02-27) |
| 학습 구간 | 2021-04-01(워밍업 이후) ~ 보정 구간 직전 |
| 이 fit으로 예측 | 2025-03-04 ~ 2025-03-31 예측일 |
| 제외 | 예측일 02-28 (라벨 공개 03-05 13:00 → 미확정) |
| 기록 | `model_fits(run_id, model_key, fit_at = 2025-03-04T16:00+09:00, train_from, train_to, calib_from, calib_to, n_train, n_calib, params, artifact_sha256)` |

### 3.4 피처 `fs_v1` (모두 `usable` 행만 사용)

| 피처 | 식 (t = base_date) |
|---|---|
| `ret_1, ret_5, ret_20` | `close_t / close_{t-k} - 1` |
| `vol_20` | 최근 20일 일간 수익률 표준편차 |
| `range_1` | `(high_t - low_t) / close_t` |
| `gap_1` | `open_t / close_{t-1} - 1` |
| `ma_dist_20` | `close_t / MA20_t - 1` |
| `vol_ratio_20` | `volume_t / mean(volume_{t-19..t})` |
| `mkt_ret_1, mkt_ret_5` | 10종목 동일가중 평균 수익률 (같은 `usable` 규칙) |
| `dow_target` | `target_date` 요일 (one-hot) |
| `gap_days` | `target_date - base_date` 달력일 수 (주말·휴장 반영) |

피처 세트 버전 = `fs_v1` + 피처 코드 모듈 해시. 피처 정의를 바꾸면 `fs_v2`가 됩니다.

### 3.5 공통 평가 집합과 지표

```
eval_row(run, ticker, prediction_date) 는 다음을 모두 만족할 때 eligible:
  1) 실행에 등록된 모든 모델(run_models)의 예측이 존재  -- 기준 모델만 등록된 실행은 기준 모델 예측만
  2) label.status = 'confirmed'
  3) 라벨이 run.eval_as_of까지 실제로 확정됨             -- walkforward run: data_cutoff_at, live run: 요청 시각
     label_available_at <= eval_as_of, observed 행은 target_ingested_at·confirmed_at <= eval_as_of도 요구
     (select_training_rows와 같은 규칙. prediction-timeline.md, 설계 결정 D-a)
  4) period_role = 'evaluation' (기본값. 튜닝 구간은 run 상세에서만 조회)

Brier(model, S) = (1/|S|) Σ_{i∈S} (p_i,model − y_i)²
ΔBrier         = Brier(model, S) − Brier(baseline, S)     -- 음수면 기준보다 좋음
```

- 필터(기간, 종목)는 **S의 부분집합만 바꾸고** 정의는 바꾸지 않습니다. 모든 응답에 `n_eligible`과 제외 사유별 개수를 포함합니다.
- 월별·종목별 집계를 합칠 때는 `Σ n_g·B_g / Σ n_g`로 가중합니다. API는 항상 원본 행에서 다시 계산합니다. 인수 테스트에서 두 방식이 같은지 확인합니다 (AT-03).
- 월 구분은 **예측일(`prediction_date`, KST)의 연월**입니다.
- 표본 기준 (API `meta.thresholds`로 내려 프론트와 공유): 요약 `n < 100` → 표본 부족, 월 `n < 30` → 표본 부족, 보정 구간 `n < 20` → 표본 적음.

---

## 4. 화면 명세

### 4.0 공통

- 라우트

| 경로 | 화면 | 우선순위 |
|---|---|---|
| `/` | 모델 비교 (첫 화면) | P0 필수 |
| `/runs/:runId/eval-rows?month=YYYY-MM&model=&tickers=` | 월별 예측 내역 (드릴다운) | P0 |
| `/tickers/:code?runId=&model=` | 종목별 예측 상세 | P0 |
| `/runs/:runId` | 검증 실행 상세 (설정, 기간, fit 목록, 데이터 해시) | P0 (단순 정의 목록) |

- 전역 헤더: 서비스명, **`합성 데이터` 배지** (`meta.dataset == "synthetic"`, 노란 배경, 모든 페이지), 기준 시각 `as_of`(KST), 실행 버전 링크.
- 날짜·시각: 서버는 ISO 8601에 `+09:00` 오프셋을 붙여 보내고, 날짜는 `YYYY-MM-DD` 문자열로 보냅니다. 프론트는 `Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul' })`만 사용합니다. 날짜 문자열을 `new Date()`로 파싱하지 않습니다 (UTC 하루 밀림 방지). 표기 예: `2026-12-07(월)`, `2026-12-07(월) 16:00 KST`.
- 필터 상태는 **URL 쿼리**에 저장합니다. 새로고침과 링크 공유가 되고 Playwright 검증이 쉬워집니다.
- 공통 상태 UI

| 상태 | 판정 | 표시 |
|---|---|---|
| 로딩 | TanStack Query `isPending` | 카드·차트 크기의 스켈레톤 |
| **조회 실패** | HTTP 4xx/5xx 또는 네트워크 오류 | 해당 패널을 빨간 테두리 박스로 바꾸고 "데이터를 불러오지 못했습니다 · 다시 시도 버튼 · 요청 ID". 이전 데이터가 있으면 흐리게 유지하고 상단에 "최신 조회 실패" 띠 |
| **데이터 없음** | `n_eligible = 0` 또는 빈 배열 | 회색 빈 상태: "선택한 조건에 평가 가능한 예측이 없습니다", 제외 사유별 개수(미확정 x, 무효 y), "필터 초기화" 버튼. 차트 축은 그리지 않음 |
| **표본 부족** | `n < 임계값` | 값은 표시하되 주황 배지 `표본 부족 n=43`. 차트 점은 속이 빈 마커, 표 행은 흐린 글씨와 경고 아이콘 |
| 부분 수집 | `coverage.status = partial` | 상세 화면 상단에 주황 띠 "3/10 종목 최신 일봉 미도착 (2026-12-07 15:30 기준)" |

### 4.1 모델 비교 (첫 화면 `/`)

```
┌──────────────────────────────────────────────────────────────────────────┐
│ brier  [합성 데이터]                    기준 시각 2026-11-30(월) 16:00 KST │
├──────────────────────────────────────────────────────────────────────────┤
│ 검증 실행 [wf-v1#a1b2c3d4 ▾]  평가 구간 2024-01-02 ~ 2026-11-30 (고정)    │
│ 기간 [2024-01 ▾]~[2026-11 ▾]  종목 [전체(10) ▾]  모델 [LightGBM ▾]  초기화 │
│ ⓘ 과거 데이터 도착 시각은 공식 갱신 규칙(다음 영업일 13:00)으로 추정        │
├────────────────────┬────────────────────┬────────────────────────────────┤
│ LightGBM Brier     │ 기준 모델 대비      │ 평가 표본                        │
│ 0.2491 (예시)      │ −0.0012 (예시, 개선) │ 7,021행 (예시)                  │
│ 낮을수록 좋음.      │ 음수 = 기준보다 좋음 │ 제외: 미확정 20 · 무효 14 ·      │
│ 항상 0.5면 0.25    │                    │ 예측 생략 31                     │
├────────────────────┴────────────────────┴────────────────────────────────┤
│ 모델 비교 (같은 평가 행)                                                   │
│ 모델            버전                     Brier    기준 대비    표본 수       │
│ 기준(rolling60) baseline-rolling60       0.2503   —          7,021        │
│ 로지스틱 회귀    logreg-9c1e…(35 fits)    0.2498   −0.0005    7,021        │
│ LightGBM ★     lgbm-3f9a…(35 fits)      0.2491   −0.0012    7,021        │
├──────────────────────────────────────────────────────────────────────────┤
│ 월별 Brier 추이                         ● 선택 모델  ┄ 기준 모델  ▓ 기준보다 나쁜 달 │
│ 0.27┤      ▓▓                                                            │
│ 0.25┤ ●─●─●▓●▓─●──●─…                                                    │
│ 0.23┤                                                                    │
│     └ 2024-01 … 2026-11      (점·월 클릭 → 해당 월 예측 내역)               │
│ 기준보다 나쁜 달: [2024-03] [2024-08] [2025-11] …  (버튼, 같은 링크)        │
├──────────────────────────────────────────────────────────────────────────┤
│ 확률 보정 (LightGBM)                                                     │
│ 실제 상승 비율 1.0┤            ╱ (y=x)                                    │
│               0.5┤      ○ ● ●                                            │
│               0.0┼────────────── 평균 예측 확률                            │
│ 표본 수 ▁▃█▆▂▁ (구간별 막대)                                               │
└──────────────────────────────────────────────────────────────────────────┘
```

**필터 동작**

| 필터 | 값 | 동작 |
|---|---|---|
| 검증 실행 | `GET /runs?kind=walkforward&status=succeeded`, 기본값 `meta.default_run_id` | 바꾸면 기간을 그 run의 평가 구간으로 초기화 |
| 기간 | 월 단위 시작·끝. 평가 구간 밖은 선택 불가 | 서버가 평가 구간으로 잘라내고 `applied.from/to`를 돌려줌. 잘렸으면 안내 |
| 종목 | 다중 선택, 기본 전체 | 표본이 줄면 카드와 표의 n이 즉시 바뀜. 종목 수를 필터 칩에 표시 |
| 모델 | 로지스틱, LightGBM (기준 모델 선택 시 차이 카드는 "—") | 카드, 월별 차트, 보정 그래프가 이 모델로 바뀜. 비교 표는 항상 3개 모델 |

**월별 Brier 차트 (ECharts line)**

- x축: 월 (`YYYY-MM`, 예측일 KST 기준, category)
- y축: Brier score (단위 없음, 낮을수록 좋음). 범위는 데이터 기준 자동, 0.25 기준선(항상 0.5 예측) 점선
- 시리즈: 선택 모델(실선과 마커), 기준 모델(점선). 선택 모델 Brier가 기준 모델보다 높은 달은 `markArea`로 연한 빨강 배경과 빨간 마커
- 툴팁: `2025-11 · LightGBM 0.2611 · 기준 0.2540 · 차이 +0.0071 (기준보다 나쁨) · n=212 · 클릭하여 예측 내역 보기`. `n<30`이면 "표본 부족" 줄 추가
- 클릭: 점 또는 x축 라벨 클릭 → `/runs/:runId/eval-rows?month=2025-11&model=lgbm&tickers=…` (현재 필터 유지). 캔버스 클릭이 어려운 사용자를 위해 아래 "기준보다 나쁜 달" 버튼 목록을 같은 링크로 제공
- 접근성과 테스트: 차트 아래에 `sr-only` 데이터 표 (월, 모델 Brier, 기준 Brier, n)를 렌더링

**확률 보정 그래프 (ECharts scatter + line, 2 grid)**

- 위 grid: x = 구간 평균 예측 확률 (0~1, `%` 표기), y = 실제 상승 비율 (0~1). y=x 대각 점선. 점 크기는 n에 비례(상한 있음). `n<20` 구간은 속이 빈 점
- 아래 grid: x 공유, 구간별 표본 수 막대
- 구간: 10개 등간격 `[0,0.1) … [0.9,1.0]`. 빈 구간은 그리지 않음
- 툴팁: `구간 0.50–0.60 · 평균 예측 54.7% · 실제 상승 51.2% · n=1,203`, `n<20`이면 `⚠ 표본 적음 (n=7): 해석 주의`

### 4.2 월별 예측 내역 (`/runs/:runId/eval-rows`)

```
← 모델 비교로   2025-11 예측 내역 · LightGBM vs 기준 · 종목 전체(10)  [합성 데이터]
요약: LightGBM 0.2611 · 기준 0.2540 · 차이 +0.0071 · n=212   (월별 차트 값과 동일해야 함)
정렬 [차이 큰 순 ▾]  종목 [전체 ▾]
예측일        종목     기준일      목표일      p(LGBM)  p(기준)  실제  (p−y)² LGBM  (p−y)² 기준  차이
2025-11-03(월) SYN003 2025-10-31 2025-11-04  71.2%    52.0%   하락  0.5069      0.2704      +0.2365
...
종목별 소계: SYN001 n=21 · 0.2702 / 0.2533 …  (P0: 표 하단 간단 소계)
```

평가에서 제외된 행(미확정, 무효)은 기본적으로 숨기고, 토글 "제외 행 보기"를 켜면 회색으로 사유와 함께 보여줍니다.

### 4.3 종목별 예측 상세 (`/tickers/:code`)

```
┌──────────────────────────────────────────────────────────────────────────┐
│ SYN003 합성전자  [합성 데이터]  실행 [wf-v1#a1b2c3d4 ▾]  모델 [LightGBM ▾]   │
├────────────────────────────── 최신 예측 ──────────────────────────────────┤
│ 상승 확률 57.3% (예시)                                                     │
│ 예측 생성 2026-11-30(월) 16:00 KST · 사용한 최신 거래일 2026-11-27(금)      │
│ 목표 거래일 2026-12-01(화) · 모델 lgbm-3f9a1c2e@2026-11-02 · 결과: 미확정    │
│ 판정식: 2026-12-01 종가 > 2026-11-27 종가                                  │
├──────────────────────────────────────────────────────────────────────────┤
│ 일봉 (원)        [기간 1M 3M 6M 1Y 전체]                                    │
│  ▮▯▮▮▯ … 캔들                                                            │
├──────────────────────────────────────────────────────────────────────────┤
│ 상승 확률 (%) — 목표 거래일 기준   ─ LightGBM  ┄ 기준 모델  ─ 50%           │
│  ● 상승 적중  ○ 미확정  × 하락                                             │
├──────────────────────────────────────────────────────────────────────────┤
│ 예측 이력                                                    페이지 1/18  │
│ 예측 생성 시각          기준일      목표일      확률    실제   상태          │
│ 2026-11-30 16:00 KST  11-27(금)  12-01(화)  57.3%   —     미확정        │
│ 2026-11-27 16:00 KST  11-26(목)  11-30(월)  48.9%   —     미확정        │
│ 2026-11-26 16:00 KST  11-25(수)  11-27(금)  52.1%   상승  확정          │
│ 2026-11-25 16:00 KST  11-24(화)  11-26(목)  —       —     예측 생략(결측)│
└──────────────────────────────────────────────────────────────────────────┘
```

- **차트 연동**: 두 차트는 같은 x축(거래일 category, 목표 거래일이 마지막 캔들 뒤에 있으면 축을 1~2칸 연장)을 쓰고 `echarts.connect(group)`로 axisPointer를 공유합니다. dataZoom 동기화는 P1이고, MVP는 상단 기간 버튼으로 두 차트를 함께 바꿉니다.
- **캔들 차트**: x = 거래일 (KST 날짜), y = 가격(원, 천 단위 구분). 한국식 색상(상승 빨강, 하락 파랑). 툴팁: `거래일 2026-11-27(금) · 시 71,200 고 72,000 저 70,800 종 71,500 · 공개 2026-11-30(월) 13:00 KST (규칙 추정) · 수집 2026-11-30 13:31 KST`. 분할 의심일은 마커와 "액면분할 의심: 전후 라벨 제외" 표시.
- **상승 확률 차트**: x = **목표 거래일**, y = 상승 확률 (%, 0~100). 50% 기준선. 결과에 따라 마커 모양이 다름. 툴팁에서 **관측한 거래일과 예측 생성 시각을 분리**:
  ```
  목표 거래일   2026-11-27(금)
  관측 기준일   2026-11-25(수)  ← 예측에 쓴 최신 일봉
  예측 생성     2026-11-26(목) 16:00 KST
  LightGBM 52.1% · 기준 50.8%
  결과         상승 (확정 2026-11-30 16:00 KST)
  ```
- **결과 상태 표기**

| 상태 값 | 화면 | 평가 포함 |
|---|---|---|
| `confirmed` | 확정 (상승/하락) | 예 |
| `pending` | **미확정** | 아니오 |
| `confirmed_after_cutoff` | 확정 · 평가 기준 시각 이후 | 아니오 (run의 `eval_as_of` 이후에 공개된 라벨) |
| `void_*` | 무효 (결측/휴장/분할) | 아니오 |
| skip | 예측 생략 (사유) | 아니오 |

---

## 5. 시스템 구성과 데이터 모델

### 5.1 시스템 구성도

```mermaid
flowchart LR
  subgraph Sources
    FSC[금융위 주식시세 API<br/>GetStockSecuritiesInfoService_V2]
    SYN[합성 데이터 생성기<br/>seed 고정]
  end
  subgraph Batch["batch 컨테이너 (brier CLI + supercronic)"]
    ING[ingest / backfill]
    CAL[calendar sync]
    LBL[labels build / confirm]
    FEAT[features fs_v1]
    WF[backtest walk-forward<br/>baseline · logreg · lgbm]
    PRED[predict daily]
    ART[(artifacts/<br/>model joblib, metrics.json)]
  end
  DB[(PostgreSQL 16)]
  API[FastAPI<br/>/api/v1]
  CADDY[Caddy<br/>정적 파일 + /api 프록시]
  WEB[React SPA<br/>Vite build]
  USER((브라우저))

  FSC -->|httpx, 사용자 키, 로컬만| ING
  SYN -->|API 응답과 같은 형태| ING
  ING --> DB
  CAL --> DB
  DB --> LBL --> DB
  DB --> FEAT --> WF --> DB
  WF --> ART
  FEAT --> PRED --> DB
  DB --> API
  CADDY -->|/api/*| API
  CADDY -->|/*| WEB
  USER -->|같은 오리진| CADDY
```

### 5.2 일일 배치 순서 (KST, 거래일만)

```mermaid
sequenceDiagram
  participant Cron as supercronic
  participant CLI as brier CLI
  participant DB as PostgreSQL
  Cron->>CLI: 13:30 ingest --date auto (누락 종목 14:30·15:30 재시도)
  CLI->>DB: UPSERT daily_prices (dataset,ticker,trade_date), ingest_runs 기록
  Cron->>CLI: 16:00 run-daily
  CLI->>DB: labels confirm (label_available_at ≤ now)
  CLI->>DB: predict (prediction_at = 오늘 16:00, 최신 published fits)
  CLI->>DB: prediction_skips 기록 (부분 수집 종목)
  Note over CLI,DB: 같은 (run, model, ticker, prediction_date)는 ON CONFLICT DO NOTHING
```

### 5.3 디렉터리 구조

```
brier/
├─ backend/                 # uv 프로젝트
│  ├─ src/brier/
│  │  ├─ config.py          # pydantic-settings
│  │  ├─ db/ (models.py, session.py)   alembic/
│  │  ├─ sources/ (fsc.py, synthetic.py, base.py)   # 같은 Row 스키마 반환
│  │  ├─ calendar.py  labels.py  features.py
│  │  ├─ models/ (baseline.py, logreg.py, lgbm.py, calibration.py)
│  │  ├─ validation/ (walkforward.py, metrics.py, versioning.py)
│  │  ├─ api/ (main.py, routers/, schemas/, queries/)
│  │  └─ cli.py             # Typer: brier ...
│  └─ tests/ (unit/, integration/, contract/)
├─ frontend/                # Vite + React + TS
│  ├─ src/ (api/ generated types, pages/, components/charts/, lib/time.ts)
│  └─ e2e/                  # Playwright
├─ configs/ (validation/wf_v1.yaml, label_spec/up_t2_close_v1.yaml, krx_calendar.yaml, tickers.yaml)
├─ deploy/ (Caddyfile, crontab)
├─ docker-compose.yml  docker-compose.prod.yml  Makefile  README.md
└─ docs/ (development-plan.md, verification-log.md, analysis/)
```

### 5.4 핵심 테이블과 고유 키

```mermaid
erDiagram
  tickers ||--o{ daily_prices : has
  ingest_runs ||--o{ daily_prices : wrote
  daily_prices ||--o{ daily_price_revisions : history
  tickers ||--o{ labels : has
  runs ||--o{ model_fits : contains
  runs ||--o{ predictions : contains
  model_fits ||--o{ predictions : produced
  runs ||--o{ prediction_skips : contains
  predictions }o--|| labels : "judged by"
```

| 테이블 | 주요 컬럼 | 고유 키 / 인덱스 |
|---|---|---|
| `tickers` | `dataset`(synthetic/fsc), `ticker_code`(6자리), `isin`, `name`, `market`, `active` | PK `(dataset, ticker_code)` |
| `trading_calendar` | `cal_date`, `is_trading_day`, `source`(yaml/observed), `note` | PK `cal_date` |
| `ingest_runs` | `id`(ULID), `dataset`, `requested_from/to`, `started_at`, `finished_at`, `status`(ok/partial/failed), `inserted`, `updated`, `unchanged`, `missing_tickers` JSONB, `error` | PK `id` |
| `daily_prices` | `dataset`, `ticker_code`, `trade_date`, `open/high/low/close` BIGINT(원), `volume` BIGINT, `trade_value` BIGINT, `listed_shares` BIGINT, `available_at`, `availability_basis`, `ingested_at`, `ingest_run_id`, `payload_hash`, `revision` | PK `(dataset, ticker_code, trade_date)`, IDX `(dataset, available_at)` |
| `daily_price_revisions` | 위 값의 이전 버전, `replaced_at` | PK `(dataset, ticker_code, trade_date, revision)` |
| `corporate_events` | `dataset`, `ticker_code`, `event_date`, `kind`(split_suspected/merge_suspected), `evidence` JSONB | UQ `(dataset, ticker_code, event_date, kind)` |
| `labels` | `dataset`, `ticker_code`, `base_date`, `target_date`, `label_spec_version`, `base_close`, `target_close`, `y` SMALLINT NULL, `status`, `label_available_at`, `confirmed_at` | PK `(dataset, ticker_code, base_date, target_date, label_spec_version)` |
| `runs` | `id`(ULID), `run_version`(예: `wf-v1#a1b2c3d4`), `kind`(walkforward/live), `dataset`, `parent_run_id`, `config_yaml`, `config_hash`, `label_spec_version`, `feature_set_version`, `code_git_sha`, `data_cutoff_at`, `data_hash`, `eval_as_of`, `tuning_from/to`, `eval_from/to`, `status`, `is_published`, `created_at`, `finished_at` | PK `id`, UQ `run_version`, UQ `(kind, dataset, config_hash, data_hash, code_git_sha)` WHERE kind='walkforward' |
| `model_fits` | `id`, `run_id`, `model_key`, `model_version`, `fit_at`, `train_from/to`, `calib_from/to`, `n_train`, `n_calib`, `params` JSONB, `calibration`, `artifact_uri`, `artifact_sha256` | UQ `(run_id, model_key, fit_at)` |
| `predictions` | `id`, `run_id`, `model_key`, `model_fit_id`(baseline은 NULL), `dataset`, `ticker_code`, `prediction_date`, `prediction_at`, `base_date`, `target_date`, `p_up` DOUBLE, `period_role`, `features_digest`, `created_at` | UQ `(run_id, model_key, ticker_code, prediction_date)`, IDX `(run_id, prediction_date)` |
| `prediction_skips` | `run_id`, `model_key`, `ticker_code`, `prediction_date`, `reason` | PK `(run_id, model_key, ticker_code, prediction_date)` |
| VIEW `v_eval_rows` | `run_id, ticker_code, prediction_date, eval_month, base_date, target_date, p_baseline, p_logreg, p_lgbm, y, label_status, display_status, period_role, eligible` | 예측 3개를 피벗하고 라벨과 `runs.eval_as_of`를 조인 |

**지표 SQL (요약)**

```sql
SELECT count(*)                               AS n,
       avg(power(p_lgbm     - y, 2))          AS brier_lgbm,
       avg(power(p_logreg   - y, 2))          AS brier_logreg,
       avg(power(p_baseline - y, 2))          AS brier_baseline
FROM v_eval_rows
WHERE run_id = :run_id AND eligible
  AND prediction_date BETWEEN :from AND :to
  AND (:tickers IS NULL OR ticker_code = ANY(:tickers))
GROUP BY CASE WHEN :group_by = 'month' THEN eval_month END;
```

### 5.5 스택 변경 제안 (모두 소규모 추가이며 기존 스택은 유지)

| 제안 | 이유 | 비용 |
|---|---|---|
| **Caddy** 리버스 프록시 추가 | 같은 오리진 제공, 자동 HTTPS, 정적 파일 서빙 | 0.5일 |
| 컨테이너 안 cron을 **supercronic**으로 실행 | Docker Compose 안에서 cron 문법을 그대로 쓰고 로그를 stdout으로 수집. 호스트 crontab 의존 제거 | 0.25일 |
| **Typer**(CLI), **openapi-typescript**(FE 타입 생성) | CLI 하위 명령 구성, API와 FE 타입 불일치 방지 | 0.5일 |
| 휴장 캘린더는 **YAML + 관측 대조** (`exchange_calendars` 미도입) | 의존성 최소화. XKRX 정확도도 검증이 필요한 것은 마찬가지 | 0.25일 |
| ECharts는 `echarts/core`로 필요한 모듈만 import하는 얇은 래퍼를 직접 작성 | 번들 크기와 `connect`·이벤트 제어. `echarts-for-react`보다 제어가 쉬움 | 0.5일 |

---

## 6. API 계약 (`/api/v1`)

공통 규칙:
- 성공 응답은 JSON. 오류는 RFC 9457 `application/problem+json` (`type, title, status, detail, request_id`).
- 지표 응답은 항상 `query`(적용된 조건)와 `definition`(평가 정의) 블록을 포함합니다. 이것으로 실행 버전, 모델 버전, 평가 기간, 필터, 표본 수를 추적합니다.
- 시각은 `+09:00` 오프셋을 붙인 ISO 8601, 날짜는 `YYYY-MM-DD`.
- 읽기 전용입니다. 배치는 API를 거치지 않고 DB에 직접 씁니다.

### 6.1 엔드포인트

| 메서드·경로 | 설명 | 주요 쿼리 |
|---|---|---|
| `GET /meta` | 데이터셋, 합성 여부, as_of, 기본 run, 임계값, 앱 버전 | — |
| `GET /tickers` | 종목 목록과 수집 범위·상태 | — |
| `GET /tickers/{code}/prices` | 일봉 (시점 필드 포함) | `from, to` |
| `GET /tickers/{code}/predictions` | 예측 이력과 라벨 상태, 최신 예측 | `run_id, model, from, to, page, page_size` |
| `GET /runs` | 검증 실행 목록 | `kind, status` |
| `GET /runs/{run_id}` | 실행 상세 (설정, 기간, 해시, fit 요약, 제외 집계) | — |
| `GET /runs/{run_id}/metrics` | Brier 지표 | `group_by=overall\|month\|ticker, from, to, tickers, models` |
| `GET /runs/{run_id}/calibration` | 확률 보정 구간 | `model, from, to, tickers, bins=10` |
| `GET /runs/{run_id}/eval-rows` | 평가 행 (드릴다운) | `month` 또는 `from,to`, `tickers, model, include_excluded, sort, page` |
| `GET /healthz` | DB 연결 확인 | — |

### 6.2 화면–엔드포인트–필드 매핑

| 화면 요소 | 엔드포인트 | 사용 필드 |
|---|---|---|
| 합성 데이터 배지, 기준 시각 | `/meta` | `dataset`, `is_synthetic`, `as_of`, `timezone` |
| 실행 선택, 평가 구간 표시 | `/runs`, `/runs/{id}` | `run_version`, `eval_period`, `eval_as_of`, `status` |
| 요약 카드 3개 | `/runs/{id}/metrics?group_by=overall` | `groups[0].models[sel].brier`, `.delta_vs_baseline`, `groups[0].n`, `excluded` |
| 비교 표 | 같은 응답 | `groups[0].models[*].{model_key, model_version_summary, brier, n}` |
| 월별 차트, 나쁜 달 목록 | `/runs/{id}/metrics?group_by=month` | `groups[*].{key, n, low_sample, models[sel].brier, models.baseline.brier, worse_than_baseline}` |
| 확률 보정 그래프 | `/runs/{id}/calibration` | `bins[*].{lower, upper, n, mean_pred, observed_rate, low_sample}` |
| 월별 예측 내역 | `/runs/{id}/eval-rows?month=` + `/metrics?group_by=overall&from=&to=` | `rows[*]`, `summary` |
| 최신 예측 카드 | `/tickers/{code}/predictions` | `latest.{p_up, prediction_at, base_date, target_date, model_version, display_status}` |
| 캔들 차트·툴팁 | `/tickers/{code}/prices` | `rows[*].{trade_date, open, high, low, close, available_at, availability_basis, ingested_at, flags}` |
| 확률 차트·이력 표 | `/tickers/{code}/predictions` | `rows[*].{target_date, base_date, prediction_at, p_up, baseline_p_up, y, display_status, confirmed_at}`, `skips[*]` |
| 부분 수집 띠 | `/tickers` | `coverage.status`, `coverage.missing`, `last_ingest_at` |

### 6.3 요청·응답 예시 (숫자는 모두 형식 예시)

**`GET /api/v1/runs/01JE8Z.../metrics?group_by=overall&from=2024-01-01&to=2026-11-30&models=baseline,logreg,lgbm`**

```json
{
  "query": {
    "run_id": "01JE8Z6Q3K...",
    "run_version": "wf-v1#a1b2c3d4",
    "group_by": "overall",
    "requested": {"from": "2024-01-01", "to": "2026-11-30", "tickers": null},
    "applied": {"from": "2024-01-02", "to": "2026-11-30", "tickers": ["SYN001","SYN002","SYN003","SYN004","SYN005","SYN006","SYN007","SYN008","SYN009","SYN010"], "clipped": true}
  },
  "definition": {
    "metric": "brier",
    "label_spec_version": "up_t2_close_v1",
    "feature_set_version": "fs_v1",
    "common_eval_set": true,
    "period_role": "evaluation",
    "eval_as_of": "2026-11-30T16:00:00+09:00",
    "data_hash": "sha256:7d1e...",
    "config_hash": "sha256:a1b2c3d4..."
  },
  "thresholds": {"low_sample_overall": 100, "low_sample_month": 30, "low_sample_bin": 20},
  "groups": [{
    "key": "overall",
    "n": 7021,
    "low_sample": false,
    "models": {
      "baseline": {"model_key": "baseline", "model_version_summary": "baseline-rolling60", "brier": 0.2503, "delta_vs_baseline": 0.0, "n": 7021},
      "logreg":   {"model_key": "logreg", "model_version_summary": "logreg-9c1e77b0 (35 fits)", "brier": 0.2498, "delta_vs_baseline": -0.0005, "n": 7021},
      "lgbm":     {"model_key": "lgbm", "model_version_summary": "lgbm-3f9a1c2e (35 fits)", "brier": 0.2491, "delta_vs_baseline": -0.0012, "n": 7021}
    }
  }],
  "excluded": {"pending": 20, "confirmed_after_cutoff": 0, "void_missing": 6, "void_non_trading": 0, "void_corporate_action": 8, "missing_model_prediction": 31}
}
```

**`group_by=month` 중 한 그룹**

```json
{"key": "2025-11", "n": 212, "low_sample": false,
 "models": {"baseline": {"brier": 0.2540, "n": 212}, "lgbm": {"brier": 0.2611, "n": 212, "delta_vs_baseline": 0.0071}},
 "worse_than_baseline": {"lgbm": true, "logreg": false}}
```

**빈 데이터** (종목 1개 + 데이터 없는 기간): HTTP 200

```json
{
  "query": {"run_version": "wf-v1#a1b2c3d4", "group_by": "overall", "applied": {"from": "2024-01-02", "to": "2024-01-31", "tickers": ["SYN010"], "clipped": false}},
  "definition": {"metric": "brier", "common_eval_set": true, "eval_as_of": "2026-11-30T16:00:00+09:00"},
  "groups": [],
  "n_eligible": 0,
  "excluded": {"pending": 0, "void_missing": 0, "void_corporate_action": 0, "missing_model_prediction": 21},
  "empty_reason": "no_eligible_rows"
}
```

**부분 수집** (`GET /api/v1/tickers`, 실데이터 로컬 예시)

```json
{
  "dataset": "fsc",
  "as_of": "2026-12-07T15:35:00+09:00",
  "coverage": {
    "status": "partial",
    "expected_latest_trade_date": "2026-12-04",
    "complete": 7, "total": 10,
    "missing": [{"ticker_code": "000660", "latest_trade_date": "2026-12-03", "last_attempt_at": "2026-12-07T15:30:12+09:00"}],
    "last_ingest_run": {"id": "01JEB...", "status": "partial", "started_at": "2026-12-07T15:30:00+09:00"}
  },
  "tickers": [
    {"ticker_code": "005930", "name": "…", "first_trade_date": "2021-01-04", "latest_trade_date": "2026-12-04", "latest_available_at": "2026-12-07T13:00:00+09:00", "latest_ingested_at": "2026-12-07T13:31:02+09:00"}
  ]
}
```

**결과 미확정** (`GET /api/v1/tickers/SYN003/predictions?run_id=...&model=lgbm&page_size=3`)

```json
{
  "query": {"run_version": "wf-v1#a1b2c3d4", "model": "lgbm", "ticker_code": "SYN003"},
  "latest": {
    "prediction_date": "2026-11-30",
    "prediction_at": "2026-11-30T16:00:00+09:00",
    "created_at": "2026-11-30T16:02:41+09:00",
    "base_date": "2026-11-27",
    "target_date": "2026-12-01",
    "p_up": 0.573,
    "model_version": "lgbm-3f9a1c2e@2026-11-02",
    "display_status": "pending",
    "label_available_at_expected": "2026-12-02T13:00:00+09:00"
  },
  "rows": [
    {"prediction_date": "2026-11-30", "base_date": "2026-11-27", "target_date": "2026-12-01", "p_up": 0.573, "baseline_p_up": 0.531, "y": null, "display_status": "pending", "confirmed_at": null},
    {"prediction_date": "2026-11-27", "base_date": "2026-11-26", "target_date": "2026-11-30", "p_up": 0.489, "baseline_p_up": 0.529, "y": null, "display_status": "pending", "confirmed_at": null},
    {"prediction_date": "2026-11-26", "base_date": "2026-11-25", "target_date": "2026-11-27", "p_up": 0.521, "baseline_p_up": 0.508, "y": 1, "display_status": "confirmed", "confirmed_at": "2026-11-30T16:00:05+09:00"}
  ],
  "skips": [{"prediction_date": "2026-11-25", "reason": "missing_window"}],
  "page": {"page": 1, "page_size": 3, "total": 412}
}
```

**보정 구간** (`GET /runs/{id}/calibration?model=lgbm`)

```json
{
  "query": {"run_version": "wf-v1#a1b2c3d4", "model": "lgbm", "model_version_summary": "lgbm-3f9a1c2e (35 fits)", "applied": {"from": "2024-01-02", "to": "2026-11-30", "tickers": "all"}},
  "definition": {"bins": 10, "binning": "equal_width", "common_eval_set": true},
  "n": 7021,
  "bins": [
    {"lower": 0.4, "upper": 0.5, "n": 2950, "mean_pred": 0.468, "observed_rate": 0.481, "low_sample": false},
    {"lower": 0.7, "upper": 0.8, "n": 7,    "mean_pred": 0.712, "observed_rate": 0.571, "low_sample": true}
  ]
}
```

**조회 실패**

```json
{"type": "about:blank", "title": "Run not found", "status": 404, "detail": "run_id 01JX... does not exist", "request_id": "req_6f2c..."}
```

---

## 7. 배치, 재실행, 버전 관리

### 7.1 CLI (Typer, 각 단계를 따로 실행 가능)

| 명령 | 역할 | 멱등성 기준 |
|---|---|---|
| `brier synth generate --seed 42 --tickers 10 --from 2021-01-04 --to 2026-11-27` | 합성 일봉을 FSC 응답과 같은 형태의 JSON으로 생성. 분할 1건, 거래정지 결측, 늦은 도착을 포함 | 같은 seed면 같은 파일(해시 기록) |
| `brier ingest --source synthetic\|fsc --from --to [--tickers]` | 수집·백필. 페이지네이션, 재시도(지수 백오프), 호출 수 기록 | UPSERT `(dataset,ticker,trade_date)`. 해시가 같으면 unchanged, 다르면 revision |
| `brier calendar sync` | YAML 휴장일 반영과 관측 대조 경고 | PK `cal_date` |
| `brier labels build [--confirm-only]` | 라벨 생성과 확정 | PK에 UPSERT. `confirmed` 라벨은 원천 정정이 없으면 불변 |
| `brier backtest --config configs/validation/wf_v1.yaml --as-of 2026-11-30T16:00+09:00 [--force]` | 튜닝 + 최종 워크포워드. run, fits, predictions, `artifacts/runs/{id}/metrics.json` 생성 | `(config_hash, data_hash, code_git_sha)`가 같은 성공 run이 있으면 재사용하고 id를 출력. `--force`면 새 run을 만듦 (덮어쓰지 않음) |
| `brier predict --date auto` | 공개된 run의 최신 fit으로 live run에 예측 추가 | UQ `(run,model,ticker,prediction_date)` ON CONFLICT DO NOTHING. 예측은 불변 |
| `brier run-daily` | `labels --confirm-only` → `predict` | 위와 같음 |
| `brier runs publish <run_id>` | 기본 run 지정 (`is_published`) | 단일 published 제약 (dataset별) |
| `brier probe-api` | FSC 실호출로 §12 검증 항목 기록 → `docs/verification-log.md` | — |

### 7.2 버전 관리

| 대상 | 버전 식별자 | 저장 위치 |
|---|---|---|
| 데이터 | `data_hash` = 컷오프에 사용 가능한 시세 행(OHLCV, `revision`, 공개·적재 시각, 출처 구분), 컷오프에 알려진 라벨 행(D-a), 컷오프 시각, 캘린더 버전을 정렬해 만든 SHA-256. 라벨이나 컷오프만 바뀌어도 새 run이 된다 (P02 DB 리뷰 반영). 수집 이력은 `ingest_runs`와 `daily_price_revisions` | `runs.data_hash` |
| 라벨 정의 | `label_spec_version` (YAML 파일명) | `labels`, `runs` |
| 피처 | `feature_set_version` + `features.py` 모듈 해시 | `runs`, `predictions.features_digest` |
| 모델 | `model_version = {key}-{hash8(params+feature_set+label_spec)}@{fit_date}` | `model_fits`, 모델 파일 `artifact_sha256` |
| 검증 설정 | `config_hash` = 정규화한 YAML의 SHA-256, 표시용 `run_version = wf-v1#{hash8}` | `runs.config_yaml`, `runs.config_hash` |
| 코드 | `code_git_sha` (dirty면 `-dirty-<diff·미추적 파일 SHA-256 앞 12자>` 접미사라 다른 미커밋 코드가 같은 run을 재사용하지 않음. 로컬 검증은 dirty run 공개를 허용하고, 공개 데모 배포에서 dirty 차단은 P04에서 적용) | `runs` |

---

## 8. 구현 계획 (4주 = 20 작업일, 버퍼 포함)

```mermaid
gantt
  dateFormat  YYYY-MM-DD
  title brier 구현 일정 (작업일 기준 예시)
  section W1 수직 관통
  스캐폴드·Compose·CI            :a1, 2026-12-08, 1d
  미니 합성데이터·ingest·캘린더     :a2, after a1, 1d
  라벨·기준모델 walk-forward·DB    :a3, after a2, 1d
  FastAPI runs/metrics           :a4, after a3, 1d
  React 비교화면 v0 + E2E 스모크    :a5, after a4, 1d
  section W2 ML 코어
  피처 fs_v1 + 누수 테스트          :b1, after a5, 2d
  logreg·lgbm·보정·튜닝·공통집합     :b2, after b1, 2d
  전체 합성데이터·버전·멱등성·FSC 수집기 :b3, after b2, 1d
  section W3 API·화면
  나머지 API + 계약 테스트          :c1, after b3, 1.5d
  모델 비교 완성 + 드릴다운          :c2, after c1, 2d
  종목 상세 화면                    :c3, after c2, 1.5d
  section W4 운영·제출
  일일 배치·cron·live run          :d1, after c3, 1d
  인수 테스트 정리                  :d2, after d1, 1.5d
  배포·README·데모 영상·분석 문서     :d3, after d2, 1.5d
  버퍼                            :d4, after d3, 1d
```

### W1 — 수직 관통: "샘플 데이터 → 검증 배치 → PostgreSQL → FastAPI → 브라우저 차트"

| 일 | 작업 | 완료 확인 |
|---|---|---|
| 1 | 모노레포, `uv init`, Vite 템플릿, `docker-compose.yml`(db, api, web dev), Alembic 초기 마이그레이션(tickers, calendar, daily_prices, ingest_runs), GitHub Actions(ruff, pytest, tsc, vitest) | `docker compose up db` 후 `alembic upgrade head` 성공, CI 녹색 |
| 2 | 미니 합성 생성기(3종목 × 1년, FSC 응답 형태), `sources/base.py` Row 스키마, `ingest --source synthetic`, 캘린더 YAML, `available_at` 규칙 | `brier ingest` 2회 실행 시 2회차 inserted=0 |
| 3 | labels, runs, predictions 테이블. **기준 모델만으로** 워크포워드, `v_eval_rows`, `metrics.json` | pytest: SQL Brier == pandas Brier |
| 4 | FastAPI `/meta`, `/runs`, `/runs/{id}/metrics?group_by=overall\|month`, Pydantic 스키마, openapi-typescript 생성 | httpx 통합 테스트 (테스트 DB) |
| 5 | React Router + TanStack Query, 합성 배지, 요약 카드 1개 + 월별 라인 차트 (ECharts), Playwright 스모크 | **M1**: 브라우저에서 배치 결과의 월별 Brier가 보이고 E2E 통과 |

> P02 구현 메모: 첫 화면은 의존성을 늘리지 않고 `URLSearchParams` 기반 URL 상태와 `AbortController`로 이전 요청을 버리는 `useApi` 훅(요청 URL = 쿼리 키)으로 만들었다. 월별 성능은 접근 가능한 표로 먼저 보이고, API 타입은 `frontend/src/lib/api.ts`에 수기로 유지한다. ECharts 차트, 월 상세 라우팅, openapi-typescript 생성은 P03에서 도입 여부를 다시 판단한다.

### W2 — ML 코어

| 일 | 작업 | 완료 확인 |
|---|---|---|
| 6–7 | 피처 `fs_v1`, `usable` 규칙, 결측·분할 처리, `prediction_skips`. **누수 테스트**: `available_at > prediction_at`인 행을 무작위로 바꿔도 피처가 같은지 확인 | AT-07 통과 |
| 8–9 | 로지스틱·LightGBM, 월간 재학습, Platt 보정, 튜닝 구간 그리드, `model_fits`·모델 파일 저장, 공통 평가 집합 | 1회 backtest 소요 시간 기록 (**[측정 전]**, 목표 10분 이내) |
| 10 | 합성 데이터 완성판(10종목, 2021~2026, 분할·결측·늦은 도착), `data_hash`/`config_hash`/멱등성, FSC 수집기(httpx, 페이지네이션, 재시도) + `probe-api` | backtest 재실행 시 같은 run id. 사용자 키로 probe 실행 후 검증 로그 작성 |

### W3 — API와 화면

| 일 | 작업 | 완료 확인 |
|---|---|---|
| 11–12(반) | `group_by=ticker`, `/calibration`, `/eval-rows`, `/tickers`, `/prices`, `/predictions`, problem+json, 기간 clip, 빈·부분·미확정 응답. 응답 스냅샷 계약 테스트 | §6.3 예시 형태의 계약 테스트 |
| 12(반)–14 | 모델 비교 화면 완성: 필터와 URL 동기화, 카드 3개, 비교 표, 나쁜 달 표시와 클릭, sr-only 표, 보정 그래프, 상태 UI 4종. 월별 예측 내역 페이지 | Vitest: 포맷·상태 분기, Playwright: 필터 → n 변화 |
| 15 | 종목 상세: 최신 예측 카드, 캔들 + 확률 차트 connect, 이력 표(미확정/무효/생략), KST 툴팁 | Playwright를 `timezoneId: America/New_York`로 실행해도 KST 표기 |

> P03 구현 메모: 로지스틱 회귀(`alpha=1/C`)와 LightGBM(결정적 설정, `n_jobs=1`)을 매월 첫 예측일 16:00에 재학습하고, 학습·보정 라벨은 그 시각에 알려진 것만 쓴다(보정 60거래일, purge 2일, 표본 200행 미만이면 `insufficient_training`). 튜닝은 튜닝 구간 예측을 최종 평가 첫날 16:00까지 알려진 라벨로만 채점한다. fit 범위·건수·파라미터·산출물 해시는 `model_fits`에, 예측은 `model_fit_id`로 연결한다. 화면은 ECharts(`echarts/core` 트리 셰이킹)와 직접 작성한 경로 라우터(`/`, `/runs/:runId/eval-rows`, `/tickers/:code`)를 쓰며 React Router·TanStack Query·openapi-typescript는 도입하지 않았다. 보정 그래프·`/calibration`, 캔들 차트·`/prices`, 모델 파일 디스크 저장, 기간 필터 UI는 후속 작업으로 남긴다. macOS에서 LightGBM을 쓰려면 `brew install libomp`가 필요하다(Linux CI는 불필요).

### W4 — 운영, 검증, 제출

| 일 | 작업 | 완료 확인 |
|---|---|---|
| 16 | `run-daily`, live run, supercronic crontab, 배치 로그, 실패 시 종료 코드 | 합성 "다음 날" 데이터 주입 후 미확정 → 확정 전이 테스트 |
| 17–18(반) | 인수 테스트 AT-01~12 정리, Playwright 오류 상태(route intercept) | CI 전체 녹색 |
| 18(반)–19 | `docker-compose.prod.yml`(Caddy, 같은 오리진), VM 배포, `PUBLIC_DEMO` 가드, README, 데모 영상, 기준 모델에 진 구간 분석 1건 | 공개 URL 동작 |
| 20 | 버퍼 | — |

**일정이 밀릴 때 줄이는 순서**: ① 종목 상세의 캔들 차트를 종가 라인으로 대체 → ② 보정 그래프의 표본 수 막대 grid를 툴팁으로만 제공 → ③ 월별 내역의 종목별 소계 제거 → ④ live run과 cron은 CLI 수동 실행만 문서화. **모델 비교 화면(카드, 비교 표, 월별 차트와 클릭)은 줄이지 않습니다.**

---

## 9. 인수 테스트

| ID | 검증 내용 | 방법 | 위치 |
|---|---|---|---|
| AT-01 | 같은 필터에서 **배치 산출물 = API** | backtest가 pandas로 독립 계산한 `metrics.json`(overall, month, 보정 구간)과 API 응답(SQL)을 비교. Brier 절대오차 < 1e-9, n 정확히 일치 | pytest integration |
| AT-02 | 같은 필터에서 **API = 화면 (카드·표·차트)** | Playwright가 같은 URL 쿼리로 API를 직접 호출해 기대값을 얻고, `data-testid` 카드·표 셀과 차트 sr-only 표 값을 비교 (화면 표기 자릿수로 반올림). 필터 3조합(전체, 종목 2개, 기간 3개월) | Playwright |
| AT-03 | 집계 일관성 | 월별 `Σ n·B / Σ n` == overall B, 종목별도 같음. 세 모델의 n이 같음 | pytest |
| AT-04 | **특정 월 클릭 → 예측 내역 이동** | 테스트 빌드에서 `window.__brier_charts.monthly`를 노출하고 `convertToPixel`로 기준보다 나쁜 첫 달의 좌표를 클릭. URL `month=`, 페이지 요약 Brier·n이 월별 차트 값과 같은지, 행 수 == n인지 확인. 나쁜 달 버튼으로도 같은 결과 | Playwright |
| AT-05 | **미확정 라벨이 평가에서 제외** | (a) 단위: 픽스처에 pending 라벨 행을 넣고 `v_eval_rows.eligible = false`, metrics의 n에서 빠지고 `excluded.pending`에 집계되는지. (b) 통합: as_of 이후 공개 라벨이 `confirmed_after_cutoff`로 분류되는지. (c) E2E: 상세 화면 최신 2행이 "미확정"으로 보이고, 해당 월 eval-rows에 그 행이 없는지 | pytest + Playwright |
| AT-06 | 학습 시 미확정 라벨 제외 | 각 `model_fits`에 대해 `max(train/calib 행의 label_available_at) <= fit_at` 단언 | pytest |
| AT-07 | 피처 누수 없음 | `available_at > prediction_at`인 행을 무작위로 변조해 피처와 `p_up`이 같은지 (hypothesis 속성 테스트) | pytest |
| AT-08 | 배치 멱등성 | ingest·labels·backtest·predict를 2회 실행했을 때 행 수 변화 0, backtest run id 같음 | pytest |
| AT-09 | 시간대 | 브라우저 timezone을 뉴욕으로 바꿔도 날짜·시각이 KST. `lib/time.ts` 단위 테스트(자정 경계) | Vitest + Playwright |
| AT-10 | 상태 UI | route intercept로 500 → 조회 실패 박스와 재시도, 빈 응답 → 데이터 없음, `n<100` → 표본 부족 배지 | Playwright |
| AT-11 | 합성 데이터 표시와 공개 가드 | 모든 라우트에 배지가 있는지. `PUBLIC_DEMO=1`이고 dataset=fsc면 API 기동 실패 | Playwright + pytest |
| AT-12 | 하드코딩 금지 | `src/` 안에서 지표 숫자 리터럴을 금지하는 ESLint 규칙(테스트·픽스처 제외) + AT-02 | lint |

---

## 10. 포트폴리오 제출물

### 10.1 README 목차

1. 한 줄 소개와 데모 링크 (합성 데이터 고지, 투자 권유 아님)
2. 스크린샷·GIF (합성 데이터 화면만)
3. 문제 정의: 라벨 식, 예측·라벨 확정 타임라인 표
4. 누수 방지 설계: 시점 필드 5종, `usable` 규칙, 도착 시각 추정 가정
5. 검증 설계: 워크포워드, 튜닝·보정·평가 구간, 공통 평가 집합, Brier
6. 결과: **배치 실행 결과 표 링크** (`docs/analysis/`. 본문에 숫자를 하드코딩하지 않고 run_version을 명시)
7. 기준 모델에 진 구간 분석 (1건 이상)
8. 아키텍처 (Mermaid), 데이터 모델, API 문서(`/api/docs`)
9. 빠른 시작: 합성 데이터 재현
10. 실제 데이터로 로컬 실행 (API 키, 이용 조건, 재배포 금지 안내)
11. 테스트와 인수 기준
12. 한계와 후속 과제 (검증 항목 목록 링크)

### 10.2 합성 데이터 재현 명령

```bash
git clone <repo> && cd brier
cp .env.example .env                      # PUBLIC_DEMO=0, DATASET=synthetic
make demo                                 # 아래 단계를 순서대로 실행
# 단계별 실행:
docker compose up -d db
docker compose run --rm batch alembic upgrade head
docker compose run --rm batch brier synth generate --seed 42 --tickers 10 --from 2021-01-04 --to 2026-11-27
docker compose run --rm batch brier ingest --source synthetic
docker compose run --rm batch brier calendar sync
docker compose run --rm batch brier labels build
docker compose run --rm batch brier backtest --config configs/validation/wf_v1.yaml --as-of 2026-11-30T16:00+09:00
docker compose run --rm batch brier runs publish latest
docker compose up -d api web              # http://localhost:8080
make test                                 # pytest + vitest + playwright
```

재현성 확인: 같은 seed와 커밋이면 `data_hash`, `config_hash`, `metrics.json` SHA-256이 같아야 합니다 (LightGBM `deterministic=true`, `num_threads=1` **[가정]**. 다르면 원인을 README에 기록).

### 10.3 2분 데모 흐름

| 시간 | 화면 | 말할 내용 |
|---|---|---|
| 0:00–0:15 | 모델 비교 상단 | "합성 데이터로 실제 배치를 돌린 결과입니다. 이 실행 버전과 평가 구간, 기준 시각에서 확정된 라벨만 평가합니다." |
| 0:15–0:40 | 카드·비교 표 | "세 모델이 정확히 같은 행으로 비교됩니다. Brier는 낮을수록 좋고, 기준 모델과의 차이를 봅니다." 종목 필터를 2개로 바꿔 n이 줄어드는 것을 보여줌 |
| 0:40–1:05 | 월별 차트 | 빨간 달을 짚고 클릭 → 예측 내역. "차이가 큰 순으로 정렬하면 어떤 예측이 손해였는지 보입니다." |
| 1:05–1:25 | 보정 그래프 | 표본이 적은 구간의 툴팁 경고 |
| 1:25–1:50 | 종목 상세 | 확률 툴팁에서 "관측 기준일 / 예측 생성 시각 / 목표 거래일" 구분, 최근 2행 "미확정" |
| 1:50–2:00 | 실행 상세 | config_hash, data_hash, git sha. "같은 명령으로 재현됩니다." |

### 10.4 기준 모델에 진 구간 분석 형식 (`docs/analysis/YYYY-MM-<model>.md`)

```markdown
# [run_version] [model] 2025-11: 기준 모델 대비 열세 분석

## 1. 사실 (API/배치 값 인용, 직접 입력 금지)
- 조회 URL: /runs/<id>/metrics?group_by=month&from=2025-11-01&to=2025-11-30
- Brier: model <값> / baseline <값> / Δ <값> / n <값>
- 직전 3개월 Δ: <값>, <값>, <값>
- 이 달에 쓰인 fit: <model_version>, 학습 행 <n_train>, 보정 행 <n_calib>

## 2. 어디서 졌나
- 종목별 Δ 상위 3개 (eval-rows 종목 소계)
- 확률 구간별: 확신이 높은(p>0.6 또는 p<0.4) 예측의 기여도 Σ(p−y)² 차이
- 날짜별 Δ 상위 5일과 그날의 시장 평균 수익률

## 3. 가설 (검증 전이면 "가설"로 명시)
- 예: 국면 전환(변동성 급증)으로 학습 분포와 달라짐 → 근거: vol_20 분포 비교

## 4. 확인 실험
- 실험 설정 (config diff) → 새 run_version → 결과 Δ
- 결론: 채택 / 기각 / 보류

## 5. 한계
- 표본 수, 월 단위 노이즈, 합성 데이터의 일반화 한계
```

---

## 11. 리스크

| 리스크 | 가능성 | 영향 | 대응 |
|---|---|---|---|
| 일간 상승 예측은 신호가 약해 세 모델이 기준과 거의 같음 | 높음 | 중 | 정상적인 결과로 취급. 포트폴리오의 핵심은 성능이 아니라 검증의 정직성과 추적 가능성. "진 구간 분석"을 결과물로 제시 |
| FSC API 사양 불일치 (오퍼레이션명, 필드, 한도) | 중 | 중 | W2에 `probe-api`, 수집기는 `sources/base.py` 인터페이스 뒤에 숨김. 합성 데이터 경로는 영향 없음 |
| 이용 조건 (공공누리 4유형, 재배포 금지) | 확정 | 높음 | §2.7 원칙. 공개 데모와 저장소는 합성 데이터만 |
| 수정주가 미제공 | 중 | 중 | 분할 탐지 + 제외 정책. 실제 분할 종목으로 검증 |
| ECharts 캔버스 클릭 E2E 불안정 | 중 | 낮음 | 차트 인스턴스 노출 + 대체 버튼 경로 |
| 워크포워드 실행 시간 | 낮음 | 낮음 | 10종목 × 약 1,400일 규모라 작음. 튜닝 그리드를 최소화하고 fit 병렬화(joblib) |
| 날짜·시간대 버그 | 중 | 중 | DATE와 TIMESTAMPTZ 구분, 프론트 날짜 문자열 정책, AT-09 |
| 일정 초과 | 중 | 중 | §8의 축소 순서, W1 수직 관통으로 통합 위험을 초기에 제거 |

---

## 12. 검증 항목 (실호출·문서 확인 전까지 사실로 취급하지 않음)

| ID | 항목 | 현재 상태 | 확인 방법 | 기록 위치 |
|---|---|---|---|---|
| V-01 | 주식시세 오퍼레이션 경로 (`/getStockPriceInfo` 여부, `_V2` 위치) | 공식 페이지에는 기본 주소 `…/GetStockSecuritiesInfoService_V2`만 있고 오퍼레이션 영문명 없음 | `probe-api`, 활용신청 후 상세 명세 문서 | `docs/verification-log.md` |
| V-02 | 응답 필드명과 타입 (`clpr, mkp, hipr, lopr, trqu, trPrc, lstgStCnt, mrktTotAmt, srtnCd, basDt`) | 공식 페이지에 하위 필드 정의 없음. 일반적으로 알려진 이름을 가정 | 실응답 JSON 저장(로컬, 비공개) | 같음 |
| V-03 | 조회 가능 기간 (가장 오래된 `basDt`) | 미확인 | 연도별 이진 탐색 호출 | 같음 |
| V-04 | 일일 호출 한도 (개발/운영 계정) | 공식 페이지에 없음 | 마이페이지 활용신청 화면 | 같음 |
| V-05 | 수정주가 제공 여부 | 미확인 (미제공 가정) | 실제 액면분할 종목의 분할 전후 종가 비교 | 같음 |
| V-06 | 갱신 시각의 실제 분포 | 공식 안내는 "영업일 하루 뒤 오후 1시 이후". 같은 페이지에 "일 1회"와 "실시간"이 함께 적혀 있어 서로 맞지 않음 | live 운영 중 `ingested_at - available_at` 2주 수집 | 같음 |
| V-07 | `endBasDt` 미만 조건, `numOfRows` 상한, 페이지네이션 | 공식 페이지: `endBasDt` 미만 검색. 상한은 미확인 | probe | 같음 |
| V-08 | 2026~2027 KRX 휴장일 (대체공휴일, 연말 휴장) | 미확인 | KRX 공지 대조, 관측 데이터 대조 | `configs/krx_calendar.yaml` 주석 |
| V-09 | 실제 데이터 기반 **집계 지표·화면**을 공개할 수 있는지 | 공공누리 제4유형, 제3자 재배포 금지 확인. 집계치 허용 여부는 미확인 | 금융위·한국거래소 문의 | `docs/verification-log.md` |
| V-10 | 모델 성능 (Brier, Δ) | **[측정 전]** | backtest 실행 | `docs/analysis/` |
| V-11 | LightGBM 결과의 플랫폼 간 결정성 | **[가정]** | 로컬(macOS)과 CI(Linux) 해시 비교 | README |

---

**승인 요청 사항**: §0의 결정(특히 D1 라벨 식과 D2 예측 시각 16:00 KST), §3.1 기간 구분, §8 일정이 맞으면 W1부터 착수합니다.
