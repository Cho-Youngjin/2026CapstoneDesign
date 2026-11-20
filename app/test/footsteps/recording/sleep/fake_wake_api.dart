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
