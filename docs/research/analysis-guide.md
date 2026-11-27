# 분석 실행 안내 (R6)

세션 폴더를 재생하고 복원해 지표·그래프를 만든다. 설계는 `docs/superpowers/specs/2026-11-07-footstep-research-implementation-design.md` 7장이다. 재생기·걸음 감지·복원 API 안내는 `replay-guide.md`·`steps-guide.md`·`route-guide.md`에 있다.

## 1. 준비 (처음 한 번)

Git Bash에서 `research/`로 가서 가상환경을 만든다. Python 3.10 이상이면 된다.

```bash
cd research
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m pytest          # 105 passed
```

`dart`가 PATH에 있어야 한다(재생기를 부른다). 없으면 `experiments.yaml`의 `dart:`에 `C:/flutter/bin/dart.bat`처럼 적는다. `packages/footstep_core/`에서 `dart pub get`을 한 번 해 둔다.

## 2. 세션 등록 — `sessions.yaml`

세션 폴더를 `research/data/sessions/<id>/`에 두고(`recording-guide.md` 3절) 목록에 적는다.

```yaml
sessions:
  - id: 20261120-101500-groundTruth
    use: pilot          # pilot | eval | battery
    course: 골목 도보 + 카페 15분 + 버스 4정거장
    carry: mixed
```

- `pilot`: 파라미터(β·σ 하한, 걸음 감지기, E)를 정할 때만 쓴다.
- `eval`: 평가용. **파라미터를 정할 때 보지 않는다**(설계 7-1). 그래프는 eval 세션이 하나라도 있으면 eval만 그린다.
- `battery`: 배터리 실험 한 회(정책 실행 모드 세션 + `batterystats.txt`, `battery-experiment-guide.md`). 방식 이름은 `meta.json`의 `policy`에서 정해진다.

## 3. 실행

```bash
cd research
.venv/Scripts/python -m analysis.run --config experiments.yaml
```

| 옵션 | 뜻 |
|---|---|
| `--no-reconstruct` | 서버 복원을 건너뛴다(`local_straight`만) |
| `--session <id>` | 이 세션만(여러 번 줄 수 있다). `sessions.yaml`에 없는 id는 오류로 멈춘다 |
| `--force` | 재생·복원 캐시를 무시하고 다시 돈다. 재생 CLI나 서버 코드를 바꾼 뒤에 쓴다 |
| `--data-dir`·`--results-dir` | 세션·결과 폴더를 바꾼다 |
| `--no-plots` | 그래프를 만들지 않는다 |

도는 순서: 세션마다 `runs`의 재생(정책 × 설정을 모두 곱한 조합) → 복원 방법마다 경로 → 지표. `step_detectors`마다 steps CLI → 걸음 지표. `battery` 세션 → 배터리 지표. 재생 결과(`results/replay/`)와 서버 응답(`results/recon/`)은 캐시라, 지표만 고쳐 다시 돌리면 몇 초 안에 끝난다. 처음에는 세션 하나에 1~2분 걸린다(재생 25개 + 걸음 감지 3개).

세션 하나가 망가져도(깨진 `meta.json`, 빠진 `summary.json` 등) 나머지 세션은 계속 돈다. 망가진 세션·재생은 `skipped.csv`에 이유를 남기고 건너뛴다.

