# 탈것 구간 노선 매칭 설계 (2026-12-09)

## 1. 배경과 목표

최종 발표 20쪽은 "GPS가 끊기는 탈것 구간도 노선을 따라 복원"(지하철 탈것 P95 536 → 17m, 버스 14 → 9m)을 보였다.
이 숫자는 저장소 밖 일회성 분석 스크립트로 낸 값이다. 정답 기록에 사람이 누른 탑승·하차 표시로 탈것 구간을 나누고,
Overpass에서 받은 OSM 노선(relation)에 붙였다. 지하철·버스 각 1세션이다. 앱과 서버에는 이 기능이 없다.
지금 서버는 탈것 구간도 OSRM 도보(foot) 도로망에 맞춘다(기본 방법 `osrm_match_radius`).

목표는 두 가지다.

1. 앱의 날짜별 발걸음 지도에서 탈것 구간이 실제 선로·노선(없으면 차도)을 따라 그려지게 한다.
2. 연구 재생으로, 모델이 붙인 `vehicle` 표시 기준의 탈것 오차를 다시 재서 발표 숫자를 확인하거나 고친다.

범위 밖: 한 탈것 구간 안의 환승(지하철 환승, 버스→지하철) 분할, 노선 방향(일방) 처리, 해외 노선, 앱 화면 변경.

알고 두는 한계: 앱은 하루 점을 2000개씩 잘라 따로 요청한다(`route_reconstruct_api.dart`의 `reconstructChunks`).
탈것 구간이 조각 경계에 걸리면 두 조각으로 나뉘어 따로 매칭된다. 하루 2000점을 넘는 날만 생기므로 이번에는 고치지 않는다.

## 2. 결정 기록

| 결정 | 고른 것 | 까닭 |
|---|---|---|
| 노선 데이터 | OSM 노선 relation을 DB(`transit_route`)에 넣고 서버가 직접 최단 경로 | 발표 분석과 같은 방법이고, 한 노선을 그대로 따라간다 |
| 버스 | 맞는 버스 노선이 있으면 노선, 없으면 차도 OSRM(car) | OSM 버스 노선은 빠진 곳이 많고, 발표 버스 숫자도 차도 최단 경로로 냈다 |
| 걷기 구간 | 직선 | 발표 7쪽("걷기는 직선")과 정확도 평가 방식이 같다 |
| 서버 기본 방법 | 새 `transit`으로 바꾼다 | 앱이 방법을 보내지 않으므로 앱 수정 없이 바뀐다 |

## 3. 데이터

### 3-1. 테이블 `transit_route` (Flyway V18)

| 칸 | 형 | 뜻 |
|---|---|---|
| `osm_id` | bigint PK | OSM relation id |
| `mode` | varchar(16) | `subway`·`train`·`light_rail`·`tram`·`monorail`·`bus` |
| `ref` | varchar(64) null | 노선 번호(예: `2`, `472`) |
| `name` | varchar(255) null | 노선 이름 |
| `min_lat`·`max_lat`·`min_lng`·`max_lng` | double | 노선을 감싸는 사각형 |
| `geometry` | text | 구성 way들의 좌표 목록 JSON: `[[[lat,lng],…],…]` |
| `imported_at` | timestamptz | 임포트 시각 |

인덱스: `(min_lat, max_lat, min_lng, max_lng)`. 조회는 "구간 사각형과 겹치는 노선"이다.

정류장·승강장 역할(`stop`, `platform`, `stop_entry_only`, `stop_exit_only`, `platform_entry_only`,
`platform_exit_only`)의 멤버와 way가 아닌 멤버는 넣지 않는다(`snap.py`의 `STOP_ROLES`와 같다).

### 3-2. 임포트

- `osrm/transit/extract_pbf.py`(pyosmium)가 OSRM이 쓰는 같은 한국 PBF(`osrm/data/south-korea.osm.pbf`)에서 노선
  relation을 뽑아 Overpass `out geom` 응답 모양으로 `osrm/data-transit/rail.json`·`bus.json`에 쓴다(git 제외). 외부 요청이
  없고 노선과 도로 데이터의 날짜가 같다. `osrm/data/`는 "지우고 setup.sh 다시"가 갱신 방법이라 노선 파일을 같이 두지 않는다.
  처음에는 공용 Overpass에서 받으려 했으나 overpass-api.de가 이 IP를 영구 차단해(2026-12-09, HTTP 200에 오류 본문)
  PBF 추출로 바꿨다. 2026-12-09 PBF 기준 철도 318개·버스 3040개, 약 50초.
