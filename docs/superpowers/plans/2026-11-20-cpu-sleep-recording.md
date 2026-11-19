# 정책 실행 모드 수면 체제(CPU를 재우는 기록) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 가속도를 쓰지 않는 정책 실행 모드(A·B·C·D[os]·E)를 wakelock 없이 정확 알람과 짧은 wakelock으로 필요할 때만 깨는 '수면 체제'로 돌려, 배터리 실험의 고정 소모(기록 서비스가 세션 내내 잡는 타임아웃 없는 `ForegroundService:WakeLock`)를 없앤다.

**Architecture:**
- 네이티브(`packages/device_probe`, Kotlin): 정확 알람 하나(`WakeAlarms`), 이름 붙은 타임아웃 wakelock(`WakeHolds`), 기본 걸음 센서 FIFO(`StepSensors`), 알람 → 서비스 isolate 다리(`WakeHub` + exported=false 수신기 `WakeAlarmReceiver`). Dart 창구는 `WakeApi`/`WakeChannel`(채널 `device_probe/wake`).
- 앱(Dart, 서비스 isolate): `cpuModeOf`가 체제를 고르고 `initRecordingService(keepCpuAwake:)`가 서비스 wakelock을 정한다. 수면 체제 `PolicyRecorder.sleeping`은 footstep_core의 실행기를 그대로 쓰고 포트만 바꾼다 — `AlarmWakeScheduler`(WakeScheduler), `HoldingLocationPort`(LocationPort 데코레이터). 한 번 깰 때의 일은 `WakeCycle`, pedometer와 같은 status 행은 `StepStatusSynth`가 만든다.
- 재생기(`footstep_core`)에는 폰과 같은 조건을 재현하는 선택 옵션 `osGridMs`(CLI `--os-grid-ms`)만 더한다. 분석(`research/analysis`)은 meta.json의 `cpu.mode`로 체제를 나누고, batterystats의 `running`으로 CPU 가동 비율을 낸다.

**Tech Stack:** Dart 3.13.2(footstep_core), Flutter 3.47.2(app·device_probe), Kotlin(device_probe: AGP 9.1, compileSdk 36, minSdk 24), flutter_foreground_task 11.0.3, Python 3 + pandas·pytest(research).

**설계 문서(근거):** `docs/superpowers/specs/2026-11-20-cpu-sleep-recording-design.md`. 연구 설계 `docs/superpowers/specs/2026-11-07-footstep-research-implementation-design.md`의 4-1·5-5·10장 위험 3을 고친다.

**실행 방식:** 태스크마다 새 서브에이전트가 맡는다. 각 태스크는 이 머리말·Global Constraints와 자기 태스크 글만 보고 끝낼 수 있게 썼다. Task 12만 컨트롤러가 사용자와 함께 한다.

**설계 검증(계획을 쓰며 저장소 밖 임시 사본에서 돌려 봄, 커밋하지 않음):** 아래 코드와 시험 기대값은 그대로 옮겨 돌려 확인했다.
- Task 1: footstep_core `dart test` 261개(기존 254 + 새 7) 통과, `dart analyze` 0건.
- Task 2: device_probe `flutter test` 10개 통과, `dart analyze` 0건.
- Task 4~8의 Dart: 수면 체제 단위(AlarmWakeScheduler·planWake·StepStatusSynth·HoldingLocationPort·WakeCycle), `PolicyRecorder`(기존 깨움 체제 시험 그대로 + 수면 체제 group), `cpuModeOf`·`sleepStartProblems`·`sessionCpuFor`·meta.json cpu 왕복 — 55개 통과, `dart analyze`(flutter_lints) 0건. 공장(`openSessionRecorder`)·게이트웨이·여행 서비스·서비스 핸들러는 플러그인이 붙어 있어 이때 돌리지 않았다(각 태스크의 `flutter test`가 확인한다).
- Task 9·10: research `pytest` 131개(기존 124 + 새 7) 통과. 계획의 '바꿀 글'은 실제 파일에서 각각 한 번씩만 찾아졌다.
- Task 3: Kotlin은 임시 사본(앱 + 패키지)에서 `gradlew :device_probe:compileProfileKotlin`이 `BUILD SUCCESSFUL`, 새 Kotlin 파일의 경고 0건이었다(기존 플러그인의 KGP 경고만 나온다). 실제 확인은 Task 3 Step 6의 profile APK 빌드다.

## 설계에서 비어 있던 곳 — 이 계획이 정한 것

설계와 어긋나지 않는 가장 단순한 쪽으로 정했다.

1. **5초 미만 처리의 자리:** `AlarmWakeScheduler`는 순수한 시각순 큐로 두고, "정확 알람이냐 짧은 깨움이냐"는 같은 파일의 순수 함수 `planWake`가 정한다. 실제로 `footstep:short`를 잡고 Dart 타이머를 거는 것은 `WakeCycle`이다(둘 다 시험할 수 있게).
2. **걸음 확인·배터리 기한은 늦어도 되는 기한:** AlarmManager는 5초보다 가까운 알람을 5초 뒤로 민다. 그래서 두 기한은 `max(기한, 지금 + 5초)`로 건다(D의 실제 간격은 5초 + 처리 시간). wakes.csv의 `scheduled_ms`는 실제로 건 시각이라 `delay_ms`는 AlarmManager가 늦은 만큼만 담는다. 배터리 기한이 다른 깨움보다 5초 안쪽으로 앞서면 그 깨움에 얹는다(B의 30초 정책·30초 배터리가 몇 ms 차이로 두 번 깨지 않게).
3. **모든 사이클이 같은 순서(설계 4-3):** 짧은 깨움·놓친 알람·fallback 타이머 사이클도 걸음을 쓰면 네이티브 `drainSteps`(flush + 꺼내기)로 걸음을 먼저 꺼낸다. 이를 위해 네이티브에 `drainSteps`를 더했다.
4. **사이클 밖의 예약 변화**(측위 결과 처리, 시작)는 마이크로태스크 하나로 모아 한 번 다시 건다. 사이클 안의 변화는 사이클 끝에 한 번 건다.
5. **`footstep:fix`를 놓는 때:** `HoldingLocationPort`는 결과를 돌려준 뒤, 실행기의 `then` 콜백(마이크로태스크)이 결과를 처리하도록 이벤트 큐로 미뤄 `settle`(= `WakeCycle.rearm`)이 끝난 다음에 놓는다.
6. **wakes.csv 값:** `steps` = 꺼낸 걸음 센서 이벤트 수(누적·감지 모두). `held_ms` = 깬 시각(짧은 깨움은 `footstep:short`를 잡은 시각)부터 그 줄을 쓰기까지(다음 알람을 걸고 응답하는 몇 ms는 빠진다). flush 시간 초과는 reason 끝에 `+flush_timeout`. reason은 `alarm`·`short`·`missed`·`timer`.
7. **사이클마다 세션 파일 전부를 쓴다(flush):** 수면 체제에서 tick(5초 repeat)은 깨어 있을 때만 와서, 다른 CSV 행이 메모리에만 남으면 서비스가 죽을 때 잃는다.
8. **늦은 알람(2초 초과) meta 경고는 처음 20번만**(meta.json을 5초마다 다시 쓰지 않게, wakes.csv에는 다 있다). 경고는 알람 사이클에만 낸다.
9. **시작 전 점검의 자리:** `openSessionRecorder`에서 세션 파일을 만들기 전(빈 CSV가 남지 않게, 기존 'start failed' 경로). 걸음을 쓰는 정책이면 걸음 센서 둘(누적·감지)이 다 있어야 한다(깨움 체제의 pedometer와 같은 입력).
10. **meta.json `cpu` 값:** 깨움 = `{mode: awake, heartbeat_ms: 5000(repeat 주기), battery_interval_ms: 30000, exact_alarm: null, battery_opt_exempt: null, step_source: 'pedometer'(정답 기록·os 감지기 정책) 또는 null}`. 수면 = `{mode: sleep, heartbeat_ms: 5000(os 걸음 정책) 또는 null, battery_interval_ms: 30000, exact_alarm·battery_opt_exempt: 시작할 때 읽은 값, step_source: 'sensor' 또는 null}`. 키는 설계대로 snake_case.
11. **fallback 회차 제외:** 알람을 걸지 못해 깨움 체제로 돈 회차는 meta 오류에 `fallback awake`를 넣고, 분석 `exclusion_reason`이 뺀다.
12. **재생기 격자:** 세션 시작부터 `osGridMs` 간격. OS 걸음 읽기는 그 시각 이후 첫 격자 시각에 넘기고(같으면 그 시각, 이벤트 시각은 그대로), 감지기가 OS 센서판이면 1초 가속도 묶음 대신 격자 시각마다 빈 묶음으로 시계를 넘긴다. 가속도 감지기는 OS 읽기를 쓰지 않아 결과가 같다. summary.json에는 옵션을 줄 때만 `os_grid_ms`가 생긴다.
13. **분석이 격자 재생을 "함께 낸다":** `RunSpec.os_grid_ms`와 experiments.yaml의 `step_budget[os] e_m=50 os_grid_ms=5000` 한 줄. 라벨에 ` grid=5s`가 붙어 곡선(본 실험)에는 안 들어가고 `path_metrics.csv`에 나온다.
14. **그래프도 체제를 섞지 않는다:** 배터리–오차 곡선은 수면 체제 행이 있으면 그것만 쓰고, 방식별 배터리 막대는 체제가 둘이면 라벨에 '· 수면'/'· 깨움'을 붙인다. 기준 빼기(`net_mah_per_h`)는 같은 체제의 기준 평균으로 뺀다.
15. **네이티브 안전장치:** 알람을 받던 엔진이 정리 없이 떨어지면 네이티브가 알람·걸음 센서·wakelock을 거둔다. 진행 중인 flush에 들어온 flush 요청은 같은 완료에 묶는다. 정확 알람을 걸 수 없으면 `arm`이 SecurityException을 던진다(조용히 부정확한 알람으로 바꾸지 않는다).

## Global Constraints

- 작업 브랜치는 `cpusleep`(이미 체크아웃됨)이다. 브랜치를 바꾸거나 새로 만들지 않는다.
- 이 PC에서 Bash 도구는 쓰지 않는다(고장). 명령은 PowerShell로 한다. 저장소 루트는 `C:\Users\조영진\OneDrive\Desktop\travel-footsteps`다.
- 테스트·분석 명령:
  - footstep_core(`packages/footstep_core/`에서): `dart test`, `dart analyze`
  - device_probe(`packages/device_probe/`에서): `flutter test`, `dart analyze`
  - 앱(`app/`에서): `flutter test`, `dart analyze`. `flutter analyze`는 이 PC(한글 경로)에서 죽으니 쓰지 않는다.
  - research(`research/`에서): `.\.venv\Scripts\python.exe -m pytest -q`
- profile APK는 ASCII 경로 사본에서 빌드한다. 저장소 루트에서:
  ```powershell
  robocopy app C:\tfbuild\app /MIR /XD build .dart_tool .gradle /NFL /NDL /NJH /NJS /NP
  robocopy packages C:\tfbuild\packages /MIR /XD build .dart_tool .gradle /NFL /NDL /NJH /NJS /NP
  ```
  그 뒤 `C:\tfbuild\app`에서 `flutter build apk --profile`(약 7분, 도구 시간 제한을 600000ms로 준다). robocopy 종료 코드는 0~7이 성공(1 = 복사함), 8 이상이 실패다. `/MIR`는 저장소에 있는(커밋하지 않는) `app/android/app/google-services.json`·`app/android/local.properties`를 사본에 그대로 옮긴다 — 이 파일 내용을 출력하거나 커밋하지 않는다. `C:\tfbuild\build.log`는 사본 밖이라 남는다. 빌드가 "hash string 'android-37'"로 실패하면 `C:\Android\SDK\platforms\android-37` 정션부터 확인한다(compileSdk를 바꾸지 않는다).
- 커밋 메시지는 한국어, 저장소 관례의 머리말(`feat(footstep_core): …`, `feat(device_probe): …`, `feat(app): …`, `research: …`, `docs: …`). `Co-Authored-By`·`Claude-Session` 같은 AI 트레일러를 절대 넣지 않는다. 커밋한 뒤 `git log -1 --format=%B`로 확인한다.
- 커밋하지 않는 것: `docs/presentation/`, `research/data/`, `research/results/`, `.venv`, 비밀 파일(`server/.env`, `firebase-service-account.json`, `google-services.json`, `local.properties`). `git add`는 파일을 하나씩 지정한다(`git add -A`·`git add .` 금지).
- 실제 좌표·위치 기록을 출력하거나 커밋하지 않는다(시험은 합성 좌표만).
- 새 pub 의존성·Python 패키지를 더하지 않는다.
- 한 번에 한 구현자만 작업 폴더를 고친다.
- `footstep_core`의 정책·실행기 코드(`lib/src/policies/`, `lib/src/runner/`)는 바꾸지 않는다. 재생기에는 선택 옵션만 더한다(설계 2장).
- 깨움 체제(정답 기록, 가속도 감지기를 쓰는 정책, 여행 기록)의 동작은 그대로다. pedometer는 깨움 체제에서 계속 쓴다. 기존 테스트는 이 계획이 명시한 것 말고는 고치지 않고 통과해야 한다.
- 수면 체제 값(설계 3·4·6장):
  - wakelock 이름과 타임아웃: `footstep:wake` 10초(네이티브가 알람마다 잡는다), `footstep:fix` 측위 제한 시간 + 10초, `footstep:short` 6초, `footstep:fallback` 3시간. 모든 wakelock에 타임아웃이 있다.
  - 걸음 확인 간격 5초(os 감지기로 걸음을 쓰는 정책만), 배터리 30초, AlarmManager 최소 간격 5초, 놓친 알람 판정 10초, 늦은 알람 경고 2초, 걸음 센서 flush 제한 300ms.
  - 순서 규칙: 한 번 깰 때는 다음 알람을 건 **뒤에** 응답한다. `footstep:fix`는 측위 결과를 처리하고 알람을 다시 건 **뒤에** 놓는다.
- 세션 파일 계약: `wakes.csv`(수면 체제만) = `t_ms,reason,scheduled_ms,delay_ms,steps,oldest_step_lag_ms,held_ms`. meta.json에 `cpu{mode, heartbeat_ms, battery_interval_ms, exact_alarm, battery_opt_exempt, step_source}`. `cpu`가 없는 예전 세션은 awake로 읽는다.
- 패키지·앱 로직의 시각은 모두 `int` UTC epoch 밀리초다.
- 코드 주석은 한국어로 '왜'를 적는다(기존 코드와 같은 문체). 식별자는 영어.
- `flutter install`은 앱 데이터를 지운다. 폰에는 `adb install -r <apk>`로만 설치한다(Task 12).

---

## 파일 구조

```
packages/footstep_core/
  lib/src/replay/replay_engine.dart        ReplayConfig.osGridMs, OS 걸음·감지기 시계의 격자 넘기기 (Task 1)
  lib/src/replay/replay_result.dart        ReplaySummary.osGridMs → summary.json os_grid_ms (Task 1)
  lib/src/cli/replay_cli.dart              --os-grid-ms (Task 1)
  test/replay/replay_engine_test.dart      (Task 1)
  test/cli/replay_cli_test.dart            (Task 1)
packages/device_probe/
  lib/device_probe.dart                    export src/wake_channel.dart (Task 2)
  lib/src/wake_channel.dart                WakeApi·WakeChannel·StepEvent·WakeSignal·StepDrain·StepSensorInfo·WakeCapabilities·WakeHoldTag (Task 2)
  test/wake_channel_test.dart              채널 시험(mock 핸들러) (Task 2)
  android/src/main/AndroidManifest.xml     WAKE_LOCK + WakeAlarmReceiver(exported=false) (Task 3)
  android/src/main/kotlin/com/travelfootsteps/device_probe/
    DeviceProbePlugin.kt                   + device_probe/wake 채널 (Task 3)
    WakeHolds.kt  WakeAlarms.kt  WakeAlarmReceiver.kt  StepSensors.kt  WakeHub.kt   (Task 3)
app/lib/features/footsteps/recording/
  cpu_mode.dart                            CpuMode·cpuModeOf·sleepStartProblems·상수 (Task 4), SessionCpu·sessionCpuFor (Task 8)
  sleep/alarm_wake_scheduler.dart          AlarmWakeScheduler·WakePlan·planWake (Task 4)
  sleep/step_status_synth.dart             StepStatusSynth (Task 5)
  sleep/holding_location_port.dart         HoldingLocationPort (Task 5)
  sleep/wake_cycle.dart                    WakeCycle·WakeSchema·WakeReason·StartTimer (Task 6)
  policy_session_files.dart                wakes.csv(수면 체제) (Task 7)
  policy_recorder.dart                     PolicyRecorder.sleeping (Task 7)
  session_recorder_factory.dart            수면 체제·시작 전 점검·wake 주입 (Task 7)
  session_meta.dart                        SessionMeta.cpu (Task 8)
  recording_task_handler.dart              meta.json에 cpu (Task 8)
  recording_controller.dart                initRecordingService(keepCpuAwake:)·게이트웨이 (Task 8)
app/lib/features/footsteps/trip/trip_recording_service.dart     keepCpuAwake: true (Task 8)
app/test/footsteps/recording/
  cpu_mode_test.dart (Task 4·8)
  sleep/fake_wake_api.dart (Task 5)        시험용 WakeApi 대역
  sleep/alarm_wake_scheduler_test.dart (Task 4)
  sleep/step_status_synth_test.dart (Task 5)
  sleep/holding_location_port_test.dart (Task 5)
  sleep/wake_cycle_test.dart (Task 6)
  policy_recorder_test.dart (Task 7)
  session_recorder_factory_test.dart (Task 7)
  policy_mode_config_test.dart (Task 8)
app/test/footsteps/trip/trip_recording_service_test.dart (Task 8)
research/
  analysis/battery.py  analysis/run.py  analysis/plots.py           (Task 9)
  analysis/gps_check.py  analysis/replay.py  analysis/config.py  experiments.yaml   (Task 10)
  tests/test_battery.py  tests/test_plots.py                        (Task 9)
  tests/test_gps_check.py  tests/test_replay.py  tests/test_config.py   (Task 10)
docs/
  research/replay-guide.md (Task 1), research/analysis-guide.md (Task 9·10)
  research/cpu-sleep-check.md (새로, Task 11), research/collection-plan.md (Task 11)
  superpowers/specs/2026-11-07-footstep-research-implementation-design.md (Task 11)
```

---

### Task 1: footstep_core — 재생기 격자 옵션(`osGridMs`, `--os-grid-ms`)

**Files:**
- Modify: `packages/footstep_core/lib/src/replay/replay_engine.dart`
- Modify: `packages/footstep_core/lib/src/replay/replay_result.dart`
- Modify: `packages/footstep_core/lib/src/cli/replay_cli.dart`
- Test: `packages/footstep_core/test/replay/replay_engine_test.dart`, `packages/footstep_core/test/cli/replay_cli_test.dart`
- Docs: `docs/research/replay-guide.md`

**Interfaces:**
- Consumes: 없음(독립).
- Produces:
  - `ReplayConfig({int ttffMs = 0, int accelBatchMs = 1000, StayParams stays = const StayParams(), int? osGridMs})`. `osGridMs`가 0 이하면 `replaySession`이 `ArgumentError`.
  - `ReplaySummary({..., int? osGridMs})` — `toJson()`은 `osGridMs`가 있을 때만 `'os_grid_ms'` 키를 낸다.
  - CLI `dart run footstep_core:replay ... --os-grid-ms <양의 정수 ms>`. 양의 정수가 아니면 종료 코드 64.
  - Task 10의 Python `replay_args`가 `--os-grid-ms 5000`을 넘긴다.

동작(설계 5장): 격자는 세션 시작(`data.startMs`)부터 `osGridMs` 간격이다. OS 걸음 읽기(`os_steps.csv`)는 그 읽기 시각 이후 첫 격자 시각(같으면 그 시각)에 실행기에 넘기고, 읽기의 이벤트 시각은 그대로 둔다(정책은 `StepUpdate.tMs`로 이벤트 시각을, `ctx.nowMs`로 처리 시각을 본다). 감지기가 `OsStepDetector`면 1초 가속도 묶음을 넘기지 않고, 격자 시각마다 `detector.onAccel(격자 시각, const [])`로 시계만 넘긴다(폰은 수면 체제에서 5초마다 깨어 FIFO를 비우고 `advanceDetectorClock()`을 부른다). 같은 격자 시각에서는 OS 읽기가 시계보다 먼저다. 기본(null)이면 이전과 같다.

- [ ] **Step 1: 실패하는 엔진 시험 작성**

`packages/footstep_core/test/replay/replay_engine_test.dart`에서 `class _Scripted` 정의가 끝난 바로 뒤(`Fix gps(...)` 위)에 추가:

```dart
/// 걸음 사건마다 (사건 시각, 처리 시각, 상태)를 모으는 시험용 정책. 처리 시각은 정책이 받은 ctx.nowMs다.
class _StepLog implements CollectionPolicy {
  final steps = <(int, int, StepState)>[];

  @override
  String get id => 'step_log';

  @override
  Map<String, Object> get params => const {};

  @override
  List<PolicyAction> onStart(PolicyContext ctx) => const [];

  @override
  List<PolicyAction> onEvent(PolicyEvent event, PolicyContext ctx) {
    if (event is StepUpdate) steps.add((event.tMs, ctx.nowMs, event.state));
    return const [];
  }
}
```

같은 파일 `main()`의 마지막 `group('재생 설정 검증', ...)` 뒤(닫는 `}` 바로 앞)에 추가:

```dart
  group('osGridMs(폰 수면 체제 흉내)', () {
    // 0~20초 가속도(정지 자세)와 OS 누적 걸음 읽기 셋. 격자는 5초다.
    final data = session(
      accel: [for (var t = 0; t <= 20000; t += 10) AccelReading(tMs: t, x: 0, y: 9.8, z: 0)],
      osSteps: [count(0, 100), count(1200, 103), count(6100, 110)],
    );

    test('OS 걸음은 다음 격자 시각에 넘기되 이벤트 시각은 그대로이고, OS 감지기의 시계는 격자 시각에만 간다', () {
      final policy = _StepLog();

      replaySession(data, policy, OsStepDetector(), config: const ReplayConfig(osGridMs: 5000));

      expect(policy.steps, [
        (0, 0, StepState.still), // 시작 시각의 읽기는 그 시각이 곧 첫 격자다
        (1200, 5000, StepState.walking), // 1.2초 걸음은 5초 격자에 넘긴다(정책은 걸음 시각을 본다)
        (6100, 10000, StepState.walking),
        (15000, 15000, StepState.still), // 마지막 걸음 4초 뒤의 첫 격자(1초 가속도 묶음이 아니라)
      ]);
    });

    test('옵션이 없으면 OS 걸음을 읽기 시각에 넘기고 1초 가속도 묶음이 시계다(이전과 같다)', () {
      final policy = _StepLog();

      replaySession(data, policy, OsStepDetector());

      expect(policy.steps, [
        (0, 0, StepState.still),
        (1200, 1200, StepState.walking),
        (5990, 5990, StepState.still),
        (6100, 6100, StepState.walking),
        (10990, 10990, StepState.still),
      ]);
    });

    test('가속도 감지기는 격자 옵션이 있어도 1초 묶음을 그대로 받는다(OS 읽기는 쓰지 않는다)', () {
      final walking = SessionData(sessionId: 'walk', accel: walk(20), osSteps: [count(0, 0), count(10000, 20)]);
      final plain = _StepLog();
      final gridded = _StepLog();

      replaySession(walking, plain, AdaptiveStepDetector());
      replaySession(walking, gridded, AdaptiveStepDetector(), config: const ReplayConfig(osGridMs: 5000));

      expect(plain.steps, isNotEmpty);
      expect(gridded.steps, plain.steps);
    });

    test('0 이하의 osGridMs는 ArgumentError다', () {
      for (final bad in [0, -5000]) {
        expect(() => replaySession(data, _StepLog(), OsStepDetector(), config: ReplayConfig(osGridMs: bad)),
            throwsArgumentError,
            reason: 'osGridMs=$bad');
      }
    });

    test('summary.json에는 옵션을 줄 때만 os_grid_ms가 있다(기존 결과 파일은 그대로)', () {
      expect(replaySession(data, _StepLog(), OsStepDetector()).summary.toJson().containsKey('os_grid_ms'), isFalse);
      expect(
          replaySession(data, _StepLog(), OsStepDetector(), config: const ReplayConfig(osGridMs: 5000))
              .summary
              .toJson()['os_grid_ms'],
          5000);
    });
  });
```

- [ ] **Step 2: 실패 확인**

Run (`packages/footstep_core/`에서): `dart test test/replay/replay_engine_test.dart`
Expected: FAIL — 컴파일 오류 `No named parameter with the name 'osGridMs'`.

- [ ] **Step 3: 엔진 구현**

`packages/footstep_core/lib/src/replay/replay_engine.dart`:

(a) import 목록에 추가(`import '../detectors/step_detector.dart';` 위):

```dart
import '../detectors/os_step_detector.dart';
```

(b) `ReplayConfig` 클래스 전체를 다음으로 바꾼다:

```dart
/// 재생 설정(설계 5-4).
class ReplayConfig {
  const ReplayConfig({
    this.ttffMs = 0,
    this.accelBatchMs = 1000,
    this.stays = const StayParams(),
    this.osGridMs,
  });

  /// GPS를 켠 뒤 첫 위치가 나오기까지 걸린다고 가정하는 시간. 기록은 GPS가 계속 켜져 있던 값이라
  /// '켜자마자 위치가 나온다'고 가정하게 되는 약점을 0·5·10초로 바꿔 가며 줄인다.
  final int ttffMs;

  /// 가속도를 걸음 감지기에 넘기는 묶음 길이. 표본 간격은 기기마다 다르다(Galaxy S23은 약 10ms).
  final int accelBatchMs;

  /// 재생이 끝난 뒤 남은 점으로 머문 곳을 묶는 설정(설계 5-6).
  final StayParams stays;

  /// 폰 수면 체제 흉내(2026-11-20 수면 체제 설계 5장). 폰은 수면 체제에서 5초마다 깨어 걸음 센서 FIFO를 비우고 감지기
  /// 시계를 넘긴다. 이 값을 주면 OS 걸음 읽기를 세션 시작부터 이 간격으로 센 격자 중 읽기 시각 이후 첫 격자 시각에 넘기고
  /// (읽기의 이벤트 시각은 그대로), OS 센서판 감지기의 시계도 1초 가속도 묶음 대신 격자 시각에만 넘긴다.
  /// null(기본)이면 이전과 같은 결과다.
  final int? osGridMs;
}
```

(c) `replaySession` 안, `config.stays.check();` 바로 위에 추가:

```dart
  final grid = config.osGridMs;
  if (grid != null && grid <= 0) throw ArgumentError('osGridMs는 양수여야 합니다: $grid');
```

(d) `final class _OsStep ...` 정의 전체를 다음 두 클래스로 바꾼다:

```dart
final class _OsStep extends _External {
  /// [atMs]는 재생기가 이 읽기를 넘기는 시각이다. 보통 읽기 시각과 같고, 격자 옵션([ReplayConfig.osGridMs])이 있으면
  /// 그다음 격자 시각이다. 읽기의 이벤트 시각([reading]의 tMs)은 바꾸지 않는다.
  _OsStep(this.reading, int atMs) : super(atMs, 2);

  final OsStepReading reading;
}

/// 격자 옵션에서 OS 센서판 감지기의 시계를 넘기는 시각(폰 수면 체제의 5초 깨움). 같은 시각의 OS 읽기 뒤에 둔다.
final class _GridTick extends _External {
  _GridTick(int tMs) : super(tMs, 5);
}
```

(e) `run()` 안의 `final timeline = _buildTimeline();`을 `final timeline = _buildTimeline(start, end);`로 바꾸고, `ReplaySummary(` 인자 중 `ttffMs: config.ttffMs,` 바로 뒤에 `osGridMs: config.osGridMs,`를 넣는다.

(f) `_buildTimeline` 메서드 전체를 다음으로 바꾼다:

```dart
  List<_External> _buildTimeline(int start, int end) {
    final grid = config.osGridMs;
    final ticks = <_External>[];
    var accelAsClock = true;
    if (grid != null && detector is OsStepDetector) {
      // 격자 옵션에서 OS 센서판 감지기는 폰 수면 체제처럼 깰 때(격자 시각)만 시계가 간다. 1초 가속도 묶음을 시계로 쓰지
      // 않는다 — 폰은 수면 체제에서 가속도를 켜지 않는다.
      accelAsClock = false;
      for (var t = start + grid; t <= end; t += grid) {
        ticks.add(_GridTick(t));
      }
    }
    final items = <_External>[
      for (final fix in data.fixes) _GpsRow(fix),
      if (accelAsClock)
        for (final batch in accelBatches(data.accel, config.accelBatchMs)) _AccelBatch(batch),
      for (final reading in data.osSteps)
        _OsStep(reading, grid == null ? reading.tMs : _nextGridMs(reading.tMs, start, grid)),
      for (final reading in data.activities) _Activity(reading),
      ..._batteryChanges(),
      ...ticks,
    ];
    final order = List<int>.generate(items.length, (i) => i);
    order.sort((a, b) {
      final x = items[a];
      final y = items[b];
      final byTime = x.tMs.compareTo(y.tMs);
      if (byTime != 0) return byTime;
      final byKind = x.order.compareTo(y.order);
      return byKind != 0 ? byKind : a.compareTo(b);
    });
    return [for (final i in order) items[i]];
  }
```

(g) `_handleExternal`의 `switch`에 마지막 case를 추가:

```dart
      case _GridTick():
        _deliverStep(detector.onAccel(event.tMs, const []));
```

(h) 파일 맨 끝에 추가:

```dart
/// [tMs] 이후(같으면 그 시각) 첫 격자 시각. 격자는 [startMs]부터 [gridMs] 간격이다.
int _nextGridMs(int tMs, int startMs, int gridMs) {
  final k = (tMs - startMs + gridMs - 1) ~/ gridMs;
  return startMs + k * gridMs;
}
```

`packages/footstep_core/lib/src/replay/replay_result.dart`의 `ReplaySummary`:

(a) 생성자 매개변수 끝(`this.stayCount = 0,` 뒤)에 `this.osGridMs,`를 넣는다.

(b) `final int stayCount;` 뒤에 추가:

```dart
  /// 재생기 격자 옵션(ReplayConfig.osGridMs). 줄 때만 summary.json에 `os_grid_ms`로 남긴다 — 옵션 없이 돈 결과 파일은
  /// 이전과 같다.
  final int? osGridMs;
```

(c) `toJson()`에서 `'ttff_ms': ttffMs,` 바로 뒤에 넣는다(null이면 항목이 빠지는 null-aware 항목 — `lints`의 `use_null_aware_elements`를 지킨다):

```dart
        'os_grid_ms': ?osGridMs,
```

- [ ] **Step 4: 통과 확인**

Run: `dart test test/replay/replay_engine_test.dart`
Expected: PASS(`All tests passed!`).

- [ ] **Step 5: 실패하는 CLI 시험 작성**

`packages/footstep_core/test/cli/replay_cli_test.dart`의 `main()` 끝(마지막 `test` 뒤)에 추가:

```dart
  test('--os-grid-ms가 재생 설정과 summary.json에 들어가고, 옵션이 없으면 os_grid_ms가 없다', () async {
    final plainDir = p.join(root.path, 'plain');
    final gridDir = p.join(root.path, 'grid');
    expect(
        await runReplayCli(['--session', session.path, '--policy', 'fixed_1m', '--out', plainDir], out: out, err: err),
        0,
        reason: err.toString());
    expect(
        await runReplayCli(
            ['--session', session.path, '--policy', 'fixed_1m', '--os-grid-ms', '5000', '--out', gridDir],
            out: out, err: err),
        0,
        reason: err.toString());

    Map<String, Object?> summaryOf(String dir) =>
        jsonDecode(File(p.join(dir, 'summary.json')).readAsStringSync()) as Map<String, Object?>;
    expect(summaryOf(plainDir).containsKey('os_grid_ms'), isFalse);
    expect(summaryOf(gridDir)['os_grid_ms'], 5000);
  });

  test('--os-grid-ms가 양의 정수가 아니면 64를 돌려준다', () async {
    for (final bad in ['0', '-5000', 'abc', '2.5']) {
      final code = await runReplayCli([
        '--session', session.path, '--policy', 'fixed_1m', '--os-grid-ms', bad, '--out', p.join(root.path, 'o'),
      ], out: StringBuffer(), err: err);
      expect(code, 64, reason: '--os-grid-ms $bad');
    }
    expect(err.toString(), contains('--os-grid-ms'));
  });
```

- [ ] **Step 6: 실패 확인**

Run: `dart test test/cli/replay_cli_test.dart`
Expected: FAIL — `Could not find an option named "--os-grid-ms"`로 64가 나와 첫 시험이 실패한다.

- [ ] **Step 7: CLI 구현**