**복원 서버** — `route-guide.md` 1·2절대로 로컬 OSRM과 서버(`local` 프로필, `dev-fake-token`)를 띄운다. `experiments.yaml`의 `reconstruct.server_url`의 포트를 서버와 맞춘다. 서버 토큰은 `reconstruct.token`(기본 `dev-fake-token`)이고, 환경변수 `TF_TOKEN`이 있으면 그 값이 우선한다.
- 서버에 연결하지 못하면(연결 실패·연결 시간 초과) 남은 복원 호출을 모두 건너뛰고 `skipped.csv`에 이유를 남긴다. `local_straight` 지표는 그대로 나온다.
- 읽기 시간 초과(`ReadTimeout`)는 느린 `hmm_steps` 요청 하나가 길어진 것일 수 있어 그 호출 하나(그 방법)만 건너뛴다. 서버가 꺼졌다고 보지 않으므로 다음 호출은 보낸다.
- 401/403(`ReconstructAuthError`)은 토큰이 틀린 것이라 이어 돌아도 소용이 없다. 실행을 멈춘다 — `TF_TOKEN`이나 `reconstruct.token`을 고친다.
- 서버는 떴는데 OSRM이 없으면 도로 맞춤 방법이 모두 직선 대체(`fallback: true`)가 된다. 그 결과를 방법 이름으로 내면 오해를 부르므로 `skipped.csv`로 보낸다(`skip_all_fallback: true`). 점이 하나뿐인 재생(`hourly`)은 대체할 것이 없어 그대로 남는다.
- 모든 구간이 직선 대체인 응답은 캐시에 쓰지 않는다. OSRM을 켠 뒤 다시 돌리면 바로 새로 받는다. 캐시 키에는 `hmm` 조정값(β·σ 하한)도 들어 있어 값이 다르면 다른 캐시다.
- 서버 코드나 OSRM 데이터를 바꾼 뒤에는 `--force`로 다시 돈다.

## 4. β·σ 하한 정하기 (pilot만)

```bash
.venv/Scripts/python -m analysis.tune --config experiments.yaml
```

- `tune.runs`의 재생(기본 `step_budget[adaptive] e_m=50`)을 pilot 세션마다 `hmm_steps`로 β ∈ {2, 5, 10, 20, 50}m × σ 하한 ∈ {3, 5, 10}m 복원하고, 경로 오차 P95의 세션 평균이 가장 작은 조합을 고른다(같으면 작은 β·σ).
- **완전한 칸만** 고를 수 있다. P95가 나온 (세션 × 재생) 수가 가장 꽉 찬 칸보다 적은 칸은 `hmm_grid.csv`의 `complete`가 False로 표에만 남는다 — 쉬운 세션만 평균 낸 칸이 우연히 이기는 것을 막는다.
- 결과: `results/hmm_grid.csv`, `results/hmm_grid_by_session.csv`, `results/hmm_best.json`. 두 표에 `fallback_share`(서버가 직선으로 대신 채운 구간 비율) 열이 있다. 0이 아니면 그 칸의 P95는 HMM 결과와 직선이 섞인 값이니 고른 조합의 `fallback_share`를 꼭 본다. 고른 값을 `experiments.yaml`의 `reconstruct.methods`에 `{name: hmm_steps_tuned, method: hmm_steps, hmm: {betaM: …, sigmaMinM: …}}`로 고정하고 eval을 돌린다.
- 종료 코드: 0 성공 / 1 결과 없음(pilot 세션 없음, `tune.runs` 비어 있음, 고를 수 있는 칸 없음 — 이때 `hmm_best.json`은 만들지 않는다) / 2 서버·OSRM을 쓸 수 없음(모든 구간이 직선이면 β·σ를 비교할 수 없다) / 3 재생 CLI(dart) 오류.

## 5. 결과 파일 (`research/results/`, 커밋하지 않는다)

