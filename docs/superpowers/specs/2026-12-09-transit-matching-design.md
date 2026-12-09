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

- `osrm/transit/fetch.sh`가 Overpass에서 한국 노선을 `out geom`으로 받아 `osrm/data/transit/*.json`에 저장한다(git 제외).
  철도(`subway|train|light_rail|tram|monorail`)는 한 번에, 버스는 시·도 단위 사각형으로 나눠 받는다(전국 한 번은 시간 초과).
  외부 다운로드라 사람이 실행한다.
- 서버를 `transit-import` 프로필로 실행하면 `TransitImportRunner`가 지정한 폴더의 JSON을 읽어 `transit_route`에
  넣는다. 같은 `osm_id`는 덮어쓴다. 여러 파일에 같은 relation이 있어도 한 행이다.

### 3-3. 차도 OSRM

`osrm/docker-compose.yml`에 `osrm-car`(포트 5003)를 더한다. 같은 한국 추출본을 OSRM 기본 car 프로필로 전처리한다
(`osrm/setup-car.sh`). 서버 설정은 `osrm.car-base-urls.KR`(`OSRM_CAR_BASE_URL`)이다. 비어 있으면 차도 단계를 건너뛴다.

## 4. 서버

### 4-1. 흐름

1. 앱은 지금처럼 측위 점(상태 포함)을 `POST /api/route/reconstruct`로 보낸다. 앱 코드는 바뀌지 않는다.
2. 방법을 보내지 않으면 `transit`이다(기존 기본값 `osrm_match_radius`는 이름으로 계속 고를 수 있다).
3. `transit`은 구간 종류별로 다르게 잇는다.
   - 걷기: `StraightReconstructor`
   - 탈것: `TransitReconstructor`(노선 → 차도 OSRM → 직선 fallback)
4. 응답 `RouteSegment`에 선택 칸 `transit`(`{mode, ref, name}`, 없으면 null)을 더한다. 앱은 지금 쓰지 않는다.

### 4-2. 탈것 구간 입력

`RouteReconstructionService.reconstructRun`이 나눈 탈것 구간(`List<Waypoint>`) 하나다.
첫 점은 탑승 직전 측위(마지막 걷기 점), 끝 점은 마지막 `vehicle` 측위다(하차 후 처음 잡힌 점은 걸음으로 설명되지 않는
이동이라 `vehicle`이다). 가운데 점은 정확도 25m 이하만 경유 근거로 쓴다.

### 4-3. 노선 고르기 (`TransitMatcher`)

1. 구간 점들의 사각형을 1km 넓혀 겹치는 `transit_route`를 가져온다.
2. 노선마다 `TransitGraph`를 만든다. 좌표를 소수 6자리로 반올림해 같은 점을 한 노드로 보고, way의 이웃 점끼리 양방향
   간선(길이 = 하버사인 거리)을 잇는다.
3. 탑승 점·하차 점에서 가장 가까운 노드를 찾는다. 탈락 조건:
   - 철도: 둘 중 하나라도 노선까지 600m 초과
   - 버스: 둘 중 하나라도 150m 초과
   - 두 노드가 같다
4. 다익스트라로 두 노드 사이 경로를 구한다. 이어지지 않으면 탈락이다.
5. 가운데 측위가 있으면 각 점에서 경로(선분 열)까지의 거리를 잰다. 평균이 버스 30m, 철도 50m를 넘으면 탈락이다.
6. 점수 = 탑승 거리 + 하차 거리 + 가운데 거리의 합. 가장 낮은 노선 하나를 고른다(철도·버스 같은 점수로 비교).

### 4-4. 잇기 (`TransitReconstructor`)

- 노선을 찾으면: `[탑승 점, 노선 경로 노드들…, 하차 점]`, `fallback=false`, `transit` 칸 채움
- 없으면: 차도 OSRM `route`를 `[탑승 점, 가운데 좋은 측위들, 하차 점]` 경유로 부른다. 성공하면 그 선, `transit=null`
- 차도 주소가 없거나 실패하면: 직선, `fallback=true`

### 4-5. 오류 처리

- `transit_route`가 비어 있거나 DB 조회가 실패하면 노선 단계 없이 차도로 넘어간다(예외를 밖으로 내지 않는다).
- OSRM car 호출은 기존 `HttpOsrmClient`의 시간 제한·차단기를 그대로 쓴다.

### 4-6. 바뀌는 코드

- 새 클래스(`route` 패키지): `TransitRoute`(엔티티), `TransitRouteRepository`, `TransitGraph`, `TransitMatcher`,
  `TransitReconstructor`, `TransitImportRunner`, `TransitInfo`(응답 칸)
- 수정: `ReconstructMethod`(`TRANSIT`), `RouteReconstructionService`(기본값, `methodFor`, 구간에 `transit` 칸),
  `RouteSegment`, `OsrmClient`·`HttpOsrmClient`·`OsrmProperties`(car 주소, 경유점 route)
- `V18__transit_route.sql`, `application.yml`
- 서버 프로덕션 코드에는 CLAUDE.md 규칙대로 Spring 설명 주석을 단다.

## 5. 수치 재검증 (연구)

- `research/analysis/reconstruct.py`는 방법 이름을 서버에 넘기므로 `transit`을 받게 한다.
- 최종 holdout 4세션의 강화학습 모델 재생(`q_table`, `fixed_since_sq_retry_l0.7_e5`)을 `transit`과
  `osrm_match_radius`로 복원해 `path_metrics`로 걷기·탈것 P95를 비교한다. 오차는 지금처럼 정답 경로에 대해 잰다.
- 발표 분석과 다른 점: 탈것 구간을 사람이 누른 표시가 아니라 모델의 `vehicle` 표시로 나눈다.
- 결과는 `docs/research/transit-matching-results.md`에 세션별(고른 노선 mode·ref, 탈것 P95, 발표 숫자와 차이)로 남긴다.
  발표 숫자와 다르면 실제 값으로 발표 20쪽을 고친다.

## 6. 테스트

서버 테스트는 실제 DB·OSRM 없이 돈다(가짜 `OsrmClient`, 메모리 저장소).

- `TransitGraph`: 노드 합치기, 다익스트라, 끊긴 그래프
- `TransitMatcher`: 지하철·버스 노선이 함께 있을 때 가운데 측위 유무로 맞는 쪽을 고름, 600m·150m·평균 거리 탈락, 후보 없음
- `TransitReconstructor`: 노선 → 차도 → 직선 순서의 fallback
- `RouteReconstructionService`: `transit`에서 걷기 직선·탈것 노선, 방법을 안 보내면 `transit`
- 임포트: 작은 Overpass JSON 예시 → 행 변환, 정류장·승강장 멤버 제외, 같은 relation 중복 제거
- 연구: `build_requests`가 `transit`을 그대로 보냄

## 7. 성공 기준

- 날짜별 지도 API가 지하철 세션의 탈것 구간을 철도 노선을 따라, 버스 세션의 탈것 구간을 버스 노선 또는 차도를 따라 돌려준다.
- 서버·연구 테스트가 통과한다.
- holdout 재검증 결과가 문서로 남고, 발표 20쪽 숫자가 그 결과와 일치한다(다르면 고친다).