`packages/footstep_core/lib/src/cli/replay_cli.dart`:

(a) `_usage`를 다음으로 바꾼다:

```dart
const _usage = '사용법: dart run footstep_core:replay --session <세션 폴더> --policy <정책 id> '
    '--out <결과 폴더> [--param k=v ...] [--detector os|brajdic|adaptive] '
    '[--detector-param k=v ...] [--ttff 초] [--stay-param k=v ...] [--os-grid-ms ms]';
```

(b) 파서 정의에서 `..addOption('out', ...)` 바로 위에 추가:

```dart
    ..addOption('os-grid-ms',
        help: 'OS 걸음 읽기와 OS 감지기 시계를 이 간격(ms)의 격자 시각에만 넘긴다(폰 수면 체제 흉내, 기본 끔)')
```

(c) `final ttffSeconds = ...` 검사 바로 뒤에 추가:

```dart
  final gridText = args.option('os-grid-ms');
  final osGridMs = gridText == null ? null : int.tryParse(gridText);
  if (gridText != null && (osGridMs == null || osGridMs <= 0)) {
    return usageError('--os-grid-ms는 양의 정수(ms)여야 합니다.');
  }
```

(d) `replaySession(...)` 호출의 config를 다음으로 바꾼다:

```dart
        config: ReplayConfig(ttffMs: (ttffSeconds * 1000).round(), stays: stays, osGridMs: osGridMs));
```

- [ ] **Step 8: 전체 통과 확인**

Run(`packages/footstep_core/`에서): `dart test`
Expected: `All tests passed!`(기존 254개 + 새 7개).
Run: `dart analyze`
Expected: `No issues found!`

- [ ] **Step 9: 안내서**

`docs/research/replay-guide.md`:
(a) 실행 예시 블록의 `  [--stay-param k=v ...]` 줄을 `  [--stay-param k=v ...] [--os-grid-ms ms]`로 바꾼다.
(b) `## 결과 파일` 바로 위에 다음 절을 넣는다:

```markdown
## 폰 수면 체제 흉내 (`--os-grid-ms`)

배터리 실험의 수면 체제(설계 `docs/superpowers/specs/2026-11-20-cpu-sleep-recording-design.md`)에서 폰은 5초마다 깨어
걸음 센서 FIFO를 비운다. 그래서 `step_budget[os]`는 걸음이 5초 격자로 도착하고 예산 측위가 평균 약 2.5초, 최대 5초 늦는다.
`--os-grid-ms 5000`을 주면 재생도 같은 조건으로 돈다.

- OS 걸음 읽기(`os_steps.csv`)를 세션 시작부터 센 5초 격자 중 읽기 시각 이후 첫 격자 시각에 넘긴다. 정책이 보는 걸음 시각은 그대로다.
- 감지기가 `os`면 1초 가속도 묶음 대신 격자 시각에만 감지기 시계를 넘긴다(멈춘 뒤 정지로 바뀌는 때도 폰과 같다).
- 가속도 감지기(`adaptive`·`brajdic`)는 결과가 바뀌지 않는다.
- 옵션을 주면 `summary.json`에 `os_grid_ms`가 남는다. 주지 않으면 이전과 같은 결과다.
```

- [ ] **Step 10: 커밋**

```powershell
git add packages/footstep_core/lib/src/replay/replay_engine.dart packages/footstep_core/lib/src/replay/replay_result.dart packages/footstep_core/lib/src/cli/replay_cli.dart packages/footstep_core/test/replay/replay_engine_test.dart packages/footstep_core/test/cli/replay_cli_test.dart docs/research/replay-guide.md
git commit -m "feat(footstep_core): 재생기 격자 옵션(osGridMs, --os-grid-ms) — 폰 수면 체제처럼 OS 걸음과 감지기 시계를 격자 시각에만 넘긴다"
git log -1 --format=%B
```

---

### Task 2: device_probe — 수면 체제 Dart 창구(`WakeApi`·`WakeChannel`)

**Files:**
- Create: `packages/device_probe/lib/src/wake_channel.dart`
- Modify: `packages/device_probe/lib/device_probe.dart`
- Modify: `packages/device_probe/pubspec.yaml`(description 한 줄)
- Test: `packages/device_probe/test/wake_channel_test.dart`

**Interfaces:**
- Consumes: 없음.
- Produces(앱 Task 4~8과 네이티브 Task 3이 이 이름·키를 그대로 쓴다):
  - `abstract final class WakeHoldTag { wake = 'footstep:wake'; fix = 'footstep:fix'; short = 'footstep:short'; fallback = 'footstep:fallback'; }`
  - `class StepEvent { const StepEvent({required String kind, required int value, required int tMs}); static const counter = 'counter'; static const detector = 'detector'; factory StepEvent.fromMap(Map<Object?, Object?>); }`
  - `class WakeSignal { const WakeSignal({required int firedAtMs, required int scheduledAtMs, List<StepEvent> steps = const [], bool flushTimedOut = false}); factory WakeSignal.fromMap(...); }`
  - `class StepDrain { const StepDrain({List<StepEvent> steps = const [], bool flushTimedOut = false}); factory StepDrain.fromMap(...); }`
  - `class StepSensorInfo { const StepSensorInfo({required String name, required bool wakeUp, required int fifoMax, required int fifoReserved}); static StepSensorInfo? maybeFrom(Object? raw); }`
  - `class WakeCapabilities { const WakeCapabilities({required bool canScheduleExactAlarms, required bool ignoringBatteryOptimizations, StepSensorInfo? stepCounter, StepSensorInfo? stepDetector}); factory WakeCapabilities.fromMap(...); }`
  - `abstract interface class WakeApi` — `Future<WakeCapabilities> capabilities()`, `Future<void> register(Future<void> Function(WakeSignal signal) onWake)`, `Future<void> unregister()`, `Future<void> arm(int atEpochMs)`, `Future<void> disarm()`, `Future<void> acquire(String tag, int timeoutMs)`, `Future<void> release(String tag)`, `Future<void> releaseAll()`, `Future<bool> startSteps({required bool counter, required bool detector})`, `Future<void> stopSteps()`, `Future<StepDrain> drainSteps()`.
  - `class WakeChannel implements WakeApi { const WakeChannel([MethodChannel channel = const MethodChannel('device_probe/wake')]); }`
  - 채널 계약(Task 3의 Kotlin이 맞춘다): Dart → 네이티브 `capabilities`(→ `{canScheduleExactAlarms, ignoringBatteryOptimizations, stepCounter: {name, wakeUp, fifoMax, fifoReserved} | null, stepDetector: … | null}`), `register`, `unregister`, `arm {atEpochMs}`, `disarm`, `acquire {tag, timeoutMs}`, `release {tag}`, `releaseAll`, `startSteps {counter, detector}`(→ bool), `stopSteps`, `drainSteps`(→ `{flushTimedOut, steps: [{kind, value, tMs}]}`). 네이티브 → Dart `onWake {firedAtMs, scheduledAtMs, flushTimedOut, steps}`, Dart가 처리를 마치면(성공·실패 모두) 응답한다.

- [ ] **Step 1: 실패하는 채널 시험 작성**

`packages/device_probe/test/wake_channel_test.dart`:

```dart
import 'dart:async';

import 'package:device_probe/device_probe.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('device_probe/wake');
  const codec = StandardMethodCodec();
  final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  late List<MethodCall> calls;

  setUp(() {
    calls = [];
    messenger.setMockMethodCallHandler(channel, (call) async {
      calls.add(call);
      switch (call.method) {
        case 'capabilities':
          return <String, Object?>{
            'canScheduleExactAlarms': true,
            'ignoringBatteryOptimizations': false,
            'stepCounter': <String, Object?>{
              'name': 'step counter',
              'wakeUp': false,
              'fifoMax': 10000,
              'fifoReserved': 300,
            },
            'stepDetector': null,
          };
        case 'startSteps':
          return true;
        case 'drainSteps':
          return <String, Object?>{
            'flushTimedOut': true,
            'steps': [
              <String, Object?>{'kind': 'counter', 'value': 1520, 'tMs': 1794227600000},
            ],
          };
      }
      return null;
    });
  });

  tearDown(() {
    messenger.setMockMethodCallHandler(channel, null);
    channel.setMethodCallHandler(null);
  });

  /// 네이티브가 알람을 받아 Dart의 onWake를 부르는 것을 흉내 낸다. 돌려받는 값은 Dart의 응답이다.
  Future<ByteData?> sendWake(Map<String, Object?> args) =>
      messenger.handlePlatformMessage(channel.name, codec.encodeMethodCall(MethodCall('onWake', args)), null);

  test('capabilities는 정확 알람·배터리 최적화 제외·걸음 센서 정보를 옮기고, 없는 센서는 null이다', () async {
    final caps = await const WakeChannel().capabilities();
    expect(caps.canScheduleExactAlarms, isTrue);
    expect(caps.ignoringBatteryOptimizations, isFalse);
    expect(caps.stepCounter?.name, 'step counter');
    expect(caps.stepCounter?.wakeUp, isFalse);
    expect(caps.stepCounter?.fifoMax, 10000);
    expect(caps.stepCounter?.fifoReserved, 300);
    expect(caps.stepDetector, isNull);
  });

  test('알람·wakelock·걸음 센서 호출은 정한 메서드 이름과 인자로 간다', () async {
    const wake = WakeChannel();
    await wake.arm(1794227605000);
    await wake.disarm();
    await wake.acquire(WakeHoldTag.fix, 25000);
    await wake.release(WakeHoldTag.fix);
    await wake.releaseAll();
    expect(await wake.startSteps(counter: true, detector: true), isTrue);
    await wake.stopSteps();

    expect([for (final c in calls) '${c.method} ${c.arguments}'], [
      'arm {atEpochMs: 1794227605000}',
      'disarm null',
      'acquire {tag: footstep:fix, timeoutMs: 25000}',
      'release {tag: footstep:fix}',
      'releaseAll null',
      'startSteps {counter: true, detector: true}',
      'stopSteps null',
    ]);
  });

  test('wakelock 이름은 batterystats에서 찾을 이름 그대로다', () {
    expect([WakeHoldTag.wake, WakeHoldTag.fix, WakeHoldTag.short, WakeHoldTag.fallback],
        ['footstep:wake', 'footstep:fix', 'footstep:short', 'footstep:fallback']);
  });

  test('drainSteps는 걸음 이벤트와 flush 시간 초과를 옮긴다', () async {
    final drain = await const WakeChannel().drainSteps();
    expect(drain.flushTimedOut, isTrue);
    expect(drain.steps.single.kind, StepEvent.counter);
    expect(drain.steps.single.value, 1520);
    expect(drain.steps.single.tMs, 1794227600000);
  });

  test('register는 이 isolate를 알람 받을 곳으로 등록하고, onWake가 끝나야 응답한다', () async {
    final signals = <WakeSignal>[];
    final gate = Completer<void>();
    await const WakeChannel().register((signal) async {
      signals.add(signal);
      await gate.future;
    });
    expect(calls.single.method, 'register');

    var replied = false;
    final reply = sendWake({
      'firedAtMs': 1794227605012,
      'scheduledAtMs': 1794227605000,
      'flushTimedOut': false,
      'steps': [
        {'kind': 'detector', 'value': 1, 'tMs': 1794227603500},
        {'kind': 'counter', 'value': 1521, 'tMs': 1794227603510},
      ],
    }).then((data) {
      replied = true;
      return data;
    });
    await pumpEventQueue();

    // onWake가 아직 끝나지 않았다 → 네이티브는 footstep:wake를 계속 잡고 있다
    expect(replied, isFalse);
    final signal = signals.single;
    expect((signal.firedAtMs, signal.scheduledAtMs, signal.flushTimedOut), (1794227605012, 1794227605000, false));
    expect([for (final s in signal.steps) '${s.kind}:${s.value}@${s.tMs}'],
        ['detector:1@1794227603500', 'counter:1521@1794227603510']);

    gate.complete();
    expect(codec.decodeEnvelope((await reply)!), isNull);
    expect(replied, isTrue);
  });

  test('onWake가 실패해도 오류로 응답한다(네이티브는 그래도 footstep:wake를 놓는다)', () async {
    await const WakeChannel().register((_) async => throw StateError('사이클 오류'));

    final reply = await sendWake({'firedAtMs': 1, 'scheduledAtMs': 1, 'flushTimedOut': false, 'steps': const []});

    expect(() => codec.decodeEnvelope(reply!), throwsA(isA<PlatformException>()));
  });

  test('unregister는 네이티브에 알리고 알람 처리기를 거둔다', () async {
    const wake = WakeChannel();
    await wake.register((_) async {});
    await wake.unregister();

    expect([for (final c in calls) c.method], ['register', 'unregister']);
    // 처리기가 없으면 응답도 없다(null)
    expect(await sendWake({'firedAtMs': 1, 'scheduledAtMs': 1, 'flushTimedOut': false, 'steps': const []}), isNull);
  });
}
```

- [ ] **Step 2: 실패 확인**

Run(`packages/device_probe/`에서): `flutter test test/wake_channel_test.dart`
Expected: FAIL — 컴파일 오류(`WakeChannel`·`WakeHoldTag`·`WakeSignal` 등을 찾을 수 없음).

- [ ] **Step 3: 구현**

`packages/device_probe/lib/src/wake_channel.dart`:

```dart
import 'package:flutter/services.dart';

/// 수면 체제가 잡는 부분 wakelock 이름(2026-11-20 수면 체제 설계 4-1 WakeHolds). batterystats에 이 이름으로 남는다.
abstract final class WakeHoldTag {
  /// 정확 알람이 울릴 때마다 네이티브가 잡는다(10초). Dart가 응답하면 놓는다.
  static const wake = 'footstep:wake';

  /// 단발 측위를 기다리는 동안(측위 제한 시간 + 10초).
  static const fix = 'footstep:fix';

  /// 5초보다 가까운 예약을 Dart 타이머로 기다리는 동안(6초).
  static const short = 'footstep:short';

  /// 정확 알람을 걸지 못해 깨움 체제처럼 돌 때(최대 3시간).
  static const fallback = 'footstep:fallback';
}

/// 걸음 센서 이벤트 하나. [kind]가 [counter]면 [value]는 부팅 후 누적 걸음 수, [detector]면 걸음 하나(1)다.
/// [tMs]는 센서가 알린 이벤트 시각(UTC epoch ms)이다 — CPU가 자는 동안 FIFO에 쌓였다가 늦게 와도 걸은 시각이 남는다.
class StepEvent {
  const StepEvent({required this.kind, required this.value, required this.tMs});

  factory StepEvent.fromMap(Map<Object?, Object?> map) => StepEvent(
        kind: map['kind'] as String,
        value: (map['value'] as num).toInt(),
        tMs: (map['tMs'] as num).toInt(),
      );

  static const counter = 'counter';
  static const detector = 'detector';

  final String kind;
  final int value;
  final int tMs;
}

List<StepEvent> _stepEvents(Object? raw) => [
      for (final e in (raw as List? ?? const [])) StepEvent.fromMap((e as Map).cast<Object?, Object?>()),
    ];

/// 정확 알람 한 번(네이티브 → Dart). [scheduledAtMs]는 그 알람을 걸 때 준 시각, [firedAtMs]는 수신기가 받은 시각이다.
/// [steps]는 받자마자 비운 걸음 센서 FIFO다. flush가 300ms 안에 끝나지 않았으면 [flushTimedOut]이다.
class WakeSignal {
  const WakeSignal({
    required this.firedAtMs,
    required this.scheduledAtMs,
    this.steps = const [],
    this.flushTimedOut = false,
  });

  factory WakeSignal.fromMap(Map<Object?, Object?> map) => WakeSignal(
        firedAtMs: (map['firedAtMs'] as num).toInt(),
        scheduledAtMs: (map['scheduledAtMs'] as num).toInt(),
        steps: _stepEvents(map['steps']),
        flushTimedOut: map['flushTimedOut'] as bool? ?? false,
      );

  final int firedAtMs;
  final int scheduledAtMs;
  final List<StepEvent> steps;
  final bool flushTimedOut;
}

/// 깨어 있을 때 Dart가 직접 걸음 센서 FIFO를 비운 결과(짧은 깨움·놓친 알람·fallback 사이클).
class StepDrain {
  const StepDrain({this.steps = const [], this.flushTimedOut = false});

  factory StepDrain.fromMap(Map<Object?, Object?> map) => StepDrain(
        steps: _stepEvents(map['steps']),
        flushTimedOut: map['flushTimedOut'] as bool? ?? false,
      );

  final List<StepEvent> steps;
  final bool flushTimedOut;
}

/// 걸음 센서 하나의 정보. 비깨움(wakeUp=false) 센서는 CPU가 자는 동안 이벤트를 하드웨어 FIFO(최대 [fifoMax]개, 이
/// 센서 몫 [fifoReserved]개)에 쌓는다.
class StepSensorInfo {
  const StepSensorInfo({required this.name, required this.wakeUp, required this.fifoMax, required this.fifoReserved});

  /// 기기에 그 센서가 없으면 네이티브가 null을 보낸다.
  static StepSensorInfo? maybeFrom(Object? raw) {
    if (raw is! Map) return null;
    final map = raw.cast<Object?, Object?>();
    return StepSensorInfo(
      name: map['name'] as String? ?? '',
      wakeUp: map['wakeUp'] as bool? ?? false,
      fifoMax: (map['fifoMax'] as num?)?.toInt() ?? 0,
      fifoReserved: (map['fifoReserved'] as num?)?.toInt() ?? 0,
    );
  }

  final String name;
  final bool wakeUp;
  final int fifoMax;
  final int fifoReserved;
}

/// 수면 체제를 시작해도 되는지 보는 값(설계 6장 시작 전 점검). 배터리 최적화에서 제외된 앱은 정확 알람 권한이 없어도
/// 정확 알람을 걸 수 있다(그때 [canScheduleExactAlarms]가 true).
class WakeCapabilities {
  const WakeCapabilities({
    required this.canScheduleExactAlarms,
    required this.ignoringBatteryOptimizations,
    this.stepCounter,
    this.stepDetector,
  });

  factory WakeCapabilities.fromMap(Map<Object?, Object?> map) => WakeCapabilities(
        canScheduleExactAlarms: map['canScheduleExactAlarms'] as bool? ?? false,
        ignoringBatteryOptimizations: map['ignoringBatteryOptimizations'] as bool? ?? false,
        stepCounter: StepSensorInfo.maybeFrom(map['stepCounter']),
        stepDetector: StepSensorInfo.maybeFrom(map['stepDetector']),
      );

  final bool canScheduleExactAlarms;
  final bool ignoringBatteryOptimizations;
  final StepSensorInfo? stepCounter;
  final StepSensorInfo? stepDetector;
}

/// 수면 체제의 네이티브 기능(정확 알람 하나·이름 붙은 wakelock·걸음 센서). 기록 서비스 isolate에서만 쓴다. 앱 시험은
/// 가짜로 바꾼다.
abstract interface class WakeApi {
  Future<WakeCapabilities> capabilities();

  /// 이 isolate를 알람을 받을 곳으로 등록한다. 알람마다 [onWake]를 부르고, 그 Future가 끝나야(성공·실패 모두)
  /// 네이티브가 footstep:wake를 놓는다.
  Future<void> register(Future<void> Function(WakeSignal signal) onWake);

  Future<void> unregister();

  /// [atEpochMs](UTC epoch ms)에 정확 알람을 건다. 알람은 늘 하나다 — 다시 걸면 앞 알람을 바꾼다. 걸 수 없으면 실패한다.
  Future<void> arm(int atEpochMs);

  Future<void> disarm();

  /// [tag] wakelock을 [timeoutMs] 동안 잡는다. 이미 잡았으면 타임아웃만 새로 건다.
  Future<void> acquire(String tag, int timeoutMs);

  Future<void> release(String tag);

  Future<void> releaseAll();

  /// 기본 걸음 센서를 듣기 시작한다. 하나라도 등록했으면 true다.
  Future<bool> startSteps({required bool counter, required bool detector});

  Future<void> stopSteps();

  /// 걸음 센서 FIFO를 비우고(flush, 최대 300ms) 쌓인 이벤트를 꺼낸다.
  Future<StepDrain> drainSteps();
}

/// [WakeApi]의 실제 구현. 채널 `device_probe/wake`는 엔진(화면 isolate·서비스 isolate)마다 따로 붙는다 — 그래서 알람을
/// 받을 엔진을 [register]로 네이티브에 알린다.
class WakeChannel implements WakeApi {
  const WakeChannel([this._channel = const MethodChannel('device_probe/wake')]);

  final MethodChannel _channel;

  @override
  Future<WakeCapabilities> capabilities() async {
    final map = await _channel.invokeMapMethod<Object?, Object?>('capabilities');
    return WakeCapabilities.fromMap(map!);
  }

  @override
  Future<void> register(Future<void> Function(WakeSignal signal) onWake) async {
    _channel.setMethodCallHandler((call) async {
      if (call.method != 'onWake') {
        throw MissingPluginException('device_probe/wake: 모르는 호출 ${call.method}');
      }
      await onWake(WakeSignal.fromMap((call.arguments as Map).cast<Object?, Object?>()));
      return null;
    });
    await _channel.invokeMethod<void>('register');
  }

  @override
  Future<void> unregister() async {
    await _channel.invokeMethod<void>('unregister');
    _channel.setMethodCallHandler(null);
  }

  @override
  Future<void> arm(int atEpochMs) => _channel.invokeMethod<void>('arm', {'atEpochMs': atEpochMs});

  @override
  Future<void> disarm() => _channel.invokeMethod<void>('disarm');

  @override
  Future<void> acquire(String tag, int timeoutMs) =>
      _channel.invokeMethod<void>('acquire', {'tag': tag, 'timeoutMs': timeoutMs});

  @override
  Future<void> release(String tag) => _channel.invokeMethod<void>('release', {'tag': tag});

  @override
  Future<void> releaseAll() => _channel.invokeMethod<void>('releaseAll');

  @override
  Future<bool> startSteps({required bool counter, required bool detector}) async =>
      await _channel.invokeMethod<bool>('startSteps', {'counter': counter, 'detector': detector}) ?? false;

  @override
  Future<void> stopSteps() => _channel.invokeMethod<void>('stopSteps');

  @override
  Future<StepDrain> drainSteps() async {
    final map = await _channel.invokeMapMethod<Object?, Object?>('drainSteps');
    return map == null ? const StepDrain() : StepDrain.fromMap(map);
  }
}
```

`packages/device_probe/lib/device_probe.dart`: 첫 줄 `import 'package:flutter/services.dart';` 바로 아래에 빈 줄과 함께 넣는다:

```dart

export 'src/wake_channel.dart';
```

`packages/device_probe/pubspec.yaml`의 description을 바꾼다:

```yaml
description: 배터리 전하량·기기 정보를 읽고, 수면 체제 기록(정확 알람·짧은 wakelock·걸음 센서 FIFO)을 다루는 앱 전용 Android 플러그인. 기록 서비스 isolate에서도 동작한다.
```

- [ ] **Step 4: 통과 확인**

Run(`packages/device_probe/`에서): `flutter test`
Expected: `All tests passed!`(기존 3개 + 새 7개).
Run: `dart analyze`
Expected: `No issues found!`

- [ ] **Step 5: 커밋**

```powershell
git add packages/device_probe/lib/src/wake_channel.dart packages/device_probe/lib/device_probe.dart packages/device_probe/pubspec.yaml packages/device_probe/test/wake_channel_test.dart
git commit -m "feat(device_probe): 수면 체제 Dart 창구 — 정확 알람·이름 붙은 wakelock·걸음 센서 채널(device_probe/wake)과 알람 신호"
git log -1 --format=%B
```

---

### Task 3: device_probe — 수면 체제 네이티브(Kotlin)와 profile APK 컴파일 확인

**Files:**
- Create: `packages/device_probe/android/src/main/kotlin/com/travelfootsteps/device_probe/WakeHolds.kt`
- Create: `.../device_probe/WakeAlarms.kt`
- Create: `.../device_probe/WakeAlarmReceiver.kt`
- Create: `.../device_probe/StepSensors.kt`
- Create: `.../device_probe/WakeHub.kt`
- Modify(전체 교체): `.../device_probe/DeviceProbePlugin.kt`
- Modify(전체 교체): `packages/device_probe/android/src/main/AndroidManifest.xml`

**Interfaces:**
- Consumes: Task 2의 채널 계약(메서드 이름·인자 키·`onWake` 인자 키). 여기서 그대로 맞춘다.
- Produces: 채널 `device_probe/wake`의 네이티브 쪽. 정확 알람 action `com.travelfootsteps.WAKE`, 수신기 `com.travelfootsteps.device_probe.WakeAlarmReceiver`(exported=false), wakelock `footstep:wake`(10초, 네이티브가 잡음).

Kotlin은 이 PC에서 단위 시험을 돌릴 수 없다. 아래 코드를 그대로 쓰고, profile APK 빌드로 컴파일을 확인하고, 리뷰어가 Step 7의 목록을 읽어서 확인한다.

설계 4-1 동작 요약: 알람이 울리면 수신기가 `onReceive` 안에서(시스템이 알람 wakelock을 잡아 준 동안) `footstep:wake`(10초)를 잡고 `WakeHub`에 넘긴다 → 걸음 센서를 flush(완료 콜백 또는 300ms) → 버퍼를 비워 Dart `onWake`를 부른다 → Dart가 응답하면(성공·실패 모두) 놓는다. 등록된 엔진이 없으면 바로 놓는다.

- [ ] **Step 1: WakeHolds.kt**

```kotlin
package com.travelfootsteps.device_probe

import android.content.Context
import android.os.PowerManager

/**
 * 이름 붙은 부분 wakelock(2026-11-20 수면 체제 설계 4-1 WakeHolds). 수면 체제에서 CPU를 잠깐 붙잡을 때만 쓴다.
 * - 늘 타임아웃을 준다. Dart가 놓기를 잊거나 서비스가 죽어도 그 시간이 지나면 시스템이 푼다.
 * - 참조를 세지 않는다(setReferenceCounted(false)). 같은 이름을 다시 잡으면 타임아웃만 새로 걸리고, 한 번 놓으면 풀린다.
 * - 이름(footstep:wake·fix·short·fallback)이 batterystats에 그대로 남는다.
 * 알람 수신기와 채널 핸들러가 함께 부르므로 묶어서(synchronized) 다룬다.
 */
object WakeHolds {
    private val locks = HashMap<String, PowerManager.WakeLock>()

    @Synchronized
    fun acquire(context: Context, tag: String, timeoutMs: Long) {
        val lock = locks.getOrPut(tag) {
            val power = context.getSystemService(Context.POWER_SERVICE) as PowerManager
            power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, tag).apply { setReferenceCounted(false) }
        }
        lock.acquire(timeoutMs.coerceAtLeast(1L))
    }

    @Synchronized
    fun release(tag: String) {
        val lock = locks[tag] ?: return
        if (lock.isHeld) lock.release()
    }

    @Synchronized
    fun releaseAll() {
        for (lock in locks.values) {
            if (lock.isHeld) lock.release()
        }
    }
}
```

- [ ] **Step 2: WakeAlarms.kt와 WakeAlarmReceiver.kt**

`WakeAlarms.kt`:

```kotlin
package com.travelfootsteps.device_probe

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.SystemClock

/**
 * 정확 알람 하나(2026-11-20 수면 체제 설계 4-1 WakeAlarms). 다음에 깰 시각을 늘 하나만 건다 — 같은 PendingIntent로 다시
 * 걸면 앞 알람이 바뀐다. 알람은 exported=false인 [WakeAlarmReceiver]를 부른다.
 * 배터리 최적화에서 제외된 앱은 정확 알람 권한 없이도 정확 알람을 걸 수 있고 Doze 할당량도 받지 않는다. AlarmManager는
 * 5초보다 가까운 알람을 5초 뒤로 민다(그래서 Dart가 5초 안의 일은 짧은 wakelock과 타이머로 처리한다).
 */
object WakeAlarms {
    const val ACTION_WAKE = "com.travelfootsteps.WAKE"
    const val EXTRA_SCHEDULED_AT_MS = "scheduledAtMs"
    private const val REQUEST_CODE = 7102

    /** 정확 알람을 걸 수 있는가. Android 12(S) 전에는 늘 된다. 배터리 최적화에서 제외된 앱은 권한 없이도 true다. */
    fun canScheduleExact(context: Context): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.S || alarmManager(context).canScheduleExactAlarms()

    /**
     * [atEpochMs](UTC epoch ms)에 깨운다. AlarmManager에는 부팅 후 경과 시간(ELAPSED_REALTIME_WAKEUP)으로 건다 — 걸어 둔
     * 사이에 벽시계가 바뀌어도(시간대·NTP) 깨는 때가 밀리지 않게, 지금의 epoch ↔ 경과 시간 차이로 바꿔 건다.
     * 정확 알람을 걸 수 없으면 SecurityException을 던진다. 부정확한 알람으로 조용히 바꾸지 않는다(설계 4-1).
     */
    fun arm(context: Context, atEpochMs: Long) {
        val manager = alarmManager(context)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && !manager.canScheduleExactAlarms()) {
            throw SecurityException("정확 알람을 걸 수 없다(배터리 최적화 제외가 아니고 정확 알람 권한도 없다)")
        }
        val triggerElapsed =
            SystemClock.elapsedRealtime() + (atEpochMs - System.currentTimeMillis()).coerceAtLeast(0L)
        manager.setExactAndAllowWhileIdle(
            AlarmManager.ELAPSED_REALTIME_WAKEUP,
            triggerElapsed,
            pendingIntent(context, atEpochMs),
        )
    }

    fun disarm(context: Context) {
        val existing = PendingIntent.getBroadcast(
            context,
            REQUEST_CODE,
            wakeIntent(context),
            PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE,
        ) ?: return
        alarmManager(context).cancel(existing)
        existing.cancel()
    }

    /** 예약 시각을 intent에 실어 보낸다 — 알람이 울렸을 때 그 알람을 걸 때의 시각을 알아 지연을 잰다. */
    private fun pendingIntent(context: Context, atEpochMs: Long): PendingIntent = PendingIntent.getBroadcast(
        context,
        REQUEST_CODE,
        wakeIntent(context).putExtra(EXTRA_SCHEDULED_AT_MS, atEpochMs),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )

    private fun wakeIntent(context: Context): Intent =
        Intent(context, WakeAlarmReceiver::class.java).setAction(ACTION_WAKE)

    private fun alarmManager(context: Context) = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
}
```

`WakeAlarmReceiver.kt`:

```kotlin
package com.travelfootsteps.device_probe

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * 정확 알람이 부르는 수신기(매니페스트에서 exported=false — 앱 밖에서 부를 수 없다). 시스템은 onReceive 동안만 알람
 * wakelock을 잡아 준다. 그래서 돌아가기 전에 [WakeHub]가 footstep:wake를 잡고, Dart가 응답할 때까지 CPU를 붙잡는다.
 * 메인 스레드에서 돈다.
 */
class WakeAlarmReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != WakeAlarms.ACTION_WAKE) return
        val firedAtMs = System.currentTimeMillis()
        val scheduledAtMs = intent.getLongExtra(WakeAlarms.EXTRA_SCHEDULED_AT_MS, firedAtMs)
        WakeHub.onAlarm(context.applicationContext, firedAtMs, scheduledAtMs)
    }
}
```

- [ ] **Step 3: StepSensors.kt**

