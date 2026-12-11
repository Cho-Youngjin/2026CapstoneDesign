# Q 표 서버 배포(1단계)와 서버 학습(2단계) (2026-12-11)

강화학습 점수표(Q 표)를 앱에 상수로만 두지 않고, 서버가 최신 표 묶음을 내려주고 앱이 받아 쓰게 한다.
2단계부터는 서버가 폰이 올린 정답 기록으로 직접 다시 학습할 수도 있다(문서 뒷부분).

- 1단계에서 학습은 연구 PC에서 한다(`research/analysis/qlearn.py`).
- 서버는 받은 파일의 형식만 확인해 그대로 내려준다.
- 계획서: `docs/superpowers/plans/2026-12-11-qtable-server-delivery.md`

```text
연구 PC                       서버                         앱(실험 화면)
qlearn --json-out  ──복사──▶  qtable.dir/latest.json  ──▶  [서버에서 다시 받기] → 파일 캐시
                              GET /api/qtables/latest       table=server table_low=server_low
                                                            → 표를 PolicyChoice에 실어 기록 서비스로
```

## 묶음 형식

```json
{
  "version": "2026-12-11T10:00:00Z",
  "default": "fixed_since_sq_retry_l0.7_e5",
  "low": "fixed_since_sq_retry_l1_e5",
  "tables": {
    "fixed_since_sq_retry_l0.7_e5": {
      "variant": "fixed", "lam": 0.7,
      "waitsS": [15, 30, 60, 120, 300, 600],
      "budgetsM": [35.0, 50.0, 75.0, null],
      "actions": [/* 상태 576개마다 행동 번호 */],
      "extra": ["since"], "retry": true
    }
  }
}
```

- `budgetsM`의 `null`은 걸음 예산 없음(무한대)이다. JSON에는 Infinity가 없어서 null로 쓴다.
- `low`는 배터리 20% 미만에서 쓰는 표다. 없으면 `null`이다.
- 앱은 받을 때 다시 검사하고(`QTableBundle`), 틀린 묶음은 쓰지 않는다. 검사 항목은 상태 수(기본 144 × 특징 칸), 행동 번호 범위, 모르는 특징이다.

## 묶음 만들기

**새로 학습해서 (보통 이쪽)** — `research`에서 실행한다:

```bash
.venv/Scripts/python -m analysis.qlearn \
  --export "이름=변형:λ[:옵션][:seeds=N],..." \
  --json-out results/qtables/<파일>.json \
  [--json-default <기본 표 이름>] [--json-low <부족 표 이름>]
```

- `--json-out`을 주면 `q_tables.dart`를 건드리지 않고 JSON만 쓴다.
- `version`은 만든 시각(UTC)이다.
- `--json-default`를 안 주면 `--export`의 첫 표가 기본 표가 된다.

**앱에 든 고정 표 그대로 (시연·비교용)** — `packages/footstep_core`에서 실행한다:

```bash
dart run footstep_core:qtable_bundle export --default fixed_since_sq_retry_l0.7_e5 \
  --low fixed_since_sq_retry_l1_e5 --version frozen-2026-12-02 --out ../../server/data/qtables/latest.json
dart run footstep_core:qtable_bundle check <묶음 파일>   # 앱에 든 같은 이름 표와 행동까지 같은지
```

## 서버에 두기

- 서버의 `qtable.dir`(환경변수 `QTABLE_DIR`, 기본 `server/data/qtables`)에 `latest.json`으로 복사한다.
- 파일을 바꾸면 다음 요청부터 반영된다. 서버를 다시 켤 필요가 없다.
- `server/data/`는 `.gitignore` 대상이라 커밋되지 않는다.
- 엔드포인트: `GET /api/qtables/latest` (`docs/api-spec.md` 11절). 묶음이 없거나 형식이 틀리면 404다.

## 앱에서 쓰기

1. 실험 화면의 **서버 점수표** 줄에서 **[서버에서 다시 받기]**를 누른다.
   - 받은 묶음은 앱 지원 폴더의 `qtables/latest.json`에 캐시된다.
   - 서버에 닿지 않을 때는 마지막으로 받은 표를 쓴다.
2. 정책 `q_table`을 고르고, 파라미터에 `table=server table_low=server_low`를 적는다. 상수 표 이름을 적으면 예전처럼 상수 표를 쓴다.
3. 기록을 시작하면 표 내용이 `PolicyChoice.qTables`에 실려 기록 서비스 isolate로 간다.
   - 서비스는 화면의 메모리를 볼 수 없어서 표 내용을 설정에 담아 보낸다.
   - `meta.json`의 `policy.qTables`·`policy.qTableVersion`에 그대로 남는다. 나중에 어떤 표로 기록했는지 알 수 있다.
4. 묶음 없이 `table=server`를 적으면 기록을 시작하기 전에 화면에 오류가 뜬다.

**바꾸지 않은 것:**
- 여행 기록 모드의 정책(`tripPolicyChoice`, 걸음 적응 모델)
- 앱에 든 상수 표(`q_tables.dart`)

