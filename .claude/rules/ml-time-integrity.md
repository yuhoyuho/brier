---
paths:
  - "backend/src/brier/{calendar,features,labels,cli}.py"
  - "backend/src/brier/{db,sources,models,validation}/**/*"
  - "backend/alembic/**/*"
  - "backend/tests/**/*"
  - "configs/**/*"
  - "docs/prediction-timeline.md"
---

# ML 시점 무결성

- 모든 컷오프에 오프셋 있는 시각을 사용한다. 거래일과 월 경계는 KST 거래일 캘린더로 계산한다.
- 라이브 피처에는 공개 시각과 최초 적재 시각을 모두 적용한다. 백필 가정은 `rule_assumed`로 기록하고 화면에서 출처를 구별한다.
- 학습·보정·기준 모델의 라벨 이력과 평가에는 각각의 컷오프를 적용한다. 현재 DB 상태를 과거 시점으로 소급하지 않는다.
- 튜닝 구간과 최종 평가 구간을 분리하고 각 fit의 데이터 범위와 평가 실행의 설정·데이터·코드 버전을 기록한다.
- 금요일 지연 적재, 컷오프 이후 라벨, 한 모델 누락, 재실행을 고정 검증으로 유지한다. 세부 정의는 `docs/prediction-timeline.md`를 따른다.
