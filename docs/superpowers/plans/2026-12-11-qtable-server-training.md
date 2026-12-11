# Q 표 서버 학습(2단계) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 폰이 올린 정답 기록 세션으로 서버가 Q 표를 다시 배우고, 지금 표보다 나쁘지 않으면 `latest.json`을 바꿔 앱이 1단계 경로로 받게 한다.

**Architecture:** 학습 알고리즘은 재생과 완전히 일치하도록 검증된 `research/analysis/qlearn.py`를 그대로 쓴다(Java로 다시 짜면 그 일치가 깨진다). Spring 서버는 ① 세션 zip을 받아 검사해 `qtable.sessions-dir`에 풀고 ② 학습 요청이 오면 하위 프로세스로 `python -m analysis.server_train`을 돌리고 ③ 결과 보고서가 "통과"이고 묶음 형식이 맞으면 `qtable.dir/latest.json`을 바꾼다(이전 표는 `history/`에 남긴다). 앱은 실험 화면에서 세션 올리기·학습 시작·학습 상태 보기를 한다.

**Tech Stack:** Python 3(numpy·pandas, 기존 research 환경), Spring Boot 3(Java 21, ProcessBuilder, multipart), Flutter(Dio, archive).

## Global Constraints

- 학습 설정은 고정 표(`q-table-freeze.md`)와 같다: `fixed` λ 0.7(기본)·1(배터리 부족), 특징 `since+square+retry`, 120바퀴, 씨앗 0~4 평균.
- 서버 배포는 하지 않는다. 로컬 서버에서 `QTABLE_TRAIN_PYTHON`을 줘야 학습이 켜진다(안 주면 학습 API는 503).
- 세션 데이터(`server/data/`)는 커밋하지 않는다. 좌표를 출력·커밋하지 않는다.
- 서버 프로덕션 코드에는 Spring 학습용 주석을 단다. 앱 분석은 `dart analyze`.
- 여행 기록 모드 정책과 앱 상수 표(`q_tables.dart`)는 바꾸지 않는다.

## 설계 결정

| 결정 | 이유 |
|---|---|
| 학습은 Python 하위 프로세스 | qlearn 시뮬레이터는 Dart 재생과 14/14 일치가 검증됐다. Java 이식은 며칠 걸리고 일치를 다시 증명해야 한다. |
| 정답 기록(groundTruth)만 받는다 | 시뮬레이터가 아무 행동이나 시험하려면 1초 GPS가 있어야 한다. 정책 모드 기록은 3단계 과제다. |
| 자동 선별: 정상 종료, 10분 이상, 정답 점 초당 0.3개 이상, 걸음 100 이상 | 기존 학습 세션 18개는 모두 통과하고, 몇 초짜리·걸음 0 세션은 빠진다(2026-12-11 확인). |
| 교체 조건: 학습 세션 재생에서 걷기 P95 중앙값과 시간당 측위가 지금 표보다 10% 넘게 나빠지지 않을 것, 세션 5개 이상 | 망가진 표가 바로 폰에 가는 것을 막는 안전장치. 학습 세션으로 재는 것이라 일반화 성능 보장은 아니다(한 세션씩 빼는 평가는 14배 오래 걸려 연구 PC 몫으로 둔다). |
| 학습은 한 번에 하나, 상태는 메모리 | 학습 하나에 약 4분, CPU를 다 쓴다. 서버를 다시 켜면 상태는 사라지지만 보고서 파일은 남는다. |
| 업로드 크기 한도 64MB | accel.csv가 시간당 약 26MB(압축 전). 채팅 사진 5MB 한도는 MessageService가 따로 검사한다. |

## 파일 구조

- Create `research/analysis/server_train.py` — 세션 선별, 학습, 지금 표와 비교, 묶음·보고서 쓰기.
- Create `research/tests/test_server_train.py`
- Create `server/src/main/java/com/travelfootsteps/qtable/TrainingSessionStore.java` — zip 검사·풀기·목록.
- Create `server/src/main/java/com/travelfootsteps/qtable/TrainingProcessRunner.java` (인터페이스) + `ProcessTrainingRunner.java`
- Create `server/src/main/java/com/travelfootsteps/qtable/QTableTrainingService.java` — 학습 작업 하나, 상태, 교체.
- Modify `server/.../qtable/QTableController.java` — 엔드포인트 4개 추가.
- Modify `server/src/main/resources/application.yml`, `server/.env.example`, `docs/api-spec.md`
- Tests: `TrainingSessionStoreTest`, `QTableTrainingServiceTest`, `QTableControllerTest`
- Modify `app/lib/features/footsteps/qtable/qtable_api.dart` — 올리기·학습 시작·상태·목록.
- Modify `app/lib/features/footsteps/lab/lab_sessions_panel.dart` — 정답 기록 세션에 [서버에 올리기].
- Modify `app/lib/features/footsteps/lab/lab_qtable_panel.dart` — [서버에서 다시 학습]·학습 상태.
- Test `app/test/footsteps/qtable_test.dart`
- Modify `docs/research/qtable-server-guide.md`