## 다시 학습한 표와 고정 표 비교 (2026-12-11)

고정 기록(`q-table-freeze.md`)의 학습 설정(평가 14 + pilot 4세션, 120바퀴, 씨앗 0~4 평균)으로 다시 학습했다. `--json-out`으로 내보낸 뒤 `qtable_bundle check`로 앱의 고정 표와 비교한 결과다.

| 표 | 결과 |
|---|---|
| `fixed_since_sq_retry_l0.7_e5` (기본) | 상태 576개 모두 행동이 같음 |
| `fixed_since_sq_retry_l1_e5` (배터리 부족) | 상태 576개 모두 행동이 같음 |

- 표 두 개를 학습하는 데 연구 PC에서 228초가 걸렸다.
- 연구 PC 학습 → JSON 묶음 → 앱 경로가 고정 표를 그대로 재현한다.
- 고정 표의 재생 결과(Python 시뮬레이터와 Dart 재생 14/14 일치, 폰 행동 74/74 일치)는 서버에서 받은 표에도 그대로 해당한다.

실행한 명령:

```bash
# research
.venv/Scripts/python -m analysis.qlearn --export "fixed_since_sq_retry_l0.7_e5=fixed:0.7:since+square+retry:seeds=5,fixed_since_sq_retry_l1_e5=fixed:1:since+square+retry:seeds=5" --json-out results/qtables/retrain.json --json-low fixed_since_sq_retry_l1_e5
# packages/footstep_core
dart run footstep_core:qtable_bundle check ../../research/results/qtables/retrain.json
```

# 2단계: 서버에서 학습 (2026-12-11)

폰이 올린 정답 기록 세션으로 서버가 Q 표를 다시 배운다. 지금 표보다 나쁘지 않으면 `latest.json`을 바꾸고, 앱은 1단계 경로(**[서버에서 다시 받기]**)로 받는다.

- 계획서: `docs/superpowers/plans/2026-12-11-qtable-server-training.md`
- API: `docs/api-spec.md` 11절

```text
앱(실험 화면)                     서버(Spring)                              research 코드
세션 목록 [올리기] ─zip─▶ POST /sessions → sessions-dir/<id>/
[서버에서 다시 학습] ───▶ POST /train ──하위 프로세스──▶ python -m analysis.server_train
[학습 상태 보기] ◀────── GET /train  ◀── train-report.json ──  선별 → 학습 → 지금 표와 비교
                                     통과면 candidate.json → latest.json (이전 표는 history/)
[서버에서 다시 받기] ◀── GET /latest
```

## 학습 알고리즘을 Python 그대로 쓰는 이유

- `qlearn.py` 시뮬레이터는 Dart 재생과 14/14, 폰 행동과 74/74가 일치한다는 검증을 거쳤다.
- Java로 다시 짜면 그 일치를 처음부터 다시 증명해야 한다.
- 그래서 서버는 같은 코드를 하위 프로세스로 부르고, 서버 쪽 일은 세 가지만 맡는다.
  - 세션 받기와 검사
  - 학습 실행과 상태 관리
  - 통과한 표로 교체

## 서버에서 하는 일

1. **세션 받기**(`TrainingSessionStore`)
   - 정답 기록(`groundTruth`)만 받는다.
   - zip 안의 세션 파일 7개만 `sessions-dir/<sessionId>/`에 풀고, 다른 파일은 버린다.
   - 같은 세션을 두 번 올리면 한 번만 저장한다.
2. **자동 선별**(`server_train.check_session`)
   - 서버에는 사람이 고른 세션 목록(`path_metrics.csv`)이 없어서 규칙으로 고른다.
   - 정상 종료, 10분 이상, 정답 점 초당 0.3개 이상, 걸음 100 이상이어야 한다.
   - 기존 학습 세션 18개는 모두 통과한다. 몇 초짜리 세션과 걸음이 0인 세션은 빠진다.
3. **학습**: 고정 표와 같은 설정이다. 두 표 모두 `fixed`, `since+square+retry`, 120바퀴, 씨앗 0~4 평균이다.
   - 기본 표: λ 0.7
   - 배터리 부족 표: λ 1
4. **비교**: 새 기본 표와 지금 기본 표를 학습 세션에서 재생한다.
   - 걷기 P95 중앙값과 시간당 측위 평균이 모두 지금 표보다 10% 넘게 나빠지지 않아야 통과한다.
   - 세션이 5개 미만이면 떨어진다.
   - 지금 표가 없으면 통과한다.
   - 학습한 세션으로 재는 것이라 일반화 성능을 보장하지는 않는다. 망가진 표가 폰에 바로 가지 않게 막는 장치다. 한 세션씩 빼는 평가는 14배 오래 걸려 연구 PC에서 한다.
5. **교체**: 지금 `latest.json`을 `history/<버전>.json`에 남기고 새 묶음으로 바꾼다.
   - 떨어지면 `candidate.json`과 보고서만 남는다.