| 파일 | 내용 |
|---|---|
| `path_metrics.csv` | 재생 × 복원 방법마다: 정답 점 수, 경로까지 거리 평균·P95(전체·도보·탈것), 복원 경로 길이·정답 이동거리·이동거리 오차 %, 측위 횟수, 시간당 측위, 추정 GPS 켜짐(초), fallback 구간 비율(`fallback_share`), **정답도 도로에 맞춘 오차**(`road_mean_m`·`road_p95_m`·`road_walk_p95_m`·`road_vehicle_p95_m`, 도로에 맞춘 정답 점 비율 `road_matched_share`) |
| `stay_metrics.csv` | 재생마다: 검출·정답 머문 곳 수, 일치 수, 정밀도·재현율·F1 |
| `step_metrics.csv` | 세션 × 감지기: 총 걸음, 걸음 수 오차(Σ 기준 부호 있는 %·구간별 \|%\| 평균), 탈것 가짜 걸음(합·분당), 보행 판정 정밀도·재현율, 첫 걸음까지 지연(초) |
| `step_counts_by_carry.csv` | 걸음 세기 구간마다 휴대 위치·직접 센 수·감지 수·오차 % |
| `battery_runs.csv` | 배터리 회차마다: 방식, 체제(`regime`: meta.json의 `cpu.mode`, 없으면 `awake`), 제외 사유, 자른 시각(`until_ms`), 잰 시간, mAh, 시간당 mAh, 계단 맞춤 여부, 잰 방법(`mah_source`: `battery_csv` 또는 `gauge`), 전류 평균(mA, 수면 체제는 비움), 체류 구간 시간·시간당 mAh(`still_*`), batterystats GPS 시간(전체·앱), 추정 GPS 켜짐 |
| `battery_summary.csv` | 방식·체제마다 n, 계단 맞춤 회차 수(`n_aligned`), 전하량 이력으로 잰 회차 수(`n_gauge`), 시간당 mAh 평균·표준편차·부트스트랩 95% 구간(`_lo`·`_hi`), 기준 방식(`battery.baseline`)의 같은 체제 평균을 뺀 값(`net_mah_per_h`), 체류 소모 평균, 하루 예상 소모(`day_mah` = 이동 × `battery.day.moving_h` + 체류 × `still_h`), 전류 평균, 앱 GPS 시간 평균 |
| `paired_stats.csv` | 같은 세션에서 `stats.target`(제안 방식)과 각 재생을 짝지은 비교: 지표마다 세션 수, 이긴·진·비긴 세션 수, 부호 검정 p(정확 이항, 양측), 평균, 평균 비율(제안 ÷ 기준)과 부트스트랩 95% 구간, 중앙값 차이(기준 − 제안, 양수 = 제안이 좋다)와 구간. `stats.use`의 세션만 쓴다 |
| `energy_runs.csv`·`energy_fit.csv`·`energy_lomo.csv`·`energy_estimates.csv`·`energy_policy.csv`·`energy_paired.csv`·`energy_summary.json` | 배터리 추정 모델(10절) — `experiments.yaml`에 `energy` 블록이 있을 때만 |
| `stride_runs.csv`·`stride_choice.json` | 보폭 학습 평가(11절) — `stride` 블록이 있을 때만 |
| `skipped.csv` | 건너뛴 세션·재생·복원과 이유 |
| `figures/` | `1_tradeoff_fixes.png`·`1_tradeoff_mah.png`(배터리–오차 곡선), `2_battery.png`, `3_stay_f1.png`, `4_steps.png`, `5_reconstruct.png`, `6_tradeoff_energy.png`(배터리 추정–오차, 10절) — 값이 있는 것만 |

- 표가 비어도(한 세션도 못 돌았거나 해당 값이 없어도) 모든 CSV에 머리줄은 쓴다. 열 이름이 없는 빈 파일은 만들지 않는다.
- 걸음 세기·탈것·10분 넘는 머문 곳 표시가 없는 세션 하나를 `--no-reconstruct`로 돌리면 그림은 `1_tradeoff_fixes.png` 하나만 나온다. 나머지는 값이 없거나(배터리·머문 곳·걸음 세기) 복원 방법이 하나뿐이라(5번) 그리지 않는다.

## 6. 지표 정의 (설계 7-2)

- **정답 경로**: `gps.csv` 중 정확도 20m 이하 행을 시각 순으로 정렬한 것(파일 안에서 순서가 섞여 있어도 같은 값이 나온다). 탈것 구간은 `board`~`alight`, 그 밖은 도보다.
- **경로 오차**: 정답 점마다 복원 경로(모든 구간)까지 가장 가까운 거리. 평균과 P95(선형 보간 백분위).
- **이동거리 오차**: (복원 경로 길이 − 정답 이동거리) ÷ 정답 이동거리. 정답 이동거리는 마지막으로 센 점에서 10m(`truth.min_hop_m`) 이상 벗어난 점만 이어 잰다 — 서 있는 동안 GPS가 몇 m씩 흔들린 것이 거리로 쌓이지 않게 하려는 것이다.
- **머문 곳**: 정답은 `arrive`~`depart` 중 10분 이상(출발을 안 눌렀으면 세션 끝까지). 겹친 시간이 두 머문 곳 **각각의** 50% 이상이고 중심이 100m 이내면 일치다. 일대일로, 겹친 시간이 긴 쌍부터 짝짓는다. 정답 구간 안에 GPS 점이 없으면 중심을 몰라 시간만 본다.
  - 정밀도(검출 0개)·재현율(정답 0개)은 분모가 0이면 비운다. F1은 한쪽(검출 또는 정답)만 비어 있으면 0.0이다 — 놓쳤거나 헛검출한 것이라 '틀렸다'는 값이지 '알 수 없다'가 아니다. 양쪽 다 비어 있을 때만 F1도 비운다.
