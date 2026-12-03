# 정책 실행 모드에서 CPU를 재우는 기록(수면 체제) 설계

2026-11-20. 배터리 실험의 고정 소모를 없애려는 개선판이다. 연구 설계 문서
`2026-11-07-footstep-research-implementation-design.md`의 4-1(기록 서비스)·5-5(정책 실행 모드)·10장 위험 3(화면이 꺼지면
타이머가 늦게 깸)을 고친다.

## 1. 왜 고치나

- 기록하지 않을 때 S23은 약 35.7 mAh/h를 쓴다(11/18 무기록 1시간). 기록 중에는 측위가 거의 없는 정책도 100~200 mA를 썼다.
- 원인은 기록 서비스다. flutter_foreground_task를 `allowWakeLock: true`로 켜서 세션 내내 타임아웃 없는 `PARTIAL_WAKE_LOCK`
  (`ForegroundService:WakeLock`)을 잡는다. 11/19 A 회차 동안 batterystats history에 `-running`이 한 번도 없다. CPU가 한 번도
  잠들지 않았다는 뜻이다.
- CPU가 계속 깨어 있으면 정책마다 다른 GPS 사용량보다 고정 소모가 더 커서 정책 차이가 보이지 않는다.
- wakelock만 끄면 안 된다. 5초 tick, 정책의 `WakeAt`(`TimerWakeScheduler`), 측위 감시 타이머, geolocator의 제한 시간,
  pedometer의 'stopped' 판정이 모두 Dart 타이머다. Dart 타이머는 CPU가 잠든 동안 흐르지 않아서 정책이 제때 깨지 못한다.

## 2. 범위

| 기록 | 체제 | 이유 |
|---|---|---|
| 정책 실행 모드 중 가속도를 쓰지 않는 것(A·B·C·D[os]·E) | **수면(sleep)** — 이 설계 | 배터리 실험 대상 |
| 정책 실행 모드 중 가속도 감지기(adaptive·brajdic) | 깨움(awake) — 지금 그대로 | 비깨움 가속도는 FIFO가 넘치면 버려지고 이벤트 시각이 무너진다 |
| 정답 기록 모드 | 깨움 — 지금 그대로 | 1초 GPS·50Hz 가속도라 원래 깨어 있어야 한다 |
| 여행 기록 | 깨움 — 지금 그대로 | adaptive(가속도) 감지기를 쓴다. 바꾸려면 감지기부터 바꿔야 한다(이번 범위 밖) |

`footstep_core`의 정책·실행기 코드는 바꾸지 않는다. 기존 포트(`WakeScheduler`, `LocationPort`)에 새 구현을 끼운다.
재생기에는 폰과 같은 조건을 재현하는 선택 옵션만 더한다(5장).

## 3. 정한 것

- **수집:** 사용자 결정(11/20). 주말 집 검증을 통과하면 11/23~27 통학을 모두 수면 체제 빌드로 잰다. 11/17~20 회차는
  '개선 전(깨움 체제)' 자료로 따로 둔다. 검증에 실패하면 지금 빌드로 원래 일정대로 간다.
- **빌드:** 수집용과 같은 profile APK다(C:\tfbuild에서 빌드).
- **D의 걸음 확인 간격:** 5초(지금 tick과 같다). 걸음 센서가 비깨움이라 걷는 동안 5초마다 깨워 FIFO의 걸음을 꺼낸다.
  11/22에 적응 간격(걷는 동안 5초, 새 걸음이 60초 없으면 30초)으로 바꿨다(11장).
- **여행 모드:** 그대로 둔다.
- **움직임 센서(SMD)로 정지 중 깨우기 줄이기, 네이티브 단발 측위, 묶음 가속도:** 하지 않는다. 효과보다 위험이 크다
  (SMD는 차 안에서도 반복 발동하고, 단발 측위 방식을 바꾸면 재생과 달라진다).

## 4. 구성

### 4-1 네이티브: `packages/device_probe`에 Kotlin 추가

새 pub 의존성은 없다. device_probe는 이미 서비스 isolate에서 돈다.

