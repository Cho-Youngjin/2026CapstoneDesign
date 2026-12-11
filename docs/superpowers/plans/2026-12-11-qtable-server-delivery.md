# Q 표 서버 배포(1단계) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 강화학습 점수표(Q 표)를 앱에 상수로 박아 두는 대신, 서버가 최신 표 묶음을 내려주고 앱이 받아 실험 화면의 정책 실행에 쓰게 한다(학습은 지금처럼 연구 PC, 서버 배포는 하지 않음).

**Architecture:**
- **연구 PC:** `qlearn.py --json-out`이 표 묶음 JSON(`version`·`default`·`low`·`tables`)을 만든다. 이 파일을 서버 디렉터리 `qtable.dir`에 `latest.json`으로 둔다.
- **서버:** `GET /api/qtables/latest`로 그 파일을 형식만 검사해 그대로 내려준다.
- **앱:** 묶음을 내려받아 파일로 캐시한다. 실험 화면에서 `table=server`·`table_low=server_low`를 고르면 표 내용을 `PolicyChoice`에 실어 기록 서비스 isolate로 보낸다. `footstep_core.createPolicy`는 상수 표보다 실어 온 표를 먼저 찾는다.
- **얻는 것:** 전역 상태가 없고, `meta.json`에 쓴 표가 그대로 남는다.

**Tech Stack:** Dart(footstep_core, `test`), Flutter(Riverpod 3, dio, path_provider), Java 21 Spring Boot 3.5(Jackson, `@WebMvcTest`), Python 3(numpy, pytest)

## Global Constraints

- 서버 프로덕션 코드(`server/src/main/**`)에는 Spring 개념 설명 주석을 단다(CLAUDE.md '코드 주석 규칙'). 테스트·Dart 코드에는 적용하지 않는다.
- 커밋에 `Co-Authored-By`·AI 트레일러를 넣지 않는다. 브랜치 이름은 `qserver`(AI 이름 금지).
- 비밀정보 커밋 금지. `server/data/`(표 파일 포함)는 커밋하지 않는다.
- 기존 상수 표(`q_tables.dart`)와 여행 기록 모드(`tripPolicyChoice`)는 바꾸지 않는다. 서버 표는 실험 화면의 정책 실행 모드에서만 고른다.
- JSON에서 걸음 예산 무한대는 `null`로 쓴다(JSON에 Infinity가 없음).
- 별칭 이름은 `server`(기본 표), `server_low`(배터리 20% 미만 표)로 고정한다.
- 로컬에서 `flutter analyze`가 죽으므로 `dart analyze`를 쓴다(메모리 flutter_analyze_crashes_locally).

## File Structure

| 파일 | 책임 |
|---|---|
| `packages/footstep_core/lib/src/policies/q_table_policy.dart` (수정) | `QTable.fromJson`/`toJson` |
| `packages/footstep_core/lib/src/policies/q_table_bundle.dart` (신규) | 묶음 모델·검사·별칭 표 |
| `packages/footstep_core/lib/src/policies/policy_registry.dart` (수정) | `createPolicy`의 세 번째 위치 인자 `extraQTables` |
| `packages/footstep_core/lib/src/cli/qtable_bundle_cli.dart` + `bin/qtable_bundle.dart` (신규) | 상수 표 → 묶음 export, 묶음 ↔ 상수 표 check |
| `research/analysis/qlearn.py` (수정) | `table_dict`, `export_json`, `--json-out/--json-default/--json-low` |
| `server/src/main/java/com/travelfootsteps/qtable/QTableBundleService.java` (신규) | 디스크 `latest.json` 읽기·형식 검사 |
| `server/src/main/java/com/travelfootsteps/qtable/QTableController.java` (신규) | `GET /api/qtables/latest` |
| `app/lib/features/footsteps/qtable/qtable_api.dart`, `qtable_cache.dart`, `server_qtables.dart` (신규) | 내려받기, 파일 캐시, Riverpod 상태, 별칭 해석 |
| `app/lib/features/footsteps/recording/policy_choice.dart` (수정) | `qTables`·`qTableVersion` 필드 |
| `app/lib/features/footsteps/lab/lab_qtable_panel.dart` (신규) + `lab_page.dart` (수정) | 서버 표 상태·다시 받기 |
| `docs/api-spec.md`, `docs/research/qtable-server-guide.md` | 엔드포인트·사용법 |

---

### Task 1: footstep_core — 표 JSON, 묶음, createPolicy 확장, 묶음 도구

**Files:**
- Modify: `packages/footstep_core/lib/src/policies/q_table_policy.dart` (class `QTable`)
- Create: `packages/footstep_core/lib/src/policies/q_table_bundle.dart`
- Modify: `packages/footstep_core/lib/src/policies/policy_registry.dart:23,89-101`
- Modify: `packages/footstep_core/lib/footstep_core.dart` (export 추가)
- Create: `packages/footstep_core/lib/src/cli/qtable_bundle_cli.dart`, `packages/footstep_core/bin/qtable_bundle.dart`
- Test: `packages/footstep_core/test/policies/q_table_bundle_test.dart`

**Interfaces:**
- Produces:
  - `QTable.fromJson(Map<String, Object?>)`, `Map<String, Object?> QTable.toJson()`
  - `class QTableBundle { String version; String defaultName; String? lowName; Map<String, QTable> tables; QTableBundle.fromJson(...); toJson(); Map<String, QTable> get aliasTables; }`
  - `const serverQTableName = 'server'`, `const serverLowQTableName = 'server_low'`
  - `CollectionPolicy createPolicy(String id, [Map<String, String> params = const {}, Map<String, QTable> extraQTables = const {}])`
  - `int runQTableBundleCli(List<String> args, StringSink out)`

- [ ] **Step 1: 실패하는 테스트 작성** — `test/policies/q_table_bundle_test.dart`