- **보행 판정**: 1초 격자. 정답 보행 = 머문 곳(길이 상관없이)과 탈것 밖. 예측 보행 = `step_states.csv`의 상태가 `walking`.
- **첫 걸음 지연**: 걸음 세기 구간마다 `count_start`에서 첫 감지 걸음까지(초)의 평균.
- **배터리**: 가장 길게 이어진 `plugged=0` 행만 쓴다. 전하량 계단이 처음 바뀐 행 ~ 마지막으로 바뀐 행 사이의 감소 ÷ 시간(계단 변화가 두 번 미만이면 처음 ~ 끝 행). `meta.json` errors에 `restarted by system` 또는 `fallback awake`(수면 체제에서 알람을 걸지 못해 깨움 체제로 돈 회차)가 있는 회차는 평균에서 뺀다. 깨움(`awake`)·수면(`sleep`) 체제는 고정 소모가 달라 요약을 따로 내고, 그림 1(mAh판)·2는 둘을 섞지 않는다(곡선은 수면 체제가 있으면 그것만). 전류(`current_ua`)의 실제 단위는 기종마다 달라 `battery.current_units`에 적는다(SM-S911N은 mA). `n_aligned`와 `n_gauge`의 합이 `n`보다 작으면 일부 회차는 처음~끝 행으로 쟀다는 뜻이다. **수면 체제 회차(2026-11-24부터)**는 `battery.dumps` 폴더의 `batterystats-*.txt` 이력에 남은 전하량 갱신 시각으로 [기록 시작]~[기록 종료](또는 `until`) 전체를 잰다(`analysis/gauge.py`). 자는 동안 전하량이 약 10분에 한 번만 갱신돼 계단 맞춤이 짧은 회차의 앞뒤를 잘라 내기 때문이다. 구간 양 끝은 앞뒤 갱신 사이를 시간으로 잇는다. 덤프가 없거나 계단 맞춤보다 짧게만 덮으면 계단 맞춤 값을 쓴다(`mah_source = battery_csv`). 깨움 체제는 그대로 계단 맞춤이다. **잰 구간은 '출발 ~ 목적지 도착, 중간 체류 제외'다**(`sessions.yaml`의 `until`·`stops`). 중간 체류는 도착 2분 뒤부터 체류 소모(`still_*`)에 넣고, 이동 구간 중 하나라도 잴 수 없으면 값을 내지 않는다. 이 기준은 11/24 B(식당까지만 재면 78.9 mAh/h)와 11/23 D(87.2)의 값을 본 뒤에 정했다. 식당까지만 재면 B가 D보다 낮고 목적지까지 재면 높다. 발표·보고서에 이 두 값을 함께 적는다.  깨움 회차 아홉에 같은 방법을 대 보면 차이는 최대 3.6 mAh/h였다.
- **batterystats GPS 시간**: 파일에서 처음 나오는 `Statistics since …` 구역만 센다(뒤 구역과 겹치면 같은 센서 시간이 두 번 더해진다). 그 구역의 `Sensor GPS: … realtime` 줄을 더한다. 앱 uid는 `Apk <패키지>:` 줄이 든 Uid 묶음에서 찾고, 못 찾으면 앱 몫은 비운다. 기종·Android 버전마다 형식이 달라 최선 노력 값이다 — 비면 `summary.json`의 추정 GPS 켜짐과 전하량만 보고한다.

## 7. 해석할 때 주의