- **WakeAlarms** — 정확 알람을 늘 하나만 둔다.
  - `arm(atEpochMs)`: `setExactAndAllowWhileIdle(ELAPSED_REALTIME_WAKEUP, …)`로 `WakeAlarmReceiver`(exported=false,
    action `com.travelfootsteps.WAKE`)를 부른다. epoch 시각을 elapsedRealtime 기준으로 바꿔 건다.
  - `disarm()`.
  - 배터리 최적화에서 제외된 앱은 정확 알람 권한 없이 정확 알람을 걸 수 있고(`EXACT_ALLOW_REASON_ALLOW_LIST`), Doze
    할당량도 받지 않는다. 최소 간격은 5초다.
  - 정확 알람을 걸 수 없으면 시작을 거절한다. 조용히 부정확한 알람으로 바꾸지 않는다.
- **WakeHolds** — 이름 붙은 partial wakelock이다. 항상 타임아웃이 있다.
  - `footstep:wake`(10초), `footstep:fix`(측위 제한 + 10초), `footstep:short`(6초), `releaseAll()`.
- **WakeHub** — 서비스 isolate가 등록한 채널 하나를 기억한다. 알람을 받으면:
  1. 시스템이 알람 wakelock을 잡은 상태에서 `footstep:wake`를 잡는다.
  2. 걸음 센서를 flush하고(완료 콜백 또는 300ms) 버퍼를 비운다.
  3. Dart에 `onWake({firedAtMs, scheduledAtMs, steps})`를 보낸다.
  4. Dart가 응답하면(성공·실패 모두) `footstep:wake`를 놓는다. 등록된 엔진이 없으면 바로 놓는다.
- **StepSensors** — 기본 `TYPE_STEP_COUNTER`·`TYPE_STEP_DETECTOR`를 `SensorEventListener2`로 등록한다.
  - 이벤트를 (종류, 값, 이벤트 시각 epoch ms)로 버퍼에 쌓는다. 이벤트 시각은 센서 timestamp(elapsedRealtimeNanos 기준)를
    epoch로 바꾼 값이다.
  - flush·drain을 지원하고, stop에서 반드시 등록을 푼다.
  - pedometer 플러그인은 걸음 감지기 리스너를 풀지 않는 버그가 있다(11/18·19 batterystats에서 `Sensor 181`이 23시간 켜져
    있었다). 수면 체제는 pedometer를 쓰지 않으므로 이 누수도 없다.
- **capabilities()** — `canScheduleExactAlarms`, `isIgnoringBatteryOptimizations`, 걸음 센서 유무와 wakeUp·FIFO 정보.
- Dart API: `WakeChannel`, `StepEvent{kind, value, tMs}`, `WakeSignal{firedAtMs, scheduledAtMs, steps}`.

### 4-2 앱(Dart, 서비스 isolate)

- **`cpuModeOf(RecordingConfig)`** — 정답 기록·가속도 감지기·여행은 `awake`, 나머지 정책 실행 모드는 `sleep`.
  `initRecordingService(keepCpuAwake:)`가 `allowWakeLock`을 이 값으로 정한다.
- **`AlarmWakeScheduler implements WakeScheduler`** — 시각순 큐(같은 시각이면 예약 순서, 재생기와 같은 규칙).
  - `nextAtMs`, `takeDue(nowMs)`·`takeNextDue(nowMs)`(만기된 것을 하나씩)를 둔다. 가장 이른 시각이 바뀌면 알려 다시 걸게 한다.
  - 5초보다 가까운 예약은 AlarmManager가 5초로 밀어내므로, `footstep:short`를 잡고 Dart Timer로 처리한다.
- **`StepStatusSynth`** — 걸음 감지 이벤트 시각으로 pedometer와 같은 status 행(walking/stopped)을 만든다.
  - 두 번째 걸음부터 walking, 마지막 걸음 + 2초에 stopped(pedometer와 같은 규칙). 타이머 없이 `advance(nowMs)`로 낸다.
  - 늦게 도착하는 걸음을 생각해 stopped는 now ≥ 마지막 걸음 + 4초일 때만 내되, 행의 시각은 마지막 걸음 + 2초다.
  - 한 번에 오든 묶여 오든 같은 출력을 내야 한다.
