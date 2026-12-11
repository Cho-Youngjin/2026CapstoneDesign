import '../params.dart';
import 'activity_gated_policy.dart';
import 'collection_policy.dart';
import 'continuous_policy.dart';
import 'fixed_interval_policy.dart';
import 'q_table_policy.dart';
import 'q_tables.dart';
import 'speed_adaptive_policy.dart';
import 'step_budget_policy.dart';
import 'step_trigger_policy.dart';
import 'still_suppress_policy.dart';
import 'time_speed_policy.dart';

/// 재생기 CLI와 정책 실행 모드가 받는 정책 id(설계 문서 5-3의 표). 마지막 `step_budget`이 제안 정책이다.
/// `step_trigger`는 걸음 수만으로 측위하는 선행연구 계열 기준선이다(2026-11-17 추가).
const policyIds = [
  'hourly', 'fixed_30s', 'fixed_1m', 'fixed_5m', 'continuous_10m',
  'speed_adaptive', 'time_speed', 'time_speed_still', 'still_suppress', 'activity_gated', 'step_trigger',
  'step_budget', 'q_table',
];

/// id와 파라미터(문자열 k=v)로 정책을 만든다. 모르는 id·파라미터, 양수가 아닌 숫자는 ArgumentError다.
/// [extraQTables]: 상수 표(q_tables.dart)보다 먼저 찾는 표. 서버에서 받은 표를 실험 화면이 별칭(server·server_low)으로
/// 실어 보낸다(2026-12-11). 위치 인자로 둔 것은 기존 호출(params까지만 넘김)을 그대로 두려는 것이다.
CollectionPolicy createPolicy(String id,
    [Map<String, String> params = const {}, Map<String, QTable> extraQTables = const {}]) {
  final reader = ParamReader('정책 $id', params);
  switch (id) {
    case 'hourly':
      reader.allowOnly(const {});
      return FixedIntervalPolicy(id: id, intervalMs: 3600000);
    case 'fixed_30s':
      reader.allowOnly(const {});
      return FixedIntervalPolicy(id: id, intervalMs: 30000);
    case 'fixed_1m':
      reader.allowOnly(const {});
      return FixedIntervalPolicy(id: id, intervalMs: 60000);
    case 'fixed_5m':
      reader.allowOnly(const {});
      return FixedIntervalPolicy(id: id, intervalMs: 300000);
    case 'continuous_10m':
      reader.allowOnly(const {});
      return ContinuousPolicy();
    case 'speed_adaptive':
      reader.allowOnly(const {});
      return SpeedAdaptivePolicy();
    case 'time_speed':
      reader.allowOnly(const {'e_m'});
      return TimeSpeedPolicy(errorBudgetM: reader.positive('e_m', 50));
    case 'time_speed_still':
      reader.allowOnly(const {'e_m'});
      return TimeSpeedPolicy(errorBudgetM: reader.positive('e_m', 50), stillGate: true);
    case 'still_suppress':
      reader.allowOnly(const {'interval_s', 'verify_s'});
      return StillSuppressPolicy(
        intervalMs: (reader.positive('interval_s', 60) * 1000).round(),
        verifyMs: (reader.positive('verify_s', 300) * 1000).round(),
      );
    case 'activity_gated':
      reader.allowOnly(const {});
      return ActivityGatedPolicy();
    case 'step_trigger':
      reader.allowOnly(const {'e_m', 'stride_m'});
      return StepTriggerPolicy(errorBudgetM: reader.positive('e_m', 50), strideM: reader.positive('stride_m', 0.75));
    case 'step_budget':
      reader.allowOnly(const {
        'e_m', 'stride_m', 'use_steps', 'suppress_still', 'vehicle_probe', 'first_check_s', 'stride_learn', 'stride_q',
        'vehicle_gap_s',
      });
      final strideLearn = reader.flag('stride_learn', false);
      // 학습을 끈 채 분위수만 주면 아무 효과가 없다 — 실험 설정 오타로 보고 멈춘다.
      if (!strideLearn && params.containsKey('stride_q')) {
        throw ArgumentError('stride_q는 stride_learn=true와 함께만 줄 수 있습니다');
      }
      final strideQ = reader.positive('stride_q', 0.75);
      if (strideQ > 1) throw ArgumentError('stride_q는 0보다 크고 1 이하여야 합니다: $strideQ');
      return StepBudgetPolicy(
        errorBudgetM: reader.positive('e_m', 50),
        strideM: reader.positive('stride_m', 0.75),
        useSteps: reader.flag('use_steps', true),
        suppressStill: reader.flag('suppress_still', true),
        vehicleProbe: reader.flag('vehicle_probe', true),
        firstCheckMs: (reader.positive('first_check_s', 60) * 1000).round(),
        strideLearn: strideLearn,
        strideQuantile: strideQ,
        // 안 주면 0(끔). 주면 양수여야 한다 — 0을 주는 건 설정 실수로 본다.
        vehicleGapMs: params.containsKey('vehicle_gap_s') ? (reader.positive('vehicle_gap_s', 30) * 1000).round() : 0,
      );
    case 'q_table':
      // Q-학습으로 배운 표(2026-12-01). 표는 research가 만든 q_tables.dart에 이름으로 들어 있고, 서버에서 받은 표는
      // extraQTables로 온다(2026-12-11). table_low를 주면 배터리 20% 미만에서 그 표로 바꾼다(배터리를 고려한 족적, 2026-12-01).
      reader.allowOnly(const {'table', 'table_low'});
      QTable? find(String? name) => name == null ? null : extraQTables[name] ?? qTables[name];
      final known = [...extraQTables.keys, ...qTables.keys].join(', ');
      final name = params['table'];
      final table = find(name);
      if (table == null) {
        throw ArgumentError('q_table에는 table=<이름>이 필요합니다 (가능: $known)');
      }
      final lowName = params['table_low'];
      final lowTable = find(lowName);
      if (lowName != null && lowTable == null) {
        throw ArgumentError('모르는 table_low: $lowName (가능: $known)');
      }
      return QTablePolicy(name: name!, table: table, lowName: lowName, lowTable: lowTable);
    default:
      throw ArgumentError('알 수 없는 정책: $id (가능: ${policyIds.join(', ')})');
  }
}