```dart
import 'dart:convert';

import 'package:footstep_core/footstep_core.dart';
import 'package:test/test.dart';

QTable table({double lam = 0.7, int action = 5}) => QTable(
      variant: 'fixed',
      lam: lam,
      waitsS: const [15, 30, 60, 120, 300, 600],
      budgetsM: const [35.0, 50.0, 75.0, double.infinity],
      actions: List.filled(576, action),
      extra: const ['since'],
      retry: true,
    );

Map<String, Object?> bundleJson() => {
      'version': 'v1',
      'default': 'a',
      'low': 'b',
      'tables': {'a': table().toJson(), 'b': table(lam: 1).toJson()},
    };

void main() {
  test('QTable은 JSON으로 갔다 와도 같고, 예산 무한대는 null로 쓴다', () {
    final json = table().toJson();
    expect(json['budgetsM'], [35.0, 50.0, 75.0, null]);
    final back = QTable.fromJson(jsonDecode(jsonEncode(json)) as Map<String, Object?>);
    expect(back.toJson(), json);
    expect(back.budgetsM.last, double.infinity);
  });

  test('앱에 든 상수 표는 모두 JSON 왕복이 같다', () {
    for (final entry in qTables.entries) {
      expect(QTable.fromJson(jsonDecode(jsonEncode(entry.value.toJson())) as Map<String, Object?>).toJson(),
          entry.value.toJson(), reason: entry.key);
    }
  });

  test('묶음을 읽고 별칭 표 server·server_low를 낸다', () {
    final bundle = QTableBundle.fromJson(jsonDecode(jsonEncode(bundleJson())) as Map<String, Object?>);
    expect(bundle.version, 'v1');
    expect(bundle.aliasTables.keys, [serverQTableName, serverLowQTableName]);
    expect(bundle.aliasTables[serverLowQTableName]!.lam, 1);
    expect(bundle.toJson(), bundleJson());
  });

  test('low가 없으면 별칭은 server 하나다', () {
    final json = bundleJson()..['low'] = null;
    expect(QTableBundle.fromJson(json).aliasTables.keys, [serverQTableName]);
  });

  test('모양이 틀린 묶음은 FormatException', () {
    expect(() => QTableBundle.fromJson({...bundleJson(), 'default': 'zz'}), throwsFormatException);
    expect(() => QTableBundle.fromJson({...bundleJson(), 'version': ''}), throwsFormatException);
    final short = table().toJson()..['actions'] = [1, 2, 3];
    expect(() => QTableBundle.fromJson({...bundleJson(), 'tables': {'a': short, 'b': table().toJson()}}),
        throwsFormatException);
    final badAction = table().toJson()..['actions'] = List.filled(576, 24);
    expect(() => QTableBundle.fromJson({...bundleJson(), 'tables': {'a': badAction, 'b': table().toJson()}}),
        throwsFormatException);
    expect(() => QTableBundle.fromJson({'version': 3}), throwsFormatException);
  });

  test('createPolicy는 실어 온 표를 상수 표보다 먼저 찾는다', () {
    final extra = {serverQTableName: table()};
    final policy = createPolicy('q_table', {'table': serverQTableName}, extra);
    expect(policy.id, 'q_table');
    expect(() => createPolicy('q_table', {'table': serverQTableName}), throwsArgumentError);
  });

  test('묶음 도구: 상수 표로 export하고 check는 같으면 0, 다르면 1', () {
    final name = qTables.keys.last;
    final out = StringBuffer();
    final json = exportBuiltInBundle(defaultName: name, version: 'frozen');
    expect(QTableBundle.fromJson(json).defaultTable.toJson(), qTables[name]!.toJson());
    expect(checkBundleAgainstBuiltIn(QTableBundle.fromJson(json), out), 0);
    final changed = QTableBundle(version: 'x', defaultName: name, tables: {name: table(action: 0)});
    expect(checkBundleAgainstBuiltIn(changed, out), 1);
    expect(runQTableBundleCli(['nope'], out), 64);
  });
}
```

- [ ] **Step 2: 실패 확인** — `cd packages/footstep_core && dart test test/policies/q_table_bundle_test.dart` → 컴파일 실패(fromJson 없음)

- [ ] **Step 3: `QTable`에 JSON 추가** — `q_table_policy.dart`의 `int get stateCount` 아래

```dart
  /// 서버가 내려준 표(JSON)를 읽는다(2026-12-11, 서버 배포 1단계). 걸음 예산 무한대는 JSON에 숫자로 쓸 수 없어 null로 온다.
  /// 모양 검사(상태 수·행동 번호)는 [QTableBundle]이 한다.
  factory QTable.fromJson(Map<String, Object?> json) => QTable(
        variant: json['variant'] as String,
        lam: (json['lam'] as num).toDouble(),
        waitsS: [for (final w in json['waitsS'] as List) (w as num).toInt()],
        budgetsM: [for (final b in json['budgetsM'] as List) b == null ? double.infinity : (b as num).toDouble()],
        actions: [for (final a in json['actions'] as List) (a as num).toInt()],
        extra: [for (final e in (json['extra'] as List?) ?? const []) e as String],
        retry: json['retry'] as bool? ?? false,
      );

  Map<String, Object?> toJson() => {
        'variant': variant,
        'lam': lam,
        'waitsS': waitsS,
        'budgetsM': [for (final b in budgetsM) b.isInfinite ? null : b],
        'actions': actions,
        'extra': extra,
        'retry': retry,
      };
```

- [ ] **Step 4: 묶음 파일 작성** — `lib/src/policies/q_table_bundle.dart`

```dart
import 'q_table_policy.dart';

/// 실험 화면에서 서버 표를 고르는 정책 파라미터 값(`table=server`, `table_low=server_low`).
const serverQTableName = 'server';
const serverLowQTableName = 'server_low';

/// 서버가 내려주는 Q 표 묶음(2026-12-11, 서버 배포 1단계). 연구 PC가 `python -m analysis.qlearn --json-out`으로 만들고
/// 서버는 받은 그대로 내려준다. 만들 때 모양을 검사해, 잘못된 표는 기록을 시작하기 전에 FormatException으로 거절한다.
class QTableBundle {
  QTableBundle({required this.version, required this.defaultName, this.lowName, required this.tables}) {
    _check();
  }

  /// 묶음을 구분하는 문자열(만든 시각 등). meta.json에 함께 남아 어떤 표로 기록했는지 가린다.
  final String version;
  final String defaultName;
  final String? lowName;
  final Map<String, QTable> tables;

  QTable get defaultTable => tables[defaultName]!;
  QTable? get lowTable => lowName == null ? null : tables[lowName];

  /// 정책 파라미터 별칭으로 쓸 표. createPolicy의 extraQTables로 넘긴다.
  Map<String, QTable> get aliasTables => {
        serverQTableName: defaultTable,
        if (lowTable != null) serverLowQTableName: lowTable!,
      };

  factory QTableBundle.fromJson(Map<String, Object?> json) {
    try {
      return QTableBundle(
        version: json['version'] as String,
        defaultName: json['default'] as String,
        lowName: json['low'] as String?,
        tables: {
          for (final e in (json['tables'] as Map).entries)
            e.key as String: QTable.fromJson((e.value as Map).cast<String, Object?>()),
        },
      );
    } on TypeError catch (e) {
      throw FormatException('Q 표 묶음 형식이 틀렸습니다: $e');
    }
  }

  Map<String, Object?> toJson() => {
        'version': version,
        'default': defaultName,
        'low': lowName,
        'tables': {for (final e in tables.entries) e.key: e.value.toJson()},
      };

  void _check() {
    if (version.trim().isEmpty) throw const FormatException('Q 표 묶음에 version이 없습니다');
    if (!tables.containsKey(defaultName)) throw FormatException('묶음에 기본 표 $defaultName이 없습니다');
    if (lowName != null && !tables.containsKey(lowName)) throw FormatException('묶음에 부족 표 $lowName이 없습니다');
    for (final MapEntry(key: name, value: t) in tables.entries) {
      if (t.waitsS.isEmpty || t.budgetsM.isEmpty || t.waitsS.any((w) => w <= 0) || t.budgetsM.any((b) => b <= 0)) {
        throw FormatException('표 $name의 행동 목록이 틀렸습니다');
      }
      for (final e in t.extra) {
        if (!QTable.extraSizes.containsKey(e)) throw FormatException('표 $name에 모르는 특징 $e');
      }
      if (t.actions.length != t.stateCount) {
        throw FormatException('표 $name의 상태 수가 ${t.stateCount}가 아닙니다: ${t.actions.length}');
      }
      final actionCount = t.waitsS.length * t.budgetsM.length;
      if (t.actions.any((a) => a < 0 || a >= actionCount)) throw FormatException('표 $name에 없는 행동 번호가 있습니다');
    }
  }
}
```