- **`HoldingLocationPort`(`LocationPort` 데코레이터)** — `currentFix` 동안 `footstep:fix`를 잡는다. 성공·제한 시간·오류
  모두에서 놓는다. 연속 측위는 위치 전달이 CPU를 깨우므로 잡지 않는다.
- **`WakeCycle`** — 수면 체제 `PolicyRecorder`가 갖는다. 한 번 깰 때의 일과 다음 알람 계산을 맡는다(4-3).
- **`PolicyRecorder.tick()`** — 수면 체제에서는 flush와 화면 상태 전송만 한다. 5초 repeat는 CPU가 깨어 있을 때만 오므로
  화면을 켠 실험 화면은 지금처럼 움직인다.

### 4-3 한 번 깨는 흐름(D, 걷는 중)

1. 5초 격자 시각 T에 알람이 울린다. 네이티브가 `footstep:wake`를 잡고 걸음 센서를 flush해, FIFO의 이벤트를 이벤트
   시각과 함께 꺼낸다.
2. Dart가 차례로 한다.
   1. 걸음 이벤트를 시각순으로 synth에 넣고 `runner.addOsStep`. 정책은 이벤트 시각으로 판단한다. 예산을 넘으면
      `RequestFix` → `HoldingLocationPort`가 `footstep:fix`를 잡는다.
   2. `synth.advance(T)`.
   3. 만기된 `WakeAt`을 실행한다. 재생기처럼 `takeNextDue`로 하나씩 꺼내 부른다(앞 콜백이 취소한 예약은 부르지 않고,
      지금 시각에 새로 건 만기 예약은 이번 깸에서 부른다). wakeups.csv의 지연은 실제 깬 시각 기준이다.
   4. `advanceDetectorClock()`.
   5. 마지막 배터리 기록 뒤 30초가 지났으면 배터리를 읽는다.
   6. wakes.csv에 한 줄 쓰고 flush한다.
   7. 다음 알람 = min(다음 정책 예약, 배터리 기한, 다음 걸음 확인(os 감지기일 때만 — 5초, 11장의 적응 간격이면 쉴 때
      30초))으로 `await arm` 한 뒤 응답한다.
3. 네이티브가 `footstep:wake`를 놓는다. 측위 중이면 `footstep:fix`가 CPU를 붙잡고 있다. 측위 결과를 처리하고 다시 알람을
   건 **다음에** `footstep:fix`를 놓는다. 채널 메시지는 보낸 순서대로 처리되므로, 이 순서를 지켜야 알람을 걸기 전에
   잠들지 않는다.

### 4-4 정책별 동작

| 방식 | 무엇이 깨우나 | 무엇이 CPU를 붙잡나 | 재생과의 차이 |
|---|---|---|---|
| A continuous_10m | 위치 전달, 배터리 30초 알람 | 없음 | 없음 |
| B fixed_30s | 30초 정책 알람(배터리 기록도 같이) | 측위 대기(≤ 제한 시간) | 알람 지연만(wakeups.csv) |
| C activity_gated | GMS 활동 인식 전달, 연속 측위(켜졌을 때), 배터리 알람 | 없음 | GPS가 꺼진 동안 활동 결과가 Dart에 닿는 시점이 다음 깨움(≤30초)까지 밀릴 수 있다 |
| D step_budget[os] | 걸음 확인 알람(5초, 11/22부터 쉬면 30초), 정책 알람 | 측위 대기 | 걸음이 5초 격자로 도착한다. 예산 측위가 평균 약 2.5초, 최대 5초 늦는다(쉰 뒤 첫 예산 측위는 최대 30초 — 11장) |
| E hourly | 1시간 정책 알람, 배터리 30초 알람 | 측위 대기 | 알람 지연만 |

## 5. 재생기 격자 옵션(footstep_core)

