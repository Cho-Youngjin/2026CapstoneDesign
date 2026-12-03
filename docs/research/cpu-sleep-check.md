# 수면 체제 실기기 점검 (2026-11-21~22, 집)

정책 실행 모드의 수면 체제(설계 `docs/superpowers/specs/2026-11-20-cpu-sleep-recording-design.md`, 계획
`docs/superpowers/plans/2026-11-20-cpu-sleep-recording.md`)가 폰에서 설계대로 CPU를 재우는지 본다. 통과하면 11/23부터
통학 배터리 회차를 이 빌드로 잰다(`collection-plan.md`).

## 0. 준비

- 개선판 APK: `C:\tfbuild\app\build\app\outputs\flutter-apk\app-profile.apk`(계획 Task 11에서 빌드). 사본이 바탕화면 `종설\apk` 폴더의 `발걸음_수집용_수면체제.apk`에 있다. 걸음 확인 적응 간격(11/22, 설계 11장)을 넣은 빌드는 같은 폴더의 `발걸음_수집용_수면체제_v3.apk`다.
- 폰에는 `adb install -r <apk>`로만 설치한다. `flutter install`은 앱 데이터(세션·로그인·권한)를 지운다. 설치 전에 폰의 세션을 PC로 옮긴다.
- 실험 화면 → 권한에서 배터리 최적화 제외를 허용하고, 설정 → 애플리케이션 → travel_footsteps → 배터리가 **제한 없음**인지 본다. 절전 앱·사용하지 않는 앱 목록에 없어야 한다.
- 진행 중인 여행이 없어야 한다(WorkManager 1시간 체크인 측위가 끼어든다).
- 통제 조건은 `collection-plan.md`와 같다: 블루투스 끔, Wi-Fi 켬(고정), 다른 앱 종료, 충전기 분리, 시작 배터리 80~90%, 측정 중 화면 끔.
- **측정 회차 동안에는 USB를 뽑는다.** USB를 꽂으면 폰이 충전돼 `battery.csv`의 전하량·mAh/h가 틀어진다. 그래서 측정 중에는 adb 명령을 쓰지 않고, 도중 점검(1-2)은 측정이 아닌 별도 점검 회차에서만 한다.
- 명령은 PowerShell에서 실행한다(Git Bash면 `/sdcard` 경로가 바뀌므로 앞에 `MSYS_NO_PATHCONV=1`을 붙인다). 덤프는 `research/data/`에 둔다(커밋하지 않는다).
- 명령을 실행할 폴더: 1-1·1-2·Doze 강제의 `adb` 명령은 **저장소 루트**에서 실행한다(덤프 경로가 `research\data\…`다). '분석 명령'만 `research/`에서 돌고, 그 블록은 끝에서 저장소 루트로 돌아온다.
- 덤프 파일 이름은 모두 `-YYYYMMDD-HHMM`(덤프를 뜬 시각)으로 맺는다. 주말에 회차가 여럿이고 회차마다 `batterystats --reset`을 하므로, 같은 날 이름이 같으면 앞 회차의 덤프를 덮어쓴다.

## 1. 회차마다

### 1-1. 측정 회차 (USB 없이)

시작 전(USB 연결 상태):

```powershell
adb shell am force-stop com.travelfootsteps.app     # 남은 리스너·요청 정리
adb shell dumpsys deviceidle whitelist              # com.travelfootsteps.app 줄이 있어야 한다(배터리 최적화 제외)
adb shell dumpsys batterystats --reset
```

앱을 열어 실험 화면 → 정책 실행 → 방식 고르기 → [기록 시작] → 알림이 남아 있는지 보고 화면을 끈 뒤 **USB를 뽑는다.** 시작 시각과 USB를 뽑은 시각을 적어 둔다.

- 시작하자마자 알림이 사라지면 시작 전 점검에 걸린 것이다. 세션 폴더 `meta.json`의 errors에서 `start failed: Bad state: 수면 체제 시작 전 점검 실패: …`를 보고 고친 뒤 다시 한다. 걸리는 것은 정확 알람 불가, 배터리 최적화 제외 아님, 걸음 센서(누적·감지) 없음 셋이다.

끝나면 앱에서 [기록 종료]를 눌러 측정을 끝낸 **뒤에** USB를 꽂고 덤프를 뜬다(저장소 루트에서):