- `local_straight`는 서버 `straight`와 달리 머문 곳 중심 치환·10분 공백(`estimated`) 처리를 하지 않는다. 서버 없이 도는 기준선이다.
- 경로 오차는 '가장 가까운 경로까지 거리'라 시간 순서를 보지 않는다. 같은 길을 되돌아온 경로에서는 오차가 실제보다 작게 나온다.
- **`road_*` 열(2026-11-27)**: 정답 GPS 점은 인도·건물 옆이라 도로 중심선에서 5~10m 떨어져 있어(실측 중앙값), 도로에 맞춘 복원(`osrm_match_radius`·`hmm_steps`)은 기존 오차에서 그만큼 손해를 본다. 그래서 정답 점도 같은 OSRM 도보 도로망에 `/match`로 맞춰(점마다 도로 위 위치, 시각 유지, `analysis/road_truth.py`) 복원 경로와 견준 값을 함께 낸다. 서버 복원을 켤 때만 계산하고 OSRM 주소는 `reconstruct.osrm_url`(기본 `http://localhost:5001`, 환경변수 `TF_OSRM_URL`)이다. 도로에 못 맞춘 정답 점(지하, 단지 안 길 등)은 빼므로 `road_matched_share`가 낮은 세션은 일부 구간만 본 값이다. 결과는 `results/road_truth/<세션>.csv`에 남는다.
- 배터리–오차 곡선(1번 그림)은 본 실험만 그린다(ttff 0, 파라미터가 없거나 `e_m` 하나). 절제 실험·ttff 민감도는 `path_metrics.csv`로 본다. 실기기 mAh판(`1_tradeoff_mah.png`)은 배터리 방식 이름과 재생 이름이 같을 때만 점이 찍힌다(예: `step_budget[adaptive] e_m=50`). 머문 곳 F1(3번 그림)도 본 실험 재생만 그린다. 라벨에 `grid=5s`가 붙은 재생(`os_grid_ms: 5000`)은 수면 체제 D와 같은 조건(OS 걸음을 5초 격자에만 넘김, 설계 2026-11-20 5장)이라 곡선에 넣지 않고 `path_metrics.csv`에서 실기기 D와 견준다. `grid=5s/30s@60s`(적응 격자, 같은 설계 11장)는 11/22 뒤 빌드(v3)의 D와 같은 조건이며 마찬가지로 표에서만 본다.
- 정답 GPS 자체에도 오차가 있다(설계 10장 위험 7). 실내 정지 구간은 정답이 약 7초 간격이다.
- 세션 데이터(`research/data/`)와 결과(`research/results/`)는 커밋하지 않는다. 가상환경(`research/.venv/`)도 올리지 않는다.
- 배터리 회차 검사(`python -m analysis.gps_check <batterystats 덤프>`)는 회차마다 시스템 GPS 켜짐과 CPU 가동 비율(`running`)·`+running` 횟수(CPU가 깬 횟수)를 낸다. 수면 체제 회차의 CPU 가동은 무기록과 비슷해야 한다. 세션이 없는 구간(무기록·Doze 강제)은 `--window "MM-DD HH:MM" "MM-DD HH:MM"`(폰 현지 시각)으로 그 구간만 본다. 명령은 `research/`에서 돌린다.

## 8. 문제가 생기면

- **한글이 깨져 보인다** — `run`·`tune`은 출력 인코딩을 UTF-8로 맞춘다. 재생 CLI(dart)의 오류 출력은 Windows 콘솔 코드 페이지(cp949)로 나오는 경우가 있어 UTF-8과 cp949 둘 다로 읽는다.
- **그림의 한글이 네모로 나온다** — 이 PC에서 한글 글꼴(맑은 고딕·AppleGothic·NanumGothic)을 못 찾으면 경고를 내고 기본 글꼴로 그린다. 글꼴을 설치한 뒤 다시 돌린다(캐시가 있어 몇 초면 끝난다).
- **CSV가 0바이트다** — `adb pull`이 중간에 끊긴 파일 등이다. 없는 파일처럼 빈 표로 읽으므로 분석은 멈추지 않고 그 값만 비어 나온다.
- **`skipped.csv`에 `session`이 보인다** — 그 세션의 파일(`meta.json`·`gps.csv`·`summary.json` 등)이 깨졌다는 뜻이다. 이유 열의 오류 이름과 메시지를 본다. 나머지 세션 결과는 정상이다.
- **`tune`이 2로 끝난다** — 서버나 OSRM이 꺼져 있다(`route-guide.md` 1·2절). 3이면 `dart`가 안 돈다(`dart:` 경로, `dart pub get`).
- **실행이 401/403으로 멈춘다** — `TF_TOKEN` 또는 `reconstruct.token`이 서버 프로필의 토큰과 다르다.
- **`--session`이 오류를 낸다** — id를 `sessions.yaml`에 적은 것과 똑같이 쓴다. 오류 메시지에 있는 id가 나열된다.

