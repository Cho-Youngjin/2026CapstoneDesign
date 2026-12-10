<div align="center">

# 👣 해외여행 발걸음 · FootStep

**해외여행 준비부터 여행 중 기록까지 — 그리고 배터리를 아끼며 발걸음을 정확히 남기는 강화학습 측위**

2026-2 종합설계 캡스톤 · 4인 팀

![Android](https://img.shields.io/badge/Android-only-3DDC84?logo=android&logoColor=white)
![Flutter](https://img.shields.io/badge/Flutter-3.x-02569B?logo=flutter&logoColor=white)
![Dart](https://img.shields.io/badge/Dart-3.13-0175C2?logo=dart&logoColor=white)
![Spring Boot](https://img.shields.io/badge/Spring_Boot-3.5-6DB33F?logo=springboot&logoColor=white)
![Java](https://img.shields.io/badge/Java-21-ED8B00?logo=openjdk&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Firebase Auth](https://img.shields.io/badge/Firebase-Auth-FFCA28?logo=firebase&logoColor=black)
![Python](https://img.shields.io/badge/Python-연구_분석-3776AB?logo=python&logoColor=white)

</div>

---

## 목차

1. [한눈에 보기](#-한눈에-보기)
2. [앱 주요 기능](#-앱-주요-기능)
3. [연구: 걸음 기반 강화학습 측위](#-연구-걸음-기반-강화학습-측위)
4. [아키텍처와 사용 기술](#-아키텍처와-사용-기술)
5. [실행 환경](#-실행-환경)
6. [프로젝트 구조](#-프로젝트-구조)
7. [구현 의도와 배운 점](#-구현-의도와-배운-점)
8. [현재 상태와 남은 작업](#-현재-상태와-남은-작업)

---

## ✨ 한눈에 보기

| | 앱 (해외여행 발걸음) | 연구 (FootStep 측위) |
|---|---|---|
| **문제** | 비자·준비물·환율·번역·일행 연락이 앱 여러 개에 흩어져 있다 | 여행 경로를 남기려면 GPS를 자주 켜야 하는데, 그러면 배터리가 빨리 닳는다 |
| **해결** | 목적지만 넣으면 비자 판정·준비 일정·체크리스트를 만들고, 여행 중에는 기록·채팅·위치공유·번역을 한 앱에서 | 폰 **걸음 센서**로 움직임을 보고, **Q-학습 점수표**가 상황마다 다음 측위 시점을 고른다 |
| **결과** | 필수 기능 6개 + 확장 기능 동작, Oracle Cloud에 서버 배포 | 30초 고정과 **같은 정확도(P95 5.0m)를 측위 25% 적게**. Galaxy S23 실측 **125시간** |

---

## 📱 앱 주요 기능

**필수 기능 6개**

| 기능 | 내용 |
|---|---|
| 🛂 비자 일정 & 알람 | 목적지·출발일·귀국일·여권 만료일을 넣으면 서버 규칙 엔진이 무비자 여부와 여권 잔여 유효기간을 판정한다. D-90(여권 재발급)부터 D-7(최종 점검)까지 준비 일정을 역산해 로컬 알람으로 예약한다 |
| 🧳 국가별 준비물 체크리스트 | 플러그 타입·전압, 카드 통용도, 보조배터리 Wh 반입 규정, 유심/eSIM, 계절 의류를 국가 데이터로 자동 생성하고 진행률을 보여 준다 |
| 👣 맵 기반 발걸음 기록 | 여행 기간에 걸음 적응 측위로 경로를 기록하고, 서버가 걷기는 직선·지하철은 선로·버스는 도로를 따라 복원한다. 세계지도의 방문국 채색과 국가별 날짜순 경로로 보여 준다. 수동 체크인과 Google Timeline JSON 임포트도 된다 |
| 💬 그룹 채팅 | 6자리 초대 코드로 그룹을 만들고 참여한다. 그룹 채팅, 1:1 DM, 사진·위치 메시지, 읽음 표시를 지원한다. Spring 서버와 PostgreSQL에 저장하고, 보내기는 REST·받기는 STOMP로 한다 |
| 📍 실시간 위치 공유 | 5초 간격 좌표를 STOMP로 보내면 서버가 메모리에서 그룹원에게 릴레이한다. 좌표는 저장하지 않고, 공유 ON/OFF 토글이 늘 보인다 |
| 🌐 번역 | 목적지 언어를 자동으로 설정한다. 텍스트 번역과 상황별 문구 프리셋(입국심사·식당·교통·응급), 카메라 OCR 번역, 음성 양방향 번역(STT→번역→TTS)을 지원한다 |

**확장 기능**

| 기능 | 내용 |
|---|---|
| 🗺️ 주변 여행 정보 | 현재 위치 기준 Google Places 10종(관광지·음식점·약국·ATM·숙소 등) 검색, 외교부 여행경보 1~4단계 배지, 재외공관 연락처·위치 카드 |
| 💱 환율 + 경비 지갑 | 한국수출입은행 고시환율(일 1회 서버 캐시), KRW 양방향 환산기, 카테고리별 경비 기록(기기 로컬 전용), 목표 환율 알림 |

**지원 국가** — 수집은 전 국가를 대상으로 하고, 검증은 2티어로 나눈다.
- **Tier A(주요 20개국):** 수기 검증까지 마쳐 규칙 엔진이 완전히 동작한다.
- **Tier B(나머지 전 국가):** 자동 수집만 하며, 파싱에 실패하면 "영사관 확인 필요"로 안내한다. 검증되지 않은 데이터로 잘못된 비자 안내를 하지 않기 위해서다.

---

## 🔬 연구: 걸음 기반 강화학습 측위

> 여행 중 발걸음을 **배터리를 아끼면서 정확하게** 남기려면 GPS를 언제 켜야 할까?

### 1. 걸음 적응 모델 (1단계)

움직이지 않으면 위치 오차도 늘지 않는다. 그래서 시간 대신 **실제로 걸은 거리**로 측위 시점을 정한다.

```text
마지막 측위 오차 + 걸음 수 × 보폭 > 오차 한도 50m  →  측위
```

- **보행:** 걸은 거리만큼 측위한다. 빨리 걸으면 자주, 천천히 걸으면 드물게 잰다.
- **정지:** 걸음이 없으면 GPS를 끄고, 확인 간격을 1 → 2 → 4 → 5분으로 늘려 가며 확인만 한다.
- **탈것:** 걸음 없이 빠르게 움직이면 탈것으로 보고, 속도 × 경과 시간으로 측위 시점을 정한다. 지하철처럼 GPS가 실패하면 재시도 간격을 늘린다.

<img src="docs/images/step-model.png" width="720" alt="걸음 적응 모델">

### 2. 강화학습 모델 (최종)

걸음 적응 모델의 "50m · 1→5분" 같은 기준값을 사람이 정하지 않고, **상황마다 스스로 고르게** 한다.

| 구성 | 내용 |
|---|---|
| 상황 576가지 | 최근 1분 걸음 수 × 걸음으로 설명 안 되는 속도 × 마지막 측위 정확도 × 연속 GPS 실패 × 마지막 측위 뒤 경과 시간 |
| 행동 24가지 | 시간 한도(15~600초) × 걸음 한도(35·50·75m·없음). 둘 중 먼저 닿는 쪽에서 측위 |
| 점수 | −(경로 오차)² − 0.7 × 배터리 비용(측위 1회 ≈ 0.33 mAh) |
| 학습 | 1초 GPS+걸음 실제 기록 18세션(22.3시간)을 PC에서 120번 반복 재생. 폰에는 결과 **점수표만 탑재**해 계산 부담이 거의 없다 |
| 안전장치 | GPS 실패 중에도 47걸음(약 35m) 걸으면 다시 측위한다. 지하철 하차 뒤 오차가 264m에서 15m로 줄었다 |

<img src="docs/images/q-design.png" width="720" alt="강화학습 모델 설계">

```mermaid
flowchart LR
  A[걸음 센서·측위 결과] --> B{상황 576가지}
  B -->|점수표 조회| C[행동: 시간 한도 × 걸음 한도]
  C --> D[GPS 측위]
  D --> A
  E[(실제 기록 18세션)] -.PC에서 재생·Q-학습.-> F[점수표 q_tables.dart]
  F -.앱에 탑재.-> B
```

### 3. 결과

**정확도.** 학습에 쓰지 않은 새 기록 4세션으로 한 번만 평가했다.

| 방식 | 걷기 경로 오차 P95 | 측위/시간 |
|---|---:|---:|
| 상시 GPS | 3.0 m | 226 |
| 30초 고정 | 4.9 m | 115 |
| 구글 활동 인식 | 14.5 m | 132 |
| 걸음 적응 모델 | 7.4 m | 101 |
| **강화학습 모델** | **5.0 m** | **86** |

- 30초 고정과 같은 오차를 **측위 25% 적게** 냈다.
- 걸음 적응 모델보다 오차가 **33% 작았다**(4세션 모두 작음).

<img src="docs/images/result-accuracy.png" width="720" alt="정확도 결과">

**배터리.** Galaxy S23으로 46회차, 125시간을 batterystats로 실측했다.
- 측위로 쓰는 GPS 배터리는 30초 고정 대비 **25% 절약**했다.
- 이동 3시간 + 머묾 9시간인 여행 하루 기준으로, 배터리(3,900 mAh)를 강화학습 **17%**, 걸음 적응 16%, 30초 고정 20%, 구글 활동 인식 23%, 상시 GPS 56% 쓴다.

<img src="docs/images/result-battery.png" width="720" alt="배터리 결과">
<img src="docs/images/result-daytrip.png" width="720" alt="여행 하루 배터리">

**그 밖의 결과**
- 폰에서 실행한 행동이 시뮬레이터와 74번 중 74번 일치했다.
- Python 시뮬레이터와 Dart 재생 결과가 14세션 모두 같았다.
- 탈것 경로 복원(선로·도로 매칭) 뒤 탈것 오차 P95가 지하철 536m → 17m, 버스 14m → 9m로 줄었다.

### 4. 실험 규모와 비교 대상

- **정확도 정답 기록:** Galaxy Z Flip 7로 1초마다 GPS·걸음을 남겼다. 22세션, 27시간이고 버스·지하철 탑승 시각도 표시했다.
- **배터리 실측:** Galaxy S23에서 한 회차에 측위 방식 하나만 설치하고, 화면을 끄고 충전하지 않았다. 46회, 125시간이다.
- **비교한 측위 정책 13개:**
  - 선행 연구 방식을 직접 구현했다: 고정 간격, 속도 적응(Galeana-Zapién 2014), 속도×시간(EnTracked 2009·RAPS 2010), 정지 억제(Zhuang 2010), 걸음 트리거(Höpfner 2012·SensTrack 2013).
  - 함께 비교했다: 상용 방식인 구글 활동 인식, 걸음 적응 모델, 강화학습 모델.
- **비교한 걸음 감지기 3개:** 폰 내장 걸음 센서, Brajdic & Harle(2013) 기준판, 직접 만든 적응형 감지기.
- **한계:** 정답 기록은 1명·기기 1대에서 나왔다. 그래서 설정은 중첩 교차검증으로 고르고, 마지막에는 학습에 안 쓴 새 기록으로 한 번만 평가했다.

📄 자세한 기록: [`docs/research/`](docs/research)
- [Q-학습 결과](docs/research/q-learning-results.md)
- [점수표 고정](docs/research/q-table-freeze.md)
- [재생기 사용법](docs/research/replay-guide.md)
- [배터리 실험](docs/research/battery-experiment-guide.md)
- [탈것 노선 매칭](docs/research/transit-matching-results.md)

---

## 🏗️ 아키텍처와 사용 기술

```mermaid
flowchart LR
  subgraph App["📱 Flutter 앱 (Android)"]
    UI[6탭 화면] --> Core[footstep_core<br/>측위 정책·걸음 감지기]
  end
  subgraph Server["☕ Spring Boot (Oracle Cloud)"]
    API[REST API] --> DB[(PostgreSQL 16)]
    WS[STOMP<br/>채팅·위치 릴레이]
    Route[경로 복원<br/>직선·선로·도로]
  end
  App -- "ID Token (Bearer)" --> API
  App <--> WS
  App -. 로그인 .-> FB[Firebase Auth]
  API -. 토큰 검증 .-> FB
  API --> Ext[외교부 공공데이터 · 수출입은행 환율<br/>Google Translation · Places]
  Route --> OSRM[OSRM 도로망]
```

**인증은 Firebase ID Token 하나로 통일했다.**
1. 앱이 Firebase Auth(Google)로 로그인해 ID Token을 받는다.
2. 서버 호출에 `Authorization: Bearer <ID Token>`을 붙인다.
3. 서버는 Firebase Admin SDK로 토큰을 검증하고 `uid`만 쓴다.

자체 회원 테이블과 JWT 발급은 만들지 않는다.

| 영역 | 기술 |
|---|---|
| 앱 | Flutter 3.x · Dart, Riverpod, go_router, dio, drift(SQLite), google_maps_flutter, geolocator(위치 요청 누수를 고친 사본), workmanager, Health Connect, ML Kit OCR, speech_to_text · flutter_tts |
| 측위 라이브러리 | `packages/footstep_core` (순수 Dart): 측위 정책 13개, 걸음 감지기 3개, 재생기, 머문 곳 감지, Q-학습 점수표 |
| 서버 | Java 21 · Spring Boot 3.5 (Web, JPA, Security, WebSocket/STOMP, Validation, AOP), PostgreSQL 16 + Flyway(V1~V18), Firebase Admin SDK, Testcontainers |
| 경로 복원 | OSRM(한국 도로망, Docker), 지하철·버스 노선 그래프 매칭, 걸음 수를 쓰는 HMM |
| 연구 분석 | Python(numpy·pandas·matplotlib·pytest), Q-학습·함수 근사(FQI), 배터리 산술 모델, batterystats 파서 |
| 외부 데이터 | 외교부 공공데이터(입국허가요건·여행경보·재외공관), 한국수출입은행 환율, Google Cloud Translation · Maps · Places |
| 배포·협업 | Oracle Cloud Always Free(ARM) + Nginx + systemd, GitHub Actions CI, GitHub Projects |

---

## ⚙️ 실행 환경

| 항목 | 값 |
|---|---|
| Flutter | 3.x stable (Dart SDK ^3.13.2) |
| JDK | Java 21 (Temurin) |
| 데이터베이스 | PostgreSQL 16 (서버 테스트는 Docker + Testcontainers 필요) |
| 빌드 대상 | Android (minSdk 23, applicationId `com.travelfootsteps.app`) — **iOS 미지원** |
| 서버 포트 | 8080 (에뮬레이터에서 로컬 서버에 접속할 때 호스트는 `10.0.2.2`) |
| 비밀 파일 | `app/android/app/google-services.json`, `server/firebase-service-account.json`, `server/.env` — 모두 `.gitignore` 대상이라 저장소에 없음 |
| 외부 키 | data.go.kr 인증키, 한국수출입은행 API 키, Google Cloud(Translation·Maps·Places) 키 — 발급 절차는 `docs/setup-external-services.md` |

```bash
# 앱
cd app && flutter pub get && flutter run

# 서버
cd server && ./gradlew bootRun

# 테스트
cd app && flutter test                          # 앱
cd packages/footstep_core && dart test          # 측위 라이브러리
cd server && ./gradlew test                     # 서버
cd research && .venv/Scripts/python -m pytest   # 연구 분석
```

**권한** — 위치(백그라운드 포함), 신체 활동(걸음), 카메라(OCR), 마이크(음성 번역), 알림. 발걸음 기록을 위해 처음 실행할 때 배터리 최적화 예외를 한 번 요청한다.

---

## 📂 프로젝트 구조

```text
travel-footsteps/
├─ app/                      # Flutter 앱 (Android 전용)
│  └─ lib/
│     ├─ core/               # auth(AuthRepository) · network(dio) · db(drift) · theme
│     └─ features/           # visa · checklist · footsteps · group · translate · nearby · wallet · rate_alert · account · login
├─ packages/
│  ├─ footstep_core/         # 측위 정책·걸음 감지기·재생기 (앱과 연구가 같은 코드를 씀)
│  ├─ geolocator_android/    # 위치 요청 누수를 고친 geolocator 사본
│  └─ device_probe/          # 실기기 점검용 Flutter 플러그인
├─ server/                   # Spring Boot API 서버
│  └─ src/main/java/com/travelfootsteps/
│     ├─ auth/               # TokenVerifier · FirebaseAuthFilter · SecurityConfig
│     ├─ country/ visa/ trip/ batch/ externaldata/   # 국가 · 비자 규칙 엔진 · 공공데이터 수집·파서
│     ├─ chat/ location/     # 그룹 채팅 · STOMP 위치 릴레이
│     ├─ footsteps/ route/   # 발걸음 동기화 · 경로 복원(직선·선로·도로)
│     └─ places/ translate/ exchangerate/ alert/ embassy/
├─ research/                 # 연구 분석(Python): 재생·Q-학습·배터리 모델·통계
│  ├─ analysis/              # qlearn.py · energy_model.py · path_metrics.py …
│  └─ sessions.yaml, experiments_*.yaml   # 세션 목록 · 실험 설정 (원자료 data/·결과 results/는 커밋하지 않음)
├─ osrm/                     # OSRM 도로망 Docker 설정 · 노선 추출
└─ docs/                     # API 명세 · 설계 문서 · 연구 기록(docs/research) · README 그림
```

**브랜치 전략** — 작업은 기능 브랜치에서 시작해 PR로 합친다. 막판 통합을 피하려고 매주 금요일 통합을 원칙으로 했다.

---

## 💡 구현 의도와 배운 점

- **자연어 데이터를 구조화하는 파서.** 외교부 입국허가요건은 "관광 목적 90일 무비자" 같은 문장이다. 이를 `{무비자여부, 허용일수, 여권잔여요건}`으로 정규화하고, 실패하면 안전하게 물러서는 설계(Tier A/B)를 했다.
- **데이터 특성에 맞춰 실시간 기술을 나눴다.** 남아야 하는 채팅은 PostgreSQL에 저장하고 STOMP로 받는다. 5초마다 바뀌는 위치는 저장하지 않고 메모리에서 릴레이만 한다. 위치를 DB에 쓰면 사용자당 시간당 720건이 쌓인다.
- **인증을 하나로 통일했다.** 회원 테이블·비밀번호·JWT 없이 Firebase ID Token 하나만 쓴다. 로그인 수단이 늘어도 서버 코드는 바뀌지 않는다.
- **확장을 전제로 한 추상화.** `AuthRepository`·`TokenVerifier`·번역 엔진·OCR/STT 서비스를 인터페이스 뒤에 뒀다. 그래서 실제 Firebase·카메라·마이크 없이 테스트할 수 있다.
- **API 키는 APK 밖에 둔다.** Translation·Places 호출은 모두 서버 프록시를 거친다.
- **앱과 연구가 같은 코드를 쓴다.** 측위 정책을 순수 Dart 패키지로 분리했다. 덕분에 폰 실행, PC 재생, Python 학습 결과가 서로 일치하는지(14/14, 74/74) 확인할 수 있었다.
- **측정한 숫자만 쓴다.** 배터리는 시뮬레이션이 아니라 실제 폰에서 쟀다. 실험 설정은 결과를 보기 전에 문서에 고정했다(사전 고정 · 새 기록 평가).

---

## 📌 현재 상태와 남은 작업

**완료**

- 필수 기능 6개와 확장 기능(주변정보, 환율·경비 지갑·환율 알림)이 동작한다.
- 서버: 공공데이터 배치·파서, 비자 규칙 엔진, 번역·Places 프록시, 환율 캐시, 채팅(그룹·DM·사진·읽음), STOMP 위치 릴레이, 경로 복원(Flyway V1~V18).
- 연구: 측위 정책 13개와 걸음 감지기 3개를 비교했다. 강화학습 점수표를 앱에 탑재했고, 125시간 배터리 실측과 새 기록 평가까지 마쳤다.
- Oracle Cloud Always Free VM에 서버를 배포했다. CI는 GitHub Actions로 돌린다.

**남은 작업**

- HTTPS 전환. 도메인이 없어 지금은 IP + HTTP로 접속한다.
- CI/CD 자동 배포. 지금은 SSH로 접속해 수동 배포한다.
- 채팅 푸시 알림(FCM).
- 여행 기록 모드의 기본 측위 정책을 걸음 적응 모델에서 강화학습 모델로 바꾸기. 강화학습 모델은 지금 실험 모드에서 실행된다.
- 여러 사람·여러 기기의 정답 기록으로 다시 검증하고, 서버에서 다시 학습해 점수표를 내려보내기.

**범위 밖 (v2 이후)** — iOS 지원, 낯선 사용자 매칭·오픈 채팅, 비자 신청 대행, 숙소·항공 예약 연동, 다인 정산, 스토어 배포.