D의 정확도를 폰과 같은 조건에서 내려고, 재생기에 선택 옵션 `osGridMs`(CLI `--os-grid-ms`)를 둔다. 주면 OS 걸음 기록과
감지기 시계를 그 격자 시각에만 실행기에 넘긴다(이벤트 시각은 그대로). 기본값은 꺼짐이라 기존 결과가 바뀌지 않는다.
분석은 수면 체제 D를 비교할 때 이 옵션으로 재생한 결과를 함께 낸다. 11장의 적응 간격은 `osGridIdleMs`·`osGridIdleAfterMs`
(CLI `--os-grid-idle-ms`·`--os-grid-idle-after-ms`)로 흉내 낸다.

## 6. 오류 처리

- **시작 전 점검(수면 체제):** 정확 알람 가능, 배터리 최적화 제외, os 감지기면 걸음 센서 있음. 하나라도 안 되면 시작하지
  않고 meta.json에 이유를 남긴다(기존 'start failed' 경로).
- **늦은 알람:** 지연을 wakes.csv에 남긴다. 2초를 넘으면 meta 경고로도 남긴다.
- **놓친 알람:** 깰 때마다 다시 건다. 깨어 있을 때 오는 repeat에서 `now > nextAt + 10초`를 보면 바로 한 번 돌리고 오류로
  남긴다.
- **알람 걸기 실패(도중):** `footstep:fallback` wakelock(최대 3시간)을 잡아 깨움 체제처럼 돌리고 meta에 `fallback awake`를
  남긴다. 이 회차는 비교에서 뺀다.
- **Dart 예외:** 기록하고 `finally`에서 다시 걸고 응답한다.
- **종료:** `disarm` → 걸음 센서 `drainSteps`(남은 걸음을 실행기에 넘긴다. `stopSteps`가 버퍼를 비우기 전에 꺼내야 마지막 걸음을
  잃지 않는다) → `stopSteps` → `releaseAll` → `unregister`. 모든 wakelock에 타임아웃이 있어 놓치더라도 오래 붙잡지 않는다.
- **시스템이 서비스를 다시 띄움:** 다시 등록한다. 남아 있던 알람은 깨우기만 하고 아무 일도 하지 않는다. 기존
  'restarted by system' 제외 규칙이 그대로 적용된다.
- **flush 시간 초과:** 그대로 진행하고 wakes.csv에 남긴다.

## 7. 세션 파일과 분석

- **meta.json:** `cpu{mode, heartbeat_ms, battery_interval_ms, exact_alarm, battery_opt_exempt, step_source}`를 더한다.
  깨움 체제 세션은 `cpu.mode = awake`, 예전 세션(필드 없음)은 awake로 읽는다.
- **wakes.csv(새 파일, 수면 체제만):** `t_ms, reason, scheduled_ms, delay_ms, steps, oldest_step_lag_ms, held_ms`.
- **wakeups.csv:** 형식은 같고, 값이 실제 AlarmManager 지연이 된다.
- **battery.csv:** 머리줄은 같다. 간격은 알람 기준 약 30초다. 더 성기게 하지 않는다(5분이면 3.7 mAh 계단 정렬 오차가
  40분 회차에서 ±20%를 넘는다). `current_ua`는 깨어 있는 순간에만 읽혀 실제보다 크게 나온다.
- **분석(`research/analysis`):**
  - `battery.py`: 행에 `regime`(meta의 `cpu.mode`, 없으면 awake)을 붙여 두 체제를 섞지 않는다. 수면 체제는 `current_ma`
    평균을 비운다.
  - `gps_check.py`: TOGGLES에 `running`을 더해 회차별 CPU 가동 비율과 `+running` 횟수를 낸다. "CPU가 잠들었다"의 1차
    증거다.
  - `sessions.yaml`: 체제를 meta에서 읽으므로 따로 적지 않는다.
- 연구 설계 문서 4-1·5-5·10장 위험 3에 이 문서를 가리키는 줄을 더한다.

## 8. 시험

