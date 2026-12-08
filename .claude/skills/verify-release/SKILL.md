---
name: verify-release
description: 합성 데이터로 PostgreSQL 마이그레이션, 배치 재실행, FastAPI 계약과 Playwright까지 검증하고 릴리스 증거를 기록한다.
---

1. `docs/tasks.md`의 릴리스 조건과 `scripts/verify-profile`을 읽는다. 릴리스 검증은 `comparison` 프로필의 결과로 판정한다.
2. 저장소 루트에서 `BRIER_REQUIRE_COMPARISON=1 ./scripts/verify.sh full`을 실행한다. 스크립트는 임시 PostgreSQL을 사용하고, 마이그레이션 후 합성 배치를 두 번 돌려 실행·예측·평가 표본·점수를 비교한다. 이어 pytest의 API 계약 테스트와 Playwright를 실행한다.
3. 실패한 검사 이름, 재현 명령, 로그 위치를 기록한다. 같은 명령으로 수정 결과를 확인한다. 화면과 API의 일치는 Playwright, 실제 점수의 정확도는 pytest 결과에서 확인한다.
4. 전체 결과와 실행에 사용한 프로필을 `docs/tasks.md`에 남긴다. FSC 인증 실호출과 배포 주소 확인은 별도 증거가 있을 때 완료로 기록한다.
5. 노션 허브 페이지 `Brier`(ID `42faf33e560e80e99400c0e50419c2f8`)의 `개발 단계` DB(`collection://430af33e-560e-81ac-9c23-000b4658c2be`)에 릴리스 검증 결과, 프로필, 로그 경로, 미검증 항목을 기록하고 허브 상단의 진행 현황을 갱신한다. Notion MCP를 쓸 수 없으면 갱신하지 못했다는 사실과 이유를 최종 보고에 남긴다.