- 서버를 `transit-import` 프로필로 실행하면 `TransitImportRunner`가 지정한 폴더의 JSON을 읽어 `transit_route`에
  넣는다. 같은 `osm_id`는 덮어쓴다. 여러 파일에 같은 relation이 있어도 한 행이다.

### 3-3. 차도 OSRM

`osrm/docker-compose.yml`에 `osrm-car`(포트 5003)를 더한다. 같은 한국 추출본을 OSRM 기본 car 프로필로 전처리한다
(`osrm/setup-car.sh`). 서버 설정은 `osrm.car-base-urls.KR`(`OSRM_CAR_BASE_URL`)이다. 비어 있으면 차도 단계를 건너뛴다.

## 4. 서버

### 4-1. 흐름

1. 앱은 지금처럼 측위 점(상태 포함)을 `POST /api/route/reconstruct`로 보낸다. 앱 동작은 바뀌지 않는다
   (`route_reconstruct_api.dart`의 "서버 기본값(`osrm_match_radius`)" 주석만 `transit`으로 고친다).
2. 방법을 보내지 않으면 `transit`이다(기존 기본값 `osrm_match_radius`는 이름으로 계속 고를 수 있다).
3. `transit`은 구간 종류별로 다르게 잇는다.
   - 걷기: `StraightReconstructor`
   - 탈것: `TransitReconstructor`(노선 → 차도 OSRM → 직선 fallback)
4. 응답 `RouteSegment`에 선택 칸 `transit`(`{mode, ref, name}`, 없으면 null)을 더한다. 앱은 지금 쓰지 않는다.

### 4-2. 탈것 구간 입력

`RouteReconstructionService.reconstructRun`이 나눈 탈것 구간(`List<Waypoint>`) 하나다.
첫 점은 탑승 직전 측위(마지막 걷기 점), 끝 점은 마지막 `vehicle` 측위다. Q 정책은 하차 뒤 처음 잡힌 측위도 직전 측위
이후 걸음으로 설명되지 않는 속도가 3 m/s 이상이면 `vehicle`로 붙이므로(`QTablePolicy.vehicleSpeedMps`), 끝 점은 보통
하차 지점 근처다.
가운데 점은 정확도 25m 이하만 경유 근거로 쓴다.

`transit`에서만 탈것 구간을 이렇게 넓힌다(다른 방법은 지금 그대로라 예전 연구 결과가 바뀌지 않는다).

- **정차 이어 붙이기:** 두 `vehicle` 점 사이에 `walking` 없이 낀 점(`still`·`unknown`·`otherMotion`·상태 없음)은 탈것으로
  본다. holdout 지하철 세션(20261204-090454)은 열차가 역에 선 동안 `still`이 두 번 찍혀, 그대로 두면 탈것 구간이 둘로
  쪼개진다. 탑승 전·하차 뒤의 `still`(정류장에서 기다림)은 바꾸지 않는다. 머문 곳(stay)은 경계다 — 두 `vehicle` 점
  사이에 있어도 탈것으로 바꾸지 않고, 이어 붙이기도 거기서 끊는다. 머문 곳 중심은 정확도가 50m라 노선이 중간 점으로
  쓰지 않으므로, 탈것으로 바꾸면 노선이 머문 곳을 건너뛰고 앞뒤 `vehicle` 점을 바로 잇는다.
- **끊김 이어 붙이기:** 10분 넘는 공백이라도 공백 뒤 첫 점이 `vehicle`이면 자르지 않고 탈것 구간에 넣는다. 공백 앞 점이
  탑승 점이 된다. holdout 지하철 세션(20261204-135842)은 탑승 직후 10분 동안 측위가 없어, 그대로 두면 탑승 앞부분이
  노선이 아닌 `estimated`(도보 최단 경로)로 그려진다. 공백이 1시간 이상이면 다른 방법처럼 자른다(2026-12-09 결정).
  밤새 폰이 꺼졌다가 아침 탈것에서 첫 측위가 잡히는 경우에 집에서 탈것까지 선이 그려지지 않게 하기 위해서다.