```kotlin
package com.travelfootsteps.device_probe

import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener2
import android.hardware.SensorManager
import android.os.Handler
import android.os.Looper
import android.os.SystemClock

/**
 * 기본 걸음 센서를 직접 듣는다(2026-11-20 수면 체제 설계 4-1 StepSensors).
 * - TYPE_STEP_COUNTER(누적 걸음)·TYPE_STEP_DETECTOR(걸음 하나)의 기본(비깨움) 센서다. CPU가 자는 동안 이벤트는 센서 FIFO에
 *   쌓였다가, 깰 때 [flush]로 꺼낸다.
 * - 이벤트는 (종류, 값, 이벤트 시각 epoch ms)로 버퍼에 모으고 [drain]으로 넘긴다.
 * - [stop]에서 반드시 등록을 푼다. pedometer 플러그인은 걸음 감지기 리스너를 풀지 않아 센서가 하루 종일 켜져 있었다
 *   (11/18·19 batterystats의 Sensor 181).
 * 등록할 때 Handler를 주지 않으므로 센서 콜백은 메인 스레드에서 돈다. 이 객체도 메인 스레드에서만 부른다.
 */
object StepSensors : SensorEventListener2 {
    const val COUNTER = "counter"
    const val DETECTOR = "detector"
    private const val FLUSH_TIMEOUT_MS = 300L

    /** 버퍼 상한. Dart가 오래 꺼내지 않아도(등록된 엔진 없음) 메모리가 끝없이 늘지 않게 오래된 것부터 버린다. */
    private const val MAX_BUFFERED = 10_000

    private val main = Handler(Looper.getMainLooper())
    private val buffer = ArrayList<Map<String, Any>>()
    private val sensors = ArrayList<Sensor>()
    private var manager: SensorManager? = null

    /** flush 완료를 기다리는 센서 type과, 끝나면 부를 함수들. 비우는 중에 들어온 요청은 같은 완료에 묶는다. */
    private val waiting = HashSet<Int>()
    private val flushCallbacks = ArrayList<(Boolean) -> Unit>()
    private val flushTimeout = Runnable { finishFlush(timedOut = true) }

    /** 기기의 기본 걸음 센서 정보. 없는 센서는 null이다. */
    fun describe(context: Context): Map<String, Any?> {
        val sm = context.getSystemService(Context.SENSOR_SERVICE) as SensorManager
        fun info(type: Int): Map<String, Any?>? {
            val sensor = sm.getDefaultSensor(type) ?: return null
            return mapOf(
                "name" to sensor.name,
                "wakeUp" to sensor.isWakeUpSensor,
                "fifoMax" to sensor.fifoMaxEventCount,
                "fifoReserved" to sensor.fifoReservedEventCount,
            )
        }
        return mapOf(
            "stepCounter" to info(Sensor.TYPE_STEP_COUNTER),
            "stepDetector" to info(Sensor.TYPE_STEP_DETECTOR),
        )
    }

    /** 하나라도 등록했으면 true. 이미 듣고 있었으면 풀고 다시 등록한다(서비스가 다시 뜬 경우). */
    fun start(context: Context, counter: Boolean, detector: Boolean): Boolean {
        stop()
        val sm = context.getSystemService(Context.SENSOR_SERVICE) as SensorManager
        manager = sm
        val types = ArrayList<Int>()
        if (counter) types.add(Sensor.TYPE_STEP_COUNTER)
        if (detector) types.add(Sensor.TYPE_STEP_DETECTOR)
        for (type in types) {
            val sensor = sm.getDefaultSensor(type) ?: continue
            // 보고 지연 0: 깨어 있을 때는 바로 받고, 자는 동안은 비깨움 센서라 CPU를 깨우지 않고 FIFO에 쌓인다.
            if (sm.registerListener(this, sensor, SensorManager.SENSOR_DELAY_NORMAL, 0)) sensors.add(sensor)
        }
        return sensors.isNotEmpty()
    }

    fun stop() {
        manager?.unregisterListener(this)
        manager = null
        sensors.clear()
        buffer.clear()
        finishFlush(timedOut = false)
    }

    /** FIFO를 비우게 하고, 모든 센서의 완료 콜백이 오거나 300ms가 지나면 [done](시간 초과 여부)을 부른다. */
    fun flush(done: (Boolean) -> Unit) {
        val sm = manager
        if (sm == null || sensors.isEmpty()) {
            done(false)
            return
        }
        flushCallbacks.add(done)
        if (flushCallbacks.size > 1) return // 이미 비우는 중이다. 끝날 때 같이 부른다.
        waiting.clear()
        for (sensor in sensors) waiting.add(sensor.type)
        main.postDelayed(flushTimeout, FLUSH_TIMEOUT_MS)
        if (!sm.flush(this)) finishFlush(timedOut = true)
    }

    fun drain(): List<Map<String, Any>> {
        val out = ArrayList(buffer)
        buffer.clear()
        return out
    }

    override fun onSensorChanged(event: SensorEvent) {
        val kind = when (event.sensor.type) {
            Sensor.TYPE_STEP_COUNTER -> COUNTER
            Sensor.TYPE_STEP_DETECTOR -> DETECTOR
            else -> return
        }
        if (buffer.size >= MAX_BUFFERED) buffer.removeAt(0)
        buffer.add(mapOf("kind" to kind, "value" to event.values[0].toLong(), "tMs" to eventEpochMs(event.timestamp)))
    }

    override fun onFlushCompleted(sensor: Sensor) {
        if (flushCallbacks.isEmpty()) return
        waiting.remove(sensor.type)
        if (waiting.isEmpty()) finishFlush(timedOut = false)
    }

    override fun onAccuracyChanged(sensor: Sensor, accuracy: Int) {}

    private fun finishFlush(timedOut: Boolean) {
        main.removeCallbacks(flushTimeout)
        waiting.clear()
        if (flushCallbacks.isEmpty()) return
        val callbacks = ArrayList(flushCallbacks)
        flushCallbacks.clear()
        for (callback in callbacks) callback(timedOut)
    }

    /** 센서 timestamp(elapsedRealtimeNanos 기준 ns)를 UTC epoch ms로 바꾼다. 지금보다 미래로 나오면 지금으로 자른다. */
    private fun eventEpochMs(timestampNs: Long): Long {
        val ageMs = (SystemClock.elapsedRealtimeNanos() - timestampNs) / 1_000_000L
        return System.currentTimeMillis() - ageMs.coerceAtLeast(0L)
    }
}
```

- [ ] **Step 4: WakeHub.kt**

```kotlin
package com.travelfootsteps.device_probe

import android.content.Context
import io.flutter.plugin.common.MethodChannel

/**
 * 알람 → Dart 다리(2026-11-20 수면 체제 설계 4-1 WakeHub). 플러그인은 엔진(화면 isolate·서비스 isolate)마다 따로 붙어
 * 채널이 둘이다. 그래서 알람을 받을 채널을 서비스 isolate가 스스로 등록하고([register]), 여기서는 그 채널 하나만 기억한다.
 * 모든 메서드는 메인 스레드에서 부른다(알람 수신기·채널 핸들러·센서 콜백 모두 메인 스레드다).
 */
object WakeHub {
    const val WAKE_TAG = "footstep:wake"
    private const val WAKE_HOLD_MS = 10_000L

    private var target: MethodChannel? = null

    /** 아직 Dart가 응답하지 않은 알람 수. 0이 될 때만 footstep:wake를 놓는다(알람이 겹쳐도 먼저 놓지 않게). */
    private var pending = 0

    fun register(channel: MethodChannel) {
        target = channel
    }

    fun unregister(channel: MethodChannel) {
        if (target === channel) target = null
    }

    fun isTarget(channel: MethodChannel): Boolean = target === channel

    fun onAlarm(context: Context, firedAtMs: Long, scheduledAtMs: Long) {
        // 1. 시스템은 onReceive 동안만 알람 wakelock을 잡는다. 돌아가기 전에 우리 것을 잡는다.
        pending++
        WakeHolds.acquire(context, WAKE_TAG, WAKE_HOLD_MS)
        if (target == null) {
            // 기록이 끝났거나 시스템이 서비스를 다시 띄우는 중에 남은 알람이다. 깨우기만 하고 아무 일도 하지 않는다.
            done()
            return
        }
        // 2. 걸음 센서 FIFO를 비운다(완료 콜백 또는 300ms).
        StepSensors.flush { flushTimedOut ->
            val channel = target
            if (channel == null) {
                done()
                return@flush
            }
            val args = mapOf(
                "firedAtMs" to firedAtMs,
                "scheduledAtMs" to scheduledAtMs,
                "flushTimedOut" to flushTimedOut,
                "steps" to StepSensors.drain(),
            )
            // 3. Dart에 알린다. 4. 응답이 오면(성공·실패 모두) 놓는다. Dart는 다음 알람을 건 뒤에 응답한다.
            channel.invokeMethod("onWake", args, object : MethodChannel.Result {
                override fun success(result: Any?) = done()
                override fun error(errorCode: String, errorMessage: String?, errorDetails: Any?) = done()
                override fun notImplemented() = done()
            })
        }
    }

    private fun done() {
        pending = (pending - 1).coerceAtLeast(0)
        if (pending == 0) WakeHolds.release(WAKE_TAG)
    }
}
```

- [ ] **Step 5: DeviceProbePlugin.kt(전체 교체)와 AndroidManifest.xml(전체 교체)**

`packages/device_probe/android/src/main/kotlin/com/travelfootsteps/device_probe/DeviceProbePlugin.kt`:

```kotlin
package com.travelfootsteps.device_probe

import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.os.Build
import android.os.PowerManager
import io.flutter.embedding.engine.plugins.FlutterPlugin
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel

/**
 * 배터리 전하량·전류와 기기 정보를 읽고(채널 device_probe), 수면 체제 기록의 정확 알람·wakelock·걸음 센서를 다룬다
 * (채널 device_probe/wake). 엔진마다 붙으므로 포그라운드 서비스 isolate에서도 동작한다.
 */
class DeviceProbePlugin : FlutterPlugin, MethodChannel.MethodCallHandler {
    private lateinit var channel: MethodChannel
    private lateinit var wakeChannel: MethodChannel
    private lateinit var context: Context

    override fun onAttachedToEngine(binding: FlutterPlugin.FlutterPluginBinding) {
        context = binding.applicationContext
        channel = MethodChannel(binding.binaryMessenger, "device_probe")
        channel.setMethodCallHandler(this)
        wakeChannel = MethodChannel(binding.binaryMessenger, "device_probe/wake")
        wakeChannel.setMethodCallHandler { call, result -> onWakeCall(call, result) }
    }

    override fun onDetachedFromEngine(binding: FlutterPlugin.FlutterPluginBinding) {
        channel.setMethodCallHandler(null)
        wakeChannel.setMethodCallHandler(null)
        if (WakeHub.isTarget(wakeChannel)) {
            // 알람을 받던 서비스 엔진이 정리 없이 사라졌다. 알람·걸음 센서·wakelock이 남아 새지 않게 거둔다.
            WakeHub.unregister(wakeChannel)
            WakeAlarms.disarm(context)
            StepSensors.stop()
            WakeHolds.releaseAll()
        }
    }

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "readBattery" -> result.success(readBattery())
            "readDevice" -> result.success(readDevice())
            else -> result.notImplemented()
        }
    }

    private fun onWakeCall(call: MethodCall, result: MethodChannel.Result) {
        try {
            when (call.method) {
                "capabilities" -> result.success(capabilities())
                "register" -> {
                    WakeHub.register(wakeChannel)
                    result.success(null)
                }
                "unregister" -> {
                    WakeHub.unregister(wakeChannel)
                    result.success(null)
                }
                "arm" -> {
                    WakeAlarms.arm(context, call.longArg("atEpochMs"))
                    result.success(null)
                }
                "disarm" -> {
                    WakeAlarms.disarm(context)
                    result.success(null)
                }
                "acquire" -> {
                    WakeHolds.acquire(context, call.stringArg("tag"), call.longArg("timeoutMs"))
                    result.success(null)
                }
                "release" -> {
                    WakeHolds.release(call.stringArg("tag"))
                    result.success(null)
                }
                "releaseAll" -> {
                    WakeHolds.releaseAll()
                    result.success(null)
                }
                "startSteps" -> result.success(
                    StepSensors.start(
                        context,
                        call.argument<Boolean>("counter") == true,
                        call.argument<Boolean>("detector") == true,
                    ),
                )
                "stopSteps" -> {
                    StepSensors.stop()
                    result.success(null)
                }
                "drainSteps" -> StepSensors.flush { timedOut ->
                    result.success(mapOf("flushTimedOut" to timedOut, "steps" to StepSensors.drain()))
                }
                else -> result.notImplemented()
            }
        } catch (e: Exception) {
            // 정확 알람을 걸 수 없으면 SecurityException이 온다. Dart가 오류로 받아 대응한다(설계 6장).
            result.error(e.javaClass.simpleName, e.message, null)
        }
    }

    private fun capabilities(): Map<String, Any?> {
        val power = context.getSystemService(Context.POWER_SERVICE) as PowerManager
        return mapOf<String, Any?>(
            "canScheduleExactAlarms" to WakeAlarms.canScheduleExact(context),
            "ignoringBatteryOptimizations" to power.isIgnoringBatteryOptimizations(context.packageName),
        ) + StepSensors.describe(context)
    }

    private fun MethodCall.longArg(name: String): Long =
        (argument<Number>(name) ?: throw IllegalArgumentException("$name 인자가 없다")).toLong()

    private fun MethodCall.stringArg(name: String): String =
        argument<String>(name) ?: throw IllegalArgumentException("$name 인자가 없다")

    private fun readBattery(): Map<String, Any?> {
        val manager = context.getSystemService(Context.BATTERY_SERVICE) as BatteryManager
        // 지원하지 않는 속성은 Integer.MIN_VALUE를 돌려준다. null로 바꿔 Dart 쪽에서 '모름'으로 다룬다.
        fun property(id: Int): Int? = manager.getIntProperty(id).takeIf { it != Int.MIN_VALUE }

        // 수신기 없이(null) 등록하면 마지막 배터리 상태(sticky intent)만 읽고 끝난다.
        val sticky: Intent? = context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val level = sticky?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val scale = sticky?.getIntExtra(BatteryManager.EXTRA_SCALE, -1) ?: -1
        val temperature = sticky?.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, Int.MIN_VALUE) ?: Int.MIN_VALUE
        val plugged = sticky?.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) ?: 0

        return mapOf(
            // 일부 기기는 미지원 전하량을 MIN_VALUE 대신 0으로 돌려준다. 0μAh는 실제 값일 수 없으므로 null(모름)로 둔다.
            // currentUa는 0이 실제 측정값일 수 있어 이 규칙을 적용하지 않는다.
            "chargeUah" to property(BatteryManager.BATTERY_PROPERTY_CHARGE_COUNTER)?.takeIf { it > 0 },
            "currentUa" to property(BatteryManager.BATTERY_PROPERTY_CURRENT_NOW),
            "levelPct" to if (level >= 0 && scale > 0) level * 100 / scale else null,
            "tempC" to if (temperature != Int.MIN_VALUE) temperature / 10.0 else null,
            "plugged" to (plugged != 0),
        )
    }

    private fun readDevice(): Map<String, Any?> {
        @Suppress("DEPRECATION")
        val info = context.packageManager.getPackageInfo(context.packageName, 0)
        return mapOf(
            "model" to "${Build.MANUFACTURER} ${Build.MODEL}",
            "sdkInt" to Build.VERSION.SDK_INT,
            "appVersion" to info.versionName,
        )
    }
}
```

`packages/device_probe/android/src/main/AndroidManifest.xml`:

```xml
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
  package="com.travelfootsteps.device_probe">

  <!-- 수면 체제 기록(2026-11-20 설계 4-1): 짧은 부분 wakelock(footstep:*)을 잡는다. 늘 타임아웃이 있다. -->
  <uses-permission android:name="android.permission.WAKE_LOCK" />

  <application>
    <!-- 정확 알람(action com.travelfootsteps.WAKE)이 부르는 수신기. 앱 밖에서 부를 수 없게 exported=false다.
         알람의 PendingIntent는 이 클래스를 직접 가리킨다(명시적 intent). -->
    <receiver
      android:name="com.travelfootsteps.device_probe.WakeAlarmReceiver"
      android:exported="false" />
  </application>
</manifest>
```

- [ ] **Step 6: Dart 시험이 그대로인지와 profile APK 컴파일 확인**

Run(`packages/device_probe/`에서): `flutter test`
Expected: `All tests passed!`

저장소 루트에서 사본을 맞추고 빌드한다(앱이 플러그인 Kotlin을 함께 컴파일한다):

```powershell
Set-Location "C:\Users\조영진\OneDrive\Desktop\travel-footsteps"
robocopy app C:\tfbuild\app /MIR /XD build .dart_tool .gradle /NFL /NDL /NJH /NJS /NP; "robocopy app exit=$LASTEXITCODE"
robocopy packages C:\tfbuild\packages /MIR /XD build .dart_tool .gradle /NFL /NDL /NJH /NJS /NP; "robocopy packages exit=$LASTEXITCODE"
Set-Location C:\tfbuild\app
flutter build apk --profile
```

Expected: 두 robocopy의 exit가 0~7, 빌드 끝에 `√ Built build\app\outputs\flutter-apk\app-profile.apk`. Kotlin 컴파일 오류가 나면 **저장소 파일**을 고치고 robocopy부터 다시 한다(사본을 직접 고치지 않는다).

- [ ] **Step 7: 리뷰어가 읽어서 확인할 것(이 태스크의 시험 대신)**

- 모든 wakelock 잡기에 타임아웃이 있다(`WakeHolds.acquire`만 쓰고, 타임아웃 없는 `acquire()`가 없다). `footstep:wake`는 10초다.
- 수신기는 `android:exported="false"`이고 PendingIntent는 명시적 컴포넌트 + `FLAG_IMMUTABLE`이다.
- 놓는 순서(설계 4-3): `footstep:wake`는 `onReceive`가 돌아가기 전에 잡고, Dart의 응답(success·error·notImplemented)이 오거나 등록된 엔진이 없을 때만 놓는다. 겹친 알람은 `pending`으로 세서 마지막 응답에서 놓는다. (Dart가 다음 알람을 건 뒤에 응답하는 것은 Task 6이 지킨다.)
- `StepSensors.stop()`이 `unregisterListener`를 부르고, 알람 대상 엔진이 떨어질 때(`onDetachedFromEngine`)도 알람·센서·wakelock을 거둔다.
- epoch ↔ elapsedRealtime: `arm`은 `elapsedRealtime() + (atEpochMs − currentTimeMillis())`, 센서 이벤트는 `currentTimeMillis() − (elapsedRealtimeNanos() − timestamp)/1e6`(미래면 지금으로 자름).
- 정확 알람을 걸 수 없으면 `arm`이 SecurityException을 던지고(부정확한 알람으로 바꾸지 않음) 채널은 오류로 돌려준다.
- `invokeMethod`와 센서·알람 콜백은 모두 메인 스레드다.

- [ ] **Step 8: 커밋**

```powershell
Set-Location "C:\Users\조영진\OneDrive\Desktop\travel-footsteps"
git add packages/device_probe/android/src/main/kotlin/com/travelfootsteps/device_probe/WakeHolds.kt packages/device_probe/android/src/main/kotlin/com/travelfootsteps/device_probe/WakeAlarms.kt packages/device_probe/android/src/main/kotlin/com/travelfootsteps/device_probe/WakeAlarmReceiver.kt packages/device_probe/android/src/main/kotlin/com/travelfootsteps/device_probe/StepSensors.kt packages/device_probe/android/src/main/kotlin/com/travelfootsteps/device_probe/WakeHub.kt packages/device_probe/android/src/main/kotlin/com/travelfootsteps/device_probe/DeviceProbePlugin.kt packages/device_probe/android/src/main/AndroidManifest.xml
git commit -m "feat(device_probe): 수면 체제 네이티브 — 정확 알람 하나·이름 붙은 타임아웃 wakelock·걸음 센서 FIFO·알람 수신기(exported=false)"
git log -1 --format=%B
```

---

### Task 4: 앱 — CPU 체제 판정(`cpuModeOf`)과 알람 예약 큐(`AlarmWakeScheduler`·`planWake`)

**Files:**
- Create: `app/lib/features/footsteps/recording/cpu_mode.dart`
- Create: `app/lib/features/footsteps/recording/sleep/alarm_wake_scheduler.dart`
- Test: `app/test/footsteps/recording/cpu_mode_test.dart`
- Test: `app/test/footsteps/recording/sleep/alarm_wake_scheduler_test.dart`

**Interfaces:**
- Consumes: Task 2 — `WakeCapabilities`, `StepSensorInfo`(`package:device_probe/device_probe.dart`). 기존 `PolicySensorNeeds.of(PolicyChoice)`(`.accel`·`.osSteps`), `RecordingConfig`, `RecordingMode`. footstep_core `WakeScheduler`(`Object schedule(int atMs, void Function() callback)`, `void cancel(Object handle)`).
- Produces:
  - `cpu_mode.dart`: `const recordingRepeatMs = 5000;`, `const sleepHeartbeatMs = 5000;`, `const recordingBatteryIntervalMs = 30000;`, `enum CpuMode { awake, sleep }`, `CpuMode cpuModeOf(RecordingConfig config)`, `List<String> sleepStartProblems(WakeCapabilities caps, {required bool needsSteps})`(문구에 '정확 알람'·'배터리 최적화'·'걸음 센서'가 들어간다).
  - `sleep/alarm_wake_scheduler.dart`: `class AlarmWakeScheduler implements WakeScheduler { AlarmWakeScheduler({void Function()? onEarliestChanged}); void Function()? onEarliestChanged; int? get nextAtMs; int get length; List<void Function()> takeDue(int nowMs); }`, `class WakePlan { const WakePlan({required int alarmAtMs, int? shortAtMs}); }`(값 비교 `==`), `WakePlan planWake({required int nowMs, required int? policyAtMs, required int? heartbeatAtMs, required int batteryAtMs, int minLeadMs = 5000})`.

- [ ] **Step 1: 실패하는 시험 작성**

`app/test/footsteps/recording/cpu_mode_test.dart`:

```dart
import 'package:app/features/footsteps/recording/cpu_mode.dart';
import 'package:app/features/footsteps/recording/policy_choice.dart';
import 'package:app/features/footsteps/recording/recording_config.dart';
import 'package:app/features/footsteps/recording/recording_mode.dart';
import 'package:device_probe/device_probe.dart';
import 'package:flutter_test/flutter_test.dart';

RecordingConfig policy(String id, String detector) => RecordingConfig(
      mode: RecordingMode.policy,
      sessionDir: '/s',
      carryInitial: 'hand',
      policy: PolicyChoice(policyId: id, detectorId: detector),
    );

const _sensor = StepSensorInfo(name: 's', wakeUp: false, fifoMax: 100, fifoReserved: 0);

void main() {
  test('가속도를 켜지 않는 정책 실행 모드만 수면 체제이고, 정답 기록·가속도 감지기 정책·여행은 깨움이다', () {
    expect(cpuModeOf(const RecordingConfig(mode: RecordingMode.groundTruth, sessionDir: '/s', carryInitial: 'hand')),
        CpuMode.awake);
    expect(
        cpuModeOf(const RecordingConfig(
            mode: RecordingMode.trip, policy: PolicyChoice(policyId: 'step_budget', detectorId: 'os'))),
        CpuMode.awake);
    for (final id in ['continuous_10m', 'fixed_30s', 'activity_gated', 'hourly']) {
      expect(cpuModeOf(policy(id, 'os')), CpuMode.sleep, reason: id);
      // 걸음을 쓰지 않는 정책은 감지기를 골라도 가속도를 켜지 않는다(PolicySensorNeeds)
      expect(cpuModeOf(policy(id, 'adaptive')), CpuMode.sleep, reason: '$id[adaptive]');
    }
    expect(cpuModeOf(policy('step_budget', 'os')), CpuMode.sleep);
    expect(cpuModeOf(policy('step_budget', 'adaptive')), CpuMode.awake);
    expect(cpuModeOf(policy('still_suppress', 'brajdic')), CpuMode.awake);
    expect(cpuModeOf(const RecordingConfig(mode: RecordingMode.policy, sessionDir: '/s')), CpuMode.awake);
  });

  test('시작 전 점검은 정확 알람·배터리 최적화 제외와, 걸음을 쓰면 걸음 센서 둘을 본다', () {
    const ready = WakeCapabilities(
        canScheduleExactAlarms: true, ignoringBatteryOptimizations: true, stepCounter: _sensor, stepDetector: _sensor);
    expect(sleepStartProblems(ready, needsSteps: true), isEmpty);

    const bare = WakeCapabilities(canScheduleExactAlarms: false, ignoringBatteryOptimizations: false);
    expect(sleepStartProblems(bare, needsSteps: false), [contains('정확 알람'), contains('배터리 최적화')]);
    expect(sleepStartProblems(bare, needsSteps: true), hasLength(3));

    const counterOnly =
        WakeCapabilities(canScheduleExactAlarms: true, ignoringBatteryOptimizations: true, stepCounter: _sensor);
    expect(sleepStartProblems(counterOnly, needsSteps: true).single, contains('걸음 센서'));
    expect(sleepStartProblems(counterOnly, needsSteps: false), isEmpty);
  });
}
```

`app/test/footsteps/recording/sleep/alarm_wake_scheduler_test.dart`:

```dart
import 'package:app/features/footsteps/recording/sleep/alarm_wake_scheduler.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('AlarmWakeScheduler', () {
    test('가장 이른 예약 시각을 알려 주고, 그 시각이 바뀔 때만 알린다', () {
      var changes = 0;
      final s = AlarmWakeScheduler(onEarliestChanged: () => changes++);
      expect(s.nextAtMs, isNull);

      final a = s.schedule(30000, () {});
      expect((s.nextAtMs, changes), (30000, 1));
      s.schedule(60000, () {}); // 더 늦은 예약: 가장 이른 시각은 그대로
      expect((s.nextAtMs, changes), (30000, 1));
      final c = s.schedule(10000, () {});
      expect((s.nextAtMs, changes), (10000, 2));
      s.cancel(a); // 가장 이른 것이 아니다
      expect((s.nextAtMs, changes, s.length), (10000, 2, 2));
      s.cancel(c);
      expect((s.nextAtMs, changes), (60000, 3));
      s.cancel(c); // 이미 취소한 것은 무시한다
      expect(changes, 3);
    });

    test('만기된 예약은 시각순, 같은 시각은 예약한 순서로 꺼내고, 꺼낼 때는 알리지 않는다', () {
      var changes = 0;
      final s = AlarmWakeScheduler(onEarliestChanged: () => changes++);
      final calls = <String>[];
      s.schedule(2000, () => calls.add('b'));
      s.schedule(1000, () => calls.add('a'));
      s.schedule(2000, () => calls.add('c'));
      s.schedule(9000, () => calls.add('later'));
      changes = 0;

      for (final callback in s.takeDue(2000)) {
        callback();
      }

      expect(calls, ['a', 'b', 'c']);
      expect(s.nextAtMs, 9000);
      expect(changes, 0);
      expect(s.takeDue(8999), isEmpty);
    });
  });

  group('planWake(다음 알람 계산)', () {
    const now = 1794227600000;

    test('정책 예약도 걸음 확인도 없으면 배터리 기한에 건다', () {
      expect(planWake(nowMs: now, policyAtMs: null, heartbeatAtMs: null, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 30000));
    });

    test('E: 1시간 정책 예약보다 배터리 30초가 먼저다', () {
      expect(planWake(nowMs: now, policyAtMs: now + 3600000, heartbeatAtMs: null, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 30000));
    });

    test('B: 배터리 기한이 정책 예약보다 5초 안쪽으로 앞서면 정책 시각에 얹고, 5초 넘게 앞서면 따로 깬다', () {
      expect(planWake(nowMs: now, policyAtMs: now + 30003, heartbeatAtMs: null, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 30003));
      expect(planWake(nowMs: now, policyAtMs: now + 40000, heartbeatAtMs: null, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 30000));
    });

    test('D: 걸음 확인·배터리는 늦어도 되는 기한이라 지금 + 5초보다 앞당기지 않는다(AlarmManager 최소 간격)', () {
      expect(planWake(nowMs: now, policyAtMs: null, heartbeatAtMs: now + 4880, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 5000));
      // 지난 배터리 기한도 지금 + 5초이고, 같은 시각의 걸음 확인과 함께 깬다
      expect(planWake(nowMs: now, policyAtMs: now + 60000, heartbeatAtMs: now + 5000, batteryAtMs: now + 2000),
          const WakePlan(alarmAtMs: now + 5000));
    });

    test('5초보다 가까운 정책 예약은 짧은 깨움으로 돌리고, 알람은 그다음 일에 건다', () {
      expect(planWake(nowMs: now, policyAtMs: now + 2000, heartbeatAtMs: null, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 30000, shortAtMs: now + 2000));
      // 지난 예약은 지금
      expect(planWake(nowMs: now, policyAtMs: now - 500, heartbeatAtMs: now + 5000, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 5000, shortAtMs: now));
      // 딱 5초면 알람으로 된다
      expect(planWake(nowMs: now, policyAtMs: now + 5000, heartbeatAtMs: null, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 5000));
    });
  });
}
```

- [ ] **Step 2: 실패 확인**

Run(`app/`에서): `flutter test test/footsteps/recording/cpu_mode_test.dart test/footsteps/recording/sleep/alarm_wake_scheduler_test.dart`
Expected: FAIL — `cpu_mode.dart`·`alarm_wake_scheduler.dart`를 찾을 수 없다는 컴파일 오류.

- [ ] **Step 3: 구현**

`app/lib/features/footsteps/recording/cpu_mode.dart`:

```dart
import 'package:device_probe/device_probe.dart' show WakeCapabilities;

import 'policy_choice.dart';
import 'recording_config.dart';
import 'recording_mode.dart';

/// 기록 서비스의 반복 이벤트(repeat) 주기(ms). 깨움 체제는 이 주기로 쓰기·배터리·감지기 시계를 돌린다(설계 4-2).
const recordingRepeatMs = 5000;

/// 수면 체제에서 걸음(os 감지기)을 확인하려고 깨우는 간격(ms, 2026-11-20 수면 체제 설계 3장).
const sleepHeartbeatMs = 5000;

/// 배터리를 읽는 간격(ms). 두 체제가 같다 — 더 성기게 하면 전하량 계단(3.7mAh) 정렬 오차가 커진다(수면 체제 설계 7장).
const recordingBatteryIntervalMs = 30000;

/// 기록 서비스가 CPU를 다루는 체제(2026-11-20 수면 체제 설계 2장).
/// - [awake]: 기록 내내 부분 wakelock을 잡는다(정답 기록, 가속도 감지기를 쓰는 정책, 여행 기록).
/// - [sleep]: wakelock 없이 정확 알람과 짧은 wakelock으로 필요할 때만 깬다(가속도를 쓰지 않는 정책 실행 모드).
enum CpuMode { awake, sleep }

/// 정답 기록·여행은 깨움, 정책 실행 모드는 가속도를 켜면 깨움이고 아니면 수면이다. 비깨움 가속도는 CPU가 자는 동안
/// FIFO가 넘쳐 버려지고 이벤트 시각이 무너진다.
CpuMode cpuModeOf(RecordingConfig config) {
  final choice = config.policy;
  if (config.mode != RecordingMode.policy || choice == null) return CpuMode.awake;
  return PolicySensorNeeds.of(choice).accel ? CpuMode.awake : CpuMode.sleep;
}

/// 수면 체제를 시작하기 전에 볼 것(설계 6장). 하나라도 걸리면 시작하지 않는다 — 부정확한 알람으로 조용히 바꾸면 회차마다
/// 재는 조건이 달라진다. [needsSteps]면 걸음 센서 둘(누적·감지)이 다 있어야 한다(깨움 체제의 pedometer와 같은 입력).
/// 문제가 없으면 빈 목록이다.
List<String> sleepStartProblems(WakeCapabilities caps, {required bool needsSteps}) => [
      if (!caps.canScheduleExactAlarms) '정확 알람을 걸 수 없음',
      if (!caps.ignoringBatteryOptimizations) '배터리 최적화 제외가 아님(설정 → 앱 → 배터리 → 제한 없음)',
      if (needsSteps && (caps.stepCounter == null || caps.stepDetector == null)) '걸음 센서(누적·감지)가 없음',
    ];
```

`app/lib/features/footsteps/recording/sleep/alarm_wake_scheduler.dart`:

```dart
import 'dart:math' as math;

import 'package:footstep_core/footstep_core.dart' show WakeScheduler;

/// [WakeScheduler]의 수면 체제 구현(2026-11-20 수면 체제 설계 4-2). 정책의 깨우기와 실행기의 위치 요청 감시를 시각순
/// 큐에 두기만 하고 스스로 깨지 않는다. 다음 정확 알람을 거는 것과 만기된 예약을 부르는 것은 WakeCycle이 한다.
/// - 같은 시각이면 예약한 순서대로 꺼낸다(재생기와 같은 규칙).
/// - 가장 이른 시각이 바뀌면(예약·취소) [onEarliestChanged]로 알린다. 꺼내는 것([takeDue])은 알리지 않는다 — 깨어 있는
///   사이클이 끝에서 다시 건다.
class AlarmWakeScheduler implements WakeScheduler {
  AlarmWakeScheduler({this.onEarliestChanged});

  void Function()? onEarliestChanged;

  final _queue = <_Entry>[];

  /// 가장 이른 예약 시각. 없으면 null이다.
  int? get nextAtMs => _queue.isEmpty ? null : _queue.first.atMs;

  int get length => _queue.length;

  @override
  Object schedule(int atMs, void Function() callback) {
    final before = nextAtMs;
    final entry = _Entry(atMs, callback);
    var i = _queue.length;
    while (i > 0 && _queue[i - 1].atMs > atMs) {
      i--;
    }
    _queue.insert(i, entry);
    _notifyIfChanged(before);
    return entry;
  }

  @override
  void cancel(Object handle) {
    final before = nextAtMs;
    if (_queue.remove(handle)) _notifyIfChanged(before);
  }

  /// [nowMs]까지 만기된 예약을 시각순(같으면 예약 순)으로 꺼낸다. 부르는 것은 호출자가 한다.
  List<void Function()> takeDue(int nowMs) {
    final due = <void Function()>[];
    while (_queue.isNotEmpty && _queue.first.atMs <= nowMs) {
      due.add(_queue.removeAt(0).callback);
    }
    return due;
  }

  void _notifyIfChanged(int? before) {
    if (nextAtMs != before) onEarliestChanged?.call();
  }
}

final class _Entry {
  _Entry(this.atMs, this.callback);

  final int atMs;
  final void Function() callback;
}

/// 다음에 깰 계획. [alarmAtMs]에 정확 알람을 건다. [shortAtMs]가 있으면 그 시각까지 footstep:short를 잡고 Dart 타이머로
/// 깬다(AlarmManager는 5초보다 가까운 알람을 5초 뒤로 민다).
class WakePlan {
  const WakePlan({required this.alarmAtMs, this.shortAtMs});

  final int alarmAtMs;
  final int? shortAtMs;

  @override
  bool operator ==(Object other) =>
      other is WakePlan && other.alarmAtMs == alarmAtMs && other.shortAtMs == shortAtMs;

  @override
  int get hashCode => Object.hash(alarmAtMs, shortAtMs);

  @override
  String toString() => 'WakePlan(alarm: $alarmAtMs, short: $shortAtMs)';
}

/// 설계 4-3의 7번: 다음 알람 = min(다음 정책 예약, 배터리 기한, 다음 걸음 확인(os 감지기일 때만)).
/// - 정책 예약([policyAtMs])은 제때 깨야 한다. [minLeadMs](5초)보다 가까우면 짧은 깨움([WakePlan.shortAtMs])으로 돌리고,
///   알람은 그다음 일에 건다(지난 예약이면 지금).
/// - 걸음 확인([heartbeatAtMs])과 배터리([batteryAtMs])는 조금 늦어도 되는 기한이라 지금 + [minLeadMs] 뒤로 민다.
/// - 배터리 기한이 다른 깨움보다 [minLeadMs] 안쪽으로 앞서면 그 깨움에 얹는다 — 30초 정책과 30초 배터리가 몇 ms 차이로
///   따로 깨지 않게 한다.
WakePlan planWake({
  required int nowMs,
  required int? policyAtMs,
  required int? heartbeatAtMs,
  required int batteryAtMs,
  int minLeadMs = 5000,
}) {
  final earliest = nowMs + minLeadMs;
  int? shortAt;
  int? firm;
  if (policyAtMs != null) {
    if (policyAtMs < earliest) {
      shortAt = math.max(policyAtMs, nowMs);
    } else {
      firm = policyAtMs;
    }
  }
  if (heartbeatAtMs != null) {
    final beat = math.max(heartbeatAtMs, earliest);
    firm = firm == null ? beat : math.min(firm, beat);
  }
  final battery = math.max(batteryAtMs, earliest);
  if (firm == null) return WakePlan(alarmAtMs: battery, shortAtMs: shortAt);
  final rideAlong = battery < firm && firm - battery < minLeadMs;
  return WakePlan(alarmAtMs: rideAlong ? firm : math.min(firm, battery), shortAtMs: shortAt);
}
```

- [ ] **Step 4: 통과 확인**

Run(`app/`에서): `flutter test test/footsteps/recording/cpu_mode_test.dart test/footsteps/recording/sleep/alarm_wake_scheduler_test.dart`
Expected: `All tests passed!`
Run: `dart analyze`
Expected: `No issues found!`

- [ ] **Step 5: 커밋**

```powershell
git add app/lib/features/footsteps/recording/cpu_mode.dart app/lib/features/footsteps/recording/sleep/alarm_wake_scheduler.dart app/test/footsteps/recording/cpu_mode_test.dart app/test/footsteps/recording/sleep/alarm_wake_scheduler_test.dart
git commit -m "feat(app): 기록 CPU 체제 판정(cpuModeOf)·시작 전 점검과 알람 예약 큐(AlarmWakeScheduler·planWake)"
git log -1 --format=%B
```

---

### Task 5: 앱 — 걸음 상태 합성(`StepStatusSynth`)과 측위 대기 wakelock(`HoldingLocationPort`)

**Files:**
- Create: `app/lib/features/footsteps/recording/sleep/step_status_synth.dart`
- Create: `app/lib/features/footsteps/recording/sleep/holding_location_port.dart`
- Create(시험 도우미): `app/test/footsteps/recording/sleep/fake_wake_api.dart`
- Test: `app/test/footsteps/recording/sleep/step_status_synth_test.dart`
- Test: `app/test/footsteps/recording/sleep/holding_location_port_test.dart`

**Interfaces:**
- Consumes: Task 2 — `WakeApi`, `WakeHoldTag`, `WakeCapabilities`, `StepSensorInfo`, `WakeSignal`, `StepDrain`. footstep_core — `OsStepReading`(`OsStepReading.status`), `LocationPort`, `Fix`.
- Produces:
  - `class StepStatusSynth { static const stopAfterMs = 2000; static const settleMs = 4000; List<OsStepReading> onStep(int tMs); List<OsStepReading> advance(int nowMs); }` — 행은 `OsStepReading(kind: 'status', value: 'walking'|'stopped')`.
  - `class HoldingLocationPort implements LocationPort { HoldingLocationPort({required LocationPort inner, required WakeApi wake, required Future<void> Function() settle, void Function(Object error)? onError}); static const extraHoldMs = 10000; }`
  - 시험 도우미 `FakeWakeApi implements WakeApi` — `log`(부른 순서: `'capabilities'`, `'register'`, `'unregister'`, `'arm:<ms>'`, `'disarm'`, `'acquire:<tag>:<ms>'`, `'release:<tag>'`, `'releaseAll'`, `'startSteps:<counter>:<detector>'`, `'stopSteps'`, `'drainSteps'`), `caps`, `onWake`, `armThrows`, `armGate`, `startStepsResult`, `drains`. Task 6·7·8 시험이 쓴다.

- [ ] **Step 1: 시험 도우미 작성**

`app/test/footsteps/recording/sleep/fake_wake_api.dart`:

```dart
import 'dart:async';

import 'package:device_probe/device_probe.dart';
import 'package:flutter/services.dart';

/// 수면 체제 네이티브 창구([WakeApi])의 대역. 부른 순서를 [log]에 남긴다 — 예: 'arm:1000', 'acquire:footstep:fix:25000',
/// 'release:footstep:fix', 'startSteps:true:true'. 로그는 부른 순간에 남긴다(await 전). 등록한 알람 처리기는 [onWake]로
/// 직접 불러 알람을 흉내 낸다.
class FakeWakeApi implements WakeApi {
  final log = <String>[];

  /// capabilities()가 돌려줄 값. 기본은 모두 갖춘 기기다.
  WakeCapabilities caps = const WakeCapabilities(
    canScheduleExactAlarms: true,
    ignoringBatteryOptimizations: true,
    stepCounter: StepSensorInfo(name: 'counter', wakeUp: false, fifoMax: 1000, fifoReserved: 0),
    stepDetector: StepSensorInfo(name: 'detector', wakeUp: false, fifoMax: 1000, fifoReserved: 0),
  );

  /// register로 받은 알람 처리기.
  Future<void> Function(WakeSignal signal)? onWake;

  /// true면 arm이 정확 알람을 걸 수 없을 때처럼 실패한다.
  bool armThrows = false;

  /// 있으면 arm이 이 Completer가 끝날 때까지 기다린다(응답 순서 시험).
  Completer<void>? armGate;

  bool startStepsResult = true;

  /// drainSteps가 차례로 돌려줄 값. 비면 빈 결과다.
  final drains = <StepDrain>[];

  @override
  Future<WakeCapabilities> capabilities() async {
    log.add('capabilities');
    return caps;
  }

  @override
  Future<void> register(Future<void> Function(WakeSignal signal) onWake) async {
    log.add('register');
    this.onWake = onWake;
  }

  @override
  Future<void> unregister() async {
    log.add('unregister');
    onWake = null;
  }

  @override
  Future<void> arm(int atEpochMs) async {
    log.add('arm:$atEpochMs');
    await armGate?.future;
    if (armThrows) throw PlatformException(code: 'SecurityException', message: '정확 알람을 걸 수 없다');
  }

  @override
  Future<void> disarm() async => log.add('disarm');

  @override
  Future<void> acquire(String tag, int timeoutMs) async => log.add('acquire:$tag:$timeoutMs');

  @override
  Future<void> release(String tag) async => log.add('release:$tag');

  @override
  Future<void> releaseAll() async => log.add('releaseAll');

  @override
  Future<bool> startSteps({required bool counter, required bool detector}) async {
    log.add('startSteps:$counter:$detector');
    return startStepsResult;
  }

  @override
  Future<void> stopSteps() async => log.add('stopSteps');

  @override
  Future<StepDrain> drainSteps() async {
    log.add('drainSteps');
    return drains.isEmpty ? const StepDrain() : drains.removeAt(0);
  }
}
```

- [ ] **Step 2: 실패하는 시험 작성**

`app/test/footsteps/recording/sleep/step_status_synth_test.dart`:

```dart
import 'package:app/features/footsteps/recording/sleep/step_status_synth.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:footstep_core/footstep_core.dart' show OsStepReading;

List<String> _rows(Iterable<OsStepReading> readings) => [for (final r in readings) '${r.value}@${r.tMs}'];

/// pedometer(Android)의 상태 규칙을 그대로 옮긴 기준. 걸음마다 2초 타이머를 다시 걸고, 앞선 걸음이 있었는데 상태가
/// walking이 아니면 walking을 낸다. 타이머가 끝나면 stopped. 마지막 걸음의 타이머까지 돈다.
List<String> _pedometer(List<int> steps) {
  final rows = <String>[];
  String? status;
  int? stopAt;
  var seen = false;
  for (final t in steps) {
    if (stopAt != null && t >= stopAt) {
      rows.add('stopped@$stopAt');
      status = 'stopped';
    }
    if (seen && status != 'walking') {
      rows.add('walking@$t');
      status = 'walking';
    }
    seen = true;
    stopAt = t + 2000;
  }
  if (stopAt != null) rows.add('stopped@$stopAt');
  return rows;
}

/// 0~10초 0.5초마다, 15~20초 0.5초마다 걷고, 30초에 한 걸음.
final _steps = [
  for (var t = 0; t <= 10000; t += 500) t,
  for (var t = 15000; t <= 20000; t += 500) t,
  30000,
];

void main() {
  test('pedometer와 같은 행을 낸다: 첫 walking은 두 번째 걸음, stopped는 마지막 걸음 + 2초', () {
    final synth = StepStatusSynth();
    final rows = [for (final t in _steps) ...synth.onStep(t), ...synth.advance(40000)];

    expect(_rows(rows), _pedometer(_steps));
    expect(_rows(rows),
        ['walking@500', 'stopped@12000', 'walking@15000', 'stopped@22000', 'walking@30000', 'stopped@32000']);
  });

  test('걸음이 5초마다 묶여 와도(폰 수면 체제) 한 번에 다 와도 같은 행이다', () {
    final batched = StepStatusSynth();
    final batchedRows = <OsStepReading>[];
    var next = 0;
    for (var now = 5000; now <= 40000; now += 5000) {
      while (next < _steps.length && _steps[next] <= now) {
        batchedRows.addAll(batched.onStep(_steps[next++]));
      }
      batchedRows.addAll(batched.advance(now));
    }

    final once = StepStatusSynth();
    final onceRows = [for (final t in _steps) ...once.onStep(t), ...once.advance(40000)];

    expect(_rows(batchedRows), _rows(onceRows));
  });

  test('마지막 걸음 뒤 4초가 지나기 전에는 stopped를 내지 않는다(늦게 올 걸음을 기다린다)', () {
    final synth = StepStatusSynth();
    expect(_rows([...synth.onStep(0), ...synth.onStep(500)]), ['walking@500']);
    expect(synth.advance(4499), isEmpty);
    expect(_rows(synth.advance(4500)), ['stopped@2500']);
    expect(synth.advance(9000), isEmpty); // 한 번만 낸다
  });

  test('걸음 하나만 있으면 walking 없이 stopped만 내고, 멈춘 뒤 첫 걸음은 바로 walking이다(pedometer와 같다)', () {
    final synth = StepStatusSynth();
    expect(synth.onStep(0), isEmpty);
    expect(_rows(synth.advance(4000)), ['stopped@2000']);
    expect(_rows(synth.onStep(10000)), ['walking@10000']);
  });
}
```

`app/test/footsteps/recording/sleep/holding_location_port_test.dart`:

```dart
import 'dart:async';

import 'package:app/features/footsteps/recording/sleep/holding_location_port.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:footstep_core/footstep_core.dart';

import 'fake_wake_api.dart';

class _FakeLocation implements LocationPort {
  final requests = <Completer<Fix?>>[];
  final continuous = StreamController<Fix>();

  @override
  Future<Fix?> currentFix({required int timeoutMs}) {
    final completer = Completer<Fix?>();
    requests.add(completer);
    return completer.future;
  }

  @override
  Stream<Fix> continuousFixes({required int intervalMs, required double distanceFilterM}) => continuous.stream;
}

void main() {
  late FakeWakeApi wake;
  late _FakeLocation inner;
  late HoldingLocationPort port;

  setUp(() {
    wake = FakeWakeApi();
    inner = _FakeLocation();
    // settle(= WakeCycle.rearm)이 언제 불렸는지 같은 로그에 남긴다.
    port = HoldingLocationPort(inner: inner, wake: wake, settle: () async => wake.log.add('settle'));
  });

  test('측위를 기다리는 동안 footstep:fix(제한 시간 + 10초)를 잡고, 실행기가 결과를 처리하고 다시 건 뒤에 놓는다', () async {
    final result = port.currentFix(timeoutMs: 15000).then((fix) => wake.log.add('runner:${fix?.tMs}'));
    await pumpEventQueue();
    expect(wake.log, ['acquire:footstep:fix:25000']);
    expect(inner.requests, hasLength(1));

    inner.requests.single.complete(const Fix(tMs: 1000, lat: 37.5, lng: 127.0, accuracyM: 5));
    await result;
    await pumpEventQueue();

    expect(wake.log, ['acquire:footstep:fix:25000', 'runner:1000', 'settle', 'release:footstep:fix']);
  });

  test('제한 시간 안에 못 받아(null) 실패해도 다시 건 뒤 놓는다', () async {
    final result = port.currentFix(timeoutMs: 30000).then((fix) => wake.log.add('runner:$fix'));
    await pumpEventQueue();

    inner.requests.single.complete(null);
    await result;
    await pumpEventQueue();

    expect(wake.log, ['acquire:footstep:fix:40000', 'runner:null', 'settle', 'release:footstep:fix']);
  });

  test('측위 오류는 그대로 전하고, 그래도 다시 건 뒤 놓는다', () async {
    final result = port.currentFix(timeoutMs: 15000).then((_) => 'ok', onError: (Object e) {
      wake.log.add('runner:error');
      return 'error';
    });
    await pumpEventQueue();

    inner.requests.single.completeError(StateError('위치 서비스 꺼짐'));
    expect(await result, 'error');
    await pumpEventQueue();

    expect(wake.log, ['acquire:footstep:fix:25000', 'runner:error', 'settle', 'release:footstep:fix']);
  });

  test('settle이 실패해도 footstep:fix를 놓고 오류를 알린다', () async {
    final errors = <Object>[];
    final failing = HoldingLocationPort(
      inner: inner,
      wake: wake,
      settle: () async => throw StateError('알람을 걸지 못함'),
      onError: errors.add,
    );
    final result = failing.currentFix(timeoutMs: 15000);
    await pumpEventQueue();

    inner.requests.single.complete(null);
    expect(await result, isNull);
    await pumpEventQueue();

    expect(wake.log.last, 'release:footstep:fix');
    expect(errors.single, isA<StateError>());
  });

  test('연속 측위는 잡지 않고 그대로 넘긴다(위치 전달이 CPU를 깨운다)', () async {
    final fixes = <Fix>[];
    final subscription = port.continuousFixes(intervalMs: 1000, distanceFilterM: 10).listen(fixes.add);

    inner.continuous.add(const Fix(tMs: 2000, lat: 37.5, lng: 127.0, accuracyM: 5));
    await pumpEventQueue();

    expect(fixes.single.tMs, 2000);
    expect(wake.log, isEmpty);
    await subscription.cancel();
  });
}
```

- [ ] **Step 3: 실패 확인**

Run(`app/`에서): `flutter test test/footsteps/recording/sleep/step_status_synth_test.dart test/footsteps/recording/sleep/holding_location_port_test.dart`
Expected: FAIL — `step_status_synth.dart`·`holding_location_port.dart`를 찾을 수 없다는 컴파일 오류.

- [ ] **Step 4: 구현**

`app/lib/features/footsteps/recording/sleep/step_status_synth.dart`:

```dart
import 'package:footstep_core/footstep_core.dart' show OsStepReading;

/// 걸음 감지 이벤트 시각으로 pedometer 플러그인과 같은 보행 상태 행(walking·stopped)을 만든다
/// (2026-11-20 수면 체제 설계 4-2).
///
/// pedometer(Android)의 규칙: 걸음마다 2초 타이머를 다시 걸고, 앞선 걸음이 있었는데 지금 상태가 walking이 아니면 walking을
/// 낸다(그래서 세션의 첫 walking은 두 번째 걸음에서 나온다). 타이머가 끝나면(마지막 걸음 + 2초) stopped를 낸다. 수면
/// 체제에서는 CPU가 자는 동안 Dart 타이머가 흐르지 않으므로, 타이머 대신 [advance]로 시간을 넘긴다.
///
/// 걸음은 FIFO에 묶여 늦게 온다. 그래서 stopped는 지금이 마지막 걸음 + 4초를 지났을 때만 확정하되, 행의 시각은 마지막
/// 걸음 + 2초다. 걸음을 시각순으로 넣으면 하나씩 오든 묶여 오든 같은 행이 나온다.
class StepStatusSynth {
  /// pedometer가 마지막 걸음 뒤 stopped를 내기까지의 시간.
  static const stopAfterMs = 2000;

  /// 늦게 도착하는 걸음을 기다리는 시간. 마지막 걸음 뒤 이만큼 지나야 stopped를 낸다.
  static const settleMs = 4000;

  bool _seenStep = false;
  bool _walking = false;
  bool _stopPending = false;
  int? _lastStepMs;

  /// 걸음 하나([tMs]는 이벤트 시각). 시각순으로 넣는다. 이 걸음으로 생기는 상태 행을 시각순으로 돌려준다.
  List<OsStepReading> onStep(int tMs) {
    final rows = <OsStepReading>[];
    final last = _lastStepMs;
    if (_stopPending && last != null && tMs - last >= stopAfterMs) {
      // pedometer라면 이 걸음 전에 타이머가 끝나 stopped를 냈다.
      rows.add(_status(last + stopAfterMs, 'stopped'));
      _walking = false;
    }
    if (_seenStep && !_walking) {
      rows.add(_status(tMs, 'walking'));
      _walking = true;
    }
    _seenStep = true;
    _lastStepMs = tMs;
    _stopPending = true;
    return rows;
  }

  /// [nowMs]까지 시간이 흘렀다. 마지막 걸음 + [settleMs]가 지났으면 stopped(시각은 마지막 걸음 + [stopAfterMs])를 낸다.
  List<OsStepReading> advance(int nowMs) {
    final last = _lastStepMs;
    if (!_stopPending || last == null || nowMs - last < settleMs) return const [];
    _stopPending = false;
    _walking = false;
    return [_status(last + stopAfterMs, 'stopped')];
  }

  OsStepReading _status(int tMs, String value) =>
      OsStepReading(tMs: tMs, kind: OsStepReading.status, value: value);
}
```

`app/lib/features/footsteps/recording/sleep/holding_location_port.dart`:

```dart
import 'dart:async';

import 'package:device_probe/device_probe.dart' show WakeApi, WakeHoldTag;
import 'package:footstep_core/footstep_core.dart' show Fix, LocationPort;

/// 수면 체제에서 단발 측위를 기다리는 동안 CPU를 붙잡는 [LocationPort] 데코레이터(2026-11-20 수면 체제 설계 4-2·4-3).
///
/// geolocator의 측위 제한 시간은 Dart 타이머라, CPU가 자면 제한 시간이 흐르지 않는다. 그래서 currentFix 동안
/// footstep:fix(제한 시간 + [extraHoldMs])를 잡는다. 놓는 것은 결과를 돌려준 **뒤**, 실행기가 결과를 처리하고(then 콜백 =
/// 마이크로태스크) [settle](WakeCycle.rearm — 다음 알람을 다시 건다)이 끝난 다음이다. 먼저 놓으면 알람을 걸기 전에 잠들 수
/// 있다. 성공·제한 시간(null)·오류 모두 같다. 연속 측위는 위치 전달이 CPU를 깨우므로 잡지 않는다.
class HoldingLocationPort implements LocationPort {
  HoldingLocationPort({required this.inner, required this.wake, required this.settle, this.onError});

  /// 측위 제한 시간 위에 더 잡는 시간(설계 4-1: footstep:fix = 측위 제한 + 10초).
  static const extraHoldMs = 10000;

  final LocationPort inner;
  final WakeApi wake;
  final Future<void> Function() settle;
  final void Function(Object error)? onError;

  @override
  Future<Fix?> currentFix({required int timeoutMs}) async {
    await _guard(() => wake.acquire(WakeHoldTag.fix, timeoutMs + extraHoldMs));
    try {
      return await inner.currentFix(timeoutMs: timeoutMs);
    } finally {
      // 이 Future의 결과는 실행기의 then 콜백(마이크로태스크)이 먼저 처리한다. 이벤트 큐로 미뤄 그 뒤에 다시 걸고 놓는다.
      unawaited(Future<void>(_settleThenRelease));
    }
  }

  @override
  Stream<Fix> continuousFixes({required int intervalMs, required double distanceFilterM}) =>
      inner.continuousFixes(intervalMs: intervalMs, distanceFilterM: distanceFilterM);

  Future<void> _settleThenRelease() async {
    try {
      await settle();
    } catch (error) {
      onError?.call(error);
    } finally {
      await _guard(() => wake.release(WakeHoldTag.fix));
    }
  }

  Future<void> _guard(Future<void> Function() body) async {
    try {
      await body();
    } catch (error) {
      onError?.call(error);
    }
  }
}
```

- [ ] **Step 5: 통과 확인**

Run(`app/`에서): `flutter test test/footsteps/recording/sleep/`
Expected: `All tests passed!`
Run: `dart analyze`
Expected: `No issues found!`

- [ ] **Step 6: 커밋**

```powershell
git add app/lib/features/footsteps/recording/sleep/step_status_synth.dart app/lib/features/footsteps/recording/sleep/holding_location_port.dart app/test/footsteps/recording/sleep/fake_wake_api.dart app/test/footsteps/recording/sleep/step_status_synth_test.dart app/test/footsteps/recording/sleep/holding_location_port_test.dart
git commit -m "feat(app): pedometer와 같은 걸음 상태 합성(StepStatusSynth)과 측위 대기 wakelock(HoldingLocationPort) — 결과 처리·다시 걸기 뒤에 놓는다"
git log -1 --format=%B
```

---

### Task 6: 앱 — 한 번 깨는 일(`WakeCycle`)

**Files:**
- Create: `app/lib/features/footsteps/recording/sleep/wake_cycle.dart`
- Test: `app/test/footsteps/recording/sleep/wake_cycle_test.dart`

**Interfaces:**
- Consumes: Task 2 — `WakeApi`, `WakeSignal`, `StepEvent`, `StepDrain`, `WakeHoldTag`. Task 4 — `AlarmWakeScheduler`(`onEarliestChanged`, `nextAtMs`, `takeDue`), `planWake`. Task 5 — `StepStatusSynth`, 시험 도우미 `FakeWakeApi`. footstep_core — `OsStepReading`.
- Produces(Task 7이 쓴다):
  - `abstract final class WakeSchema { static const wakesFile = 'wakes.csv'; static const wakesHeader = ['t_ms', 'reason', 'scheduled_ms', 'delay_ms', 'steps', 'oldest_step_lag_ms', 'held_ms']; }`
  - `abstract final class WakeReason { alarm = 'alarm'; short = 'short'; missed = 'missed'; timer = 'timer'; flushTimeoutSuffix = '+flush_timeout'; }`
  - `typedef StartTimer = Timer Function(Duration delay, void Function() callback);`
  - `class WakeCycle`:
    - 생성자 `WakeCycle({required WakeApi wake, required AlarmWakeScheduler scheduler, required int Function() clock, required void Function(OsStepReading reading) addOsStep, required void Function() advanceDetectorClock, required Future<void> Function() readBattery, required void Function(List<Object?> row) writeRow, required Future<void> Function() flush, required void Function(String source, Object error) onError, int? heartbeatMs, int batteryIntervalMs = 30000, StartTimer? startTimer})` — 생성자가 `scheduler.onEarliestChanged`를 차지한다.
    - `Future<void> attach()`(register + 걸음을 쓰면 `startSteps(counter: true, detector: true)`, false면 `StateError`), `Future<void> begin({required int batteryReadAtMs})`, `Future<void> onAlarm(WakeSignal signal)`, `Future<void> rearm()`, `Future<void> checkMissed()`, `Future<void> stop()`.
    - `bool get usesSteps`, `bool get isFallback`, `int? get armedAtMs`.
    - 상수 `minLeadMs = 5000`, `missedAfterMs = 10000`, `shortHoldMs = 6000`, `fallbackHoldMs = 10800000`, `lateWarnMs = 2000`, `maxLateWarnings = 20`, `maxDueRounds = 100`.
    - 오류 문구 계약(분석·점검이 찾는다): `'late alarm: …'`, `'missed alarm: …'`, `'fallback awake: …'`(source는 모두 `'wake'`).

한 번 깰 때(설계 4-3) 차례: ① 걸음(이벤트 시각순, 같은 시각은 받은 순서) → 누적은 `count` 읽기, 감지는 `StepStatusSynth` 행 → ② `synth.advance(지금)` → ③ 만기된 정책 예약(라운드마다 `clock()`으로 다시 보고, 최대 100라운드) → ④ `advanceDetectorClock()` → ⑤ 마지막 배터리 뒤 30초면 배터리 → ⑥ wakes.csv 한 줄 + `flush`(세션 파일 전부) → ⑦ `rearm()`을 **기다린 뒤** 끝난다. 예외는 `onError('wake', …)`로 남기고 `finally`에서 다시 건다.

- [ ] **Step 1: 실패하는 시험 작성**

`app/test/footsteps/recording/sleep/wake_cycle_test.dart`:

```dart
import 'dart:async';

import 'package:app/features/footsteps/recording/sleep/alarm_wake_scheduler.dart';
import 'package:app/features/footsteps/recording/sleep/wake_cycle.dart';
import 'package:device_probe/device_probe.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_wake_api.dart';

const t0 = 1794227600000;

/// 손으로 부르는 타이머. 사이클의 짧은 깨움·fallback 타이머를 실제 시간 없이 시험한다.
class _FakeTimer implements Timer {
  _FakeTimer(this.delay, this._callback);

  final Duration delay;
  final void Function() _callback;
  bool _active = true;

  @override
  bool get isActive => _active;

  @override
  int get tick => 0;

  @override
  void cancel() => _active = false;

  void fire() {
    if (!_active) return;
    _active = false;
    _callback();
  }
}

/// WakeCycle과 그 주변(네이티브·실행기·파일)을 기록하는 대역 묶음.
class _Harness {
  _Harness({int? heartbeatMs, this.flushThrows = false}) {
    cycle = WakeCycle(
      wake: wake,
      scheduler: scheduler,
      clock: () => now,
      addOsStep: (r) => events.add('os:${r.kind}=${r.value}@${r.tMs}'),
      advanceDetectorClock: () => events.add('clock@$now'),
      readBattery: () async => events.add('battery@$now'),
      writeRow: rows.add,
      flush: () async {
        events.add('flush');
        if (flushThrows) throw StateError('디스크 가득');
      },
      onError: (source, error) => errors.add('$source: $error'),
      heartbeatMs: heartbeatMs,
      startTimer: (delay, callback) {
        final timer = _FakeTimer(delay, callback);
        timers.add(timer);
        return timer;
      },
    );
  }

  final bool flushThrows;
  int now = t0;
  final wake = FakeWakeApi();
  final scheduler = AlarmWakeScheduler();
  final events = <String>[];
  final rows = <List<Object?>>[];
  final errors = <String>[];
  final timers = <_FakeTimer>[];
  late final WakeCycle cycle;

  Future<void> alarm({int? scheduledAtMs, List<StepEvent> steps = const [], bool flushTimedOut = false}) =>
      cycle.onAlarm(WakeSignal(
        firedAtMs: now,
        scheduledAtMs: scheduledAtMs ?? now,
        steps: steps,
        flushTimedOut: flushTimedOut,
      ));

  List<String> get arms => [for (final line in wake.log) if (line.startsWith('arm:')) line];
}

void main() {
  test('알람 한 번: 걸음(시각순) → 상태 합성 → 만기 예약 → 감지기 시계 → 배터리 → wakes.csv, 그리고 다시 건다', () async {
    final h = _Harness(heartbeatMs: 5000);
    await h.cycle.begin(batteryReadAtMs: t0);
    h.scheduler.schedule(t0 + 29000, () => h.events.add('due:a'));
    await pumpEventQueue();
    h.now = t0 + 30000;
    h.wake.log.clear();

    await h.alarm(scheduledAtMs: t0 + 29990, steps: const [
      StepEvent(kind: StepEvent.detector, value: 1, tMs: t0 + 27500),
      StepEvent(kind: StepEvent.counter, value: 101, tMs: t0 + 27000),
      StepEvent(kind: StepEvent.detector, value: 1, tMs: t0 + 27000),
    ]);

    expect(h.events, [
      'os:count=101@${t0 + 27000}', // 같은 시각이면 받은 순서
      'os:status=walking@${t0 + 27500}', // 두 번째 걸음에서 walking(pedometer 규칙)
      'due:a',
      'clock@${t0 + 30000}',
      'battery@${t0 + 30000}', // 마지막 배터리 뒤 30초
      'flush',
    ]);
    // t_ms, reason, scheduled_ms, delay_ms, steps, oldest_step_lag_ms, held_ms
    expect(h.rows.single, [t0 + 30000, 'alarm', t0 + 29990, 10, 3, 3000, 0]);
    expect(h.wake.log, ['arm:${t0 + 35000}']); // 걸음 확인: 깬 시각 + 5초
  });

  test('응답(onAlarm의 Future)은 다음 알람을 건 뒤에야 끝난다', () async {
    final h = _Harness();
    await h.cycle.begin(batteryReadAtMs: t0);
    h.wake.armGate = Completer<void>();
    h.now = t0 + 30000;
    var acknowledged = false;

    final done = h.alarm().then((_) => acknowledged = true);
    await pumpEventQueue();
    expect(h.wake.log.last, 'arm:${t0 + 60000}');
    expect(acknowledged, isFalse);

    h.wake.armGate!.complete();
    await done;
    expect(acknowledged, isTrue);
  });

  test('사이클 안에서 예외가 나도 오류로 남기고, 다시 건 뒤 응답한다', () async {
    final h = _Harness(flushThrows: true);
    await h.cycle.begin(batteryReadAtMs: t0);
    h.scheduler.schedule(t0 + 10000, () => throw StateError('정책 오류'));
    await pumpEventQueue();
    h.now = t0 + 10000;
    h.wake.log.clear();

    await h.alarm();

    expect(h.errors, [contains('정책 오류'), contains('디스크 가득')]);
    expect(h.rows, hasLength(1));
    expect(h.arms, ['arm:${t0 + 30000}']);
  });

  test('배터리는 마지막으로 읽은 뒤 30초가 지난 깸에서만 읽는다', () async {
    final h = _Harness(heartbeatMs: 5000);
    await h.cycle.begin(batteryReadAtMs: t0);
    for (var k = 1; k <= 7; k++) {
      h.now = t0 + k * 5000;
      await h.alarm();
    }
    expect([for (final e in h.events) if (e.startsWith('battery')) e], ['battery@${t0 + 30000}']);
  });

  test('다음 알람: 걸음 확인은 깬 시각 + 5초이고, 걸음을 쓰지 않으면 1시간 예약보다 배터리 30초가 먼저다', () async {
    final h = _Harness(heartbeatMs: 5000);
    await h.cycle.begin(batteryReadAtMs: t0);
    expect(h.arms, ['arm:${t0 + 5000}']);

    h.now = t0 + 7000; // 2초 늦게 깼다
    await h.alarm(scheduledAtMs: t0 + 5000);
    expect(h.arms.last, 'arm:${t0 + 12000}');

    final e = _Harness();
    await e.cycle.begin(batteryReadAtMs: t0);
    e.scheduler.schedule(t0 + 3600000, () {});
    await pumpEventQueue();
    expect(e.arms.last, 'arm:${t0 + 30000}');
  });

  test('5초보다 가까운 예약은 footstep:short를 잡고 타이머로 깨며, 그 사이클이 걸음을 꺼내고 다시 건 뒤 놓는다', () async {
    final h = _Harness(heartbeatMs: 5000);
    await h.cycle.begin(batteryReadAtMs: t0);
    h.wake.log.clear();

    h.scheduler.schedule(t0 + 2000, () => h.events.add('due:soon'));
    await pumpEventQueue();
    expect(h.wake.log, ['acquire:footstep:short:6000', 'arm:${t0 + 5000}']);
    expect(h.timers.single.delay, const Duration(milliseconds: 2000));

    h.wake.drains.add(const StepDrain(steps: [StepEvent(kind: StepEvent.counter, value: 7, tMs: t0 + 1500)]));
    h.now = t0 + 2000;
    h.wake.log.clear();
    h.timers.single.fire();
    await pumpEventQueue();

    expect(h.events, containsAllInOrder(['os:count=7@${t0 + 1500}', 'due:soon']));
    expect(h.rows.single, [t0 + 2000, 'short', t0 + 2000, 0, 1, 500, 2000]);
    expect(h.wake.log, ['drainSteps', 'arm:${t0 + 7000}', 'release:footstep:short']);
  });

  test('예약이 취소돼 짧은 깨움이 필요 없어지면 타이머를 거두고 footstep:short를 놓는다', () async {
    final h = _Harness();
    await h.cycle.begin(batteryReadAtMs: t0);
    final handle = h.scheduler.schedule(t0 + 2000, () {});
    await pumpEventQueue();
    h.wake.log.clear();

    h.scheduler.cancel(handle);
    await pumpEventQueue();

    expect(h.timers.single.isActive, isFalse);
    expect(h.wake.log, ['release:footstep:short', 'arm:${t0 + 30000}']);
  });

  test('걸어 둔 알람이 10초 넘게 오지 않으면 repeat에서 오류로 남기고 바로 한 번 돈다', () async {
    final h = _Harness();
    await h.cycle.begin(batteryReadAtMs: t0); // t0 + 30초에 걸었다

    h.now = t0 + 40000;
    await h.cycle.checkMissed();
    expect(h.rows, isEmpty); // 10초까지는 기다린다

    h.now = t0 + 40001;
    await h.cycle.checkMissed();
    expect(h.errors.single, contains('missed alarm'));
    expect(h.rows.single[1], 'missed');
    expect(h.events, contains('battery@${t0 + 40001}'));
    expect(h.arms.last, 'arm:${t0 + 70001}');
  });

  test('알람을 걸지 못하면 footstep:fallback을 잡고 fallback awake를 남긴 뒤 Dart 타이머로 돈다', () async {
    final h = _Harness();
    h.wake.armThrows = true;
    await h.cycle.begin(batteryReadAtMs: t0);

    expect(h.cycle.isFallback, isTrue);
    expect(h.errors.single, contains('fallback awake'));
    expect(h.wake.log, contains('acquire:footstep:fallback:10800000'));
    final timer = h.timers.single;
    expect(timer.delay, const Duration(seconds: 30));

    h.now = t0 + 30000;
    h.wake.log.clear();
    timer.fire();
    await pumpEventQueue();

    expect(h.rows.single[1], 'timer');
    expect(h.arms, isEmpty); // 다시 알람을 걸려 하지 않는다
    expect(h.timers.last.delay, const Duration(seconds: 30));
    expect(h.timers.last.isActive, isTrue);
  });

  test('2초 넘게 늦은 알람은 meta 경고로도 남기되 20번까지만, flush 시간 초과는 reason에 붙는다', () async {
    final h = _Harness();
    await h.cycle.begin(batteryReadAtMs: t0);
    for (var k = 1; k <= 25; k++) {
      h.now = t0 + k * 30000 + 2500;
      await h.alarm(scheduledAtMs: t0 + k * 30000, flushTimedOut: k == 1);
    }

    expect(h.errors.where((e) => e.contains('late alarm')), hasLength(WakeCycle.maxLateWarnings));
    expect(h.rows.first[1], 'alarm+flush_timeout');
    expect(h.rows.first[3], 2500);
    expect(h.rows[1][1], 'alarm');
  });

  test('시작 전(begin 전)이나 멈춘 뒤에 온 알람은 아무 일도 하지 않고 바로 응답한다', () async {
    final h = _Harness();
    await h.alarm();
    expect(h.rows, isEmpty);
    expect(h.arms, isEmpty);

    await h.cycle.begin(batteryReadAtMs: t0);
    await h.cycle.stop();
    h.wake.log.clear();
    h.now = t0 + 30000;
    await h.alarm();
    expect(h.rows, isEmpty);
    expect(h.wake.log, isEmpty);
  });

  test('attach는 알람 받을 곳으로 등록하고, 걸음을 쓰면 걸음 센서(누적·감지)를 켠다', () async {
    final steps = _Harness(heartbeatMs: 5000);
    await steps.cycle.attach();
    expect(steps.wake.log, ['register', 'startSteps:true:true']);
    expect(steps.wake.onWake, isNotNull);

    final plain = _Harness();
    await plain.cycle.attach();
    expect(plain.wake.log, ['register']);

    final broken = _Harness(heartbeatMs: 5000);
    broken.wake.startStepsResult = false;
    await expectLater(broken.cycle.attach(), throwsStateError);
  });

  test('stop은 알람·걸음 센서·wakelock을 거두고 등록을 풀며, 그 뒤 예약이 바뀌어도 다시 걸지 않는다', () async {
    final h = _Harness(heartbeatMs: 5000);
    await h.cycle.attach();
    await h.cycle.begin(batteryReadAtMs: t0);
    h.wake.log.clear();

    await h.cycle.stop();
    expect(h.wake.log, ['disarm', 'stopSteps', 'releaseAll', 'unregister']);

    h.scheduler.schedule(t0 + 60000, () {});
    await pumpEventQueue();
    expect(h.arms, isEmpty);
  });
}
```

