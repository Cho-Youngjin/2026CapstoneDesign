# Q 표 고정 기록 (2026-12-02 00:20, 새 정답 기록을 보기 전)

이번 주 팀원(SM-F766N)이 정답 기록 5~6회를 더 보낸다. 그 기록을 보기 **전에** 폰에 넣을 Q 표와 평가 방법을 여기 고정한다.
새 기록은 표를 고르거나 배우는 데 쓰지 않고, 아래 방법으로 한 번만 평가한다.

## 고정한 표

| 표 | 용도 | SHA-256 (q_tables.dart의 그 표 블록 9줄, LF 이음) |
|---|---|---|
| `fixed_since_sq_retry_l0.7_e5` | 기본(`table=`) | `15fd7373d71b56a7b96fb36b90501099440f6f2495d29f846e634c2eefba1359` |
| `fixed_since_sq_retry_l1_e5` | 배터리 20% 미만(`table_low=`) | `9f2dfce5334f5bb5056d9c20c76ce2744c67a3581b7e4211eec75979d018f6d7` |

`packages/footstep_core/lib/src/policies/q_tables.dart` 전체 SHA-256: `da3fd2e9842dcedcc3ec7e532de8f29daf16983de156759b3866041a1814abbb`

- 학습: 평가용 14세션 + pilot 4세션 전체, 표 기반 Q-학습 120바퀴, 씨앗 0~4로 따로 배운 Q 값의 평균(앙상블).
- 설정: 고정 보폭 0.75m, 상태 = 기본 144칸 × 마지막 성공 측위 뒤 경과 시간 4칸, 제곱 보상(탈것 구간 제외),
  실패 중 47걸음 재시도 안전장치(retry), λ = 0.7(기본)·1(부족).
- 재현: `research`에서 `python -m analysis.qlearn --export "…,fixed_since_sq_retry_l0.7_e5=fixed:0.7:since+square+retry:seeds=5,fixed_since_sq_retry_l1_e5=fixed:1:since+square+retry:seeds=5"`.
- Dart 재생과 시뮬레이터 측위 시각: 평가용 14세션 모두 같음(2026-12-02 00:20).

## 이 표를 고른 과정 (사후 선택이 섞여 있음)

- 2026-12-01 밤 약 60개 설정을 같은 14세션의 한 세션씩 빼는 평가(LOSO)로 견준 뒤 since + square를 골랐다.
- 씨앗 0 표 하나가 지하철 세션에서 무너진 것(걷기 P95 250m)을 보고 씨앗 평균을 더했고, 평균 표도 LOSO에서 한 세션이
  무너진 것(264m)을 보고 retry 안전장치를 더했다. 둘 다 결과를 본 뒤 더한 규칙이다.
- 그 뒤 LOSO(5씨앗 평균 표): 측위 87.1회/h, 걷기 P95 평균 5.1m·중앙 5.1m·최대 14.8m
  (재생 B 115회/h·5.2m, D 97회/h·10.7m).

## 새 정답 기록 평가 방법 (미리 정함)

1. 대상: 2026-12-02부터 받은 팀원 정답 기록 전부(sessions.yaml에 `use: holdout`으로 등록). 빼는 기록이 있으면 이유를 적는다.
2. 재생: 위 기본 표(`q_table table=fixed_since_sq_retry_l0.7_e5`, os 감지기, ttff 0)와 B(fixed_30s), D(step_budget[os] e_m=50),
   새 D(e_m=50 vehicle_gap_s=30)를 같은 세션에 재생한다.
3. 주 지표: 측위/h, 걷기·정지 P95(local straight, 탑승~하차 표시 구간 제외). 부 지표: 서버 hybrid 복원 걷기 P95, 탈것 P95.
4. 비교: 세션 짝 비교(정확한 부호순위 검정), Q 대 B·D. 세션이 5~6개라 p값은 약하다 — 방향과 세션별 값을 함께 보인다.
5. 결과가 나빠도 표를 바꾸지 않고 그대로 보고한다.

실행(2026-12-03 준비, 위 1~4를 그대로 옮긴 것): `research`에서
`python -m analysis.run --config experiments_holdout.yaml` → `python -m analysis.holdout_report`
(세션별 표 `results/holdout/holdout_sessions.csv`, 짝 비교 `holdout_paired.csv`). hybrid는 서버 18090·한국 OSRM이 켜져 있어야 한다.
`use: holdout` 세션은 qlearn·qnested·tune이 읽지 않는다(그 코드는 pilot·eval만 읽는다).

## 2026-12-04 holdout 도착과 추가 비교 (결과를 보기 전에 적음)

- 받은 기록: 팀원 정답 기록 4개(12/3 07:20·13:03, 12/4 09:04·13:58). 예정한 5~6개보다 적다. 빼는 기록 없음.
  12/4 09:04는 팀원 메모('하차 태그 5분 늦음')대로 하차 표시를 5분 앞당겼다(평가용 11/23 기록과 같은 처리, 원본 marks.orig.csv).
- 추가 비교: 위 표를 고정한 뒤(12/4) 폰 걸음 확인 30초 격자로 배운 표 `fixed_since_sq_retry_grid30_l0.7_e5`를 30초 격자로,
  고정 표를 폰 기본 5초 격자로 재생해 견준다(experiments_holdout.yaml 아래 두 run). 주 비교(위 1~4)는 바꾸지 않는다.
  30초는 평가용 14세션 LOSO 결과를 보고 고른 값이라, 이 holdout이 그 선택을 처음 따로 확인하는 자리다.
