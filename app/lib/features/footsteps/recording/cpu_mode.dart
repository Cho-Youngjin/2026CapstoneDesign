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