```powershell
# 저장소 루트에서 실행한다(research\data\는 루트 기준 경로다).
adb shell dumpsys sensorservice > research\data\sensorservice-YYYYMMDD-HHMM.txt   # 걸음 센서 wakeUp·FIFO, 종료 뒤 등록이 남지 않았는지
adb shell dumpsys alarm > research\data\alarm-YYYYMMDD-HHMM.txt                   # 남은 알람, 깨운 횟수
adb shell dumpsys power > research\data\power-YYYYMMDD-HHMM.txt                   # 남은 wakelock
adb shell dumpsys batterystats > research\data\batterystats-YYYYMMDD-HHMM.txt
```

세션 폴더를 꺼내(`battery-experiment-guide.md` 3장) `research/data/sessions/`에 둔다. 종료 직전에 울린 알람의 `footstep:wake`는 최대 10초 남을 수 있으니, 종료 뒤 15초쯤 지나서 위 덤프를 뜬다.

### 1-2. 점검 회차 (측정 아님, USB 연결)

도중에 `dumpsys`로 살아 있는 상태(잡고 있는 wakelock, 걸린 알람)를 보려면 USB를 꽂아야 하므로 mAh는 쓰지 않는다. 측정 회차 전에 E와 D[os]를 10분씩 따로 돌려 본다(앱에서 [기록 시작] → 화면 끄기 → USB를 꽂은 채 PC에서):

```powershell
adb shell dumpsys power | Select-String "footstep|ForegroundService"                 # 잡고 있는 wakelock
adb shell dumpsys alarm | Select-String -Context 0,3 "com.travelfootsteps.WAKE"      # 다음 알람
```

`ForegroundService:WakeLock`이 보이면 수면 체제가 아니다(깨움 체제로 시작됐거나 wakelock이 남은 것). 점검 회차도 [기록 종료] 뒤 1-1의 종료 뒤 덤프를 떠서 정리 상태를 본다.

## 2. 볼 것과 통과 기준

| 무엇 | 어디서 | 통과 |
|---|---|---|
| 기록 서비스 wakelock | 점검 회차 도중의 `dumpsys power`, 측정 회차는 batterystats의 앱 uid wakelock 목록 | 수면 체제 회차에 `ForegroundService:WakeLock`이 **없다** |
| footstep wakelock | batterystats의 `footstep:wake`·`footstep:fix`·`footstep:short` 시간 합 | `wakes.csv`의 `held_ms` 합 + 측위 대기 시간(`summary.json`의 `gps_on_s`)과 비슷하다 |
| 알람 깨움 | batterystats의 `*walarm*:com.travelfootsteps.WAKE` 횟수, `wakes.csv` 행 수 | E는 약 120/h. D(os)는 걸음 확인 적응 간격(설계 11장, v3 빌드)부터 걷는 동안 약 720/h(5초), 서 있는 동안 약 120/h(새 걸음이 60초 없으면 30초 — 배터리 30초와 같은 때)다. 그 전 빌드의 D는 늘 약 720/h다. `wakes.csv`의 `reason`은 대부분 `alarm`(5초보다 가까운 정책 예약은 `short`)이다. 끝에 `+flush_timeout`이 붙은 행은 걸음 센서 flush가 300ms 안에 끝나지 않은 것(그대로 알람 행으로 센다)이고, `missed`·`timer`가 끼면 아래 오류 행을 본다 |
| CPU 가동 | `analysis.gps_check`의 CPU 가동 비율·+running 횟수(아래 '분석 명령'). 세션이 없는 무기록·Doze 구간은 `--window` | E(수면)의 CPU 가동 비율과 mAh/h가 무기록과 비슷하다. 참고값: 11/17~19 깨움 체제 회차는 CPU 가동 100%·+running 0(wakelock을 계속 잡음), 기록 없는 덤프(`batterystats-idle-20261118.txt`)는 CPU 가동 7.7%·+running 87회(시간당 약 83회)다 — 수면 체제 E는 후자처럼 보여야 한다 |
| 알람 정확도 | `wakes.csv`·`wakeups.csv`의 `delay_ms`, meta.json의 `late alarm` | 대부분 수십 ms, 2초 넘는 것이 드물다 |
| 걸음 지연(D) | `wakes.csv`의 `oldest_step_lag_ms` | 걷는 동안 대체로 5초 + flush 안쪽. v3 빌드는 쉬다가 걷기 시작한 첫 깸만 최대 30초 + flush |
| 종료 뒤 정리 | 종료 뒤 `dumpsys sensorservice`(우리 앱의 걸음 센서 등록), `dumpsys alarm`(`com.travelfootsteps.WAKE`), `dumpsys power`(`footstep:`) | 셋 다 남아 있지 않다 |
| 오류 | meta.json errors | `fallback awake`·`missed alarm`이 없다(`fallback awake` 회차는 분석이 뺀다) |
| 체제 | meta.json `cpu` | 수면 체제 회차는 `mode: sleep`, `exact_alarm`·`battery_opt_exempt`가 true |