**단위 시험(TDD).**
- 앱(`flutter test`):
  - `AlarmWakeScheduler`: 가장 이른 것만 걸기, 취소, 만기된 것 순서, 5초 미만 처리.
  - `StepStatusSynth`: pedometer와 같은 결과, 한 번에 와도 묶여 와도 같은 출력.
  - `WakeCycle`: 순서(걸음 → 만기 예약 → 감지기 시계), 배터리 30초 간격, 응답 전 다시 걸기, 예외에도 응답.
  - `HoldingLocationPort`: 성공·제한 시간·오류에서 놓기.
  - `cpuModeOf`, 시작 전 점검.
- device_probe: 채널 시험(mock 핸들러).
- footstep_core(`dart test`): 재생기 `osGridMs`.
- research(pytest): running 비율, regime.
- 정적 분석은 `dart analyze`(flutter analyze는 이 PC에서 죽는다).

**실기기(사용자와 함께).**
```
adb shell am force-stop com.travelfootsteps.app       # 회차마다(남은 리스너·요청 정리)
adb shell dumpsys deviceidle whitelist                # 앱이 배터리 최적화 제외인지
adb shell dumpsys sensorservice                       # 걸음 센서 wakeUp·FIFO, 종료 뒤 등록이 남지 않았는지
adb shell dumpsys alarm                               # 다음 알람, 깨운 횟수
adb shell dumpsys power                               # 잡고 있는 wakelock
adb shell dumpsys batterystats > research/data/batterystats-YYYYMMDD-HHMM.txt   # 회차마다 이름이 달라야 덮어쓰지 않는다
```

**통과 기준(batterystats).**
- 수면 체제 회차에 `ForegroundService:WakeLock`이 없다.
- `footstep:*` wakelock 합계가 wakes.csv의 held 합 + 측위 대기 시간과 비슷하다.
- 알람 깨움 횟수가 E는 약 120/h, D(os)는 약 720/h다(11/22 적응 간격부터 D는 걷는 동안 약 720/h, 서 있는 동안 약 120/h —
  11장).
- E 동안 CPU 가동 비율과 mAh/h가 무기록과 비슷하다.

## 9. 주말 검증(11/21~22, 집)

- 개선 전 기준: 지금 빌드로 E(깨움) 1시간, 무기록 1시간.
- 개선판: 무기록 1시간, E(수면) 2시간, Doze 강제 상태 20분, D[os] 정지 1.5시간(5초 깨우기 비용), 걷기 15분(예산 측위·걸음
  지연), B 30분(알람 정확도).
- 통과하면 11/23부터 통학을 개선판으로 잰다.

## 10. 위험과 한계

- 삼성: 앱 배터리 설정이 '제한 없음'이 아니거나 '절전 앱'에 들어가면 알람과 서비스가 제한된다. 시작 전 점검으로 막는다.
- 채널 처리 순서: wakelock을 놓는 시점이 틀리면 알람을 걸기 전에 잠든다. 4-3의 순서로 막는다.
- C의 활동 결과 지연은 실측으로만 안다.
- D는 걸음이 5초 격자로 도착해 측위 수가 조금 줄고 정확도가 바뀐다. 재생기 격자 옵션으로 같은 조건의 정확도를 낸다.
- 깨움 체제 회차(A 2회 포함)는 수면 체제와 직접 비교하지 않는다. '개선 전/후'로만 쓴다.
- 진행 중인 여행이 있으면 WorkManager 1시간 체크인 측위가 끼어들 수 있다. 배터리 회차 때는 진행 중인 여행이 없어야 한다.

## 11. 걸음 확인 적응 간격 (2026-11-22 결정)

**왜.** 11/22 S23에서 `step_budget[os] e_m=50`을 수면 체제로 1.5시간 세워 두었더니 79 mAh/h였다. 같은 체제의 E(`hourly`)는
37 mAh/h다. 차이는 걸음 확인이다. 5초마다 깨우는데, CPU가 정말 잠들면 알람이 약 1초 늦게 와서 실제로는 약 6초마다, 시간당
611번 깼다(CPU 가동 8%, 깰 때마다 약 0.5초). 그동안 측위는 21번(GPS 24초)뿐이었다.