### 4-3. 노선 고르기 (`TransitMatcher`)

1. 노선 사각형을 600m 넓혔을 때 탑승 점과 하차 점을 둘 다 품는 노선만 가져온다(두 끝이 모두 노선 가까이 있어야 하므로,
   서울처럼 버스 노선이 수백 개인 곳에서도 후보가 적다). `TransitMatcher`는 JPA 저장소를 직접 쓰지 않고
   `TransitRouteLookup` 인터페이스(두 점 + 여유 → 노선 목록)를 쓴다. 운영 구현은 `TransitRouteRepository`를 감싼
   `JpaTransitRouteLookup`이고, 테스트는 메모리 구현을 넣는다.
2. 노선마다 `TransitGraph`를 만든다. 좌표를 소수 6자리로 반올림해 같은 점을 한 노드로 보고, way의 이웃 점끼리 양방향
   간선(길이 = 하버사인 거리)을 잇는다.
3. 탑승 점·하차 점에서 가장 가까운 노드를 찾는다. 탈락 조건:
   - 철도: 둘 중 하나라도 노선까지 600m 초과, 또는 탑승·하차 점 사이 직선거리가 500m 미만(한 정거장은 약 1km다.
     짧은 탈것 구간은 걷기 판정이 흔들린 경우가 많고, 역 출구에서 선로까지 최대 600m를 오가는 선이 튀어 보인다)
   - 버스: 둘 중 하나라도 150m 초과
   - 두 노드가 같다
4. 다익스트라로 두 노드 사이 경로를 구한다. 이어지지 않으면 탈락이다.
5. 가운데 측위가 있으면 각 점에서 경로(선분 열)까지의 거리를 잰다. 평균이 버스 30m, 철도 50m를 넘으면 탈락이다.
6. 점수 = 탑승 거리 + 하차 거리 + 가운데 거리의 합. 가장 낮은 노선 하나를 고른다(철도·버스 같은 점수로 비교).

### 4-4. 잇기 (`TransitReconstructor`)

- 노선을 찾으면: `[탑승 점, 노선 경로 노드들…, 하차 점]`, `fallback=false`, `transit` 칸 채움
- 없으면: 차도 OSRM을 `[탑승 점, 가운데 좋은 측위들, 하차 점]` 경유로 부른다. 성공하면 그 선, `transit=null`.
  지금 `OsrmClient.route`는 두 점만 받고 도보 주소만 쓰므로, 경유점 목록을 받는 `carRoute(country, waypoints)`를
  더한다(기본 구현은 빈 목록 — 기존 가짜 클라이언트가 그대로 컴파일된다). 경유점은 양 끝을 포함해 최대 25개이고,
  가운데 점이 더 많으면 고르게 솎는다.
- 차도 주소가 없거나 실패하면: 직선, `fallback=true`

### 4-5. 오류 처리

- `transit_route`가 비어 있거나 DB 조회가 실패하면 노선 단계 없이 차도로 넘어간다(예외를 밖으로 내지 않는다).
- OSRM car 호출은 기존 `HttpOsrmClient`의 시간 제한(`osrm.timeout-seconds`)과 주소별 차단기(전송 실패 뒤 30초 건너뜀)를
  그대로 쓴다. 차도 주소는 도보 주소와 달라 차단기도 따로 열린다.

### 4-6. 바뀌는 코드

- 새 클래스(`route` 패키지): `TransitRoute`(엔티티), `TransitRouteRepository`, `TransitRouteLookup`·
  `JpaTransitRouteLookup`, `TransitLine`(조회한 노선 값), `TransitGraph`, `TransitMatcher`, `TransitReconstructor`,
  `TransitImportParser`·`TransitImporter`·`TransitImportRunner`, `TransitInfo`(응답 칸)
- `GeoMath`에 점-선분·점-꺾은선 거리
- 수정: `ReconstructMethod`(`TRANSIT`), `RouteReconstructionService`(기본값, `methodFor`, 구간에 `transit` 칸),
  `RouteSegment`, `OsrmClient`·`HttpOsrmClient`·`OsrmProperties`(car 주소, `carRoute`)
