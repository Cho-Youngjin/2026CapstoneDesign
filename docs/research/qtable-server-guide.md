# Q 표 서버 배포 (1단계, 2026-12-11)

강화학습 점수표(Q 표)를 앱에 상수로만 두지 않고, 서버가 최신 표 묶음을 내려주고 앱이 받아 쓰게 한다.

- 학습은 지금처럼 연구 PC에서 한다(`research/analysis/qlearn.py`).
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

## 2단계로 이어지는 곳

- 서버 학습을 넣는다면 서버가 받은 정답 기록으로 `qlearn --json-out`을 돌린다.
- 결과를 같은 `qtable.dir/latest.json`에 쓰면 앱 쪽은 바꿀 것이 없다.
- 새 표를 내보내기 전에 기존 표보다 나쁘지 않은지 확인하는 단계(한 세션씩 빼는 평가)를 두는 것이 안전하다.
- 정책이 실제로 측위한 점만 남는 일반 사용자 기록으로 학습하는 것은 별도 연구 과제다. 재생기는 1초 기록이 있어야 아무 행동이나 시험해 볼 수 있다.