**규칙(사용자 결정).** 걷는 동안 5초, 새 걸음이 60초 없으면 30초마다 걸음을 확인한다.
- 새 걸음은 감지 걸음이거나, 이 세션에서 앞서 본 값보다 큰 누적값이다. 걸음 센서를 켜자마자 오는 첫 누적값은 기준일 뿐 걸음이
  아니다. 시각은 끌어올린 이벤트 시각(켠 시각보다 이르면 켠 시각)으로 센다.
- 새 걸음 전에는 걸음 센서를 켠 시각부터 센다. 그래서 시작하고 60초 동안은 5초다.
- 깰 때마다 다음 걸음 확인을 정한다. 이번 깸에 새 걸음을 넘겼거나 마지막 새 걸음이 이번 깸보다 60초 안쪽이면 5초 뒤, 아니면
  30초 뒤다. 쉬는 중에 새 걸음이 오면 바로 다음 깸은 5초 뒤다(알람이 늦어 60초보다 오래된 걸음을 받아도 그렇다).
- 정책 알람, 배터리 30초, 짧은 깨움, 놓친 알람, fallback, 순서 규칙(응답 전에 다시 걸기, `footstep:fix`는 다시 건 뒤에 놓기)은
  그대로다. `planWake`에는 이 걸음 확인 시각만 넘긴다.
- meta.json `cpu` 블록에 `idle_heartbeat_ms`(30000)·`idle_after_ms`(60000)를 더한다. 수면 체제에서 걸음을 쓰는 정책만 값이 있고
  나머지는 null이다. 그 전 세션에는 키가 없다(그대로 읽는다).

**기대 효과.** 서 있는 동안 깸이 시간당 약 600번에서 약 120번으로 준다. 30초 걸음 확인은 배터리 30초와 같은 때에 깨므로 E와
깸 수가 같아진다. 걷는 동안은 그대로 약 720/h다.

**대가.** 쉬는 동안 걷기 시작하면 걸음이 다음 깸(최대 30초 뒤)에야 실행기에 닿는다. 그래서 쉰 뒤 첫 예산 측위(와 정지 → 보행
판정)가 최대 30초 늦을 수 있다. 그 뒤로는 다시 5초 격자다.

**재생.** 재생기의 적응 격자 옵션(`--os-grid-ms 5000 --os-grid-idle-ms 30000 --os-grid-idle-after-ms 60000`)이 같은 규칙으로
재생한다(`replay-guide.md`). `experiments.yaml`에 `step_budget[os] e_m=50 grid=5s/30s@60s`를 두어 곡선 밖(표)에서 실기기 D와
견준다. 로컬 정답 세션 셋에서 고정 5초 격자와 견준 측위 수는 277 → 280, 182 → 184, 16 → 16이었다. 재생 격자는 세션 시작부터
세므로, 폰이 정책·배터리 깸에서 다음 걸음 확인을 다시 세는 것은 흉내 내지 않는다(고정 격자와 같은 한계).

**실기기 통과 기준.** D의 알람 깸이 걷는 동안 약 720/h, 서 있는 동안 약 120/h다(`cpu-sleep-check.md` 2장). 빌드는
`발걸음_수집용_수면체제_v3.apk`다.

**실측(11/22 v3, `cpu-sleep-check.md` 5장).**
- 시작 61초 뒤 30초 간격으로 쉬었다. 첫 걸음을 받은 다음 깸은 5.0초 뒤였다.
- 걷는 동안 깸 간격은 약 6초(시간당 약 600번)다. 알람이 약 1초 늦고, 다음 깸을 깬 시각부터 5초 뒤로 걸기 때문이다. 재생기의 5초 격자는 이보다 측위를 최대 약 1초 이르게 본다. 민감도가 필요하면 `--os-grid-ms 6000`으로 다시 재생한다(아직 하지 않았다).
- 걷기 20분: 약 68 mAh/h, CPU 가동 19%, 측위 42번.
- 서 있는 동안의 v3 mAh/h는 따로 재지 않았다.