## API

| 메서드·경로 | 요청 | 응답 |
|---|---|---|
| `POST /api/qtables/sessions` | multipart `file` = 세션 폴더 zip | 201 `{sessionId, created:true}` · 이미 있으면 200 `created:false` · 형식 틀림 400 |
| `GET /api/qtables/sessions` | — | 200 `{sessionIds:[...]}` |
| `POST /api/qtables/train` | — | 202 상태 · 이미 학습 중 409 · 학습 꺼짐 503 |
| `GET /api/qtables/train` | — | 200 상태 `{state, startedAt, finishedAt, version, message, report}` |

`state`: `IDLE`·`RUNNING`·`PUBLISHED`(새 표로 바꿈)·`REJECTED`(비교에서 떨어져 그대로 둠)·`FAILED`.

## 보고서(`train-report.json`)

```json
{"version": "2026-12-11T10:00:00Z", "accepted": true, "reason": "...",
 "sessions": ["2026...-groundTruth"], "skipped": [{"session": "...", "reason": "..."}],
 "candidate": {"walkP95Median": 9.1, "fixesPerHour": 85.7},
 "current": {"version": "frozen-2026-12-02", "walkP95Median": 9.1, "fixesPerHour": 85.7},
 "seconds": 230.5}
```

---

### Task 1: research `server_train.py`

- [ ] 실패하는 테스트: 선별(짧은·걸음 없는·정책 모드·`.`로 시작하는 폴더는 빠짐), 표 → one-hot Q 되돌리기(행동이 같음), 비교 규칙(10% 경계, 지금 표 없음, 세션 5개 미만), `run`이 묶음·보고서를 쓰고 `--seeds 1 --epochs 2`로 끝까지 돈다.
- [ ] 구현: `SPECS`, `check_session`, `select_sessions`, `table_q`, `score`, `decide`, `run`, `main`. 묶음은 `qlearn.export_json`으로 쓴다.
- [ ] `pytest tests/test_server_train.py` 통과, 전체 pytest 통과. 커밋.

### Task 2: server 세션 받기

- [ ] `TrainingSessionStoreTest`: 평평한 zip·폴더 하나 아래 zip 모두 받음, 모르는 파일은 버림, meta.json 없음·mode가 groundTruth 아님·sessionId 형식 틀림·필수 파일 없음은 거절, 같은 세션 두 번은 `created=false`, 풀린 크기 한도 초과 거절, 목록은 정렬.
- [ ] 구현 후 테스트 통과. 커밋.

### Task 3: server 학습 작업

- [ ] `QTableTrainingServiceTest`(가짜 runner, 같은 스레드 실행기): 꺼져 있으면 예외, 통과 보고서면 latest 교체·이전 표 history 보관·`PUBLISHED`, 떨어지면 latest 그대로·`REJECTED`, 종료 코드 0 아님·묶음 형식 틀림이면 `FAILED`, 실행 중 다시 시작하면 예외, 명령줄에 경로·추가 인자가 들어간다.
- [ ] `ProcessTrainingRunner`(로그 파일로 출력, 시간 초과 시 강제 종료).
- [ ] 컨트롤러 엔드포인트 4개 + `QTableControllerTest`(201/200/400, 202/409/503, 상태, 토큰 없음 401).
- [ ] application.yml(`qtable.sessions-dir`, `qtable.train.*`, multipart 64MB), `.env.example`, api-spec. 커밋.

### Task 4: app

- [ ] `qtable_api.dart`: `uploadTrainingSession`, `fetchTrainingSessionIds`, `startTraining`, `fetchTrainingStatus` + `TrainingStatus`. 테스트(경로·multipart·409를 상태로 읽기).
- [ ] 세션 패널: 정상 종료한 groundTruth 세션에만 [서버에 올리기] 아이콘. 실험 화면 점수표 패널: [서버에서 다시 학습]·[학습 상태 보기]와 상태 줄.
- [ ] `flutter test`, `dart analyze`. 커밋.

### Task 5: 끝까지 확인과 문서

- [ ] 연구 세션 18개를 `server/data/qtables/sessions`에 복사하고 서버를 띄워(또는 `server_train`을 서버와 같은 인자로) 학습 → 보고서·고정 표와 행동 비교를 기록한다.
- [ ] `qtable-server-guide.md`에 2단계 사용법과 결과. Codex 리뷰. PR.