- [ ] **Step 2: 실패 확인**

Run(`app/`에서): `flutter test test/footsteps/recording/sleep/wake_cycle_test.dart`
Expected: FAIL — `wake_cycle.dart`를 찾을 수 없다는 컴파일 오류.

- [ ] **Step 3: 구현**

`app/lib/features/footsteps/recording/sleep/wake_cycle.dart`:

```dart
import 'dart:async';
import 'dart:math' as math;

import 'package:device_probe/device_probe.dart' show StepEvent, WakeApi, WakeHoldTag, WakeSignal;
import 'package:footstep_core/footstep_core.dart' show OsStepReading;

import 'alarm_wake_scheduler.dart';
import 'step_status_synth.dart';

/// wakes.csv — 수면 체제 세션에만 있다(2026-11-20 수면 체제 설계 7장). 깰 때마다 한 줄이다.
/// - t_ms: 깬 시각(알람이면 네이티브 수신기가 받은 시각)
/// - reason: [WakeReason]. 걸음 센서 flush가 300ms 안에 끝나지 않았으면 끝에 '+flush_timeout'이 붙는다
/// - scheduled_ms·delay_ms: 걸어 둔 시각과 그보다 늦은 만큼
/// - steps: 이번에 꺼낸 걸음 센서 이벤트 수(누적값·감지 모두), oldest_step_lag_ms: 그중 가장 오래된 이벤트가 기다린 시간
/// - held_ms: 깬 뒤(짧은 깨움은 footstep:short를 잡은 뒤) 이 줄을 쓰기까지 걸린 시간. 다음 알람을 걸고 응답하는 몇 ms는 빠진다
abstract final class WakeSchema {
  static const wakesFile = 'wakes.csv';
  static const wakesHeader = ['t_ms', 'reason', 'scheduled_ms', 'delay_ms', 'steps', 'oldest_step_lag_ms', 'held_ms'];
}

/// wakes.csv의 reason 값.
abstract final class WakeReason {
  /// 정확 알람.
  static const alarm = 'alarm';

  /// 5초보다 가까운 정책 예약(footstep:short + Dart 타이머).
  static const short = 'short';

  /// 걸어 둔 알람이 10초 넘게 오지 않아, 깨어 있을 때 오는 repeat가 대신 돌렸다.
  static const missed = 'missed';

  /// 알람을 걸지 못해 footstep:fallback을 잡고 Dart 타이머로 돈다(깨움 체제처럼 — 이 회차는 비교에서 뺀다).
  static const timer = 'timer';

  static const flushTimeoutSuffix = '+flush_timeout';
}

/// 타이머를 만드는 함수. 시험은 손으로 부르는 타이머로 바꾼다.
typedef StartTimer = Timer Function(Duration delay, void Function() callback);

/// 수면 체제의 한 번 깨는 일과 다음 알람 계산(2026-11-20 수면 체제 설계 4-3). 수면 체제 PolicyRecorder가 가진다.
///
/// 한 번 깰 때 차례로 한다: 걸음(이벤트 시각순) → 걸음 상태 합성 → 만기된 정책 예약 → 감지기 시계 → 배터리(30초) →
/// wakes.csv 한 줄과 쓰기 → 다음 알람. 다음 알람을 건 **뒤에** 끝난다 — 알람 사이클이면 그때 네이티브가 footstep:wake를
/// 놓으므로, 순서가 바뀌면 알람을 걸기 전에 잠든다.
class WakeCycle {
  WakeCycle({
    required this.wake,
    required this.scheduler,
    required this.clock,
    required this.addOsStep,
    required this.advanceDetectorClock,
    required this.readBattery,
    required this.writeRow,
    required this.flush,
    required this.onError,
    this.heartbeatMs,
    this.batteryIntervalMs = 30000,
    StartTimer? startTimer,
  }) : _startTimer = startTimer ?? Timer.new {
    scheduler.onEarliestChanged = _onScheduleChanged;
  }

  /// AlarmManager는 이보다 가까운 알람을 이만큼 뒤로 민다.
  static const minLeadMs = 5000;

  /// 걸어 둔 알람이 이만큼 넘게 오지 않으면 놓친 것으로 본다.
  static const missedAfterMs = 10000;

  static const shortHoldMs = 6000;
  static const fallbackHoldMs = 3 * 60 * 60 * 1000;

  /// 알람이 이보다 늦으면 meta.json에도 경고로 남긴다(처음 [maxLateWarnings]번만 — wakes.csv에는 다 있다).
  static const lateWarnMs = 2000;
  static const maxLateWarnings = 20;

  /// 만기된 예약을 부르는 반복의 상한(정책이 지금 시각에 거듭 예약해도 사이클이 끝나게).
  static const maxDueRounds = 100;

  final WakeApi wake;
  final AlarmWakeScheduler scheduler;

  /// 지금 시각(UTC epoch ms).
  final int Function() clock;
  final void Function(OsStepReading reading) addOsStep;
  final void Function() advanceDetectorClock;
  final Future<void> Function() readBattery;
  final void Function(List<Object?> row) writeRow;

  /// 세션 파일을 디스크에 쓴다. 수면 체제에서는 tick이 깨어 있을 때만 오므로 깰 때마다 쓴다.
  final Future<void> Function() flush;
  final void Function(String source, Object error) onError;

  /// 걸음 확인 간격. os 감지기로 걸음을 쓰는 정책만 있다(그때만 걸음 센서를 켜고 깰 때마다 비운다). 없으면 null이다.
  final int? heartbeatMs;
  final int batteryIntervalMs;
  final StartTimer _startTimer;

  final _synth = StepStatusSynth();
  Future<void> _tail = Future.value();
  bool _begun = false;
  bool _stopped = false;
  bool _inCycle = false;
  bool _fallback = false;
  bool _rearmQueued = false;
  int _lastWakeMs = 0;
  int _lastBatteryMs = 0;
  int? _armedAtMs;
  Timer? _shortTimer;
  int? _shortAtMs;
  int? _shortHeldSinceMs;
  Timer? _fallbackTimer;
  int _lateWarnings = 0;

  bool get usesSteps => heartbeatMs != null;

  /// 알람을 걸지 못해 깨움 체제처럼 도는 중인가.
  bool get isFallback => _fallback;

  /// 마지막으로 건 정확 알람 시각. 놓친 알람을 찾는 데 쓴다.
  int? get armedAtMs => _armedAtMs;

  /// 알람을 받을 곳으로 이 isolate를 등록하고, 걸음을 쓰면 걸음 센서를 켠다. 실행기를 시작하기 전에 부른다.
  Future<void> attach() async {
    await wake.register(onAlarm);
    if (usesSteps && !await wake.startSteps(counter: true, detector: true)) {
      throw StateError('걸음 센서를 켜지 못했습니다');
    }
  }

  /// 기록을 시작한 뒤 한 번 부른다. 시작할 때 배터리를 읽은 시각을 받아 첫 알람을 건다.
  Future<void> begin({required int batteryReadAtMs}) async {
    _lastBatteryMs = batteryReadAtMs;
    _lastWakeMs = clock();
    _begun = true;
    await rearm();
  }

  /// 정확 알람 한 번(네이티브 → Dart). 네이티브는 이 Future가 끝나야 footstep:wake를 놓으므로, 다음 알람을 건 뒤에 끝난다.
  Future<void> onAlarm(WakeSignal signal) => _serial(() => _cycle(
        reason: signal.flushTimedOut ? '${WakeReason.alarm}${WakeReason.flushTimeoutSuffix}' : WakeReason.alarm,
        firedAtMs: signal.firedAtMs,
        scheduledAtMs: signal.scheduledAtMs,
        holdStartMs: signal.firedAtMs,
        steps: signal.steps,
      ));

  /// 다음 깨움을 다시 건다(설계 4-3의 7). 사이클 끝, 측위 결과를 처리한 뒤(HoldingLocationPort의 settle), 사이클 밖에서
  /// 예약이 바뀔 때 부른다. 시작 전·멈춘 뒤에는 아무것도 하지 않는다.
  Future<void> rearm() async {
    if (!_begun || _stopped) return;
    final now = clock();
    final beat = heartbeatMs;
    final plan = planWake(
      nowMs: now,
      policyAtMs: scheduler.nextAtMs,
      heartbeatAtMs: beat == null ? null : _lastWakeMs + beat,
      batteryAtMs: _lastBatteryMs + batteryIntervalMs,
      minLeadMs: minLeadMs,
    );
    // 짧은 깨움(footstep:short)을 먼저 잡는다 — 알람 사이클이면 응답보다 먼저 네이티브에 닿는다.
    _planShort(plan.shortAtMs, now);
    if (!_fallback) {
      try {
        await wake.arm(plan.alarmAtMs);
        _armedAtMs = plan.alarmAtMs;
        return;
      } catch (error) {
        await _enterFallback(error);
      }
    }
    _planFallbackTimer(plan.alarmAtMs, now);
  }

  /// 깨어 있을 때 오는 5초 repeat에서 부른다. 걸어 둔 알람이 10초 넘게 오지 않았으면 오류로 남기고 바로 한 번 돈다.
  Future<void> checkMissed() async {
    final armed = _armedAtMs;
    if (!_begun || _stopped || _fallback || _inCycle || armed == null) return;
    final now = clock();
    if (now <= armed + missedAfterMs) return;
    _armedAtMs = null;
    onError('wake', 'missed alarm: 예약 $armed보다 ${now - armed}ms 늦었다');
    await _serial(() => _drainedCycle(WakeReason.missed, scheduledAtMs: armed, holdStartMs: now));
  }

  /// 알람·걸음 센서·wakelock을 거두고 등록을 푼다. 실행기를 멈추기 전에 부른다 — 실행기가 멈추며 예약을 취소할 때 알람을
  /// 다시 걸지 않게 한다.
  Future<void> stop() async {
    if (_stopped) return;
    _stopped = true;
    _shortTimer?.cancel();
    _fallbackTimer?.cancel();
    await _guard(wake.disarm);
    if (usesSteps) await _guard(wake.stopSteps);
    await _guard(wake.releaseAll);
    await _guard(wake.unregister);
  }

  void _onScheduleChanged() {
    // 사이클 안의 변화는 사이클 끝에 한 번 건다. 사이클 밖의 변화(측위 결과 처리 등)는 한 마이크로태스크로 모아 한 번 건다.
    if (_inCycle || _rearmQueued) return;
    _rearmQueued = true;
    scheduleMicrotask(() {
      _rearmQueued = false;
      unawaited(rearm());
    });
  }

  /// 짧은 깨움·놓친 알람·fallback 사이클. 걸음을 쓰면 FIFO를 직접 비운 뒤 알람 사이클과 같은 순서로 돈다.
  Future<void> _drainedCycle(String reason,
      {required int scheduledAtMs, required int holdStartMs, bool releaseShort = false}) async {
    final firedAtMs = clock();
    var steps = const <StepEvent>[];
    var timedOut = false;
    if (usesSteps) {
      try {
        final drained = await wake.drainSteps();
        steps = drained.steps;
        timedOut = drained.flushTimedOut;
      } catch (error) {
        onError('wake', error);
      }
    }
    await _cycle(
      reason: timedOut ? '$reason${WakeReason.flushTimeoutSuffix}' : reason,
      firedAtMs: firedAtMs,
      scheduledAtMs: scheduledAtMs,
      holdStartMs: holdStartMs,
      steps: steps,
      releaseShort: releaseShort,
    );
  }

  Future<void> _cycle({
    required String reason,
    required int firedAtMs,
    required int scheduledAtMs,
    required int holdStartMs,
    required List<StepEvent> steps,
    bool releaseShort = false,
  }) async {
    if (!_begun || _stopped) return;
    _inCycle = true;
    try {
      final now = clock();
      _lastWakeMs = now;
      // 1. 걸음(이벤트 시각순) → 실행기. 정책은 이벤트 시각으로 판단한다.
      _deliverSteps(steps);
      // 2. 걸음 상태 합성의 시계
      for (final reading in _synth.advance(now)) {
        addOsStep(reading);
      }
      // 3. 만기된 정책 예약. wakeups.csv의 지연은 실제로 깬 시각 기준이다.
      _runDue();
      // 4. OS 센서판 감지기의 시계
      advanceDetectorClock();
      // 5. 배터리(마지막 기록 뒤 30초)
      if (now - _lastBatteryMs >= batteryIntervalMs) {
        _lastBatteryMs = now;
        await readBattery();
      }
      // 6. wakes.csv 한 줄과 쓰기
      final delayMs = firedAtMs - scheduledAtMs;
      if (reason.startsWith(WakeReason.alarm) && delayMs > lateWarnMs && _lateWarnings < maxLateWarnings) {
        _lateWarnings++;
        onError('wake', 'late alarm: ${delayMs}ms 늦게 깼다(예약 $scheduledAtMs)');
      }
      int? oldest;
      for (final event in steps) {
        oldest = oldest == null ? event.tMs : math.min(oldest, event.tMs);
      }
      writeRow([
        firedAtMs,
        reason,
        scheduledAtMs,
        delayMs,
        steps.length,
        oldest == null ? null : firedAtMs - oldest,
        clock() - holdStartMs,
      ]);
      await flush();
    } catch (error) {
      onError('wake', error);
    } finally {
      _inCycle = false;
      // 7. 다음 알람을 건 뒤에 끝난다(설계 4-3) — 알람 사이클이면 그때 네이티브가 footstep:wake를 놓는다.
      await rearm();
      if (releaseShort && _shortAtMs == null && _shortHeldSinceMs != null) {
        _shortHeldSinceMs = null;
        await _guard(() => wake.release(WakeHoldTag.short));
      }
    }
  }

  void _deliverSteps(List<StepEvent> steps) {
    // 이벤트 시각순, 같은 시각은 받은 순서(List.sort는 안정 정렬이 아니라 번호로 정렬한다).
    final order = List<int>.generate(steps.length, (i) => i)
      ..sort((a, b) {
        final byTime = steps[a].tMs.compareTo(steps[b].tMs);
        return byTime != 0 ? byTime : a.compareTo(b);
      });
    for (final i in order) {
      final event = steps[i];
      if (event.kind == StepEvent.counter) {
        addOsStep(OsStepReading(tMs: event.tMs, kind: OsStepReading.count, value: '${event.value}'));
      } else if (event.kind == StepEvent.detector) {
        for (final reading in _synth.onStep(event.tMs)) {
          addOsStep(reading);
        }
      }
    }
  }

  void _runDue() {
    // 콜백이 지금 시각에 또 예약할 수 있다(지난 시각은 실행기가 지금으로 당긴다). 라운드마다 시계를 다시 보고, 상한까지만 돈다.
    for (var round = 0; round < maxDueRounds; round++) {
      final due = scheduler.takeDue(clock());
      if (due.isEmpty) return;
      for (final callback in due) {
        try {
          callback();
        } catch (error) {
          onError('wake', error);
        }
      }
    }
  }

  void _planShort(int? atMs, int nowMs) {
    if (atMs == _shortAtMs) return;
    _shortTimer?.cancel();
    _shortTimer = null;
    _shortAtMs = atMs;
    if (atMs == null) {
      // 짧은 깨움이 필요 없어졌다(예약이 취소되거나 알람 사이클이 먼저 처리함). 잡아 둔 것을 놓는다. 짧은 깨움 사이클
      // 자신의 마지막 놓기는 _cycle의 releaseShort가 맡는다 — 그때는 _shortAtMs가 이미 null이라 위 첫 줄에서 돌아간다.
      if (_shortHeldSinceMs != null) {
        _shortHeldSinceMs = null;
        unawaited(_guard(() => wake.release(WakeHoldTag.short)));
      }
      return;
    }
    _shortHeldSinceMs ??= nowMs;
    unawaited(_guard(() => wake.acquire(WakeHoldTag.short, shortHoldMs)));
    _shortTimer = _startTimer(Duration(milliseconds: math.max(0, atMs - nowMs)), () {
      _shortTimer = null;
      _shortAtMs = null;
      final heldSince = _shortHeldSinceMs ?? atMs;
      unawaited(_serial(() =>
          _drainedCycle(WakeReason.short, scheduledAtMs: atMs, holdStartMs: heldSince, releaseShort: true)));
    });
  }

  void _planFallbackTimer(int atMs, int nowMs) {
    _fallbackTimer?.cancel();
    _fallbackTimer = _startTimer(Duration(milliseconds: math.max(0, atMs - nowMs)), () {
      _fallbackTimer = null;
      unawaited(_serial(() => _drainedCycle(WakeReason.timer, scheduledAtMs: atMs, holdStartMs: clock())));
    });
  }

  Future<void> _enterFallback(Object error) async {
    if (_fallback) return;
    _fallback = true;
    _armedAtMs = null;
    onError('wake',
        'fallback awake: 알람을 걸지 못해 footstep:fallback을 잡고 깨움 체제처럼 돈다 — 이 회차는 비교에서 뺀다($error)');
    await _guard(() => wake.acquire(WakeHoldTag.fallback, fallbackHoldMs));
  }

  /// 사이클을 한 줄로 세운다(알람·짧은 깨움·놓친 알람이 겹쳐도 차례로 돈다). 앞 사이클이 실패해도 다음은 돈다.
  Future<void> _serial(Future<void> Function() body) {
    final run = _tail.then((_) => body());
    _tail = run.catchError((Object _) {});
    return run;
  }

  Future<void> _guard(Future<void> Function() body) async {
    try {
      await body();
    } catch (error) {
      onError('wake', error);
    }
  }
}
```

- [ ] **Step 4: 통과 확인**

Run(`app/`에서): `flutter test test/footsteps/recording/sleep/`
Expected: `All tests passed!`
Run: `dart analyze`
Expected: `No issues found!`

- [ ] **Step 5: 커밋**

```powershell
git add app/lib/features/footsteps/recording/sleep/wake_cycle.dart app/test/footsteps/recording/sleep/wake_cycle_test.dart
git commit -m "feat(app): 수면 체제의 한 번 깨는 일(WakeCycle) — 걸음 → 예약 → 감지기 시계 → 배터리 → wakes.csv → 다시 건 뒤 응답, 짧은 깨움·놓친 알람·fallback"
git log -1 --format=%B
```

---

### Task 7: 앱 — 정책 실행 기록기의 수면 체제(`PolicyRecorder.sleeping`)·wakes.csv·시작 전 점검

**Files:**
- Modify(전체 교체): `app/lib/features/footsteps/recording/policy_session_files.dart`
- Modify(전체 교체): `app/lib/features/footsteps/recording/policy_recorder.dart`
- Modify(전체 교체): `app/lib/features/footsteps/recording/session_recorder_factory.dart`
- Test: `app/test/footsteps/recording/policy_recorder_test.dart`(수면 체제 group 추가)
- Test: `app/test/footsteps/recording/session_recorder_factory_test.dart`(시험 2개 추가)

**Interfaces:**
- Consumes: Task 2 — `WakeApi`, `WakeChannel`, `WakeSignal`, `StepEvent`, `WakeCapabilities`. Task 4 — `CpuMode`, `cpuModeOf`, `sleepStartProblems`, `sleepHeartbeatMs`, `AlarmWakeScheduler`. Task 5 — `HoldingLocationPort`, `FakeWakeApi`(시험). Task 6 — `WakeCycle`, `WakeSchema`, `StartTimer`.
- Produces:
  - `PolicySessionFiles.open(Directory directory, {bool sleep = false})`, `final CsvWriter? wakes`(수면 체제만).
  - `PolicyRecorder.sleeping({required SensorSources sources, required PolicySessionFiles files, required DateTime Function() clock, required void Function(SessionError) onError, required CollectionPolicy policy, required StepDetector detector, required LocationPort location, required WakeApi wake, required PolicySensorNeeds needs, Duration batteryInterval = const Duration(seconds: 30), StartTimer? startTimer})` — `files.wakes`가 없으면 `ArgumentError`. 기존 `PolicyRecorder(...)`(깨움 체제)는 그대로다.
  - `openSessionRecorder(RecordingConfig config, Directory sessionDir, {required DateTime Function() clock, required void Function(SessionError) onError, WakeApi wake = const WakeChannel()})` — 수면 체제면 파일을 만들기 전에 `sleepStartProblems`로 점검하고 걸리면 `StateError('수면 체제 시작 전 점검 실패: …')`.
  - 수면 체제의 `status.rowCounts`에 `wakes.csv`가 있다.

수면 체제 기록기의 순서(설계 4-2): `start()` = 알람 등록·걸음 센서(`WakeCycle.attach`) → 실행기 시작 → (pedometer는 듣지 않음) → 배터리 → `WakeCycle.begin`(첫 알람). `tick()` = 놓친 알람 확인 + 쓰기(배터리·감지기 시계는 사이클이 한다). `stop()` = `WakeCycle.stop()`을 **먼저**(실행기가 예약을 취소할 때 다시 걸지 않게) → 기존 정리.

- [ ] **Step 1: 실패하는 시험 작성**

`app/test/footsteps/recording/policy_recorder_test.dart`:

(a) import 목록에 추가:

```dart
import 'package:device_probe/device_probe.dart' show StepEvent, WakeSignal;

import 'sleep/fake_wake_api.dart';
```

(`import 'package:path/path.dart' as p;` 뒤에 빈 줄을 두고 상대 경로 import를 둔다.)

(b) `Future<void> _settle() => ...` 정의 바로 위에 추가:

```dart
/// 시험에서 짧은 깨움·fallback 타이머가 실제로 울리지 않게 하는 대역.
class _IdleTimer implements Timer {
  @override
  bool get isActive => false;

  @override
  int get tick => 0;

  @override
  void cancel() {}
}
```

(c) `main()`의 마지막 `test('stop하면 센서 구독을 끊고, start·stop을 두 번 불러도 괜찮다', ...)` 뒤(닫는 `}` 바로 앞)에 추가:

```dart
  group('수면 체제', () {
    late FakeWakeApi wake;

    Future<PolicyRecorder> sleeping(PolicyChoice choice) async {
      files = await PolicySessionFiles.open(dir, sleep: true);
      return PolicyRecorder.sleeping(
        sources: sources,
        files: files,
        clock: () => now,
        onError: errors.add,
        policy: createPolicy(choice.policyId, choice.policyParams),
        detector: createDetector(choice.detectorId, choice.detectorParams),
        location: location,
        wake: wake,
        needs: PolicySensorNeeds.of(choice),
        startTimer: (_, _) => _IdleTimer(),
      );
    }

    setUp(() => wake = FakeWakeApi());

    test('알람 등록 → 걸음 센서 → 실행기 → 배터리 → 첫 알람 순으로 시작하고, pedometer는 듣지 않는다', () async {
      final r = await sleeping(const PolicyChoice(policyId: 'step_budget', detectorId: 'os'));
      await r.start();
      final t0 = now.millisecondsSinceEpoch;

      expect(wake.log.where((line) => !line.startsWith('arm:')), [
        'register',
        'startSteps:true:true',
        'acquire:footstep:fix:25000', // step_budget은 시작하자마자 잰다: 제한 15초 + 10초
      ]);
      expect(wake.log.last, 'arm:${t0 + 5000}'); // 걸음 확인 5초(위치 요청 감시 20초·배터리 30초보다 먼저)
      expect(sources.stepsController.hasListener, isFalse);
      expect(sources.batteryReads, 1);
      expect(lines('wakes.csv'), ['t_ms,reason,scheduled_ms,delay_ms,steps,oldest_step_lag_ms,held_ms']);
    });

    test('알람의 걸음 센서 값은 이벤트 시각으로 실행기에 가고, 깰 때마다 wakes.csv에 한 줄 쓴다', () async {
      final r = await sleeping(const PolicyChoice(policyId: 'step_budget', detectorId: 'os'));
      await r.start();
      final t0 = now.millisecondsSinceEpoch;

      now = now.add(const Duration(seconds: 5));
      await wake.onWake!(WakeSignal(firedAtMs: t0 + 5000, scheduledAtMs: t0 + 5000, steps: [
        StepEvent(kind: StepEvent.counter, value: 100, tMs: t0 + 1000),
        StepEvent(kind: StepEvent.counter, value: 112, tMs: t0 + 4000),
      ]));

      expect(r.status.stepsSinceFix, 12);
      expect(lines('wakes.csv').skip(1), ['${t0 + 5000},alarm,${t0 + 5000},0,2,4000,0']);
      expect(r.status.rowCounts['wakes.csv'], 1);
    });

    test('측위 결과를 처리하고 다음 알람을 다시 건 뒤에 footstep:fix를 놓는다', () async {
      final r = await sleeping(const PolicyChoice(policyId: 'fixed_30s', detectorId: 'os'));
      await r.start();
      final t0 = now.millisecondsSinceEpoch;
      // 걸음을 쓰지 않아 걸음 센서를 켜지 않는다. 위치 요청 감시(20초)가 가장 이르다.
      expect(wake.log.where((line) => !line.startsWith('arm:')), ['register', 'acquire:footstep:fix:25000']);
      expect(wake.log.last, 'arm:${t0 + 20000}');
      wake.log.clear();

      now = now.add(const Duration(seconds: 3));
      location.requests.single
          .complete(Fix(tMs: now.millisecondsSinceEpoch, lat: 37.5665, lng: 126.978, accuracyM: 6.5));
      await _settle();
      await pumpEventQueue();

      final release = wake.log.indexOf('release:footstep:fix');
      expect(release, greaterThan(0));
      expect(wake.log.sublist(0, release), everyElement(startsWith('arm:')));
      expect(wake.log.last, 'release:footstep:fix');
      expect(wake.log[release - 1], 'arm:${t0 + 30000}'); // 감시가 풀려 다음 예약(30초 측위·배터리)에 다시 건다
      expect(r.status.rowCounts['fixes.csv'], 1);
    });

    test('tick(깨어 있을 때만 오는 repeat)은 배터리를 읽지 않고 쓰기만 하며, 10초 넘게 밀린 알람은 대신 돌린다', () async {
      final r = await sleeping(const PolicyChoice(policyId: 'step_budget', detectorId: 'os'));
      await r.start();
      r.mark(Mark(at: now, kind: MarkKind.board, value: 'bus'));

      now = now.add(const Duration(seconds: 3));
      await r.tick();
      expect(sources.batteryReads, 1);
      expect(lines('marks.csv'), hasLength(2)); // 쓰기는 한다
      expect(lines('wakes.csv'), hasLength(1));

      now = now.add(const Duration(seconds: 13)); // 5초 알람이 16초째 오지 않았다
      await r.tick();
      expect(errors.map((e) => e.message), contains(startsWith('missed alarm')));
      expect(lines('wakes.csv').skip(1).single.split(',')[1], 'missed');
    });

    test('stop은 알람·걸음 센서·wakelock을 먼저 거두고(그 뒤 다시 걸지 않는다) summary.json을 쓴다', () async {
      final r = await sleeping(const PolicyChoice(policyId: 'step_budget', detectorId: 'os'));
      await r.start();
      wake.log.clear();

      now = now.add(const Duration(minutes: 1));
      await r.stop();
      await pumpEventQueue();

      expect(wake.log, ['disarm', 'stopSteps', 'releaseAll', 'unregister']);
      expect(File(p.join(dir.path, 'summary.json')).existsSync(), isTrue);
    });

    test('수면 체제는 wakes.csv를 연 세션 파일로만 만든다', () async {
      files = await PolicySessionFiles.open(dir);
      expect(
        () => PolicyRecorder.sleeping(
          sources: sources,
          files: files,
          clock: () => now,
          onError: errors.add,
          policy: createPolicy('hourly'),
          detector: createDetector('os'),
          location: location,
          wake: wake,
          needs: PolicySensorNeeds.of(const PolicyChoice(policyId: 'hourly', detectorId: 'os')),
        ),
        throwsArgumentError,
      );
    });
  });
```