## 9. 범위 밖 (선택 과제)

설계 7-2의 위치공유 전송량 비교(현재 5초 고정 ↔ "상태 변화·20m 이동·60초 경과 중 하나면 전송")는 이번 R6에 넣지 않았다. 같은 1초 GPS로 메시지 수와 받는 쪽 위치 오차를 재는 함수 하나(`analysis/share.py`)로 나중에 붙일 수 있다.

## 10. 배터리 추정 모델 (2026-11-21)

설계는 `docs/superpowers/specs/2026-11-21-energy-model-design.md`다. `experiments.yaml`에 `energy` 블록이 있을 때만 돈다.

- 배터리 회차(`use: battery`) 중 `energy.regime`(기본 `sleep`) 체제이고 제외되지 않았고 `min_hours`(0.4시간) 이상인 회차로
  `시간당 mAh = base + c_req × 시간당 단발 측위 요청 + c_cont × 연속 측위 켜짐 비율 + k_os × [걸음 센서(os)] + k_act × [활동 인식]`을
  맞춘다(회차 시간 가중, 계수 0 이상). 특징값은 폰 회차의 `actions.csv`·`fixes.csv`(배터리를 잰 바로 그 구간)와 재생 결과의 같은
  파일(세션 전체)에서 같은 규칙으로 센다.
- 회차가 모자라 맞추지 못한 항은 비운다(`energy_fit.csv`의 `status`: `unsupported`·`collinear`). 그 항이 필요한 회차는 맞추기에서
  빠지고(`energy_runs.csv`의 `why_not = unfitted:<항>`), 그 항이 필요한 재생 설정은 추정하지 않는다(`energy_estimates.csv`의
  `reason = unidentified:<항>`). 가속도 감지기 설정은 수면 체제 모델로 추정하지 않는다(`awake_only`).
- 검증: `energy_runs.csv`의 `loo_predicted`(그 회차를 빼고 맞춘 모델의 예측)와 `energy_lomo.csv`(방식 하나를 통째로 빼고 맞힌 결과).
  발표에서 모델 오차로 말할 숫자는 LOMO다.
- `energy_policy.csv`의 `est_*`는 추정, `measured_*`는 같은 이름의 실측이다. 그림 6은 추정을 빈 점·점선, 실측을 찬 점으로 그린다(`energy_summary.json`의 `weak`이면 제목에 경고를 붙인다). `measured_n`은 배터리 요약(`battery_summary.csv`)의 회차 수라 `min_hours`보다 짧은 회차도 세어져 있을 수 있다 — 모델이 맞추기에 쓴 회차 수와 다를 수 있다(쓴 회차는 `energy_runs.csv`의 `used`).
- 그림 6의 95% 구간은 끝점 그대로 그린다(구간이 점 추정을 품지 않아도 점까지 늘리지 않는다). 한 설정의 추정(재생한 세션 평균)과 경로 오차(복원에 성공한 세션 평균)가 같은 세션 집합일 때만 점을 찍는다 — 복원이 일부 세션에서 실패했으면 그 설정은 빼고 제목에 뺀 개수를 적는다.
- 수면 체제 회차가 없거나 세션이 맞는 설정이 하나도 없으면 그림 6은 그리지 않는다. 회차가 없으면 `energy_summary.json`의 `status`가 `no_runs`이고 추정은 모두 `no_fit`이다.

### 10-1. 계수가 믿을 만한지 읽는 법 (`condition`·`flags`)

회차가 적으면 두 항의 값이 거의 같이 움직여서, 합은 맞아도 항마다 얼마인지는 가려낼 수 없는 경우가 생긴다(예: 요청 수가 60회·61회뿐인 두 회차로 '측위 1회 비용'과 '걸음 센서 비용'을 가르면 측위 0·걸음 센서 20 같은 엉터리가 나온다). 그래서 맞춘 뒤에 아래를 표시한다. 항을 빼지는 않는다 — 수면 체제 자료를 보기 전에 정한 기준이다.