[기록 종료]는 걸음 센서를 멈추기 전에 남은 이벤트를 비워 넘기므로 세션 마지막 걸음이 빠지지 않는다. 알람 응답이 늦거나 오지 않아도 네이티브는 알람마다 따로 세어 10초가 지난 것을 정리하므로, 종료 뒤 15초가 지나서도 `footstep:`·`com.travelfootsteps.WAKE`가 남아 있으면 실패다.

### 분석 명령

`gps_check`는 `research/` 폴더에서 돌린다(저장소 루트에서는 `No module named analysis`로 실패한다. `sessions.yaml`·`data/sessions`도 그 폴더 기준이다). 아래 블록은 저장소 루트에서 시작해 `research/`로 들어갔다가, 끝에서 루트로 돌아온다 — 안의 `data\…` 경로는 `research/` 기준이다.

```powershell
Push-Location research      # 저장소 루트에서 research/로 들어간다

# 세션이 있는 회차: sessions.yaml에 use: battery로 등록한 뒤. 회차마다 시스템 GPS·CPU 가동·+running을 낸다.
.\.venv\Scripts\python.exe -m analysis.gps_check data\batterystats-YYYYMMDD-HHMM.txt

# 세션이 없는 구간(무기록, Doze 강제): 폰 현지 시각 "MM-DD HH:MM" 둘을 큰따옴표로 준다.
.\.venv\Scripts\python.exe -m analysis.gps_check data\batterystats-YYYYMMDD-HHMM.txt --window "11-21 10:05" "11-21 10:55"

# 요약(3장의 4. 분석): battery_runs.csv의 regime을 본다. 이것도 research/ 안에서 돌린다.
.\.venv\Scripts\python.exe -m analysis.run

Pop-Location                # 저장소 루트로 돌아온다(다음 회차의 1-1 덤프 경로가 루트 기준이다)
```

- `--window`는 그 구간만 보고 시스템 GPS 비율·화면 초·CPU 가동 비율·+running 횟수와 시간당 횟수를 낸다. 출력 첫 줄 `기록 범위`가 덤프가 덮는 시각이다. 구간은 그 **안쪽**으로 잡는다(양 끝이 기록 범위를 벗어나면 `알 수 없음`이 나온다. 0%로 보이지 않는다. 시각을 분 단위로 쓰므로 기록 범위의 첫·끝 분도 벗어난 것으로 나올 수 있다). `--reset` 직후부터 덤프까지가 기록 범위이므로 시작·끝에서 1~2분씩 안쪽으로 줄여 준다.
- 예: `batterystats-idle-20261118.txt`에 `--window "11-18 20:20" "11-18 21:15"`를 주면 CPU 가동 7%, +running 시간당 83회가 나온다(위 참고값과 같은 기록 없는 덤프).
- 덤프의 연도는 올해로 읽는다(다른 해면 `--year`).

## 3. 주말 일정

**1. 개선 전 기준(지금 빌드, 개선판을 설치하기 전에).** E(`hourly`, 깨움) 1시간, 무기록 1시간. 측정 회차이므로 USB 없이(1-1).

**2. 개선판 설치.** `adb install -r`.

**3. 개선판 회차.** 먼저 E·D[os] 점검 회차(1-2) 10분씩, 그다음 측정 회차:

| 회차 | 길이 | 보는 것 |
|---|---|---|
| 무기록 | 1시간 | 같은 날의 바탕 소모. 세션이 없어 `--window`로 CPU 가동·+running을 본다 |
| E `hourly`(수면) | 2시간 | `ForegroundService:WakeLock` 없음, 알람 약 120/h, CPU 가동·mAh/h가 무기록과 비슷 |
| Doze 강제 | 20분 | D[os]로 돌리며 Doze를 강제한다: 5초 알람이 Doze에서도 할당량 없이 오는지(`wakes.csv` 약 240행, 지연). 강제 구간을 `--window`로 본다 |
| D `step_budget[os] e_m=50` 정지 | 1.5시간 | 5초 깨우기 비용(mAh/h), 알람 약 720/h(v3 빌드로 다시 재면 약 120/h, mAh/h가 E에 가까운지) |
| D 걷기 | 15분 | 예산 측위가 걸음 지연(평균 약 2.5초, 최대 약 5초)만큼만 늦는지, `oldest_step_lag_ms`, fixes.csv의 `steps_since_prev` |
| B `fixed_30s` | 30분 | 30초 측위 알람의 정확도(`wakeups.csv` 지연) |