`app/test/footsteps/recording/session_recorder_factory_test.dart`:

(a) import 목록을 다음으로 바꾼다:

```dart
import 'dart:io';

import 'package:app/features/footsteps/recording/policy_choice.dart';
import 'package:app/features/footsteps/recording/recording_config.dart';
import 'package:app/features/footsteps/recording/recording_mode.dart';
import 'package:app/features/footsteps/recording/session_meta.dart';
import 'package:app/features/footsteps/recording/session_recorder_factory.dart';
import 'package:device_probe/device_probe.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;

import 'sleep/fake_wake_api.dart';
```

(b) `main()` 끝에 추가:

```dart
  RecordingConfig policyConfig(Directory at, PolicyChoice choice) =>
      RecordingConfig(mode: RecordingMode.policy, sessionDir: at.path, carryInitial: 'hand', policy: choice);

  test('수면 체제는 시작 전 점검에 걸리면 파일을 만들기 전에 이유를 모아 멈춘다', () async {
    final wake = FakeWakeApi()
      ..caps = const WakeCapabilities(canScheduleExactAlarms: false, ignoringBatteryOptimizations: false);

    await expectLater(
      openSessionRecorder(policyConfig(dir, const PolicyChoice(policyId: 'step_budget', detectorId: 'os')), dir,
          clock: DateTime.now, onError: (SessionError _) {}, wake: wake),
      throwsA(isA<StateError>().having(
          (e) => e.message, 'message', allOf(contains('정확 알람'), contains('배터리 최적화'), contains('걸음 센서')))),
    );
    expect(dir.listSync(), isEmpty);
  });

  test('수면 체제가 점검을 통과하면 wakes.csv까지 열고, 가속도 감지기 정책은 점검 없이 깨움 체제로 연다', () async {
    final wake = FakeWakeApi();
    final sleeping = await openSessionRecorder(
        policyConfig(dir, const PolicyChoice(policyId: 'fixed_30s', detectorId: 'os')), dir,
        clock: DateTime.now, onError: (SessionError _) {}, wake: wake);
    expect(wake.log, ['capabilities']);
    expect(File(p.join(dir.path, 'wakes.csv')).existsSync(), isTrue);
    await sleeping.stop();

    final awakeDir = await Directory.systemTemp.createTemp('session_recorder_factory_awake');
    addTearDown(() => awakeDir.delete(recursive: true));
    final awakeWake = FakeWakeApi();
    final awake = await openSessionRecorder(
        policyConfig(awakeDir, const PolicyChoice(policyId: 'step_budget', detectorId: 'adaptive')), awakeDir,
        clock: DateTime.now, onError: (SessionError _) {}, wake: awakeWake);
    expect(awakeWake.log, isEmpty);
    expect(File(p.join(awakeDir.path, 'wakes.csv')).existsSync(), isFalse);
    await awake.stop();
  });
```

- [ ] **Step 2: 실패 확인**

Run(`app/`에서): `flutter test test/footsteps/recording/policy_recorder_test.dart test/footsteps/recording/session_recorder_factory_test.dart`
Expected: FAIL — `No named parameter with the name 'sleep'`·`PolicyRecorder.sleeping`을 찾을 수 없다는 컴파일 오류.

- [ ] **Step 3: 세션 파일**

`app/lib/features/footsteps/recording/policy_session_files.dart`(전체 교체):

```dart
import 'dart:io';

import 'package:footstep_core/footstep_core.dart' show ReplaySchema, RunnerSchema;
import 'package:path/path.dart' as p;

import 'csv_writer.dart';
import 'session_schema.dart';
import 'sleep/wake_cycle.dart' show WakeSchema;

/// 정책 실행 모드의 세션 파일(설계 5-5): 측위 결과(fixes.csv)·할 일(actions.csv)·깨우기 지연(wakeups.csv)·
/// 배터리·관찰 표시와, 끝날 때 쓰는 summary.json. fixes.csv·actions.csv·summary.json은 재생기와 같은 이름·형식이라
/// R6 분석이 재생 결과와 실기기 결과를 같은 코드로 읽는다. 수면 체제 세션에는 깰 때마다 한 줄인 wakes.csv가 더 있다
/// (2026-11-20 수면 체제 설계 7장).
class PolicySessionFiles {
  PolicySessionFiles._({
    required this.directory,
    required this.fixes,
    required this.actions,
    required this.wakeups,
    required this.battery,
    required this.marks,
    this.wakes,
  });

  /// [sleep]이면 wakes.csv도 연다.
  static Future<PolicySessionFiles> open(Directory directory, {bool sleep = false}) async {
    Future<CsvWriter> openCsv(String name, List<String> header) =>
        CsvWriter.open(File(p.join(directory.path, name)), header);

    return PolicySessionFiles._(
      directory: directory,
      fixes: await openCsv(ReplaySchema.fixesFile, ReplaySchema.fixesHeader),
      actions: await openCsv(ReplaySchema.actionsFile, ReplaySchema.actionsHeader),
      wakeups: await openCsv(RunnerSchema.wakeupsFile, RunnerSchema.wakeupsHeader),
      battery: await openCsv(SessionSchema.batteryFile, SessionSchema.batteryHeader),
      marks: await openCsv(SessionSchema.marksFile, SessionSchema.marksHeader),
      wakes: sleep ? await openCsv(WakeSchema.wakesFile, WakeSchema.wakesHeader) : null,
    );
  }

  final Directory directory;
  final CsvWriter fixes;
  final CsvWriter actions;
  final CsvWriter wakeups;
  final CsvWriter battery;
  final CsvWriter marks;

  /// 깰 때마다 한 줄(수면 체제만). 깨움 체제 세션에서는 null이다.
  final CsvWriter? wakes;

  File get summaryFile => File(p.join(directory.path, ReplaySchema.summaryFile));

  List<CsvWriter> get all => [fixes, actions, wakeups, battery, marks, ?wakes];

  Future<void> flushAll() async {
    for (final writer in all) {
      await writer.flush();
    }
  }

  Future<void> closeAll() async {
    for (final writer in all) {
      await writer.close();
    }
  }
}
```

- [ ] **Step 4: 기록기**

`app/lib/features/footsteps/recording/policy_recorder.dart`(전체 교체):

```dart
import 'dart:async';
import 'dart:convert';

import 'package:device_probe/device_probe.dart' show WakeApi;
import 'package:footstep_core/footstep_core.dart';

import 'cpu_mode.dart' show sleepHeartbeatMs;
import 'mark.dart';
import 'policy_choice.dart';
import 'policy_session_files.dart';
import 'recorder_status.dart';
import 'sensor_samples.dart';
import 'session_meta.dart';
import 'session_recorder.dart';
import 'sleep/alarm_wake_scheduler.dart';
import 'sleep/holding_location_port.dart';
import 'sleep/wake_cycle.dart';

/// 정책 실행 모드(설계 4-1·5-5, 배터리 실험). 고른 정책 하나를 걸음 감지기와 함께 폰에서 돌리고, 측위 결과·할 일·
/// 깨우기 지연·배터리·관찰 표시만 쓴다. 1초 GPS와 가속도 원본은 쓰지 않는다 — 정답 기록을 같이 돌리면 배터리
/// 측정이 오염된다. 센서도 정책이 쓰는 것만 켠다([PolicySensorNeeds]).
///
/// 두 체제로 돈다(2026-11-20 수면 체제 설계).
/// - 깨움(기본 생성자): 기록 서비스가 부분 wakelock을 잡고 5초마다 [tick]을 불러 배터리 읽기·감지기 시계·디스크 쓰기를
///   맡긴다. 깨우기는 Dart 타이머, OS 걸음은 pedometer 플러그인이다.
/// - 수면([PolicyRecorder.sleeping]): wakelock 없이 정확 알람으로 깬다. 한 번 깰 때의 일(걸음·예약·감지기 시계·배터리·
///   wakes.csv)은 [WakeCycle]이 맡고, [tick]은 깨어 있을 때만 와서 쓰기와 놓친 알람 확인만 한다.
class PolicyRecorder implements SessionRecorder {
  /// 깨움 체제.
  PolicyRecorder({
    required this.sources,
    required this.files,
    required this.clock,
    required this.onError,
    required CollectionPolicy policy,
    required StepDetector detector,
    required LocationPort location,
    required WakeScheduler scheduler,
    required this.needs,
    this.batteryInterval = const Duration(seconds: 30),
  }) {
    _runner = _newRunner(policy, detector, location, scheduler);
    _cycle = null;
  }

  /// 수면 체제. 정책의 깨우기와 위치 요청 감시는 [AlarmWakeScheduler]가 받고, 단발 측위를 기다리는 동안은
  /// [HoldingLocationPort]가 footstep:fix로 CPU를 붙잡는다([location]은 실제 측위 포트다). OS 걸음은 pedometer가 아니라
  /// 네이티브 걸음 센서 FIFO에서 깰 때마다 꺼낸다(os 감지기면 5초마다 깬다). [files]는 wakes.csv를 연 것이어야 한다
  /// (PolicySessionFiles.open(sleep: true)). [startTimer]는 시험이 바꾼다.
  PolicyRecorder.sleeping({
    required this.sources,
    required this.files,
    required this.clock,
    required this.onError,
    required CollectionPolicy policy,
    required StepDetector detector,
    required LocationPort location,
    required WakeApi wake,
    required this.needs,
    this.batteryInterval = const Duration(seconds: 30),
    StartTimer? startTimer,
  }) {
    final wakes = files.wakes;
    if (wakes == null) {
      throw ArgumentError('수면 체제는 wakes.csv를 연 세션 파일로 만든다(PolicySessionFiles.open(sleep: true)).');
    }
    final scheduler = AlarmWakeScheduler();
    final holding = HoldingLocationPort(
      inner: location,
      wake: wake,
      // 실행기가 측위 결과를 처리한 뒤 다음 알람을 다시 걸고 나서 footstep:fix를 놓는다(설계 4-3의 3).
      settle: () => _cycle!.rearm(),
      onError: (error) => _reportError('wake', error),
    );
    _runner = _newRunner(policy, detector, holding, scheduler);
    _cycle = WakeCycle(
      wake: wake,
      scheduler: scheduler,
      clock: () => clock().millisecondsSinceEpoch,
      addOsStep: _runner.addOsStep,
      advanceDetectorClock: _runner.advanceDetectorClock,
      readBattery: _readBattery,
      writeRow: wakes.add,
      flush: files.flushAll,
      onError: _reportError,
      heartbeatMs: needs.osSteps ? sleepHeartbeatMs : null,
      batteryIntervalMs: batteryInterval.inMilliseconds,
      startTimer: startTimer,
    );
  }

  final SensorSources sources;
  final PolicySessionFiles files;
  final DateTime Function() clock;
  final void Function(SessionError error) onError;
  final PolicySensorNeeds needs;
  final Duration batteryInterval;
  late final PolicyRunner _runner;

  /// 수면 체제에서만 있다.
  late final WakeCycle? _cycle;

  @override
  final FieldState field = FieldState();

  final _subscriptions = <StreamSubscription<Object?>>[];
  DateTime? _startedAt;
  DateTime? _lastBatteryAt;
  int _errorCount = 0;
  int? _lastChargeUah;
  int? _lastLevelPct;

  PolicyRunner _newRunner(
    CollectionPolicy policy,
    StepDetector detector,
    LocationPort location,
    WakeScheduler scheduler,
  ) =>
      PolicyRunner(
        policy: policy,
        detector: detector,
        location: location,
        scheduler: scheduler,
        clock: () => clock().millisecondsSinceEpoch,
        sink: _FileSink(files),
        onError: (error, _) => _reportError('runner', error),
      );

  @override
  Future<void> start() async {
    // 두 번 불러도 센서를 두 번 구독하지 않는다(실행기도 한 번만 시작한다).
    if (_startedAt != null) return;
    _startedAt = clock();
    final cycle = _cycle;
    // 수면 체제: 알람을 받을 곳을 먼저 등록하고 걸음 센서를 켠다 — 실행기가 시작하자마자 낸 예약·측위도 놓치지 않게.
    if (cycle != null) await cycle.attach();
    _runner.start();
    if (needs.accel) {
      _listen(sources.accel(), 'accel', (AccelSample s) {
        _runner.addAccel(AccelReading(tMs: s.at.millisecondsSinceEpoch, x: s.x, y: s.y, z: s.z));
      });
    }
    // 깨움 체제의 OS 걸음은 pedometer 플러그인으로 듣는다. 수면 체제는 WakeCycle이 네이티브 걸음 센서에서 꺼내 넣는다.
    if (needs.osSteps && cycle == null) {
      _listen(sources.osSteps(), 'os_steps', (OsStepSample s) {
        _runner.addOsStep(
            OsStepReading(tMs: s.at.millisecondsSinceEpoch, kind: s.kind, value: s.value));
      });
    }
    if (needs.activity) {
      _listen(sources.activity(), 'activity', (ActivitySample s) {
        _runner.addActivity(ActivityReading(
            tMs: s.at.millisecondsSinceEpoch, type: s.type, confidence: s.confidence));
      });
    }
    await _readBattery();
    if (cycle != null) {
      await cycle.begin(batteryReadAtMs: (_lastBatteryAt ?? clock()).millisecondsSinceEpoch);
    }
  }

  /// 센서 하나가 실패해도 나머지는 계속 돈다. 실패는 meta.json의 errors로 남긴다.
  void _listen<T>(Stream<T> stream, String source, void Function(T sample) onSample) {
    _subscriptions.add(stream.listen(onSample, onError: (Object e) => _reportError(source, e)));
  }

  @override
  Future<void> tick() async {
    final cycle = _cycle;
    if (cycle != null) {
      // 수면 체제: 이 repeat는 CPU가 깨어 있을 때만 온다. 놓친 알람 확인과 쓰기만 한다 — 배터리·감지기 시계는
      // WakeCycle이 깰 때 한다(설계 4-2).
      await cycle.checkMissed();
      await files.flushAll();
      return;
    }
    // OS 센서판 감지기는 가속도 없이 이 주기를 시계로 써야 멈춘 뒤 정지로 바뀐다(PolicyRunner.advanceDetectorClock).
    if (needs.osSteps) _runner.advanceDetectorClock();
    final last = _lastBatteryAt;
    if (last == null || clock().difference(last) >= batteryInterval) await _readBattery();
    await files.flushAll();
  }

  @override
  void mark(Mark mark) {
    field.observe(mark);
    files.marks.add(mark.toCsvRow());
  }

  @override
  RecorderStatus get status {
    return RecorderStatus(
      startedAt: _startedAt ?? clock(),
      rowCounts: {
        ReplaySchema.fixesFile: files.fixes.totalRows,
        ReplaySchema.actionsFile: files.actions.totalRows,
        RunnerSchema.wakeupsFile: files.wakeups.totalRows,
        SessionSchema.batteryFile: files.battery.totalRows,
        SessionSchema.marksFile: files.marks.totalRows,
        if (files.wakes case final wakes?) WakeSchema.wakesFile: wakes.totalRows,
      },
      errorCount: _errorCount,
      atPlace: field.atPlace,
      onVehicle: field.onVehicle,
      carry: field.carry,
      lastGpsAccuracyM: _runner.lastFix?.accuracyM,
      lastChargeUah: _lastChargeUah,
      lastLevelPct: _lastLevelPct,
      policyState: _runner.stateLabel,
      stepsSinceFix: _runner.stepsSinceLastFix,
    );
  }

  @override
  Future<void> stop() async {
    try {
      // 수면 체제: 알람·걸음 센서·wakelock을 먼저 거둔다. 실행기가 멈추며 예약을 취소할 때 알람을 다시 걸지 않게 한다.
      await _cycle?.stop();
      for (final subscription in _subscriptions) {
        try {
          await subscription.cancel();
        } catch (e) {
          // 센서 하나를 끊다 실패해도(플랫폼 채널) 요약을 쓰고 파일을 닫는다 — R6가 읽는 summary.json을 잃지 않게.
          _reportError('stop', e);
        }
      }
      _subscriptions.clear();
      final summary = await _runner.stop();
      try {
        await files.summaryFile.writeAsString(
          const JsonEncoder.withIndent('  ').convert(summary.toJson()),
          flush: true,
        );
      } catch (e) {
        _reportError('summary', e);
      }
    } finally {
      await files.closeAll();
    }
  }

  Future<void> _readBattery() async {
    _lastBatteryAt = clock();
    try {
      final battery = await sources.readBattery();
      files.battery.add(battery.toCsvRow());
      _lastChargeUah = battery.chargeUah;
      final level = battery.levelPct;
      _lastLevelPct = level;
      // 정책이 배터리 20% 미만 대응을 할 수 있게 잔량을 알린다(바뀔 때만 — 실행기가 거른다).
      if (level != null) _runner.addBatteryLevel(battery.at.millisecondsSinceEpoch, level);
    } catch (e) {
      _reportError('battery', e);
    }
  }

  void _reportError(String source, Object error) {
    _errorCount++;
    onError(SessionError(at: clock(), source: source, message: '$error'));
  }
}

/// 실행기의 기록을 세션 CSV에 쓴다. 열 순서는 재생기 결과와 같다.
class _FileSink implements RunnerSink {
  _FileSink(this.files);

  final PolicySessionFiles files;

  @override
  void fix(FixRecord record) => files.fixes.add([
        record.tMs,
        record.fix.lat,
        record.fix.lng,
        record.fix.accuracyM,
        record.stepsSincePrev,
        record.state,
        record.kind,
      ]);

  @override
  void action(ActionRecord record) =>
      files.actions.add([record.tMs, record.action.logName, record.action.logArgs]);

  @override
  void wakeup(WakeupRecord record) =>
      files.wakeups.add([record.tMs, record.tag, record.scheduledMs, record.delayMs]);
}
```

- [ ] **Step 5: 기록기 공장**

`app/lib/features/footsteps/recording/session_recorder_factory.dart`(전체 교체):

```dart
import 'dart:io';

import 'package:device_probe/device_probe.dart' show WakeApi, WakeChannel;
import 'package:footstep_core/footstep_core.dart' show createDetector, createPolicy;

import 'cpu_mode.dart';
import 'ground_truth_recorder.dart';
import 'plugin_location_port.dart';
import 'plugin_sensor_sources.dart';
import 'policy_choice.dart';
import 'policy_recorder.dart';
import 'policy_session_files.dart';
import 'recording_config.dart';
import 'recording_mode.dart';
import 'session_files.dart';
import 'session_meta.dart';
import 'session_recorder.dart';

/// 기록 서비스가 모드에 맞는 기록기를 만든다. 플러그인을 직접 부르므로 기록 서비스 isolate 안에서만 쓴다.
/// 정책·감지기 설정이 잘못됐거나 수면 체제의 시작 전 점검(2026-11-20 수면 체제 설계 6장)에 걸리면 파일을 만들기 전에
/// 멈춘다(서비스가 시작 실패로 meta.json에 남긴다). [wake]는 시험이 가짜로 바꾼다.
Future<SessionRecorder> openSessionRecorder(
  RecordingConfig config,
  Directory sessionDir, {
  required DateTime Function() clock,
  required void Function(SessionError error) onError,
  WakeApi wake = const WakeChannel(),
}) async {
  switch (config.mode) {
    case RecordingMode.groundTruth:
      return GroundTruthRecorder(
        sources: PluginSensorSources(),
        files: await SessionFiles.open(sessionDir),
        clock: clock,
        onError: onError,
      );
    case RecordingMode.policy:
      final choice = config.policy;
      if (choice == null) throw StateError('정책 실행 모드인데 고른 정책이 없습니다.');
      final policy = createPolicy(choice.policyId, choice.policyParams);
      final detector = createDetector(choice.detectorId, choice.detectorParams);
      final needs = PolicySensorNeeds.of(choice);
      if (cpuModeOf(config) == CpuMode.sleep) {
        final problems = sleepStartProblems(await wake.capabilities(), needsSteps: needs.osSteps);
        if (problems.isNotEmpty) throw StateError('수면 체제 시작 전 점검 실패: ${problems.join(', ')}');
        return PolicyRecorder.sleeping(
          sources: PluginSensorSources(),
          files: await PolicySessionFiles.open(sessionDir, sleep: true),
          clock: clock,
          onError: onError,
          policy: policy,
          detector: detector,
          location: GeolocatorLocationPort(clock: clock),
          wake: wake,
          needs: needs,
        );
      }
      return PolicyRecorder(
        sources: PluginSensorSources(),
        files: await PolicySessionFiles.open(sessionDir),
        clock: clock,
        onError: onError,
        policy: policy,
        detector: detector,
        location: GeolocatorLocationPort(clock: clock),
        scheduler: TimerWakeScheduler(clock: clock),
        needs: needs,
      );
    case RecordingMode.trip:
      // 여행 기록은 세션 파일 없이 앱 DB에 쓴다 — TripRecordingTaskHandler가 TripRecorder를 직접 연다.
      throw StateError('여행 기록 모드는 실험 세션 기록기로 열지 않습니다.');
  }
}
```

- [ ] **Step 6: 통과 확인**

Run(`app/`에서): `flutter test test/footsteps/recording/`
Expected: `All tests passed!`(기존 정책 실행·공장 시험 포함 — 깨움 체제 동작은 그대로다).
Run: `dart analyze`
Expected: `No issues found!`

- [ ] **Step 7: 커밋**

```powershell
git add app/lib/features/footsteps/recording/policy_session_files.dart app/lib/features/footsteps/recording/policy_recorder.dart app/lib/features/footsteps/recording/session_recorder_factory.dart app/test/footsteps/recording/policy_recorder_test.dart app/test/footsteps/recording/session_recorder_factory_test.dart
git commit -m "feat(app): 정책 실행 모드 수면 체제(PolicyRecorder.sleeping) — wakes.csv, 알람 등록·걸음 센서·시작 전 점검, 먼저 거두고 멈춘다"
git log -1 --format=%B
```

---

### Task 8: 앱 — 체제에 따라 서비스 wakelock 정하기(`initRecordingService(keepCpuAwake:)`)와 meta.json `cpu`

**Files:**
- Modify: `app/lib/features/footsteps/recording/cpu_mode.dart`(`SessionCpu`·`sessionCpuFor` 추가)
- Modify(전체 교체): `app/lib/features/footsteps/recording/session_meta.dart`
- Modify: `app/lib/features/footsteps/recording/recording_task_handler.dart`
- Modify: `app/lib/features/footsteps/recording/recording_controller.dart`
- Modify: `app/lib/features/footsteps/trip/trip_recording_service.dart`
- Test: `app/test/footsteps/recording/cpu_mode_test.dart`, `app/test/footsteps/recording/policy_mode_config_test.dart`, `app/test/footsteps/trip/trip_recording_service_test.dart`

**Interfaces:**
- Consumes: Task 2 — `WakeApi`, `WakeCapabilities`, `WakeChannel`. Task 4 — `CpuMode`, `cpuModeOf`, `recordingRepeatMs`, `sleepHeartbeatMs`, `recordingBatteryIntervalMs`. 기존 `PolicySensorNeeds`. 시험 — Task 5의 `FakeWakeApi`.
- Produces:
  - `class SessionCpu { const SessionCpu({required CpuMode mode, int? heartbeatMs, int? batteryIntervalMs, bool? exactAlarm, bool? batteryOptExempt, String? stepSource}); Map<String, Object?> toJson(); factory SessionCpu.fromJson(Map<String, Object?>); }` — JSON 키 `mode, heartbeat_ms, battery_interval_ms, exact_alarm, battery_opt_exempt, step_source`.
  - `Future<SessionCpu> sessionCpuFor(RecordingConfig config, WakeApi wake)`.
  - `SessionMeta({..., SessionCpu? cpu})`, `SessionMeta.cpu`, `CpuMode get cpuMode`(cpu가 없으면 awake). meta.json 키 `cpu`.
  - `void initRecordingService({required bool keepCpuAwake})` — `allowWakeLock: keepCpuAwake`.
  - `RecordingServiceGateway.start({required String notificationTitle, required String notificationText, required Function callback, required bool keepCpuAwake, List<NotificationButton>? notificationButtons})`.
  - 실험 화면 시작은 `keepCpuAwake: cpuModeOf(config) == CpuMode.awake`, 여행 기록 시작은 `keepCpuAwake: true`.

- [ ] **Step 1: 실패하는 시험 작성**

`app/test/footsteps/recording/cpu_mode_test.dart`:

(a) import 목록에 추가:

```dart
import 'package:flutter/services.dart';

import 'sleep/fake_wake_api.dart';
```

(`package:flutter_test/flutter_test.dart` 뒤에 `package:flutter/services.dart`를 알파벳 순서에 맞춰 두고, 빈 줄 뒤에 상대 경로 import를 둔다.)

(b) 파일 끝(마지막 `}` 뒤)에 추가:

```dart
/// capabilities()가 실패하는 네이티브 대역.
class _ThrowingWake extends FakeWakeApi {
  @override
  Future<WakeCapabilities> capabilities() async => throw PlatformException(code: 'unavailable');
}
```

(c) `main()` 끝에 추가:

```dart
  group('sessionCpuFor(meta.json의 cpu 블록)', () {
    test('깨움 체제: repeat 5초·배터리 30초, 정확 알람·배터리 최적화는 비우고, OS 걸음을 쓰면 pedometer다', () async {
      final wake = FakeWakeApi();
      final truth = await sessionCpuFor(
          const RecordingConfig(mode: RecordingMode.groundTruth, sessionDir: '/s', carryInitial: 'hand'), wake);
      expect(truth.toJson(), {
        'mode': 'awake',
        'heartbeat_ms': 5000,
        'battery_interval_ms': 30000,
        'exact_alarm': null,
        'battery_opt_exempt': null,
        'step_source': 'pedometer',
      });
      expect((await sessionCpuFor(policy('step_budget', 'adaptive'), wake)).toJson()['step_source'], isNull);
      expect(wake.log, isEmpty); // 깨움 체제는 네이티브를 묻지 않는다
    });

    test('수면 체제: 시작할 때의 정확 알람·배터리 최적화 상태를 남기고, 걸음을 쓰면 걸음 확인 5초·sensor다', () async {
      final wake = FakeWakeApi();
      expect((await sessionCpuFor(policy('step_budget', 'os'), wake)).toJson(), {
        'mode': 'sleep',
        'heartbeat_ms': 5000,
        'battery_interval_ms': 30000,
        'exact_alarm': true,
        'battery_opt_exempt': true,
        'step_source': 'sensor',
      });
      expect((await sessionCpuFor(policy('hourly', 'os'), wake)).toJson(), {
        'mode': 'sleep',
        'heartbeat_ms': null,
        'battery_interval_ms': 30000,
        'exact_alarm': true,
        'battery_opt_exempt': true,
        'step_source': null,
      });
    });

    test('네이티브를 읽지 못해도 cpu 블록은 만든다(정확 알람·배터리 최적화만 비운다)', () async {
      final cpu = await sessionCpuFor(policy('hourly', 'os'), _ThrowingWake());
      expect(cpu.mode, CpuMode.sleep);
      expect(cpu.exactAlarm, isNull);
      expect(cpu.batteryOptExempt, isNull);
    });
  });
```

`app/test/footsteps/recording/policy_mode_config_test.dart`:

(a) import 목록에 `import 'package:app/features/footsteps/recording/cpu_mode.dart';`를 첫 앱 import로 넣는다.

(b) `main()` 끝에 추가:

```dart
  test('meta.json의 cpu 블록은 설계의 키로 오가고, 예전 meta(cpu 없음)는 깨움 체제로 읽는다', () {
    final meta = SessionMeta(
      sessionId: '20261121-100000-policy',
      mode: RecordingMode.policy,
      deviceModel: 'samsung SM-S911N',
      androidSdk: 36,
      appVersion: '1.0.0',
      startedAt: DateTime.utc(2026, 11, 21, 1),
      carryInitial: 'bag',
      policy: _choice,
      cpu: const SessionCpu(
        mode: CpuMode.sleep,
        heartbeatMs: 5000,
        batteryIntervalMs: 30000,
        exactAlarm: true,
        batteryOptExempt: true,
        stepSource: 'sensor',
      ),
    );
    final json = (jsonDecode(jsonEncode(meta.toJson())) as Map).cast<String, Object?>();
    expect(json['cpu'], {
      'mode': 'sleep',
      'heartbeat_ms': 5000,
      'battery_interval_ms': 30000,
      'exact_alarm': true,
      'battery_opt_exempt': true,
      'step_source': 'sensor',
    });

    final back = SessionMeta.fromJson(json);
    expect(back.cpuMode, CpuMode.sleep);
    expect(back.cpu?.heartbeatMs, 5000);
    // 오류를 더하거나 끝 시각을 적어도(copyWith) cpu는 그대로다
    expect(back.withError(SessionError(at: DateTime.utc(2026, 11, 21, 2), source: 'wake', message: 'x')).cpu?.stepSource,
        'sensor');
    expect(back.copyWith(endedAt: DateTime.utc(2026, 11, 21, 3)).cpuMode, CpuMode.sleep);

    final old = Map<String, Object?>.of(json)..remove('cpu');
    expect(SessionMeta.fromJson(old).cpu, isNull);
    expect(SessionMeta.fromJson(old).cpuMode, CpuMode.awake);
  });
```

`app/test/footsteps/trip/trip_recording_service_test.dart`:

(a) import 목록에 `import 'package:app/features/footsteps/recording/policy_choice.dart';`를 넣는다(`recording_config.dart` import 위).

(b) `FakeServiceGateway`의 필드에 추가(`int stops = 0;` 뒤):

```dart
  /// start마다 받은 keepCpuAwake(깨움 체제면 true).
  final cpuAwakeRequests = <bool>[];
```

(c) `FakeServiceGateway.start` 전체를 바꾼다:

```dart
  @override
  Future<ServiceRequestResult> start({
    required String notificationTitle,
    required String notificationText,
    required Function callback,
    required bool keepCpuAwake,
    List<NotificationButton>? notificationButtons,
  }) async {
    await startGate?.future;
    if (running) return ServiceRequestFailure(error: ServiceAlreadyStartedException());
    starts++;
    cpuAwakeRequests.add(keepCpuAwake);
    running = true;
    return const ServiceRequestSuccess();
  }
```

(d) `main()` 끝에 추가:

```dart
  group('기록 서비스의 CPU 체제(2026-11-20 수면 체제 설계)', () {
    test('여행 기록은 깨움 체제로 켠다(기록 내내 부분 wakelock)', () async {
      await tripService().start(trip);
      expect(gateway.cpuAwakeRequests, [true]);
    });

    test('실험 화면: 정답 기록·가속도 감지기 정책은 깨움, 가속도를 쓰지 않는 정책은 수면 체제로 켠다', () async {
      Future<bool> startOnce(RecordingMode mode, [PolicyChoice? policy]) async {
        await lab().start(mode: mode, carryInitial: 'hand', policy: policy);
        await lab().stop();
        return gateway.cpuAwakeRequests.last;
      }

      expect(await startOnce(RecordingMode.groundTruth), isTrue);
      expect(await startOnce(RecordingMode.policy, const PolicyChoice(policyId: 'step_budget', detectorId: 'adaptive')),
          isTrue);
      expect(await startOnce(RecordingMode.policy, const PolicyChoice(policyId: 'step_budget', detectorId: 'os')),
          isFalse);
      expect(await startOnce(RecordingMode.policy, const PolicyChoice(policyId: 'hourly', detectorId: 'os')), isFalse);
    });
  });
```

- [ ] **Step 2: 실패 확인**

Run(`app/`에서): `flutter test test/footsteps/recording/cpu_mode_test.dart test/footsteps/recording/policy_mode_config_test.dart test/footsteps/trip/trip_recording_service_test.dart`
Expected: FAIL — `sessionCpuFor`·`SessionCpu`·`cpu` 매개변수를 찾을 수 없고, 게이트웨이 `start`의 `keepCpuAwake`가 인터페이스에 없다는 컴파일 오류.

- [ ] **Step 3: `SessionCpu`·`sessionCpuFor`**

`app/lib/features/footsteps/recording/cpu_mode.dart`:

(a) 첫 import를 `import 'package:device_probe/device_probe.dart' show WakeApi, WakeCapabilities;`로 바꾼다.

(b) 파일 끝에 추가:

```dart
/// meta.json의 cpu 블록(2026-11-20 수면 체제 설계 7장). 분석이 깨움·수면 회차를 섞지 않게 남긴다. 키는 설계대로
/// snake_case다. 이 블록이 없는 예전 세션은 깨움 체제로 읽는다(SessionMeta.cpuMode).
class SessionCpu {
  const SessionCpu({
    required this.mode,
    this.heartbeatMs,
    this.batteryIntervalMs,
    this.exactAlarm,
    this.batteryOptExempt,
    this.stepSource,
  });

  factory SessionCpu.fromJson(Map<String, Object?> json) => SessionCpu(
        mode: CpuMode.values.byName(json['mode'] as String? ?? CpuMode.awake.name),
        heartbeatMs: (json['heartbeat_ms'] as num?)?.toInt(),
        batteryIntervalMs: (json['battery_interval_ms'] as num?)?.toInt(),
        exactAlarm: json['exact_alarm'] as bool?,
        batteryOptExempt: json['battery_opt_exempt'] as bool?,
        stepSource: json['step_source'] as String?,
      );

  final CpuMode mode;

  /// 깨움: 서비스 repeat 주기. 수면: 걸음 확인 간격(걸음을 쓰지 않으면 null).
  final int? heartbeatMs;
  final int? batteryIntervalMs;

  /// 수면 체제를 시작할 때 읽은 정확 알람 가능 여부와 배터리 최적화 제외 여부. 깨움 체제와 읽지 못한 때는 null이다.
  final bool? exactAlarm;
  final bool? batteryOptExempt;

  /// OS 걸음을 어디서 받는가: 'pedometer'(깨움), 'sensor'(수면, 네이티브 걸음 센서 FIFO), 걸음을 쓰지 않으면 null.
  final String? stepSource;

  Map<String, Object?> toJson() => {
        'mode': mode.name,
        'heartbeat_ms': heartbeatMs,
        'battery_interval_ms': batteryIntervalMs,
        'exact_alarm': exactAlarm,
        'battery_opt_exempt': batteryOptExempt,
        'step_source': stepSource,
      };
}

/// [config]의 cpu 블록을 만든다. 수면 체제면 네이티브에서 정확 알람·배터리 최적화 제외 상태를 읽는다(읽지 못하면 비워
/// 둔다 — 기록 시작을 막는 것은 openSessionRecorder의 시작 전 점검이다).
Future<SessionCpu> sessionCpuFor(RecordingConfig config, WakeApi wake) async {
  final choice = config.policy;
  final osSteps = config.mode == RecordingMode.policy && choice != null && PolicySensorNeeds.of(choice).osSteps;
  if (cpuModeOf(config) == CpuMode.awake) {
    return SessionCpu(
      mode: CpuMode.awake,
      heartbeatMs: recordingRepeatMs,
      batteryIntervalMs: recordingBatteryIntervalMs,
      stepSource: config.mode == RecordingMode.groundTruth || osSteps ? 'pedometer' : null,
    );
  }
  WakeCapabilities? caps;
  try {
    caps = await wake.capabilities();
  } catch (_) {
    // 부가 정보다. 읽지 못해도 기록은 시작 전 점검이 판단한다.
  }
  return SessionCpu(
    mode: CpuMode.sleep,
    heartbeatMs: osSteps ? sleepHeartbeatMs : null,
    batteryIntervalMs: recordingBatteryIntervalMs,
    exactAlarm: caps?.canScheduleExactAlarms,
    batteryOptExempt: caps?.ignoringBatteryOptimizations,
    stepSource: osSteps ? 'sensor' : null,
  );
}
```

- [ ] **Step 4: `SessionMeta.cpu`**

`app/lib/features/footsteps/recording/session_meta.dart`(전체 교체):

```dart
import 'dart:convert';
import 'dart:io';

import 'cpu_mode.dart';
import 'policy_choice.dart';
import 'recording_mode.dart';

/// 기록 중 생긴 문제 하나(센서 실패, 서비스 재시작 등). 분석 때 그 구간을 따로 볼 수 있게
/// 시각과 출처를 남긴다.
class SessionError {
  const SessionError({required this.at, required this.source, required this.message});

  final DateTime at;
  final String source;
  final String message;

  Map<String, Object?> toJson() => {
        'at': at.toUtc().toIso8601String(),
        'source': source,
        'message': message,
      };

  factory SessionError.fromJson(Map<String, Object?> json) => SessionError(
        at: DateTime.parse(json['at'] as String),
        source: json['source'] as String,
        message: json['message'] as String,
      );
}

/// 세션 폴더의 meta.json(설계 4-2). 키 이름은 재생기·분석이 읽는 계약이다.
class SessionMeta {
  const SessionMeta({
    required this.sessionId,
    required this.mode,
    required this.deviceModel,
    required this.androidSdk,
    required this.appVersion,
    required this.startedAt,
    required this.carryInitial,
    this.endedAt,
    this.note,
    this.policy,
    this.cpu,
    this.errors = const [],
  });

  final String sessionId;
  final RecordingMode mode;
  final String deviceModel;
  final int androidSdk;
  final String appVersion;
  final DateTime startedAt;
  final DateTime? endedAt;
  final String carryInitial;
  final String? note;

  /// 정책 실행 모드에서 고른 정책·감지기(설계 4-2의 policy). 정답 기록 모드에서는 null이다.
  final PolicyChoice? policy;

  /// 기록 체제(2026-11-20 수면 체제 설계 7장). 이 필드가 생기기 전의 세션은 null이다.
  final SessionCpu? cpu;
  final List<SessionError> errors;

  /// cpu가 없는 예전 세션은 깨움 체제였다(기록 서비스가 늘 wakelock을 잡았다).
  CpuMode get cpuMode => cpu?.mode ?? CpuMode.awake;

  SessionMeta copyWith({DateTime? endedAt, List<SessionError>? errors}) => SessionMeta(
        sessionId: sessionId,
        mode: mode,
        deviceModel: deviceModel,
        androidSdk: androidSdk,
        appVersion: appVersion,
        startedAt: startedAt,
        endedAt: endedAt ?? this.endedAt,
        carryInitial: carryInitial,
        note: note,
        policy: policy,
        cpu: cpu,
        errors: errors ?? this.errors,
      );

  SessionMeta withError(SessionError error) => copyWith(errors: [...errors, error]);

  Map<String, Object?> toJson() => {
        'sessionId': sessionId,
        'mode': mode.name,
        'deviceModel': deviceModel,
        'androidSdk': androidSdk,
        'appVersion': appVersion,
        'startedAt': startedAt.toUtc().toIso8601String(),
        'endedAt': endedAt?.toUtc().toIso8601String(),
        'carryInitial': carryInitial,
        'note': note,
        'policy': policy?.toJson(),
        'cpu': cpu?.toJson(),
        'errors': [for (final e in errors) e.toJson()],
      };

  factory SessionMeta.fromJson(Map<String, Object?> json) => SessionMeta(
        sessionId: json['sessionId'] as String,
        mode: RecordingMode.values.byName(json['mode'] as String),
        deviceModel: json['deviceModel'] as String,
        androidSdk: json['androidSdk'] as int,
        appVersion: json['appVersion'] as String,
        startedAt: DateTime.parse(json['startedAt'] as String),
        endedAt: json['endedAt'] == null ? null : DateTime.parse(json['endedAt'] as String),
        carryInitial: json['carryInitial'] as String,
        note: json['note'] as String?,
        policy: json['policy'] == null
            ? null
            : PolicyChoice.fromJson((json['policy'] as Map).cast<String, Object?>()),
        cpu: json['cpu'] == null ? null : SessionCpu.fromJson((json['cpu'] as Map).cast<String, Object?>()),
        errors: [
          for (final e in (json['errors'] as List? ?? const []))
            SessionError.fromJson((e as Map).cast<String, Object?>()),
        ],
      );
}

/// meta.json 읽기·쓰기. 쓰기를 한 줄로 세운다 — 센서 오류가 연달아 나면 같은 파일을 동시에 쓰려다
/// 내용이 섞일 수 있다. 앞의 쓰기가 실패해도 뒤의 쓰기는 계속 시도한다.
class SessionMetaStore {
  SessionMetaStore(this.file);

  final File file;
  Future<void> _queue = Future.value();

  Future<void> write(SessionMeta meta) {
    return _queue = _queue.catchError((Object _) {}).then((_) async {
      await file.parent.create(recursive: true);
      await file.writeAsString(
        const JsonEncoder.withIndent('  ').convert(meta.toJson()),
        flush: true,
      );
    });
  }

  Future<SessionMeta?> read() async {
    if (!await file.exists()) return null;
    final json = jsonDecode(await file.readAsString()) as Map<String, Object?>;
    return SessionMeta.fromJson(json);
  }
}
```

- [ ] **Step 5: 기록 서비스 연결**

`app/lib/features/footsteps/recording/recording_task_handler.dart`:

(a) import 목록의 `import 'mark.dart';` 위에 `import 'cpu_mode.dart';`를 넣는다(`package:device_probe/device_probe.dart`는 이미 import돼 있다).

(b) `_newMeta`가 돌려주는 `SessionMeta(` 인자 중 `policy: config.policy,` 바로 뒤에 넣는다:

```dart
      // 기록 체제(2026-11-20 수면 체제 설계 7장). 분석이 깨움·수면 회차를 섞지 않게 남긴다.
      cpu: await sessionCpuFor(config, const WakeChannel()),
```

`app/lib/features/footsteps/recording/recording_controller.dart`:

(a) import 목록의 `import 'mark.dart';` 위에 `import 'cpu_mode.dart';`를 넣는다.

(b) `RecordingServiceGateway.start` 선언과 그 doc을 다음으로 바꾼다:

```dart
  /// 알림 채널을 맞춘 뒤 위치 포그라운드 서비스를 켠다. 이미 돌고 있으면 플러그인이 실패 결과를 돌려준다.
  /// [keepCpuAwake]면 기록 내내 부분 wakelock을 잡는다(깨움 체제). 수면 체제는 잡지 않는다(2026-11-20 수면 체제 설계).
  Future<ServiceRequestResult> start({
    required String notificationTitle,
    required String notificationText,
    required Function callback,
    required bool keepCpuAwake,
    List<NotificationButton>? notificationButtons,
  });
```

(c) `PluginRecordingServiceGateway.start` 전체를 바꾼다:

```dart
  @override
  Future<ServiceRequestResult> start({
    required String notificationTitle,
    required String notificationText,
    required Function callback,
    required bool keepCpuAwake,
    List<NotificationButton>? notificationButtons,
  }) {
    initRecordingService(keepCpuAwake: keepCpuAwake);
    return FlutterForegroundTask.startService(
      serviceId: recordingServiceId,
      serviceTypes: [ForegroundServiceTypes.location],
      notificationTitle: notificationTitle,
      notificationText: notificationText,
      notificationButtons: notificationButtons,
      callback: callback,
    );
  }
```

(d) `initRecordingService` 전체(doc 포함)를 바꾼다:

```dart
/// 기록 서비스의 알림 채널·반복 주기·wakelock을 정한다. 실험 화면(ForegroundRecordingController)과 여행 기록
/// (ForegroundTripRecordingService)이 서비스를 켜기 전에 부른다. [keepCpuAwake]면 기록 내내 부분 wakelock을 잡는다
/// (깨움 체제: 정답 기록·가속도 감지기 정책·여행 기록). 수면 체제는 잡지 않고, 정확 알람과 짧은 wakelock으로 필요할
/// 때만 깬다 — 이때 5초 repeat는 CPU가 깨어 있을 때만 온다(2026-11-20 수면 체제 설계).
void initRecordingService({required bool keepCpuAwake}) {
  FlutterForegroundTask.init(
    androidNotificationOptions: AndroidNotificationOptions(
      channelId: 'footstep_recording',
      channelName: '발걸음 기록',
      channelDescription: '발걸음 실험·여행 기록이 진행 중일 때 표시됩니다.',
      onlyAlertOnce: true,
    ),
    iosNotificationOptions: const IOSNotificationOptions(),
    foregroundTaskOptions: ForegroundTaskOptions(
      // 5초마다 디스크에 쓰고 화면에 상태를 보낸다(설계 4-2). 여행 기록은 이 주기에 날짜를 확인한다(설계 9-2).
      eventAction: ForegroundTaskEventAction.repeat(recordingRepeatMs),
      // 재부팅 뒤에는 다시 켜지 않는다 — 여행 기록은 다음에 앱을 열 때 다시 켜진다(설계 9-2).
      autoRunOnBoot: false,
      autoRunOnMyPackageReplaced: false,
      allowWakeLock: keepCpuAwake,
      allowWifiLock: false,
    ),
  );
}
```

(e) `ForegroundRecordingController.start` 안의 `_service.start(` 인자 중 `notificationButtons: recordingNotificationButtons(FieldState()),` 바로 위에 넣는다:

```dart
        keepCpuAwake: cpuModeOf(config) == CpuMode.awake,
```

`app/lib/features/footsteps/trip/trip_recording_service.dart`의 `_service.start(` 인자 중 `callback: tripRecordingStartCallback,` 바로 위에 넣는다:

```dart
          // 여행 기록은 가속도 감지기(adaptive)를 써서 깨움 체제다(2026-11-20 수면 체제 설계 2장).
          keepCpuAwake: true,
```

- [ ] **Step 6: 통과 확인**

Run(`app/`에서): `flutter test`
Expected: `All tests passed!`(전체 — 실험 화면·여행 기록 시험 포함).
Run: `dart analyze`
Expected: `No issues found!`

- [ ] **Step 7: 커밋**

```powershell
git add app/lib/features/footsteps/recording/cpu_mode.dart app/lib/features/footsteps/recording/session_meta.dart app/lib/features/footsteps/recording/recording_task_handler.dart app/lib/features/footsteps/recording/recording_controller.dart app/lib/features/footsteps/trip/trip_recording_service.dart app/test/footsteps/recording/cpu_mode_test.dart app/test/footsteps/recording/policy_mode_config_test.dart app/test/footsteps/trip/trip_recording_service_test.dart
git commit -m "feat(app): 체제에 따라 기록 서비스 wakelock을 정한다(initRecordingService keepCpuAwake)와 meta.json cpu 블록 — 여행·정답 기록·가속도 감지기는 깨움"
git log -1 --format=%B
```

---

### Task 9: research — 배터리 회차에 체제(`regime`)를 붙여 깨움·수면을 섞지 않는다

**Files:**
- Modify: `research/analysis/battery.py`
- Modify: `research/analysis/run.py`
- Modify: `research/analysis/plots.py`
- Test: `research/tests/test_battery.py`, `research/tests/test_plots.py`
- Docs: `docs/research/analysis-guide.md`

**Interfaces:**
- Consumes: meta.json `cpu.mode`(Task 8), meta 오류 문구 `fallback awake`(Task 6).
- Produces:
  - `battery.py`: `FALLBACK = "fallback awake"`, `AWAKE, SLEEP = "awake", "sleep"`, `regime(meta: dict) -> str`, `exclusion_reason`가 `fallback awake`도 돌려준다. `battery_run` 행에 `"regime"`(`"method"` 바로 뒤), 수면 체제면 `current_ma`가 None. `battery_summary`는 (method, regime)마다 행을 내고 열에 `"regime"`(`"method"` 바로 뒤)이 있으며, `net_mah_per_h`는 같은 체제의 기준 평균을 뺀다. `regime` 열이 없는 표는 awake로 본다.
  - `run.py`: `_BATTERY_COLS`에 `"regime"`(`"method"` 바로 뒤).
  - `plots.py`: `prefer_sleep(battery: pd.DataFrame) -> pd.DataFrame`. 배터리–오차 곡선은 수면 체제 행이 있으면 그것만, 배터리 막대는 체제가 둘이면 라벨에 ` · 수면`/` · 깨움`.

- [ ] **Step 1: 실패하는 시험 작성**

`research/tests/test_battery.py`:

(a) import 줄을 바꾼다:

```python
from analysis.battery import (battery_run, battery_summary, charge_rate, current_rate, exclusion_reason,
                              gps_seconds_from_batterystats, longest_unplugged, method_label, parse_duration_ms,
                              regime)
```

(b) 파일 끝에 추가:

```python
def test_regime_and_fallback_exclusion():
    assert regime({}) == "awake"                       # cpu가 없는 예전 세션은 깨움 체제였다
    assert regime({"cpu": None}) == "awake"
    assert regime({"cpu": {"mode": "sleep"}}) == "sleep"
    # 수면 체제에서 알람을 걸지 못해 깨움 체제로 돈 회차는 비교에서 뺀다
    assert exclusion_reason({"errors": [{"message": "fallback awake: 알람을 걸지 못해 …"}]}) == "fallback awake"
    assert exclusion_reason({"errors": [{"message": "missed alarm: 예약 …"}]}) is None


def test_battery_run_marks_regime_and_blanks_current_for_sleep(tmp_path):
    rows = [[T0 + k * H // 2, 3_700_000 - k * 3_700, -150, 88, 30, 0] for k in range(4)]
    policy = {"policyId": "hourly", "detectorId": "os"}
    sleep = make_session(tmp_path, "sl", battery=rows,
                         meta={"mode": "policy", "policy": policy, "cpu": {"mode": "sleep"}, "deviceModel": "X"})
    awake = make_session(tmp_path, "aw", battery=rows, meta={"mode": "policy", "policy": policy, "deviceModel": "X"})
    rs = battery_run(sleep, current_units={"X": "mA"})
    ra = battery_run(awake, current_units={"X": "mA"})
    assert (rs["regime"], ra["regime"]) == ("sleep", "awake")
    # 수면 체제의 current_ua는 깨어 있는 순간에만 읽혀 실제보다 크다 → 평균을 내지 않는다
    assert rs["current_ma"] is None and ra["current_ma"] == pytest.approx(150.0)
    assert rs["mah_per_h"] == pytest.approx(ra["mah_per_h"])
    assert list(rs)[:4] == ["session", "device", "method", "regime"]


def test_battery_summary_keeps_regimes_apart_with_baseline_per_regime():
    runs = pd.DataFrame({"method": ["hourly", "hourly", "a", "a"], "regime": ["awake", "sleep", "awake", "sleep"],
                         "excluded": [None] * 4, "mah_per_h": [100.0, 40.0, 150.0, 60.0], "aligned": [True] * 4,
                         "current_ma": [1.0, None, 1.0, None], "gps_s_app": [None] * 4})
    s = battery_summary(runs, baseline="hourly").set_index(["method", "regime"])
    assert len(s) == 4
    assert s.loc[("a", "awake"), "net_mah_per_h"] == pytest.approx(50.0)     # 같은 체제의 기준을 뺀다
    assert s.loc[("a", "sleep"), "net_mah_per_h"] == pytest.approx(20.0)
    assert pd.isna(s.loc[("a", "sleep"), "current_ma_mean"])
    assert list(battery_summary(runs).columns)[:2] == ["method", "regime"]
```

`research/tests/test_plots.py` 끝에 추가:

```python
def test_battery_plots_do_not_mix_regimes(tmp_path, monkeypatch):
    from analysis import plots
    summary = pd.DataFrame([
        {"method": "fixed_1m", "regime": "awake", "n": 3, "mah_per_h_mean": 180.0, "mah_per_h_std": 5.0},
        {"method": "fixed_1m", "regime": "sleep", "n": 2, "mah_per_h_mean": 90.0, "mah_per_h_std": 4.0},
    ])
    assert plots.prefer_sleep(summary)["mah_per_h_mean"].tolist() == [90.0]
    assert plots.prefer_sleep(summary[summary["regime"] == "awake"])["mah_per_h_mean"].tolist() == [180.0]
    assert plots.prefer_sleep(_tables()["battery_summary"])["mah_per_h_mean"].tolist() == [180.0]   # regime 없는 예전 표

    seen = {}
    import matplotlib.axes
    orig = matplotlib.axes.Axes.barh

    def spy(self, y, width, *a, **k):
        seen["labels"] = list(y)
        return orig(self, y, width, *a, **k)

    monkeypatch.setattr(matplotlib.axes.Axes, "barh", spy)
    assert plots.plot_battery(summary, tmp_path / "b.png") is not None
    assert seen["labels"] == ["fixed_1m · 수면", "fixed_1m · 깨움"]          # 시간당 mAh 오름차순
    assert plot_tradeoff(_path_rows(), tmp_path / "t.png", battery=summary) is not None
```

- [ ] **Step 2: 실패 확인**

Run(`research/`에서): `.\.venv\Scripts\python.exe -m pytest tests/test_battery.py tests/test_plots.py -q`
Expected: FAIL — `ImportError: cannot import name 'regime'`, `AttributeError: module 'analysis.plots' has no attribute 'prefer_sleep'`.

- [ ] **Step 3: 구현**

`research/analysis/battery.py`:

(a) `RESTARTED = "restarted by system"` 줄 뒤에 추가:

```python
# 수면 체제에서 알람을 걸지 못해 깨움 체제처럼 돈 회차(2026-11-20 수면 체제 설계 6장). 비교에서 뺀다.
FALLBACK = "fallback awake"
# 기록 체제(meta.json의 cpu.mode). 깨움은 기록 내내 wakelock, 수면은 정확 알람으로 필요할 때만 깬다.
AWAKE, SLEEP = "awake", "sleep"
```

(b) `exclusion_reason` 전체를 바꾸고, 그 위에 `regime`을 넣는다:

```python
def regime(meta: dict) -> str:
    """기록 체제(2026-11-20 수면 체제 설계 7장): meta.json의 cpu.mode. cpu가 없는 예전 세션은 깨움(awake)이다."""
    return str((meta.get("cpu") or {}).get("mode") or AWAKE)


def exclusion_reason(meta: dict) -> str | None:
    """비교에서 뺄 회차의 이유. 시스템이 기록 서비스를 다시 띄운 회차는 정책이 처음부터 다시 돌고
    (battery-experiment-guide 5절), 수면 체제에서 알람을 걸지 못한 회차는 깨움 체제로 돌았다(fallback awake)."""
    for e in meta.get("errors") or []:
        message = str(e.get("message", ""))
        for reason in (RESTARTED, FALLBACK):
            if reason in message:
                return reason
    return None
```

(c) `battery_run`에서 `row = {...}`부터 `row.update({"hours": ...})`까지를 다음으로 바꾼다:

```python
    row = {"session": meta.get("sessionId", session_dir.name), "device": device,
           "method": method_label(policy.get("policyId", meta.get("mode", "?")), policy.get("detectorId"),
                                  policy.get("policyParams")),
           "regime": regime(meta), "excluded": exclusion_reason(meta), "until_ms": until_ms}
    rate = charge_rate(run, align_steps)
    # 수면 체제의 current_ua는 CPU가 깨어 있는 순간에만 읽혀 실제보다 크게 나온다(설계 2026-11-20 7장). 평균을 내지 않는다.
    current = current_rate(run, unit) if row["regime"] == AWAKE else None
    row.update({"hours": rate["hours"], "mah_used": rate["mah_used"], "mah_per_h": rate["mah_per_h"],
                "aligned": rate["aligned"], "current_ma": current})
```

(d) `battery_summary` 전체를 바꾼다:

```python
def battery_summary(runs: pd.DataFrame, baseline: str | None = None, day: dict | None = None) -> pd.DataFrame:
    """방식·체제마다 평균 ± 표준편차(표본, ddof=1)와 부트스트랩 95% 구간. 제외된 회차와 값이 없는 회차는 빼고 센다.

    깨움(awake)·수면(sleep) 체제는 고정 소모가 달라 한 평균에 섞지 않는다(2026-11-20 수면 체제 설계 7장). regime 열이
    없는 표(예전 결과)는 모두 깨움으로 본다.
    n_aligned는 n회차 중 전하량 계단에 맞춰 잰(aligned) 회차 수다. n보다 작으면 일부는 처음~끝 행으로 쟀다는 뜻이다.
    baseline(GPS를 거의 안 쓰는 기준 방식, 예: hourly)이 있으면 net_mah_per_h = 평균 − 같은 체제의 기준 평균(앱 고정
    소모를 뺀 위치 수집 몫)을 낸다. day = {moving_h, still_h}가 있으면 이동·체류 소모로 하루 예상 소모(day_mah)를 낸다.
    """
    cols = ["method", "regime", "n", "n_aligned", "mah_per_h_mean", "mah_per_h_std", "mah_per_h_lo", "mah_per_h_hi",
            "net_mah_per_h", "still_n", "still_mah_per_h_mean", "day_mah", "current_ma_mean", "gps_s_app_mean"]
    if runs.empty:
        return pd.DataFrame(columns=cols)
    ok = runs[runs["excluded"].isna() & runs["mah_per_h"].notna()].copy()
    ok["regime"] = ok["regime"].fillna(AWAKE) if "regime" in ok else AWAKE
    base_means = {}
    if baseline:
        for reg, g in ok[ok["method"] == baseline].groupby("regime"):
            base_means[reg] = float(g["mah_per_h"].mean())
    rows = []
    for (method, reg), g in ok.groupby(["method", "regime"], sort=True):
        v = g["mah_per_h"].to_numpy(float)
        lo, hi = _mean_ci(v)
        still = pd.to_numeric(g["still_mah_per_h"], errors="coerce").dropna() if "still_mah_per_h" in g \
            else pd.Series(dtype=float)
        still_mean = float(still.mean()) if len(still) else None
        day_mah = None
        if day and still_mean is not None:
            day_mah = float(v.mean() * float(day.get("moving_h", 0)) + still_mean * float(day.get("still_h", 0)))
        base_mean = base_means.get(reg)
        rows.append({"method": method, "regime": reg, "n": len(g),
                     "n_aligned": int(g["aligned"].fillna(False).astype(bool).sum()) if "aligned" in g else 0,
                     "mah_per_h_mean": float(v.mean()),
                     "mah_per_h_std": g["mah_per_h"].std(ddof=1) if len(g) > 1 else None,
                     "mah_per_h_lo": lo, "mah_per_h_hi": hi,
                     "net_mah_per_h": float(v.mean()) - base_mean if base_mean is not None else None,
                     "still_n": int(len(still)), "still_mah_per_h_mean": still_mean, "day_mah": day_mah,
                     "current_ma_mean": g["current_ma"].mean(),
                     "gps_s_app_mean": g["gps_s_app"].mean() if g["gps_s_app"].notna().any() else None})
    return pd.DataFrame(rows, columns=cols)
```

`research/analysis/run.py`의 `_BATTERY_COLS`를 바꾼다:

```python
_BATTERY_COLS = ["session", "device", "method", "regime", "excluded", "until_ms", "hours", "mah_used", "mah_per_h",
                 "aligned", "current_ma", "still_hours", "still_mah_per_h", "gps_s_total", "gps_s_app",
                 "gps_on_s_est", "use"]
```

`research/analysis/plots.py`:

(a) `pick_method` 정의 바로 위에 추가:

```python
def prefer_sleep(battery: pd.DataFrame) -> pd.DataFrame:
    """배터리 요약에서 한 체제만 고른다(2026-11-20 수면 체제 설계: 깨움·수면을 섞지 않는다). 수면 체제 행이 있으면
    그것만, 없으면(예전 표·깨움 회차뿐) 그대로 쓴다."""
    if "regime" not in battery or not (battery["regime"] == "sleep").any():
        return battery
    return battery[battery["regime"] == "sleep"]
```

(b) `plot_tradeoff`의 `if battery is not None:` 블록을 다음으로 바꾼다:

```python
    if battery is not None:
        if battery.empty:
            return None
        chosen = prefer_sleep(battery)
        g = g.merge(chosen.rename(columns={"method": "run"}), on="run")
        g["x"] = g["mah_per_h_mean"]
        sleep = "regime" in chosen and (chosen["regime"] == "sleep").any()
        xlabel = "시간당 mAh (실기기, 수면 체제)" if sleep else "시간당 mAh (실기기)"
```

(c) `plot_battery` 함수 전체를 바꾼다:

```python
def plot_battery(summary: pd.DataFrame, out: Path):
    """2. 방식별 시간당 mAh(평균 ± 표준편차, 실기기). 체제(깨움·수면)가 둘이면 막대 이름에 체제를 붙인다."""
    if summary.empty:
        return None
    s = summary.sort_values("mah_per_h_mean")
    labels = list(s["method"])
    if "regime" in s and s["regime"].nunique() > 1:
        # 두 체제의 같은 방식을 한 막대로 보이지 않게 이름에 체제를 붙인다
        labels = [f"{m} · {'수면' if r == 'sleep' else '깨움'}" for m, r in zip(s["method"], s["regime"])]
    fig, ax = plt.subplots(figsize=(8, 0.5 * len(s) + 1.5))
    std = pd.to_numeric(s["mah_per_h_std"], errors="coerce").fillna(0)
    ax.barh(labels, s["mah_per_h_mean"], xerr=std, color=SERIES[0], height=0.6,
            error_kw={"ecolor": INK, "elinewidth": 1, "capsize": 3})
    for y, (v, n) in enumerate(zip(s["mah_per_h_mean"], s["n"])):
        ax.annotate(f"{v:.0f} (n={n})", (v, y), textcoords="offset points", xytext=(6, -3), fontsize=8, color=INK)
    ax.set_xlabel("시간당 mAh")
    ax.grid(axis="y", visible=False)
    ax.set_title("방식별 배터리 소모", loc="left")
    return _save(fig, out)
```

- [ ] **Step 4: 통과 확인**

Run(`research/`에서): `.\.venv\Scripts\python.exe -m pytest -q`
Expected: 모두 통과(기존 `test_run.py`의 고정 머리줄 시험 포함).

- [ ] **Step 5: 분석 안내서**

`docs/research/analysis-guide.md`:
(a) `battery_runs.csv` 행: `배터리 회차마다: 방식, 제외 사유,`를 `배터리 회차마다: 방식, 체제(\`regime\`: meta.json의 \`cpu.mode\`, 없으면 \`awake\`), 제외 사유,`로, `전류 평균(mA),`를 `전류 평균(mA, 수면 체제는 비움),`로 바꾼다.
(b) `battery_summary.csv` 행: `방식마다 n,`을 `방식·체제마다 n,`으로, `기준 방식(\`battery.baseline\`) 평균을 뺀 값(\`net_mah_per_h\`)`을 `기준 방식(\`battery.baseline\`)의 같은 체제 평균을 뺀 값(\`net_mah_per_h\`)`으로 바꾼다.
(c) 6장 **배터리** 항목의 `\`meta.json\` errors에 \`restarted by system\`이 있는 회차는 평균에서 뺀다.`를 다음으로 바꾼다: `\`meta.json\` errors에 \`restarted by system\` 또는 \`fallback awake\`(수면 체제에서 알람을 걸지 못해 깨움 체제로 돈 회차)가 있는 회차는 평균에서 뺀다. 깨움(\`awake\`)·수면(\`sleep\`) 체제는 고정 소모가 달라 요약을 따로 내고, 그림 1(mAh판)·2는 둘을 섞지 않는다(곡선은 수면 체제가 있으면 그것만).`

- [ ] **Step 6: 커밋**

```powershell
git add research/analysis/battery.py research/analysis/run.py research/analysis/plots.py research/tests/test_battery.py research/tests/test_plots.py docs/research/analysis-guide.md
git commit -m "research: 배터리 회차에 체제(regime)를 붙여 깨움·수면을 섞지 않는다 — 체제별 요약·기준 빼기, 수면 체제 전류 평균 비움, fallback awake 회차 제외"
git log -1 --format=%B
```

---

### Task 10: research — CPU 가동 비율(gps_check `running`)과 재생 격자 옵션(`os_grid_ms`)

**Files:**
- Modify(전체 교체): `research/analysis/gps_check.py`
- Modify: `research/analysis/replay.py`, `research/analysis/config.py`, `research/experiments.yaml`
- Test: `research/tests/test_gps_check.py`, `research/tests/test_replay.py`, `research/tests/test_config.py`
- Docs: `docs/research/analysis-guide.md`

**Interfaces:**
- Consumes: Task 1의 CLI `--os-grid-ms`. Task 9의 `analysis.battery.regime`.
- Produces:
  - `gps_check.py`: `TOGGLES = ("gps", "screen", "running")`, `count_on(events, key, start, end) -> int | None`([start, end)의 `+key` 횟수), `check_run` 행에 `regime`, `running_s`, `running_share`, `running_ups`. 출력 줄에 `CPU 가동 N% (+running K회, 시간당 R회)`.
  - `RunSpec(..., os_grid_ms: int = 0)` — 0이 아니면 라벨에 ` grid=5s`, 키에 `-g5000`, `replay_args`에 `--os-grid-ms 5000`.
  - `expand_runs`가 runs 항목의 `os_grid_ms`(값 또는 목록)를 펼친다.
  - experiments.yaml에 `step_budget`·`os`·`e_m=50`·`os_grid_ms: 5000` 한 줄.

- [ ] **Step 1: 실패하는 시험 작성**

`research/tests/test_gps_check.py`:

(a) import 줄을 `from analysis.gps_check import check_run, count_on, on_seconds, parse_history`로 바꾼다.

(b) `test_parse_history_reads_only_the_history_block`의 첫 assert를 바꾼다(14:00 줄의 `+running`이 이제 잡힌다):

```python
    assert [(e[1], e[2]) for e in events] == [("", None), ("running", True), ("screen", False), ("gps", True),
                                              ("screen", True), ("screen", False), ("gps", False), ("gps", True),
                                              ("", None)]
```

(c) 파일 끝에 추가:

```python
DUMP_SLEEP = """Battery History [Format: 2] (1% used):
  11-21 10:00:00.000 100 status=discharging +running -screen
  11-21 10:00:10.000 100 -running
  11-21 10:00:30.000 100 +running
  11-21 10:00:31.000 100 -running
  11-21 10:01:00.000 100 +running
  11-21 10:01:01.000 099 -running
  11-21 10:02:00.000 099 +running
"""


def test_running_share_and_wakeups(tmp_path):
    events = parse_history(DUMP_SLEEP.splitlines(), 2026)
    start, end = datetime(2026, 11, 21, 10, 0), datetime(2026, 11, 21, 10, 2)
    assert on_seconds(events, "running", start, end) == 12
    assert count_on(events, "running", start, end) == 3          # 10:00:00·10:00:30·10:01:00(끝 시각 10:02는 빼고)
    assert count_on(events, "running", datetime(2026, 11, 21, 9, 0), end) is None   # 기록 앞 구간은 모른다

    d = tmp_path / "s"
    d.mkdir()
    (d / "meta.json").write_text(json.dumps({"startedAt": "2026-11-21T01:00:00Z", "endedAt": "2026-11-21T01:02:00Z",
                                             "policy": {"policyId": "hourly"}, "cpu": {"mode": "sleep"}}),
                                 encoding="utf-8")
    r = check_run(d, events, None, 9)
    assert r["regime"] == "sleep" and r["running_s"] == 12 and r["running_ups"] == 3
    assert abs(r["running_share"] - 12 / 120) < 1e-9
    assert r["sys_gps_s"] == 0
```

`research/tests/test_replay.py` 끝에 추가:

```python
def test_os_grid_label_key_and_args():
    s = RunSpec("step_budget", "os", params=(("e_m", "50"),), os_grid_ms=5000)
    assert s.label == "step_budget[os] e_m=50 grid=5s"
    assert s.key == "step_budget-os-e_m=50-ttff0-g5000"
    assert replay_args(Path("S"), s, Path("O"))[-2:] == ["--os-grid-ms", "5000"]
    assert "--os-grid-ms" not in replay_args(Path("S"), RunSpec("step_budget"), Path("O"))
```

`research/tests/test_config.py`:

(a) 파일 끝에 추가:

```python
def test_expand_runs_os_grid():
    runs = expand_runs([{"policy": "step_budget", "detector": "os", "params": {"e_m": 50},
                         "os_grid_ms": [0, 5000]}], default_ttff=0)
    assert [r.os_grid_ms for r in runs] == [0, 5000]
    assert expand_runs([{"policy": "fixed_1m"}], default_ttff=0)[0].os_grid_ms == 0
```

(b) `test_repo_config_files_load`의 마지막 assert 뒤에 추가:

```python
    assert any(r.policy == "step_budget" and r.detector == "os" and r.os_grid_ms == 5000 for r in exp.runs)
```

- [ ] **Step 2: 실패 확인**

Run(`research/`에서): `.\.venv\Scripts\python.exe -m pytest tests/test_gps_check.py tests/test_replay.py tests/test_config.py -q`
Expected: FAIL — `ImportError: cannot import name 'count_on'`, `TypeError: RunSpec.__init__() got an unexpected keyword argument 'os_grid_ms'`.

- [ ] **Step 3: 구현**

`research/analysis/gps_check.py`(전체 교체):

```python
"""배터리 회차 검증: 기록하는 동안 시스템 GPS가 실제로 얼마나 켜져 있었나, CPU가 얼마나 깨어 있었나(batterystats 기록으로).

앱이 세는 GPS 켜짐(summary.json의 gps_on_s)은 앱이 요청한 시간이다. 다른 요청(앱이 앞서 열고 해제하지 못한 위치 요청 등)이
GPS를 켜 두면 앱 숫자로는 보이지 않는다. 2026-11-19에 정책 실행 회차 내내 GPS가 켜져 있던 것을 이 방법으로 찾았다
(packages/geolocator_android/PATCHED.md). 회차를 비교에 쓰기 전에 한 번씩 돌린다.

CPU 가동(running)은 수면 체제(2026-11-20 설계)가 CPU를 재웠다는 1차 증거다. 깨움 체제 회차는 기록 내내 wakelock을 잡아
거의 100%이고, 수면 체제 회차는 무기록과 비슷해야 한다. +running 횟수는 CPU가 깬 횟수(알람 등)다.

    adb shell dumpsys batterystats > data/batterystats-YYYYMMDD.txt     # 그날 저녁, 다음 완충 전에
    .venv/Scripts/python -m analysis.gps_check data/batterystats-YYYYMMDD.txt

삼성 폰은 100% 충전 뒤 충전기를 뽑을 때 기록을 지우므로 그날 회차는 그날(다음 완충 전) 덤프에만 남는다.
기록 시각은 폰의 현지 시각이고 연도가 없다. 세션 시각(UTC)을 --utc-offset(기본 +9시간) 만큼 옮겨 맞춘다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .battery import regime
from .config import load_sessions

_LINE = re.compile(r"^\s+(\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}) \d+ (.*)$")
TOGGLES = ("gps", "screen", "running")


def parse_history(lines, year: int) -> list[tuple[datetime, str, bool | None]]:
    """'Battery History'의 +gps/-gps·+screen/-screen·+running/-running 바뀜을 (현지 시각, 이름, 켜짐)으로 돌려준다.

    기록이 어디까지 덮는지 알 수 있게 첫 줄과 마지막 줄 시각을 ("", None) 항목으로 앞뒤에 넣는다."""
    events, inside, first, last = [], False, None, None
    for line in lines:
        if line.lstrip("\ufeff").startswith("Battery History"):
            inside = True
            continue
        if not inside:
            continue
        if line.startswith(("Per-PID", "Daily stats")):
            break
        m = _LINE.match(line)
        if not m:
            continue
        t = datetime.strptime(f"{year}-{m.group(1)}", "%Y-%m-%d %H:%M:%S.%f")
        first = first or t
        last = t
        for tok in m.group(2).split():
            if tok[:1] in "+-" and tok[1:] in TOGGLES:
                events.append((t, tok[1:], tok[0] == "+"))
    if first is None:
        return []
    return [(first, "", None), *events, (last, "", None)]


def _covers(events, start: datetime, end: datetime) -> bool:
    return bool(events) and events[0][0] <= start and events[-1][0] >= end


def on_seconds(events, key: str, start: datetime, end: datetime) -> float | None:
    """[start, end) 동안 key가 켜져 있던 초. 기록이 구간을 다 덮지 못하면(덤프 전후) 알 수 없어 None."""
    own = [(t, on) for t, k, on in events if k == key]
    if not _covers(events, start, end):
        return None
    state = False
    for t, on in own:
        if t <= start:
            state = on
    total, last = 0.0, start
    for t, on in own:
        if t <= start or t >= end:
            continue
        if state:
            total += (t - last).total_seconds()
        state, last = on, t
    if state:
        total += (end - last).total_seconds()
    return total


def count_on(events, key: str, start: datetime, end: datetime) -> int | None:
    """[start, end) 동안 key가 켜진(+) 횟수 — running이면 CPU가 깬 횟수다. 기록이 구간을 다 덮지 못하면 None."""
    if not _covers(events, start, end):
        return None
    return sum(1 for t, k, on in events if k == key and on and start <= t < end)


def check_run(session_dir: Path, events, until_ms: int | None, utc_offset_h: float) -> dict:
    meta = json.loads((session_dir / "meta.json").read_text(encoding="utf-8"))
    shift = timedelta(hours=utc_offset_h)

    def local(iso: str) -> datetime:
        return (datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc) + shift).replace(tzinfo=None)

    start = local(meta["startedAt"])
    end = local(meta["endedAt"]) if meta.get("endedAt") else None
    if until_ms is not None:
        cut = (datetime.fromtimestamp(until_ms / 1000, timezone.utc) + shift).replace(tzinfo=None)
        end = cut if end is None else min(end, cut)
    row = {"session": session_dir.name, "policy": (meta.get("policy") or {}).get("policyId"), "regime": regime(meta),
           "start": start, "end": end, "sys_gps_s": None, "sys_gps_share": None, "screen_s": None,
           "running_s": None, "running_share": None, "running_ups": None, "app_gps_s": None}
    if end is None or end <= start:
        return row
    span = (end - start).total_seconds()
    gps = on_seconds(events, "gps", start, end)
    running = on_seconds(events, "running", start, end)
    row.update(sys_gps_s=gps, sys_gps_share=None if gps is None else gps / span,
               screen_s=on_seconds(events, "screen", start, end),
               running_s=running, running_share=None if running is None else running / span,
               running_ups=count_on(events, "running", start, end))
    summary = session_dir / "summary.json"
    if summary.exists() and until_ms is None:
        row["app_gps_s"] = json.loads(summary.read_text(encoding="utf-8")).get("gps_on_s")
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m analysis.gps_check", description=__doc__.splitlines()[0])
    ap.add_argument("dump", help="adb shell dumpsys batterystats 출력 파일")
    ap.add_argument("--sessions", default="sessions.yaml")
    ap.add_argument("--data-dir", default="data/sessions")
    ap.add_argument("--year", type=int, default=datetime.now().year)
    ap.add_argument("--utc-offset", type=float, default=9.0, help="폰 현지 시각과 UTC의 차이(시간)")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    lines = Path(args.dump).read_text(encoding="utf-8-sig", errors="replace").splitlines()
    events = parse_history(lines, args.year)
    if not events:
        print("Battery History에서 GPS·화면·CPU 기록을 찾지 못했습니다.")
        return 1
    print(f"기록 범위: {events[0][0]:%m-%d %H:%M} ~ {events[-1][0]:%m-%d %H:%M}")
    for s in load_sessions(Path(args.sessions)):
        if s["use"] != "battery":
            continue
        sdir = Path(args.data_dir) / s["id"]
        if not (sdir / "meta.json").exists():
            continue
        r = check_run(sdir, events, s.get("until_ms"), args.utc_offset)
        if r["sys_gps_share"] is None:
            continue
        app = "" if r["app_gps_s"] is None else f", 앱이 센 GPS {r['app_gps_s']:.0f}초"
        cpu = ""
        if r["running_share"] is not None:
            hours = (r["end"] - r["start"]).total_seconds() / 3600
            cpu = (f", CPU 가동 {r['running_share']:.0%} (+running {r['running_ups']}회, "
                   f"시간당 {r['running_ups'] / hours:.0f}회)")
        print(f"{r['session']} {r['policy']}[{r['regime']}]: 시스템 GPS {r['sys_gps_share']:.0%} "
              f"({r['sys_gps_s']:.0f}초){app}, 화면 {r['screen_s'] or 0:.0f}초{cpu}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

`research/analysis/replay.py`:

(a) `RunSpec`의 docstring과 필드에 추가 — 클래스 첫 줄 docstring을 다음으로 바꾸고, `stay_params: tuple = ()` 뒤에 필드를 넣는다:

```python
    """재생 한 번의 설정. params·detector_params·stay_params는 (이름, 값) 튜플을 이름순으로 둔다(해시·비교용).
    os_grid_ms가 0이 아니면 OS 걸음과 감지기 시계를 그 격자 시각에만 넘긴다(수면 체제 D와 같은 조건, --os-grid-ms)."""
```

```python
    os_grid_ms: int = 0
```

(b) `label`의 `return text` 바로 위에 넣는다:

```python
        if self.os_grid_ms:
            text += f" grid={self.os_grid_ms / 1000:g}s"
```

(c) `key`의 `parts += [f"s.{k}={v}" for k, v in self.stay_params]` 바로 뒤에 넣는다:

```python
        if self.os_grid_ms:
            parts.append(f"g{self.os_grid_ms}")
```

(d) `replay_args`의 `return args` 바로 위에 넣는다:

```python
    if spec.os_grid_ms:
        args += ["--os-grid-ms", str(spec.os_grid_ms)]
```

`research/analysis/config.py`의 `expand_runs` 전체를 바꾼다:

```python
def expand_runs(runs: list[dict], default_ttff) -> list[RunSpec]:
    """runs 항목마다 detector·params·detector_params·stay_params·ttff·os_grid_ms의 목록을 모두 곱해 재생 설정을 만든다."""
    out: list[RunSpec] = []
    for r in runs:
        for det, p, dp, sp, ttff, grid in itertools.product(
                _as_list(r.get("detector", "os")), _grid(r.get("params")), _grid(r.get("detector_params")),
                _grid(r.get("stay_params")), _as_list(r.get("ttff", default_ttff)),
                _as_list(r.get("os_grid_ms", 0))):
            spec = RunSpec(r["policy"], det or "os", p, dp, float(ttff or 0), sp, int(grid or 0))
            if spec not in out:
                out.append(spec)
    return out
```

`research/experiments.yaml`의 보폭 민감도 항목(`params: {e_m: 50, stride_m: [0.6, 0.9]}`) 바로 뒤에 넣는다:

```yaml
  # 수면 체제 D와 같은 조건: OS 걸음과 감지기 시계를 5초 격자에만 넘긴다(2026-11-20 수면 체제 설계 5장).
  # 라벨에 ' grid=5s'가 붙어 곡선(본 실험)에는 안 들어가고 path_metrics.csv에서 실기기 D와 견준다
  - policy: step_budget
    detector: os
    params: {e_m: 50}
    os_grid_ms: 5000
```

- [ ] **Step 4: 통과 확인**

Run(`research/`에서): `.\.venv\Scripts\python.exe -m pytest -q`
Expected: 모두 통과.

- [ ] **Step 5: 분석 안내서**

`docs/research/analysis-guide.md` 7장의 배터리–오차 곡선 항목 끝(`머문 곳 F1(3번 그림)도 본 실험 재생만 그린다.` 뒤)에 문장을 더한다: ` 라벨에 \`grid=5s\`가 붙은 재생(\`os_grid_ms: 5000\`)은 수면 체제 D와 같은 조건(OS 걸음을 5초 격자에만 넘김, 설계 2026-11-20 5장)이라 곡선에 넣지 않고 \`path_metrics.csv\`에서 실기기 D와 견준다.`
그리고 같은 7장 끝에 항목을 더한다: `- 배터리 회차 검사(\`python -m analysis.gps_check <batterystats 덤프>\`)는 회차마다 시스템 GPS 켜짐과 CPU 가동 비율(\`running\`)·\`+running\` 횟수(CPU가 깬 횟수)를 낸다. 수면 체제 회차의 CPU 가동은 무기록과 비슷해야 한다.`

- [ ] **Step 6: 커밋**

```powershell
git add research/analysis/gps_check.py research/analysis/replay.py research/analysis/config.py research/experiments.yaml research/tests/test_gps_check.py research/tests/test_replay.py research/tests/test_config.py docs/research/analysis-guide.md
git commit -m "research: gps_check에 CPU 가동 비율·+running 횟수, 재생 격자 옵션(os_grid_ms)으로 수면 체제 D와 같은 조건의 재생"
git log -1 --format=%B
```

---

### Task 11: 문서·전체 확인·profile APK

**Files:**
- Create: `docs/research/cpu-sleep-check.md`
- Modify: `docs/research/collection-plan.md`
- Modify: `docs/superpowers/specs/2026-11-07-footstep-research-implementation-design.md`

**Interfaces:**
- Consumes: Task 1~10 전부(이름·파일·오류 문구).
- Produces: 실기기 점검 절차(Task 12가 따른다)와 개선판 profile APK `C:\tfbuild\app\build\app\outputs\flutter-apk\app-profile.apk`.

- [ ] **Step 1: 연구 설계 문서에 가리키는 줄**

`docs/superpowers/specs/2026-11-07-footstep-research-implementation-design.md`:

(a) 4-1의 `- 기록 중에는 부분 wake lock을 유지한다. 모든 모드와 정책이 같은 조건에서 돌게 하기 위해서다(10장 위험 3).` 줄 바로 뒤에 넣는다:

```markdown
- **2026-11-20 개선(수면 체제):** 정책 실행 모드 중 가속도를 쓰지 않는 기록(A·B·C·D[os]·E)은 wakelock 없이 정확 알람과 짧은 wakelock으로 필요할 때만 깬다. 정답 기록·가속도 감지기 정책·여행 기록은 위처럼 깨움 체제다 → `2026-11-20-cpu-sleep-recording-design.md`.
```

(b) 5-5의 `- 화면이 꺼지면 타이머가 늦게 깰 수 있다. 예약 시각과 실제 깬 시각을 함께 로그에 남겨 지연을 보고한다.` 줄 바로 뒤에 넣는다:

```markdown
- 수면 체제(2026-11-20)에서는 `WakeAt`·위치 요청 감시가 정확 알람(`AlarmWakeScheduler`)으로, 단발 측위 대기는 `footstep:fix` wakelock(`HoldingLocationPort`)으로, OS 걸음은 pedometer 대신 네이티브 걸음 센서 FIFO(5초마다 비움)로 바뀐다. 실행기·정책 코드는 그대로다 → `2026-11-20-cpu-sleep-recording-design.md` 4장.
```

(c) 10장 표의 위험 3 행을 다음으로 바꾼다:

```markdown
| 3 | 화면이 꺼지면 타이머가 늦게 깬다 | 모든 방식을 부분 wake lock 조건에서 측정, 예약·실제 깬 시각 로그로 지연 보고, 보고서 한계에 명시. 2026-11-20부터 가속도를 쓰지 않는 정책 실행 모드는 정확 알람으로 깨는 수면 체제로 잰다(`2026-11-20-cpu-sleep-recording-design.md`) — 깨움 체제 회차와 섞지 않고 '개선 전/후'로만 견준다 |
```

- [ ] **Step 2: 수집 계획**

`docs/research/collection-plan.md`:

(a) `- 다 하면 B 4·C 3·D 4·A 3회(A는 기존 2회 포함). 집 기준 측정은 주말 11/21~22에 E 3회·무기록 1회.`를 `- 다 하면 B 4·C 3·D 4·A 3회(A는 기존 2회 포함). 집 기준 측정(E·무기록)은 아래 2026-11-20 주말 검증으로 바뀌었다.`로 바꾼다.

(b) 회차 검사 항목의 `회차마다 시스템 GPS가 켜진 비율을 본다.`를 `회차마다 시스템 GPS가 켜진 비율과 CPU 가동 비율을 본다.`로 바꾼다.

(c) `**통제 조건 (매회 같게)**` 줄 바로 위에(빈 줄을 두고) 넣는다:

```markdown
**2026-11-20 바꾼 일정 — 수면 체제:** 기록 서비스가 세션 내내 타임아웃 없는 wakelock(`ForegroundService:WakeLock`)을 잡아 CPU가 한 번도 잠들지 않았다(11/19 A 회차 batterystats에 `-running`이 없다). 그 고정 소모(측위가 거의 없어도 100~200 mA)가 정책 차이를 덮는다. 가속도를 쓰지 않는 정책 실행 모드(A·B·C·D[os]·E)를 정확 알람과 짧은 wakelock으로 필요할 때만 깨는 **수면 체제**로 고쳤다(설계 `docs/superpowers/specs/2026-11-20-cpu-sleep-recording-design.md`, 점검 `docs/research/cpu-sleep-check.md`).
- 11/17~20 회차는 '개선 전(깨움 체제)' 자료로 따로 둔다. 분석은 meta.json의 `cpu.mode`(없으면 깨움)로 체제를 나눠 한 평균에 섞지 않는다(`battery_runs.csv`의 `regime`).
- 주말(11/21~22) 집 검증(`cpu-sleep-check.md`):
  1. 개선판을 설치하기 **전에** 지금 빌드로 E(`hourly`, 깨움) 1시간·무기록 1시간(개선 전 기준)
  2. 개선판(profile APK)을 `adb install -r`로 설치
  3. 무기록 1시간, E(수면) 2시간, Doze 강제 20분, D[os] 정지 1.5시간(5초 깨우기 비용), 걷기 15분(예산 측위·걸음 지연), B 30분(알람 정확도)
- 통과하면 **11/23부터 통학 회차를 모두 수면 체제 빌드로** 잰다(위 표의 순서 그대로). E·무기록 기준이 더 필요하면 저녁에 집에서 잰다. 검증에 실패하면 지금 빌드로 원래 일정대로 간다.
```

- [ ] **Step 3: 실기기 점검 절차(새 문서)**

`docs/research/cpu-sleep-check.md`:

````markdown
# 수면 체제 실기기 점검 (2026-11-21~22, 집)

정책 실행 모드의 수면 체제(설계 `docs/superpowers/specs/2026-11-20-cpu-sleep-recording-design.md`, 계획
`docs/superpowers/plans/2026-11-20-cpu-sleep-recording.md`)가 폰에서 설계대로 CPU를 재우는지 본다. 통과하면 11/23부터
통학 배터리 회차를 이 빌드로 잰다(`collection-plan.md`).

## 0. 준비

- 개선판 APK: `C:\tfbuild\app\build\app\outputs\flutter-apk\app-profile.apk`(계획 Task 11에서 빌드).
- 폰에는 `adb install -r <apk>`로만 설치한다. `flutter install`은 앱 데이터(세션·로그인·권한)를 지운다. 설치 전에 폰의 세션을 PC로 옮긴다.
- 실험 화면 → 권한에서 배터리 최적화 제외를 허용하고, 설정 → 애플리케이션 → travel_footsteps → 배터리가 **제한 없음**인지 본다. 절전 앱·사용하지 않는 앱 목록에 없어야 한다.
- 진행 중인 여행이 없어야 한다(WorkManager 1시간 체크인 측위가 끼어든다).
- 통제 조건은 `collection-plan.md`와 같다: 블루투스 끔, Wi-Fi 켬(고정), 다른 앱 종료, 충전기 분리, 시작 배터리 80~90%, 측정 중 화면 끔.
- 명령은 PowerShell에서 실행한다(Git Bash면 `/sdcard` 경로가 바뀌므로 앞에 `MSYS_NO_PATHCONV=1`을 붙인다). 덤프는 `research/data/`에 둔다(커밋하지 않는다).

## 1. 회차마다

시작 전:

```powershell
adb shell am force-stop com.travelfootsteps.app     # 남은 리스너·요청 정리
adb shell dumpsys deviceidle whitelist              # com.travelfootsteps.app 줄이 있어야 한다(배터리 최적화 제외)
adb shell dumpsys batterystats --reset
```

앱을 열어 실험 화면 → 정책 실행 → 방식 고르기 → [기록 시작] → 알림이 남아 있는지 보고 화면을 끈다.

- 시작하자마자 알림이 사라지면 시작 전 점검에 걸린 것이다. 세션 폴더 `meta.json`의 errors에서 `start failed: 수면 체제 시작 전 점검 실패: …`를 보고 고친 뒤 다시 한다.

도중(화면을 켜지 않고 PC에서):

```powershell
adb shell dumpsys power | Select-String "footstep|ForegroundService"                 # 잡고 있는 wakelock
adb shell dumpsys alarm | Select-String -Context 0,3 "com.travelfootsteps.WAKE"      # 다음 알람
```

끝나면 [기록 종료] 뒤:

```powershell
adb shell dumpsys sensorservice > research\data\sensorservice-YYYYMMDD-HHMM.txt   # 걸음 센서 wakeUp·FIFO, 종료 뒤 등록이 남지 않았는지
adb shell dumpsys alarm > research\data\alarm-YYYYMMDD-HHMM.txt                   # 남은 알람, 깨운 횟수
adb shell dumpsys power > research\data\power-YYYYMMDD-HHMM.txt                   # 남은 wakelock
adb shell dumpsys batterystats > research\data\batterystats-YYYYMMDD.txt
```

세션 폴더를 꺼내(`battery-experiment-guide.md` 3장) `research/data/sessions/`에 둔다.

## 2. 볼 것과 통과 기준

| 무엇 | 어디서 | 통과 |
|---|---|---|
| 기록 서비스 wakelock | 도중의 `dumpsys power`, batterystats의 앱 uid wakelock 목록 | 수면 체제 회차에 `ForegroundService:WakeLock`이 **없다** |
| footstep wakelock | batterystats의 `footstep:wake`·`footstep:fix`·`footstep:short` 시간 합 | `wakes.csv`의 `held_ms` 합 + 측위 대기 시간(`summary.json`의 `gps_on_s`)과 비슷하다 |
| 알람 깨움 | batterystats의 `*walarm*:com.travelfootsteps.WAKE` 횟수, `wakes.csv` 행 수 | E는 약 120/h, D(os)는 약 720/h |
| CPU 가동 | `.venv/Scripts/python -m analysis.gps_check <batterystats 덤프>`의 CPU 가동 비율·+running 횟수 | E(수면)의 CPU 가동 비율과 mAh/h가 무기록과 비슷하다 |
| 알람 정확도 | `wakes.csv`·`wakeups.csv`의 `delay_ms`, meta.json의 `late alarm` | 대부분 수십 ms, 2초 넘는 것이 드물다 |
| 걸음 지연(D) | `wakes.csv`의 `oldest_step_lag_ms` | 걷는 동안 대체로 5초 + flush 안쪽 |
| 종료 뒤 정리 | 종료 뒤 `dumpsys sensorservice`(우리 앱의 걸음 센서 등록), `dumpsys alarm`(`com.travelfootsteps.WAKE`), `dumpsys power`(`footstep:`) | 셋 다 남아 있지 않다 |
| 오류 | meta.json errors | `fallback awake`·`missed alarm`이 없다(`fallback awake` 회차는 분석이 뺀다) |
| 체제 | meta.json `cpu` | 수면 체제 회차는 `mode: sleep`, `exact_alarm`·`battery_opt_exempt`가 true |

## 3. 주말 일정

1. **개선 전 기준(지금 빌드, 개선판을 설치하기 전에):** E(`hourly`, 깨움) 1시간, 무기록 1시간.
2. 개선판 설치(`adb install -r`).
3. **개선판:**

| 회차 | 길이 | 보는 것 |
|---|---|---|
| 무기록 | 1시간 | 같은 날의 바탕 소모 |
| E `hourly`(수면) | 2시간 | `ForegroundService:WakeLock` 없음, 알람 약 120/h, CPU 가동·mAh/h가 무기록과 비슷 |
| Doze 강제 | 20분 | D[os]로 돌리며 Doze를 강제한다: 5초 알람이 Doze에서도 할당량 없이 오는지(`wakes.csv` 약 240행, 지연) |
| D `step_budget[os] e_m=50` 정지 | 1.5시간 | 5초 깨우기 비용(mAh/h), 알람 약 720/h |
| D 걷기 | 15분 | 예산 측위가 걸음 지연(평균 약 2.5초, 최대 약 5초)만큼만 늦는지, `oldest_step_lag_ms`, fixes.csv의 `steps_since_prev` |
| B `fixed_30s` | 30분 | 30초 측위 알람의 정확도(`wakeups.csv` 지연) |

Doze 강제(USB를 꽂은 채라 이 회차의 mAh는 쓰지 않는다):

```powershell
adb shell dumpsys battery unplug
adb shell dumpsys deviceidle force-idle      # 화면을 끈 뒤
# 20분 뒤
adb shell dumpsys deviceidle unforce
adb shell dumpsys battery reset
```

4. 분석: 세션을 `sessions.yaml`에 `use: battery`로 등록하고(체제는 meta에서 읽으므로 따로 적지 않는다) `python -m analysis.run`·`analysis.gps_check`로 본다. `battery_runs.csv`의 `regime`이 `sleep`인지 확인한다.

## 4. 판정

- 2장의 통과 기준을 모두 만족하면 11/23부터 통학 회차를 개선판으로 잰다. E(수면)와 무기록의 차이는 숫자로 기록해 두고, '비슷하다'는 사용자가 판정한다.
- 하나라도 실패하면(Doze에서 알람이 막힘, `ForegroundService:WakeLock`이 남음, 종료 뒤 센서·알람·wakelock이 남음, `fallback awake`) 원인을 적고 지금 빌드로 원래 일정대로 간다(`collection-plan.md`).
````

- [ ] **Step 4: 전체 시험·분석**

```powershell
Set-Location "C:\Users\조영진\OneDrive\Desktop\travel-footsteps\packages\footstep_core"; dart test; dart analyze
Set-Location "C:\Users\조영진\OneDrive\Desktop\travel-footsteps\packages\device_probe"; flutter test; dart analyze
Set-Location "C:\Users\조영진\OneDrive\Desktop\travel-footsteps\app"; flutter test; dart analyze
Set-Location "C:\Users\조영진\OneDrive\Desktop\travel-footsteps\research"; .\.venv\Scripts\python.exe -m pytest -q
```

Expected: 셋 다 `All tests passed!`, 셋 다 `No issues found!`, pytest 모두 통과.

- [ ] **Step 5: 개선판 profile APK**

```powershell
Set-Location "C:\Users\조영진\OneDrive\Desktop\travel-footsteps"
robocopy app C:\tfbuild\app /MIR /XD build .dart_tool .gradle /NFL /NDL /NJH /NJS /NP; "robocopy app exit=$LASTEXITCODE"
robocopy packages C:\tfbuild\packages /MIR /XD build .dart_tool .gradle /NFL /NDL /NJH /NJS /NP; "robocopy packages exit=$LASTEXITCODE"
Set-Location C:\tfbuild\app
flutter build apk --profile
Get-Item C:\tfbuild\app\build\app\outputs\flutter-apk\app-profile.apk | Select-Object Length, LastWriteTime
```

Expected: robocopy exit 0~7, `√ Built build\app\outputs\flutter-apk\app-profile.apk`, 방금 만든 시각의 파일.

- [ ] **Step 6: 커밋과 트레일러 확인**

```powershell
Set-Location "C:\Users\조영진\OneDrive\Desktop\travel-footsteps"
git add docs/research/cpu-sleep-check.md docs/research/collection-plan.md docs/superpowers/specs/2026-11-07-footstep-research-implementation-design.md
git commit -m "docs: 수면 체제 실기기 점검 절차, 수집 계획(주말 검증·11/23부터 수면 체제 빌드), 연구 설계 4-1·5-5·위험 3에 새 설계를 가리키는 줄"
git log -1 --format=%B
git log -15 --format=%B | Select-String -Pattern "Co-Authored-By|Claude-Session"
```

Expected: 마지막 명령은 아무것도 출력하지 않는다. `git status --short`에 `docs/presentation/` 말고 남은 변경이 없다.

---

### Task 12: 실기기 검증 (컨트롤러와 사용자가 함께 — 구현 서브에이전트에 맡기지 않는다)

**Files:** 없음(결과는 `research/data/`에, 커밋하지 않는다). 필요하면 결과 요약을 `docs/research/cpu-sleep-check.md` 끝에 '결과' 절로 더해 따로 커밋한다.

- [ ] **Step 1:** 개선판을 설치하기 **전에** 지금 빌드로 E(깨움) 1시간·무기록 1시간을 잰다(`cpu-sleep-check.md` 3장 1).
- [ ] **Step 2:** 폰의 세션을 PC로 옮긴 뒤 Task 11의 APK를 `adb install -r C:\tfbuild\app\build\app\outputs\flutter-apk\app-profile.apk`로 설치한다. 권한·배터리 '제한 없음'을 확인한다.
- [ ] **Step 3:** `cpu-sleep-check.md` 3장 3의 회차를 차례로 하고, 회차마다 1장의 명령으로 덤프를 남긴다.
- [ ] **Step 4:** `analysis.gps_check`·`analysis.run`으로 2장의 표를 채우고, 사용자와 통과 여부를 정한다.
- [ ] **Step 5:** 통과하면 `collection-plan.md`대로 11/23부터 개선판으로 통학 회차를 잰다. 실패하면 원인을 적고 지금 빌드로 돌아간다(다시 설치할 때도 `adb install -r`).

---

## 설계 대응표 (자체 검토)

| 설계 | 태스크 |
|---|---|
| 1·2장 범위(가속도 안 쓰는 정책 실행 모드만 수면, 정답·가속도 감지기·여행은 깨움) | Task 4 `cpuModeOf`, Task 8 `keepCpuAwake`(여행 true) |
| 3장 수집·빌드·D 5초·여행 그대로 | Task 4 `sleepHeartbeatMs`, Task 11 APK·수집 계획 |
| 4-1 WakeAlarms·WakeHolds·WakeHub·StepSensors·capabilities·Dart API | Task 2(Dart), Task 3(Kotlin) |
| 4-2 cpuModeOf·AlarmWakeScheduler·StepStatusSynth·HoldingLocationPort·WakeCycle·tick | Task 4·5·6·7 |
| 4-3 한 번 깨는 흐름과 놓는 순서 | Task 3(네이티브), Task 5(`footstep:fix`), Task 6(다시 건 뒤 응답) |
| 4-4 정책별 동작 | Task 6·7(사이클·포트), Task 12(실측) |
| 5장 재생기 격자 옵션 | Task 1, 분석 연결 Task 10 |
| 6장 오류 처리(시작 전 점검·늦은/놓친 알람·fallback·예외·종료·재시작·flush 시간 초과) | Task 6·7, Task 3(엔진 떨어짐·남은 알람) |
| 7장 meta.json cpu·wakes.csv·wakeups·battery·분석(regime·running·sessions.yaml)·연구 설계 포인터 | Task 6·7·8, Task 9·10, Task 11 |
| 8장 단위 시험(TDD)·dart analyze | Task 1~10 |
| 8장 실기기·통과 기준, 9장 주말 검증 | Task 11 문서, Task 12 |