- **`energy_fit.csv`의 `condition`**: 맞춘 항들의 설계 행렬(열을 단위 길이로 맞춘 것)의 조건수다. 클수록 항들이 서로 겹친다. 상수항만 맞췄으면 1이다. 맞춘 항(`status = fitted`)에 같은 값이 들어가고, 못 맞춘 항은 비어 있다.
- **`energy_fit.csv`의 `flags`**: 맞춘 항에 붙는 표시를 ` · `로 잇는다.
  - `weak`: 조건수가 30을 넘는다. 맞춘 항 전체에 붙는다. **항별 분할(측위 1회 비용 대 걸음 센서 비용 등)을 믿지 말고, 합계(재생 설정의 추정 시간당 mAh)만 참고한다.** 발표에서 항 하나의 값을 말하지 않는다.
  - `at_bound`: 계수가 0에 걸렸다(계수는 0 이상으로 제한한다). 그 항의 근거가 없다는 신호다 — 0이라는 값을 '비용이 없다'로 읽지 않는다.
- **`energy_summary.json`**: `condition`(조건수, 모델이 없으면 null), `weak`(true/false), `at_bound`(0에 걸린 항 목록)가 위와 같은 뜻이다. 콘솔의 `[energy]` 줄에도 `주의`로 나온다.
- **`energy_summary.json`의 LOO·LOMO 오차**: `loo_*`는 회차 하나씩 빼고 맞힌 오차, `lomo_*`는 방식 하나를 통째로 빼고 맞힌 오차다. `*_n`은 예측을 낸 수, `*_total`은 전체 수(차이가 크면 모델이 못 맞히는 회차·방식이 많다), `*_mae`는 평균 절대 오차(mAh/h), `*_mean_abs_rel`은 평균 절대 상대 오차(0.1 = 10%)다. **'재지 않은 방식도 추정할 수 있다'는 주장은 LOMO 값(`lomo_mae`·`lomo_mean_abs_rel`·`lomo_n`)에 기댄다** — LOO는 같은 방식의 다른 회차가 남아 있어 더 후하다. LOMO는 방식마다 한 번씩 세므로 방식이 몇 개 안 되면 숫자가 거칠다. 예측을 낸 방식이 없으면 값은 null이다.
- **`energy_policy.csv`의 `interval_reason`**: 95% 구간(`est_lo`·`est_hi`)이 비었을 때 그 이유다. 구간이 있으면 비어 있다. 구간이 없는 것과 구간이 좁은 것은 다르므로 `est_lo`가 비면 먼저 이 열을 본다.
  - `no_bootstrap`: 부트스트랩 모델이 없다(`energy.bootstrap`을 0으로 했거나 맞출 회차가 없다).
  - `unstable`: 부트스트랩 모델의 절반 미만이 그 설정을 추정했다. 구간을 믿을 수 없다.
  - 그 밖의 값(`unidentified:<항>`·`awake_only`·`no_fit`·`no_features`)은 점 추정 자체를 못 낸 이유(`reason`)와 같다.
  - 그림 6은 구간이 없는 추정을 빈 마름모로 그리고 범례에 '구간 없음'을 적는다(폭 0짜리 막대는 좁은 구간처럼 보이기 때문이다).
- 구간은 회차·세션을 다시 뽑은 변동만 담는다. `energy_paired.csv`의 구간은 세션 변동만이고 계수의 불확실성은 들어 있지 않다.
- 값이 빠진 행: `energy_estimates.csv`의 `reason = no_features`는 그 재생의 특징값을 세지 못한 것이다(0으로 채워 추정하지 않는다). 못 센 재생도 행은 남고 `skipped.csv`에 `what = <설정> / energy` 줄이 짝으로 남는다 — 평가용 재생이 전부 못 세도 정책표의 범위(`scope`)는 평가용 그대로다. `energy_runs.csv`의 `why_not`에는 `no_rate`(시간당 mAh가 없거나 무한대)·`bad_hours`(시간이 무한대)도 나온다. 폰 회차의 특징값을 못 세면 `skipped.csv`에 `what = energy` 줄이 남는다(`battery_runs.csv` 행은 그대로다).

## 11. 보폭 학습 평가 (2026-11-21)