**Doze 강제.** USB를 꽂고 `batterystats --reset`을 한 뒤 D[os] 정책 실행을 **먼저 시작**하고, 화면을 끈 다음 Doze를 건다. 충전 중이면 Doze에 들지 않으므로 `battery unplug`로 충전 중이 아닌 것처럼 만든다. USB를 꽂은 채라 이 회차의 mAh는 쓰지 않는다:

```powershell
# 앱에서 D step_budget[os] [기록 시작]을 먼저 한다. 시작·강제 시각을 적어 둔다.
adb shell input keyevent 26                       # 화면 끄기(전원 키라 이미 꺼져 있으면 켜진다)
adb shell dumpsys power | Select-String mWakefulness   # Asleep이어야 한다. Awake면 한 번 더 누른다
adb shell dumpsys battery unplug
adb shell dumpsys deviceidle force-idle
adb shell dumpsys deviceidle get deep             # IDLE이면 Doze에 든 것
# 20분 뒤
adb shell dumpsys deviceidle unforce
adb shell dumpsys battery reset
# 앱에서 [기록 종료], 1-1의 종료 뒤 덤프(batterystats 포함)
```

**4. 분석.** 세션을 `sessions.yaml`에 `use: battery`로 등록하고(체제는 meta에서 읽으므로 따로 적지 않는다) 위 '분석 명령' 블록(`Push-Location research` … `Pop-Location`)으로 `analysis.gps_check`와 요약(`analysis.run`)을 본다 — 둘 다 `Pop-Location` 전, `research/` 안에서 돈다. `battery_runs.csv`의 `regime`이 `sleep`인지 확인한다.

## 4. 판정

- 2장의 통과 기준을 모두 만족하면 11/23부터 통학 회차를 개선판으로 잰다(A도 새로 잰다). E(수면)와 무기록의 차이는 숫자로 기록해 두고, '비슷하다'는 사용자가 판정한다.
- 하나라도 실패하면(Doze에서 알람이 막힘, `ForegroundService:WakeLock`이 남음, 종료 뒤 센서·알람·wakelock이 남음, `fallback awake`) 원인을 적고 지금 빌드로 원래 일정대로 간다(`collection-plan.md`).
- 11/17~20 깨움 체제 회차는 '개선 전' 자료로만 쓴다. 개선판 회차와 한 평균에 섞지 않는다(`regime` 열로 나뉜다).

## 5. 결과 (2026-11-21~22, S23, 집과 집 근처)

**판정: 통과.** 11/23부터 통학 회차를 v3 빌드(`발걸음_수집용_수면체제_v3.apk`, 폰에 설치됨)로 잰다. 측정 회차는 USB 없이, 점검 회차(Doze)는 USB를 꽂은 채라 mAh를 쓰지 않는다. 무기록과 D 걷기의 mAh/h는 batterystats 기록의 `charge=` 값으로 잰다. 전하량 계단은 3.7 mAh이고, 폰이 자는 동안은 약 10분에 한 번만 갱신된다.

| 회차 | 세션 | 빌드·체제 | 시각 | mAh/h | CPU 가동 | +running/h | 측위 |
|---|---|---|---|---|---|---|---|
| E `hourly` | `20261121-155708-policy` | 깨움(개선 전) | 11/21 15:58~16:56 | 96.5 | 100% | 0 | — |
| 무기록 | 없음 | — | 11/21 17:03~18:03 | 48.0 | 5% | — | — |
| 무기록 | 없음 | — | 11/21 18:33~19:33 | 48.3~48.8 | 3% | — | — |
| E `hourly` | `20261121-201155-policy` | 수면 v2 | 11/21 20:12~22:12 | 37.2 | 3% | 182 | — |
| D `step_budget[os] e_m=50` 정지 | `20261122-160600-policy` | 수면 v2(5초 고정) | 11/22 16:06~17:36 | 79.1 | 8% | 깸 611/h | 21회 |
| B `fixed_30s` 정지 | `20261122-174840-policy` | 수면 v2 | 11/22 17:48~18:26 | 64.9 | 11% | — | 73회 |
| D Doze 강제(점검, USB) | `20261122-193657-policy` | 수면 v3 | 11/22 19:36~19:58 | 쓰지 않음 | — | — | — |
| D 걷기(밖) | `20261122-214434-policy` | 수면 v3 | 11/22 21:44~22:04 | 약 68 | 19% | 567 | 42회 |
| 무기록(저녁) | 없음 | — | 11/22 22:16~00:03 | 37.0 | 3% | 84 | — |