- [ ] **Step 5: createPolicy 확장** — `policy_registry.dart` 23행 시그니처와 `q_table` 분기

```dart
/// [extraQTables]: 상수 표(q_tables.dart)보다 먼저 찾는 표. 서버에서 받은 표를 실험 화면이 별칭(server·server_low)으로
/// 실어 보낸다(2026-12-11). 위치 인자로 둔 것은 기존 호출(params까지만 넘김)을 그대로 두려는 것이다.
CollectionPolicy createPolicy(String id,
    [Map<String, String> params = const {}, Map<String, QTable> extraQTables = const {}]) {
```

```dart
    case 'q_table':
      // Q-학습으로 배운 표(2026-12-01). 표는 research가 만든 q_tables.dart에 이름으로 들어 있고, 서버에서 받은 표는
      // extraQTables로 온다(2026-12-11). table_low를 주면 배터리 20% 미만에서 그 표로 바꾼다.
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
```

- [ ] **Step 6: 묶음 도구** — `lib/src/cli/qtable_bundle_cli.dart`

```dart
import 'dart:convert';
import 'dart:io';

import '../policies/q_table_bundle.dart';
import '../policies/q_tables.dart';

/// 앱에 든 상수 표로 서버용 묶음 JSON을 만든다(지금 고정 표를 그대로 서버에 올려 보는 용도).
Map<String, Object?> exportBuiltInBundle({required String defaultName, String? lowName, required String version}) {
  QTableBundle bundle;
  final names = [defaultName, ?lowName];
  for (final n in names) {
    if (!qTables.containsKey(n)) throw ArgumentError('앱에 없는 표: $n (가능: ${qTables.keys.join(', ')})');
  }
  bundle = QTableBundle(
    version: version,
    defaultName: defaultName,
    lowName: lowName,
    tables: {for (final n in names) n: qTables[n]!},
  );
  return bundle.toJson();
}

/// 묶음의 표가 앱에 든 같은 이름 표와 행동까지 같은지 본다. 같으면 0, 다르거나 앱에 없는 이름이면 1.
int checkBundleAgainstBuiltIn(QTableBundle bundle, StringSink out) {
  var failed = false;
  for (final MapEntry(key: name, value: table) in bundle.tables.entries) {
    final builtIn = qTables[name];
    if (builtIn == null) {
      out.writeln('$name: 앱에 같은 이름 표가 없습니다');
      failed = true;
    } else if (jsonEncode(builtIn.toJson()) != jsonEncode(table.toJson())) {
      out.writeln('$name: 앱의 표와 다릅니다');
      failed = true;
    } else {
      out.writeln('$name: 같음');
    }
  }
  return failed ? 1 : 0;
}

/// `export --default <이름> [--low <이름>] --version <문자열> --out <파일>` 또는 `check <파일>`. 사용법 오류는 64.
int runQTableBundleCli(List<String> args, StringSink out) {
  String? opt(String name) {
    final i = args.indexOf(name);
    return i >= 0 && i + 1 < args.length ? args[i + 1] : null;
  }

  if (args.isNotEmpty && args.first == 'export') {
    final def = opt('--default'), version = opt('--version'), path = opt('--out');
    if (def == null || version == null || path == null) {
      out.writeln('사용법: export --default <이름> [--low <이름>] --version <문자열> --out <파일>');
      return 64;
    }
    final json = exportBuiltInBundle(defaultName: def, lowName: opt('--low'), version: version);
    File(path)
      ..parent.createSync(recursive: true)
      ..writeAsStringSync(jsonEncode(json));
    out.writeln('$path 에 묶음을 썼다 (version $version)');
    return 0;
  }
  if (args.length == 2 && args.first == 'check') {
    final json = jsonDecode(File(args[1]).readAsStringSync()) as Map<String, Object?>;
    return checkBundleAgainstBuiltIn(QTableBundle.fromJson(json), out);
  }
  out.writeln('사용법: qtable_bundle export ... | check <파일>');
  return 64;
}
```

`bin/qtable_bundle.dart`:

```dart
import 'dart:io';

import 'package:footstep_core/src/cli/qtable_bundle_cli.dart';

/// Q 표 묶음 도구(2026-12-11). `dart run footstep_core:qtable_bundle export|check ...`.
void main(List<String> args) => exitCode = runQTableBundleCli(args, stdout);
```

`lib/footstep_core.dart`에 `export 'src/policies/q_table_bundle.dart';`와 `export 'src/cli/qtable_bundle_cli.dart' show exportBuiltInBundle, checkBundleAgainstBuiltIn, runQTableBundleCli;`를 더한다.

- [ ] **Step 7: 통과 확인** — `dart test test/policies/q_table_bundle_test.dart` PASS, `dart test` 전체 PASS, `dart analyze` 이슈 없음

- [ ] **Step 8: 커밋** — `git add packages/footstep_core && git commit -m "feat(footstep_core): Q 표 JSON·서버 묶음과 createPolicy의 실어 온 표"`

---

### Task 2: research — 학습한 표를 묶음 JSON으로 내보내기

**Files:**
- Modify: `research/analysis/qlearn.py` (`export_dart` 근처, `main`의 `--export` 처리)
- Test: `research/tests/test_qlearn.py`

**Interfaces:**
- Consumes: Task 1의 JSON 형식(`variant, lam, waitsS, budgetsM(null=무한), actions, extra, retry`, 묶음 `version, default, low, tables`)
- Produces: `table_dict(variant, lam, q, opts=BASE) -> dict`, `export_json(entries, path, default, low=None, version=None) -> dict`, CLI `--json-out PATH [--json-default NAME] [--json-low NAME]`

- [ ] **Step 1: 실패하는 테스트** — `test_qlearn.py` 끝에 추가(import 줄에 `export_json` 추가, 파일 위에 `import json` 없으면 추가)