## 켜는 법 (로컬)

`server/.env`에 적는다. 서버를 다시 켜야 반영된다. 이 파일은 자바 properties 형식이라 줄 끝 주석을 쓰지 못한다.
설명은 따로 `#` 줄에 둔다.

```properties
# 비우면 학습 API가 503
QTABLE_TRAIN_PYTHON=../research/.venv/Scripts/python.exe
# 시연용으로 빨리 돌릴 때만
# QTABLE_TRAIN_ARGS=--seeds 1 --epochs 20
```

- 학습은 `server/`에서 본 `../research`(`QTABLE_TRAIN_WORKDIR`)에서 돈다.
- 세션은 `server/data/qtables/sessions`(`QTABLE_SESSIONS_DIR`)에 쌓인다.
  - `server/data/`는 커밋되지 않는다.
  - 세션에는 좌표가 들어 있으니 이 폴더를 공유하지 않는다.
- 학습 하나에 약 5분이 걸린다. 한 번에 하나만 돌고, 상태는 서버 메모리에 있다(서버를 다시 켜면 `IDLE`).

## 앱에서 쓰기

1. 실험 화면 세션 목록에서 정상 종료한 정답 기록 옆의 **올리기**(구름) 버튼을 누른다.
2. 점수표 패널에서 **[서버에서 다시 학습]**을 누른다.
3. 몇 분 뒤 **[학습 상태 보기]**를 누른다. 결과는 둘 중 하나다.
   - "새 표 …로 바꿨어요": **[서버에서 다시 받기]**를 눌러 새 표를 받는다.
   - "지금 표를 그대로 둬요 — <이유>": 서버 표는 바뀌지 않는다.

## 2단계 결과 (2026-12-11, 로컬 서버 실제 실행)

### 실행 조건

- 서버: `local` 프로필, 포트 9090. 데이터 폴더는 `server/data`가 아닌 임시 폴더를 썼다.
- 세션: 기존 학습 세션 18개(평가용 14 + pilot 4)를 zip으로 묶어 `POST /api/qtables/sessions`로 올렸다.
  - 18개 모두 201을 받았다. zip 크기는 1.3~16.2MB였다.
  - 같은 세션을 다시 올리면 200(`created:false`), zip이 아닌 파일은 400이었다.

### 두 번 학습한 결과

| 회차 | 지금 표 | 결과 | 걸린 시간 |
|---|---|---|---|
| 1 | 고정 표(`frozen-2026-12-02`) | `REJECTED`(그대로 둠) | 318초 |
| 2 | 없음(서버 첫 학습을 흉내 냄) | `PUBLISHED`. `GET /latest`가 새 버전 `2026-12-11T15:03:32Z`를 내려줬다 | 280초 |

1회차에 학습 도중 다시 시작하면 409였다. 두 회차의 점수(학습 세션 18개 재생)는 다음과 같다.

| 표 | 걷기 P95 중앙값 | 시간당 측위 |
|---|---|---|
| 서버가 배운 표 | 5.64 m | 84.6회 |
| 고정 표 | 4.44 m | 92.0회 |

- 서버 표는 측위를 8% 덜 하는 대신 P95가 27% 크다. 10% 기준을 넘어서 1회차는 교체되지 않았다.
- 서버가 배운 표와 고정 표의 행동이 같은 상태 수는 다음과 같다.
  - 기본 표: 576개 중 432개
  - 배터리 부족 표: 576개 중 424개
- 서버 표는 footstep_core(`qtable_bundle check`)가 정상으로 읽었다.

### 왜 같은 세션인데 다른 표가 나왔나: 세션 넣는 순서

- 학습은 바퀴마다 세션 순서를 씨앗으로 섞는다. 섞기 전의 처음 순서가 다르면 결과가 달라진다.
  - 연구 PC 순서: 평가용 이름순, 그다음 pilot 이름순
  - 서버 순서: 전체 이름순(서버는 평가용과 pilot의 구분을 모른다)
- 확인 방법: 서버와 같은 코드·세션으로 연구 PC 순서만 맞춰 다시 학습했다.
- 결과: 두 표 모두 상태 576개의 행동이 고정 표와 같았다.
- 결론: 차이는 처음 순서 하나에서 온다. 씨앗 5개를 평균해도 Q-학습 결과가 데이터 순서에 꽤 민감하다는 뜻이다.
- 그래서 서버가 새 표를 비교 없이 바로 내보내면 안 된다. 1회차의 `REJECTED`가 그 안전장치가 동작한 경우다.

## 3단계로 이어지는 곳

- 정책이 실제로 측위한 점만 남는 일반 사용자 기록으로 학습하는 것은 별도 연구 과제다. 재생기는 1초 기록이 있어야 아무 행동이나 시험해 볼 수 있다.
- 교체 조건을 학습 세션 재생 대신 따로 둔 세션(최근에 올라온 세션 등)으로 재면 일반화를 더 잘 본다.