- `V18__transit_route.sql`, `application.yml`
- 앱: `route_reconstruct_api.dart` 주석 한 줄
- 서버 프로덕션 코드에는 CLAUDE.md 규칙대로 Spring 설명 주석을 단다.

## 5. 수치 재검증 (연구)

- `research/analysis/reconstruct.py`는 방법 이름을 그대로 서버에 넘기므로 고칠 것이 없다. 설정 `research/experiments_transit.yaml`과
  보고 `research/analysis/transit_report.py`(세션 × 방법 P95 표, 탈것 구간을 이은 방식)를 더한다.
- 최종 holdout 4세션(`20261203-072017`, `20261203-130325`(버스), `20261204-090454`(지하철), `20261204-135842`)의
  강화학습 모델 재생(`q_table-os-table=fixed_since_sq_retry_l0.7_e5-ttff0`)을 `transit`과 `osrm_match_radius`로 복원해
  `path_metrics`로 걷기·탈것 P95를 비교한다. 오차는 지금처럼 정답 경로에 대해 잰다.
- 세션 데이터와 재생 결과(`research/data`, `research/results`)는 git 밖이라 원래 작업 폴더에만 있다. 평가는 그 폴더의
  재생 결과를 읽고, 이 브랜치로 띄운 로컬 서버(`transit_route` 임포트 완료, 차도 OSRM 켬)에 보낸다.
- 발표 분석과 다른 점: 탈것 구간을 사람이 누른 표시가 아니라 모델의 `vehicle` 표시로 나눈다.
- 결과는 `docs/research/transit-matching-results.md`에 세션별(탈것 구간을 이은 방식 — 지하철·버스 노선·차도·직선,
  탈것 P95, 발표 숫자와 차이)로 남긴다. 노선 번호·이름은 사는 곳과 통학 경로가 드러나므로 문서에 적지 않고 화면으로만 본다.
  발표 숫자와 다르면 실제 값으로 발표 20쪽을 고친다.
- 비교 방법은 `local_straight`(발표의 "직선"), `osrm_match_radius`(지금 앱 기본값), `hybrid`(지난 평가), `transit`이다.

## 6. 테스트

서버 단위 테스트는 실제 DB·OSRM 없이 돈다(가짜 `OsrmClient`, 메모리 `TransitRouteLookup`). 사각형 겹침 조회 하나만
기존 저장소 테스트(`CountryRepositoryTest`)처럼 Testcontainers PostgreSQL로 확인한다.

- `TransitGraph`: 노드 합치기, 다익스트라, 끊긴 그래프
- `TransitMatcher`: 지하철·버스 노선이 함께 있을 때 가운데 측위 유무로 맞는 쪽을 고름, 600m·150m·평균 거리 탈락, 후보 없음
- `TransitReconstructor`: 노선 → 차도 → 직선 순서의 fallback
- `RouteReconstructionService`: `transit`에서 걷기 직선·탈것 노선, 방법을 안 보내면 `transit`, 정차 `still`과 탈것 앞
  10분 공백(1시간 미만)을 탈것 구간에 넣음, 두 탈것 점 사이의 머문 곳은 바꾸지 않고 이어 붙이기를 끊음, 1시간 이상
  공백은 자름(다른 방법은 예전처럼 자름)
- 임포트: 작은 Overpass JSON 예시 → 행 변환, 정류장·승강장 멤버 제외, 같은 relation 중복 제거
- 추출: 작은 OSM XML 예시 → rail.json·bus.json(노선 종류 거르기, way 멤버만, 없는 노드는 null, 한글 경로 열기)
- 연구: `build_requests`가 `transit`을 그대로 보냄

## 7. 성공 기준

- 날짜별 지도 API가 지하철 세션의 탈것 구간을 철도 노선을 따라, 버스 세션의 탈것 구간을 버스 노선 또는 차도를 따라 돌려준다.
- 서버·연구 테스트가 통과한다.
- holdout 재검증 결과가 문서로 남고, 발표 20쪽 숫자가 그 결과와 일치한다(다르면 고친다).