```python
def test_export_json_bundle(tmp_path):
    o = Options(extra=("since",), retry=True)
    q = np.zeros((o.n_states, len(actions_for("fixed"))))
    q[:, 5] = 1.0
    out = tmp_path / "b.json"
    export_json([("a", "fixed", 0.7, q, o), ("b", "fixed", 1.0, q, o)], out, default="a", low="b", version="v1")
    data = json.loads(out.read_text(encoding="utf-8"))
    assert (data["version"], data["default"], data["low"]) == ("v1", "a", "b")
    t = data["tables"]["a"]
    assert t["budgetsM"] == [35.0, 50.0, 75.0, None]
    assert t["waitsS"] == [15, 30, 60, 120, 300, 600]
    assert t["actions"] == [5] * o.n_states
    assert t["extra"] == ["since"] and t["retry"] is True and t["lam"] == 0.7


def test_export_json_rejects_missing_default(tmp_path):
    o = Options()
    q = np.zeros((o.n_states, len(actions_for("fixed"))))
    with pytest.raises(ValueError):
        export_json([("a", "fixed", 0.7, q, o)], tmp_path / "b.json", default="zz")
```

- [ ] **Step 2: 실패 확인** — `cd research && .venv/Scripts/python -m pytest tests/test_qlearn.py -k export_json -q` → ImportError

- [ ] **Step 3: 구현** — `export_dart` 바로 아래(필요하면 파일 위에 `import json`, `from datetime import datetime, timezone`)

```python
def table_dict(variant: str, lam: float, q: np.ndarray, opts: Options = BASE) -> dict:
    """배운 표 하나를 JSON용 dict로(footstep_core QTable.fromJson이 읽는다). 행동 고르기는 export_dart와 같다.
    걸음 예산 무한대는 JSON에 쓸 수 없어 None(null)로 쓴다."""
    budgets = [None if math.isinf(b) else float(b) for b in BUDGETS_M] if variant != "none" else [None]
    return {"variant": variant, "lam": float(lam), "waitsS": list(WAITS_S), "budgetsM": budgets,
            "actions": [int(a) for a in q.argmax(axis=1)], "extra": list(opts.extra), "retry": bool(opts.retry)}


def export_json(entries: list[tuple], path: Path, default: str, low: str | None = None,
                version: str | None = None) -> dict:
    """배운 표들을 서버용 묶음 JSON 하나로 쓴다(2026-12-11, 서버 배포 1단계). 서버 qtable.dir/latest.json에 두면
    앱이 GET /api/qtables/latest로 받아 table=server(기본)·table_low=server_low(부족)로 쓴다."""
    tables = {name: table_dict(variant, lam, q, rest[0] if rest else BASE) for name, variant, lam, q, *rest in entries}
    if default not in tables:
        raise ValueError(f"기본 표 {default}가 내보낼 표에 없습니다: {list(tables)}")
    if low is not None and low not in tables:
        raise ValueError(f"부족 표 {low}가 내보낼 표에 없습니다: {list(tables)}")
    bundle = {"version": version or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "default": default, "low": low, "tables": tables}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(bundle, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return bundle
```

`main`에 인자를 더하고 `--export` 처리 끝을 바꾼다:

```python
    ap.add_argument("--json-out", default="", help="--export 표를 q_tables.dart 대신 서버용 묶음 JSON으로 쓴다")
    ap.add_argument("--json-default", default="", help="묶음의 기본 표 이름(없으면 --export 첫 표)")
    ap.add_argument("--json-low", default="", help="묶음의 배터리 부족 표 이름(없으면 없음)")
```

```python
        if args.json_out:
            bundle = export_json(entries, Path(args.json_out), default=args.json_default or entries[0][0],
                                 low=args.json_low or None)
            print(f"{args.json_out} 에 표 {len(entries)}개 묶음을 썼다 (version {bundle['version']})")
        else:
            export_dart(entries, append=args.append)
            print(f"{DART_TABLES} 에 {len(entries)}개 표를 {'더했다' if args.append else '썼다'}")
```

- [ ] **Step 4: 통과 확인** — `.venv/Scripts/python -m pytest tests/test_qlearn.py -q` PASS

- [ ] **Step 5: 커밋** — `git add research/analysis/qlearn.py research/tests/test_qlearn.py && git commit -m "feat(research): 학습한 Q 표를 서버용 묶음 JSON으로 내보내기"`

---

### Task 3: server — 최신 표 묶음 내려주기

**Files:**
- Create: `server/src/main/java/com/travelfootsteps/qtable/QTableBundleService.java`
- Create: `server/src/main/java/com/travelfootsteps/qtable/QTableController.java`
- Modify: `server/src/main/resources/application.yml` (끝에 `qtable.dir`)
- Test: `server/src/test/java/com/travelfootsteps/qtable/QTableBundleServiceTest.java`, `QTableControllerTest.java`
- Modify: `docs/api-spec.md` (엔드포인트 절 추가)

**Interfaces:**
- Consumes: Task 1·2의 묶음 JSON
- Produces: `GET /api/qtables/latest` → 200 `application/json`(파일 그대로) / 404(없거나 형식 틀림). 인증은 다른 `/api/**`처럼 Firebase ID Token.

- [ ] **Step 1: 실패하는 테스트** — `QTableBundleServiceTest.java`

```java
package com.travelfootsteps.qtable;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.file.Files;
import java.nio.file.Path;

import static org.assertj.core.api.Assertions.assertThat;

class QTableBundleServiceTest {

    static final String VALID = """
            {"version":"v1","default":"a","low":"b","tables":{"a":{"actions":[1]},"b":{"actions":[2]}}}""";

    @TempDir Path dir;

    QTableBundleService service() {
        return new QTableBundleService(dir.toString(), new ObjectMapper());
    }

    @Test
    void 파일이_없으면_비어_있다() {
        assertThat(service().latestJson()).isEmpty();
    }

    @Test
    void 형식이_맞으면_파일을_그대로_돌려준다() throws Exception {
        Files.writeString(dir.resolve("latest.json"), VALID);
        assertThat(service().latestJson()).contains(VALID);
    }

    @Test
    void 형식이_틀리면_비어_있다() throws Exception {
        Path file = dir.resolve("latest.json");
        Files.writeString(file, "{not json");
        assertThat(service().latestJson()).isEmpty();
        Files.writeString(file, "{\"version\":\"v1\",\"default\":\"zz\",\"tables\":{\"a\":{}}}");
        assertThat(service().latestJson()).isEmpty();
        Files.writeString(file, "{\"version\":\"\",\"default\":\"a\",\"tables\":{\"a\":{}}}");
        assertThat(service().latestJson()).isEmpty();
        Files.writeString(file, "{\"version\":\"v1\",\"default\":\"a\",\"low\":\"zz\",\"tables\":{\"a\":{}}}");
        assertThat(service().latestJson()).isEmpty();
    }
}
```

`QTableControllerTest.java` (PlacesControllerTest와 같은 틀)