- **다시 잰 값(2026-11-24).** 위 표의 수면 회차 E·D 정지·B 정지는 계단 맞춤 값이다. 전하량 갱신 시각으로 전체 구간을 재면(`analysis-guide.md` 배터리) E 수면 39.6, D 정지 80.1, B 정지 69.7, D 걷기 68.6 mAh/h다.
- **E 수면과 무기록(2026-11-24 고침).** 깨움 체제 E 96.5 → 수면 E 37.2다. 무기록은 11/21 18:33~19:33에 48.3~48.8, 11/22 22:16~00:03에 37.0으로 달랐고 조건마다 한 번씩이라, E 수면이 무기록과 같다고도 차이가 시간대 때문이라고도 말할 수 없다. 처음에는 '같은 시간대 무기록과 같다'고 적었으나 날짜와 시각이 달랐다.
- **D 5초 고정 → v3.** 서 있는 동안 5초 걸음 확인이 79 mAh/h(E의 두 배)를 만들어 적응 간격(설계 11장)을 넣었다. v3의 서 있는 동안 mAh/h는 따로 재지 않았다. 간격은 Doze 점검과 걷기 회차 시작에서 확인했다(아래). 통학 D 회차의 정차·대기 구간이 그 값을 대신 보여 준다.
- **D 걷기(v3).**
  - 시작하고 60초 동안 5초, 21:45:35(시작 61초 뒤)부터 30초 간격이다. 21:47:07 깸이 첫 걸음 10개(가장 오래된 걸음 2.2초 전)를 받자 다음 깸은 5.0초 뒤였다. 그 뒤 걷는 동안 30초로 돌아가지 않았다. 21:52의 짧은 정지(60초 미만)에서도 그대로였다.
  - 걷는 동안 깸 간격은 중앙값 **6.0초**다(알람 지연 중앙값 0.98초, 최대 1.9초). 다음 깸을 깬 시각부터 5초 뒤로 걸기 때문이다. 그래서 알람 깸은 2장의 약 720/h가 아니라 약 600/h다. 재생기의 5초 격자보다 측위가 최대 약 1초 늦다.
  - `oldest_step_lag_ms`는 중앙값 5.7초(깸 간격과 같은 크기), 최대 13.5초(21:52~21:53 구간, 원인은 확인하지 않았다)다.
  - 측위 42번 모두 성공(GPS 대기 39.5초, 시스템 GPS 69초)이다. 보행 상태 측위 38번 중 32번은 앞 측위와의 걸음이 46~63이고 나머지 여섯은 12·15·27·37·40·45다. 정확도가 71·76 m로 나쁜 두 번 뒤에는 12·15걸음 만에 다시 쟀다.
  - `footstep:` wakelock 합(실제 51.8초)이 `held_ms` 합 13.1초 + `gps_on_s` 39.5초와 맞는다. `ForegroundService:WakeLock`은 없다.
- **Doze 강제(v3).** 5초 알람이 Doze에서도 할당량 없이 제때 왔고, 시작 60초 뒤부터 30초 간격이었다.
- **알람 지연(2026-11-24 고침).** USB 없는 회차는 약 1초 늦다. 2초를 넘은 것은 E 수면 3번·D 정지 8번·B 정지 1번(알람 1227번 중 12번, 최대 2.015초)이고 meta.json에 `late alarm`으로 남았다.
- **종료 뒤 정리.** 수면 회차 모두 종료 뒤 걸음 센서 등록·`com.travelfootsteps.WAKE` 대기 알람·`footstep:` wakelock이 남지 않았다. `fallback awake`·`missed alarm`은 없고 오류는 위의 `late alarm` 12건뿐이다.
- **sessions.yaml.** E 두 회차만 `use: battery`로 등록했다(E는 원래 집에서 재는 고정 소모 기준이다). D 정지·B 정지·D 걷기·Doze는 집과 집 근처 점검 회차라 통학 회차 평균에 섞이지 않게 등록하지 않고 이 표에만 남긴다. 세션 폴더와 덤프는 `research/data/`에 있다(`batterystats-20261122-*`·`-20261123-0007`). 배터리 추정 모델에 넣을지는 11/27 뒤 모델을 다시 맞출 때 정한다.