설계는 `docs/superpowers/specs/2026-11-21-stride-learning-design.md`다. `step_budget`에 `stride_learn=true`를 주면 보행 예산의
보폭을 정책이 잰 측위로 배운다(재생 전용, 폰 수집은 고정 보폭). `experiments.yaml`에 `stride` 블록이 있을 때 아래가 나온다.

- `stride_runs.csv`: step_budget 재생마다 E·처음 보폭·학습 여부·분위수, 배운 보폭(`learned_m`)·표본 수(`samples`), 측위 수, 예산 맞춤
  — 이웃한 두 단발 측위가 모두 보행 상태이고 뒤 측위까지 20걸음 이상·120초 안·두 오차 20m 이하인 쌍(`pairs`)에서 (앞 측위 오차 +
  두 측위 사이 직선거리) ÷ 예산의 중앙값(`ratio_median`)·90백분위(`ratio_p90`)·1을 넘은 비율(`exceed_rate`). 예산은 E이고, 세션
  `battery.csv`의 잔량이 20% 미만인 구간은 정책처럼 2E로 나눈다(쌍 사이에 20% 경계를 넘은 쌍은 어느 예산인지 몰라 뺀다). 초과율이
  높을수록 보폭을 작게 잡았다는 뜻이지만, 걷는 보폭을 맞게 넣어도 0이 되지는 않는다(아래 '읽을 때 주의').
- `stride_choice.json`: **pilot 세션만** 보고 고른 학습판. 학습판(분위수 0.75)의 pilot 초과율이 고정판보다 `max_extra_exceed`(0.05)
  넘게 높으면 `fallback_run`(분위수 0.9)을 고른다. 고정판·학습판 행이 모두 있는 pilot 세션만 견준다 — 재생 하나가 실패해 한 판만
  있는 세션은 빼고 `pilot_sessions_unmatched`와 `reason`에 적는다(`pilot_sessions`는 견준 세션). 고른 판이 `learn_run`이 아니면
  `stats.target`·`energy.plot_extra_runs`와 본 비교 재생(E 25·50·100)의 분위수를 그 판으로 바꿔 다시 돈다.
- 학습판 대 고정판의 세션 짝 비교는 `paired_stats.csv`(`stats.target`에 학습판이 있다)와 `energy_paired.csv`(추정 배터리)에 있다.
- 처음 보폭을 틀리게 둔 재생(`stride_m=0.6·0.9`)으로 고정판과 학습판의 흔들림을 견준다(설계 5장).
- 밝혀 둘 것: 예산 맞춤의 쌍 조건(20걸음·120초·오차 20m)은 첫 실행(모든 세션 출력)을 본 뒤, 걸음 예산과 상관없는 쌍(멈춤 확인·큰 오차)을
  빼려고 정했다. 평가 지표 정의를 전체 자료를 보고 다듬은 것이므로 보고서에 그렇게 적는다(설계 6장). 정책·추정기의 값과 pilot 규칙은
  그 출력을 보고 바꾸지 않았다. 이 밝힘은 `stride_choice.json`의 `note`에도 남고, 같은 파일의 `decided_by`가 `rule`이면 pilot 규칙이
  견주어 고른 것, `no_comparison`이면 pilot 쌍이 없어 견주지 못하고 기본 학습판(`learn_run`)을 둔 것이다.
- 읽을 때 주의(2026-11-21 현재 자료로 최종 코드를 재생한 집계): 긴 세션 셋(재생 측위 170개 이상)에서 고정 보폭 재생의 초과율은
  0.6m에서 쌍의 56~85%, 0.75m에서 23~31%, 0.9m에서 4~10%였다. 예산을 지키려면 걷는 보폭보다 큰 유효 보폭이 필요하다(측위 오차와 경로 굴곡 때문으로 보지만 따로 가르지는
  않았다). 그래서 걷는 보폭을 배우는 것만으로는 초과율이 줄지 않았다(pilot 28.2% 대 고정 0.75m 23.9%, 분위수 0.75는 한도 5%p 안이라
  유지). 학습판의 배운 보폭은 세션마다 0.60~0.76m(대부분 0.66~0.74m)로 기본값과 비슷했고, eval 두 세션의 짝 비교에서는 차이가 없었다
  (설계 8장).