```java
package com.travelfootsteps.qtable;

import com.travelfootsteps.auth.SecurityConfig;
import com.travelfootsteps.auth.TokenVerifier;
import com.travelfootsteps.support.StubTokenVerifier;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

import java.util.Optional;

import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.reset;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(QTableController.class)
@ActiveProfiles("test")
@Import({SecurityConfig.class, QTableControllerTest.TestBeans.class})
class QTableControllerTest {

    @TestConfiguration
    static class TestBeans {
        @Bean
        TokenVerifier tokenVerifier() {
            StubTokenVerifier stub = new StubTokenVerifier();
            stub.register("valid-token", "uid-123");
            return stub;
        }

        @Bean
        QTableBundleService qTableBundleService() {
            return mock(QTableBundleService.class);
        }
    }

    @Autowired MockMvc mockMvc;
    @Autowired QTableBundleService service;

    @BeforeEach
    void resetMock() {
        reset(service);
    }

    @Test
    void 최신_묶음을_JSON으로_내려준다() throws Exception {
        when(service.latestJson()).thenReturn(Optional.of("{\"version\":\"v1\",\"default\":\"a\",\"tables\":{}}"));
        mockMvc.perform(get("/api/qtables/latest").header("Authorization", "Bearer valid-token"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.version").value("v1"));
    }

    @Test
    void 묶음이_없으면_404() throws Exception {
        when(service.latestJson()).thenReturn(Optional.empty());
        mockMvc.perform(get("/api/qtables/latest").header("Authorization", "Bearer valid-token"))
                .andExpect(status().isNotFound());
    }

    @Test
    void 토큰이_없으면_막는다() throws Exception {
        mockMvc.perform(get("/api/qtables/latest")).andExpect(status().isUnauthorized());
    }
}
```

(다른 컨트롤러 테스트가 토큰 없음을 403으로 확인하면 그 값에 맞춘다.)

- [ ] **Step 2: 실패 확인** — `cd server && .\gradlew.bat test --tests "com.travelfootsteps.qtable.*"` → 컴파일 실패

- [ ] **Step 3: 서비스 구현** — `QTableBundleService.java`

```java
package com.travelfootsteps.qtable;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Optional;

/**
 * 연구 PC에서 학습한 Q 표 묶음(latest.json)을 서버 디스크에서 읽어 주는 서비스다(2026-12-11, 서버 배포 1단계).
 * 학습은 연구 PC의 {@code python -m analysis.qlearn --json-out}이 하고, 만든 파일을 {@code qtable.dir}에 복사하면
 * 다음 요청부터 앱이 새 표를 받는다. 서버는 표 내용을 해석하지 않고 형식만 확인해 그대로 넘긴다
 * (표를 쓰는 규칙은 앱의 footstep_core에 있고, 앱이 받을 때 다시 자세히 검사한다).
 *
 * <p>{@code @Service}: 스프링이 이 클래스를 빈(스프링이 만들어 들고 있는 객체)으로 등록하게 하는 표시다.
 * 컨트롤러는 생성자 인자로 이 빈을 받는다(의존성 주입). 요청-응답 흐름에서는 컨트롤러 다음, 디스크 앞에 있다.
 *
 * <p>{@code @Value("${qtable.dir:./data/qtables}")}: application.yml의 {@code qtable.dir} 값을 생성자 인자로 넣는다.
 * 콜론 뒤는 값이 없을 때 쓰는 기본값이다. DB를 쓰지 않는 이유: 표는 통째로 바뀌는 작은 파일 하나라
 * 테이블로 나눌 이점이 없고, 다음 단계(서버 학습)도 결과를 같은 디렉터리에 쓰면 된다.
 */
@Service
public class QTableBundleService {

    private static final Logger log = LoggerFactory.getLogger(QTableBundleService.class);
    static final String FILE_NAME = "latest.json";

    private final Path file;
    private final ObjectMapper objectMapper;

    // ObjectMapper: JSON을 읽고 쓰는 Jackson 객체. 스프링 부트가 빈으로 만들어 두므로 생성자 인자로 받기만 하면 된다.
    public QTableBundleService(@Value("${qtable.dir:./data/qtables}") String dir, ObjectMapper objectMapper) {
        this.file = Path.of(dir).toAbsolutePath().normalize().resolve(FILE_NAME);
        this.objectMapper = objectMapper;
    }

    /** 형식이 맞는 최신 묶음 JSON. 파일이 없거나 틀리면 비어 있다(앱은 캐시해 둔 표를 계속 쓴다). */
    public Optional<String> latestJson() {
        if (!Files.isRegularFile(file)) {
            return Optional.empty();
        }
        try {
            String json = Files.readString(file, StandardCharsets.UTF_8);
            if (!isValid(objectMapper.readTree(json))) {
                log.warn("Q 표 묶음 형식이 틀려 내려주지 않습니다: {}", file);
                return Optional.empty();
            }
            return Optional.of(json);
        } catch (IOException e) {
            log.warn("Q 표 묶음을 읽지 못했습니다: {} ({})", file, e.getMessage());
            return Optional.empty();
        }
    }

    /** version(빈 문자열 아님), default(tables에 있는 이름), low(없거나 tables에 있는 이름), tables(객체)를 확인한다. */
    static boolean isValid(JsonNode root) {
        if (root == null || !root.isObject()) {
            return false;
        }
        JsonNode version = root.get("version");
        JsonNode def = root.get("default");
        JsonNode tables = root.get("tables");
        if (version == null || !version.isTextual() || version.asText().isBlank()) {
            return false;
        }
        if (def == null || !def.isTextual() || tables == null || !tables.isObject() || !tables.has(def.asText())) {
            return false;
        }
        JsonNode low = root.get("low");
        return low == null || low.isNull() || (low.isTextual() && tables.has(low.asText()));
    }
}
```

- [ ] **Step 4: 컨트롤러 구현** — `QTableController.java`

```java
package com.travelfootsteps.qtable;

import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 앱이 최신 Q 표 묶음을 받아 가는 엔드포인트다(2026-12-11, 서버 배포 1단계).
 *
 * <p>{@code @RestController}: 메서드 반환값을 화면(HTML)이 아니라 응답 본문으로 바로 쓰는 컨트롤러라는 표시다.
 * 요청은 먼저 FirebaseAuthFilter(인증 필터)를 지나고, 토큰이 맞을 때만 이 메서드까지 온다 — 컨트롤러는 인증을 모른다.
 * {@code @RequestMapping("/api/qtables")}: 이 클래스 메서드들의 공통 경로 앞부분이다.
 * {@code @RequiredArgsConstructor}(lombok): final 필드를 받는 생성자를 만들어 주어, 스프링이 서비스 빈을 넣는다.
 */
@RestController
@RequestMapping("/api/qtables")
@RequiredArgsConstructor
public class QTableController {

    private final QTableBundleService service;

    // produces = JSON: 응답 Content-Type을 application/json으로 둔다. 본문은 파일 문자열 그대로라
    // 객체로 바꿨다가 다시 JSON으로 쓰는 과정이 없다(숫자 표기 등이 바뀌지 않는다).
    // ResponseEntity: 상태 코드까지 직접 고르는 응답. 묶음이 없으면 404로 알려 앱이 캐시를 계속 쓰게 한다.
    @GetMapping(value = "/latest", produces = MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<String> latest() {
        return service.latestJson()
                .map(ResponseEntity::ok)
                .orElseGet(() -> ResponseEntity.notFound().build());
    }
}
```

`application.yml` 끝에:

```yaml

# 학습한 Q 표 묶음(latest.json)을 두는 디렉터리(QTableBundleService). 연구 PC에서
# `python -m analysis.qlearn --export ... --json-out <파일>`로 만든 파일을 여기에 latest.json으로 복사한다.
qtable:
  dir: ${QTABLE_DIR:./data/qtables}
```

`server/.gitignore`(또는 루트 `.gitignore`)가 `data/`를 이미 무시하는지 확인하고, 아니면 `server/data/`를 더한다.

`docs/api-spec.md`에 절 추가:

```markdown
## Q 표 묶음

### GET /api/qtables/latest

서버 `qtable.dir`(환경변수 `QTABLE_DIR`, 기본 `./data/qtables`)의 `latest.json`을 그대로 내려준다(2026-12-11).
연구 PC가 `python -m analysis.qlearn --export ... --json-out <파일>`로 만든다.

- 200: `{"version": "...", "default": "<기본 표 이름>", "low": "<부족 표 이름>|null", "tables": {"<이름>": {"variant", "lam", "waitsS", "budgetsM"(무한대는 null), "actions", "extra", "retry"}}}`
- 404: 파일이 없거나 형식이 틀림(앱은 마지막으로 받은 표를 계속 쓴다)
- 인증: Firebase ID Token(다른 `/api/**`와 같음)
```

- [ ] **Step 5: 통과 확인** — `.\gradlew.bat test --tests "com.travelfootsteps.qtable.*"` PASS

- [ ] **Step 6: 커밋** — `git add server docs/api-spec.md && git commit -m "feat(server): 학습한 Q 표 묶음을 내려주는 GET /api/qtables/latest"`

---

### Task 4: app — 내려받기·캐시·실험 화면에서 서버 표로 기록

**Files:**
- Create: `app/lib/features/footsteps/qtable/qtable_api.dart`, `qtable_cache.dart`, `server_qtables.dart`
- Modify: `app/lib/features/footsteps/recording/policy_choice.dart`
- Modify: `app/lib/features/footsteps/recording/session_recorder_factory.dart:40`, `app/lib/features/footsteps/trip/trip_recording_task_handler.dart:66`
- Create: `app/lib/features/footsteps/lab/lab_qtable_panel.dart`; Modify: `app/lib/features/footsteps/lab/lab_page.dart`
- Test: `app/test/footsteps/qtable/qtable_test.dart` (기존 테스트 폴더 구조에 맞춰 위치 조정)

**Interfaces:**
- Consumes: Task 1 `QTableBundle`, `serverQTableName`, `serverLowQTableName`, `createPolicy(id, params, extraQTables)`; Task 3 `GET /api/qtables/latest`
- Produces:
  - `Future<QTableBundle?> fetchQTableBundle(Dio dio)` (404 → null)
  - `class QTableCache { QTableCache(Directory dir); Future<QTableBundle?> read(); Future<void> write(QTableBundle); }`
  - `PolicyChoice(..., qTables: Map<String, QTable>, qTableVersion: String?)`
  - `PolicyChoice withServerTables(PolicyChoice choice, QTableBundle? bundle)`
  - `serverQTableProvider` (AsyncNotifier, 상태 `QTableBundle?`, 메서드 `Future<void> refresh()`)

- [ ] **Step 1: 실패하는 테스트** — `qtable_test.dart`

```dart
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:app/features/footsteps/qtable/qtable_api.dart';
import 'package:app/features/footsteps/qtable/qtable_cache.dart';
import 'package:app/features/footsteps/qtable/server_qtables.dart';
import 'package:app/features/footsteps/recording/policy_choice.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:footstep_core/footstep_core.dart';

QTable table(double lam) => QTable(
      variant: 'fixed',
      lam: lam,
      waitsS: const [15, 30, 60, 120, 300, 600],
      budgetsM: const [35.0, 50.0, 75.0, double.infinity],
      actions: List.filled(576, 5),
      extra: const ['since'],
      retry: true,
    );

QTableBundle bundle() =>
    QTableBundle(version: 'v1', defaultName: 'a', lowName: 'b', tables: {'a': table(0.7), 'b': table(1)});

class _Adapter implements HttpClientAdapter {
  _Adapter(this.status, this.body);
  final int status;
  final String body;
  String? path;

  @override
  Future<ResponseBody> fetch(RequestOptions options, Stream<Uint8List>? requestStream, Future<void>? cancelFuture) async {
    path = options.path;
    return ResponseBody.fromString(body, status, headers: {
      Headers.contentTypeHeader: [Headers.jsonContentType],
    });
  }

  @override
  void close({bool force = false}) {}
}

void main() {
  test('GET /api/qtables/latest를 묶음으로 읽는다', () async {
    final adapter = _Adapter(200, jsonEncode(bundle().toJson()));
    final dio = Dio(BaseOptions(baseUrl: 'http://test'))..httpClientAdapter = adapter;
    final got = await fetchQTableBundle(dio);
    expect(adapter.path, '/api/qtables/latest');
    expect(got!.version, 'v1');
  });

  test('서버에 묶음이 없으면(404) null', () async {
    final dio = Dio(BaseOptions(baseUrl: 'http://test'))..httpClientAdapter = _Adapter(404, '');
    expect(await fetchQTableBundle(dio), isNull);
  });

  test('캐시는 쓰고 다시 읽으면 같고, 깨진 파일은 null', () async {
    final dir = await Directory.systemTemp.createTemp('qtable');
    addTearDown(() => dir.delete(recursive: true));
    final cache = QTableCache(dir);
    expect(await cache.read(), isNull);
    await cache.write(bundle());
    expect((await cache.read())!.toJson(), bundle().toJson());
    await File('${dir.path}/qtables/latest.json').writeAsString('{broken');
    expect(await cache.read(), isNull);
  });

  test('table=server·server_low를 묶음 표로 바꿔 싣고 버전을 남긴다', () {
    const choice = PolicyChoice(
      policyId: 'q_table',
      detectorId: 'os',
      policyParams: {'table': serverQTableName, 'table_low': serverLowQTableName},
    );
    final resolved = withServerTables(choice, bundle());
    expect(resolved.qTables.keys, [serverQTableName, serverLowQTableName]);
    expect(resolved.qTableVersion, 'v1');
    expect(createPolicy('q_table', resolved.corePolicyParams, resolved.qTables).id, 'q_table');
  });

  test('서버 표를 골랐는데 묶음이 없으면 StateError, 상수 표만 쓰면 그대로', () {
    const server = PolicyChoice(policyId: 'q_table', detectorId: 'os', policyParams: {'table': serverQTableName});
    expect(() => withServerTables(server, null), throwsStateError);
    final builtIn = PolicyChoice(policyId: 'q_table', detectorId: 'os', policyParams: {'table': qTables.keys.first});
    expect(withServerTables(builtIn, bundle()), same(builtIn));
  });

  test('PolicyChoice는 실은 표까지 JSON 왕복이 같고, 표가 없으면 예전 모양 그대로다', () {
    final resolved = withServerTables(
      const PolicyChoice(policyId: 'q_table', detectorId: 'os', policyParams: {'table': serverQTableName}),
      bundle(),
    );
    final back = PolicyChoice.fromJson(jsonDecode(jsonEncode(resolved.toJson())) as Map<String, Object?>);
    expect(back, resolved);
    expect(back.qTables[serverQTableName]!.toJson(), table(0.7).toJson());
    const plain = PolicyChoice(policyId: 'fixed_5m', detectorId: 'os');
    expect(plain.toJson().containsKey('qTables'), isFalse);
    expect(PolicySensorNeeds.of(resolved).osSteps, isTrue);
  });
}
```

- [ ] **Step 2: 실패 확인** — `cd app && flutter test test/footsteps/qtable/qtable_test.dart` → 컴파일 실패

- [ ] **Step 3: API·캐시** — `qtable_api.dart`

```dart
import 'package:dio/dio.dart';
import 'package:footstep_core/footstep_core.dart';

/// 서버의 최신 Q 표 묶음(GET /api/qtables/latest, 2026-12-11). 서버에 묶음이 없으면(404) null.
/// 형식이 틀리면 QTableBundle.fromJson이 FormatException을 던진다.
Future<QTableBundle?> fetchQTableBundle(Dio dio) async {
  try {
    final response = await dio.get<Map<String, dynamic>>('/api/qtables/latest');
    return QTableBundle.fromJson(response.data!);
  } on DioException catch (e) {
    if (e.response?.statusCode == 404) return null;
    rethrow;
  }
}
```

`qtable_cache.dart`

```dart
import 'dart:convert';
import 'dart:io';

import 'package:footstep_core/footstep_core.dart';

/// 내려받은 Q 표 묶음을 파일 하나로 둔다. 서버에 닿지 않아도 마지막으로 받은 표로 기록할 수 있게 한다.
class QTableCache {
  QTableCache(this.dir);

  final Directory dir;

  File get _file => File('${dir.path}/qtables/latest.json');

  /// 저장된 묶음. 없거나 깨졌으면 null.
  Future<QTableBundle?> read() async {
    if (!await _file.exists()) return null;
    try {
      return QTableBundle.fromJson(jsonDecode(await _file.readAsString()) as Map<String, Object?>);
    } on FormatException {
      return null;
    }
  }

  Future<void> write(QTableBundle bundle) async {
    await _file.parent.create(recursive: true);
    await _file.writeAsString(jsonEncode(bundle.toJson()));
  }
}
```

- [ ] **Step 4: PolicyChoice 확장** — 필드·생성자·toJson·fromJson·==·hashCode

```dart
  const PolicyChoice({
    required this.policyId,
    required this.detectorId,
    this.policyParams = const {},
    this.detectorParams = const {},
    this.qTables = const {},
    this.qTableVersion,
  });

  /// 서버에서 받아 실어 보내는 Q 표(별칭 server·server_low → 표, 2026-12-11). 기록 서비스 isolate는 화면의 메모리를
  /// 못 보므로 표 내용을 설정에 담아 넘긴다. meta.json에도 그대로 남아 어떤 표로 기록했는지 다시 볼 수 있다.
  final Map<String, QTable> qTables;

  /// [qTables]를 받은 서버 묶음의 version. 상수 표만 쓰면 null.
  final String? qTableVersion;
```

```dart
  Map<String, Object?> toJson() => {
        'policyId': policyId,
        'policyParams': policyParams,
        'detectorId': detectorId,
        'detectorParams': detectorParams,
        if (qTables.isNotEmpty) 'qTables': {for (final e in qTables.entries) e.key: e.value.toJson()},
        if (qTableVersion != null) 'qTableVersion': qTableVersion,
      };

  factory PolicyChoice.fromJson(Map<String, Object?> json) => PolicyChoice(
        policyId: json['policyId'] as String,
        detectorId: json['detectorId'] as String,
        policyParams: Map<String, String>.from(json['policyParams'] as Map? ?? const {}),
        detectorParams: Map<String, String>.from(json['detectorParams'] as Map? ?? const {}),
        qTables: {
          for (final e in ((json['qTables'] as Map?) ?? const {}).entries)
            e.key as String: QTable.fromJson((e.value as Map).cast<String, Object?>()),
        },
        qTableVersion: json['qTableVersion'] as String?,
      );
```

`==`에 `other.qTableVersion == qTableVersion && _tablesKey(other.qTables) == _tablesKey(qTables)`를 더하고 `hashCode`에 `qTableVersion`을 더한다:

```dart
  static String _tablesKey(Map<String, QTable> tables) =>
      jsonEncode({for (final e in tables.entries) e.key: e.value.toJson()});
```

(파일 위 import: `dart:convert`의 `jsonEncode`, `footstep_core`에서 `QTable, qTables`.) `_qTableUsesSteps`는 `(choice.qTables[name] ?? qTables[name])?.variant`로 바꾼다(`name = choice.policyParams['table']`).

- [ ] **Step 5: 별칭 해석·상태** — `server_qtables.dart`

```dart
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:footstep_core/footstep_core.dart';
import 'package:path_provider/path_provider.dart';

import '../../../core/network/api_client.dart';
import '../recording/policy_choice.dart';
import 'qtable_api.dart';
import 'qtable_cache.dart';

/// 정책 파라미터가 서버 표 별칭(server·server_low)을 쓰면 [bundle]의 표를 실어 버전과 함께 돌려준다.
/// 별칭을 안 쓰면 [choice]를 그대로 돌려준다. 별칭을 썼는데 묶음이 없으면 StateError(기록 시작 전에 화면에 알린다).
PolicyChoice withServerTables(PolicyChoice choice, QTableBundle? bundle) {
  if (choice.policyId != 'q_table') return choice;
  final used = [choice.policyParams['table'], choice.policyParams['table_low']]
      .whereType<String>()
      .where((n) => n == serverQTableName || n == serverLowQTableName)
      .toList();
  if (used.isEmpty) return choice;
  if (bundle == null) throw StateError('서버 점수표를 아직 받지 않았습니다. [서버에서 다시 받기]를 눌러 주세요.');
  final aliases = bundle.aliasTables;
  for (final n in used) {
    if (!aliases.containsKey(n)) throw StateError('서버 묶음 ${bundle.version}에 $n 표가 없습니다.');
  }
  return PolicyChoice(
    policyId: choice.policyId,
    detectorId: choice.detectorId,
    policyParams: choice.policyParams,
    detectorParams: choice.detectorParams,
    qTables: {for (final n in used) n: aliases[n]!},
    qTableVersion: bundle.version,
  );
}

/// 서버 Q 표 묶음 상태. 처음엔 캐시를 읽고, [refresh]가 서버에서 받아 캐시를 바꾼다.
class ServerQTableNotifier extends AsyncNotifier<QTableBundle?> {
  Future<QTableCache> _cache() async => QTableCache(await getApplicationSupportDirectory());

  @override
  Future<QTableBundle?> build() async => (await _cache()).read();

  /// 서버에서 받는다. 서버에 묶음이 없으면 캐시를 그대로 두고, 네트워크 오류는 던져 화면이 알린다(상태는 이전 값 유지).
  Future<void> refresh() async {
    final fetched = await fetchQTableBundle(ref.read(apiClientProvider));
    if (fetched == null) return;
    await (await _cache()).write(fetched);
    state = AsyncData(fetched);
  }
}

final serverQTableProvider = AsyncNotifierProvider<ServerQTableNotifier, QTableBundle?>(ServerQTableNotifier.new);
```

(기존 AsyncNotifier 사용 예를 `grep -rn "extends AsyncNotifier" app/lib`로 보고 Riverpod 3 문법에 맞춘다.)

- [ ] **Step 6: 호출부** — 세 곳에 실은 표를 넘긴다

`session_recorder_factory.dart:40`: `final policy = createPolicy(choice.policyId, choice.corePolicyParams, choice.qTables);`
`trip_recording_task_handler.dart:66`: `policy: createPolicy(choice.policyId, choice.corePolicyParams, choice.qTables),`
`lab_page.dart` `_policyChoice()`:

```dart
    final picked = PolicyChoice(policyId: _policyId, policyParams: params, detectorId: _detectorId);
    final choice = withServerTables(picked, ref.read(serverQTableProvider).value);
    createPolicy(_policyId, choice.corePolicyParams, choice.qTables);
```

- [ ] **Step 7: 실험 화면 패널** — `lab_qtable_panel.dart`

```dart
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:footstep_core/footstep_core.dart';

import '../qtable/server_qtables.dart';

/// 서버 점수표 상태와 [서버에서 다시 받기](2026-12-11). 정책 q_table에 table=server table_low=server_low를 주면 이 표로 기록한다.
class LabQTablePanel extends ConsumerStatefulWidget {
  const LabQTablePanel({super.key, required this.enabled});

  final bool enabled;

  @override
  ConsumerState<LabQTablePanel> createState() => _LabQTablePanelState();
}

class _LabQTablePanelState extends ConsumerState<LabQTablePanel> {
  bool _busy = false;
  String? _message;

  Future<void> _refresh() async {
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await ref.read(serverQTableProvider.notifier).refresh();
    } catch (e) {
      _message = '받지 못했어요: $e';
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final bundle = ref.watch(serverQTableProvider).value;
    final message = _message;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          bundle == null
              ? '서버 점수표: 아직 없음'
              : '서버 점수표: ${bundle.version} · 기본 ${bundle.defaultName}'
                  '${bundle.lowName == null ? '' : ' · 부족 ${bundle.lowName}'}',
          key: const Key('lab-qtable-status'),
        ),
        const Text('정책 q_table에 table=$serverQTableName table_low=$serverLowQTableName 를 적으면 이 표로 기록해요.'),
        TextButton(
          key: const Key('lab-qtable-refresh'),
          onPressed: widget.enabled && !_busy ? _refresh : null,
          child: Text(_busy ? '받는 중…' : '서버에서 다시 받기'),
        ),
        if (message != null) Text(message, style: TextStyle(color: Theme.of(context).colorScheme.error)),
      ],
    );
  }
}
```

`lab_page.dart`의 `LabModePanel(...)` 다음에 `const SizedBox(height: 8), LabQTablePanel(enabled: !_running && !_busy),`를 넣는다.

- [ ] **Step 8: 통과 확인** — `flutter test test/footsteps/qtable/qtable_test.dart` PASS, `flutter test` 전체 PASS, `dart analyze` 새 이슈 없음

- [ ] **Step 9: 커밋** — `git add app && git commit -m "feat(app): 서버 Q 표 묶음을 받아 실험 화면 정책 실행에 쓴다"`

---

### Task 5: 끝까지 확인·문서·PR

**Files:**
- Create: `docs/research/qtable-server-guide.md`

- [ ] **Step 1: 고정 표로 묶음 만들기** — `cd packages/footstep_core && dart run footstep_core:qtable_bundle export --default fixed_since_sq_retry_l0.7_e5 --low fixed_since_sq_retry_l1_e5 --version frozen-2026-12-02 --out ../../server/data/qtables/latest.json` → 파일 생성, `check` 결과 두 표 "같음"

- [ ] **Step 2: 다시 배운 표가 고정 표와 같은지** — `cd research && .venv/Scripts/python -m analysis.qlearn --export "fixed_since_sq_retry_l0.7_e5=fixed:0.7:since+square+retry:seeds=5,fixed_since_sq_retry_l1_e5=fixed:1:since+square+retry:seeds=5" --json-out results/qtables/retrain.json --json-low fixed_since_sq_retry_l1_e5` 후 `dart run footstep_core:qtable_bundle check ../../research/results/qtables/retrain.json` → "같음"이면 PC 학습 → 서버 → 앱 경로가 고정 표를 그대로 재현한다는 확인. 다르면 차이를 가이드에 적는다(표를 바꾸지 않는다).

- [ ] **Step 3: 가이드 작성** — `docs/research/qtable-server-guide.md`: 묶음 형식, 만드는 두 방법(qlearn `--json-out`, `qtable_bundle export`), 서버에 두는 곳(`QTABLE_DIR`/`latest.json`), 앱에서 쓰는 법(실험 화면 [서버에서 다시 받기] → `table=server table_low=server_low`), meta.json의 `qTables`·`qTableVersion`, 2단계(서버 학습)로 이어지는 지점, Step 2 결과.

- [ ] **Step 4: 전체 확인** — footstep_core `dart test`, research `pytest`, server `.\gradlew.bat test --tests "com.travelfootsteps.qtable.*"`(전체는 CI), app `flutter test`, `dart analyze`(app·footstep_core)

- [ ] **Step 5: 커밋·푸시·PR** — 가이드 커밋, `git log --format=%B master..qserver`에 AI 트레일러가 없는지 확인, `git push -u origin qserver`, `gh pr create --base master`

- [ ] **Step 6: Codex 리뷰** — `codex review --base master` 결과를 실제 파일로 검증하고, 맞는 지적만 고쳐 커밋·푸시
