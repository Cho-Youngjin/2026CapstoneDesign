# 탈것 구간 노선 매칭 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 날짜별 발걸음 지도의 탈것 구간을 OSM 지하철·버스 노선(없으면 차도)을 따라 그리고, holdout 재생으로 탈것 오차를 다시 재서 발표 20쪽 숫자를 확인한다.

**Architecture:** 서버 경로 복원에 새 방법 `transit`을 더해 기본값으로 삼는다. 걷기 구간은 직선, 탈것 구간은 `TransitReconstructor`가 노선(DB `transit_route` → `TransitGraph` 최단 경로) → 차도 OSRM(`carRoute`) → 직선 순서로 잇는다. 노선 데이터는 OSRM과 같은 한국 PBF에서 pyosmium으로 뽑은 Overpass 응답 모양 JSON을 `transit-import` 프로필로 DB에 넣는다(공용 Overpass는 이 IP를 차단해 2026-12-09에 바꿈). 연구 쪽은 설정 하나와 보고 모듈 하나를 더해 holdout 4세션을 다시 잰다.

**Tech Stack:** Spring Boot 3.5.3(Java 21, JPA, Flyway, PostgreSQL 16, Testcontainers), OSRM(Docker), pyosmium(`osmium` 4.3.2, PBF 노선 추출), Python 3(pandas, pytest).

**설계:** `docs/superpowers/specs/2026-12-09-transit-matching-design.md`

**작업 위치:** 작업 폴더 `C:\Users\조영진\OneDrive\Desktop\tf-transit`, 브랜치 `transit`(origin/master 기준). 원래 폴더 `C:\Users\조영진\OneDrive\Desktop\travel-footsteps`(브랜치 `hbgrid`, 커밋 안 한 연구 파일 있음)는 건드리지 않는다. 연구 데이터·재생 결과·holdout 세션 목록은 원래 폴더에만 있다(Task 9).

## Global Constraints

- 커밋 메시지는 한국어, 이 저장소 형식(`feat(server): …`, `docs: …`, `research: …`). `Co-Authored-By`·Claude 같은 AI 표시 금지, 브랜치 이름에 AI 이름 금지. push는 사용자가 요청할 때만.
- 서버 프로덕션 코드(`server/src/main/**`)에는 Spring 개념 설명 주석을 단다(CLAUDE.md). 테스트·앱·Python에는 적용하지 않는다.
- 커밋하지 않는 것: `server/.env`, `research/data`, `research/results`, `osrm/data*`, `.venv`. 세션 좌표는 출력·커밋하지 않는다. 결과 문서에 노선 번호·이름을 적지 않는다(종류만).
- 외부 다운로드(Geofabrik PBF, PyPI 패키지)는 사용자가 채팅으로 허락한 뒤에만 실행한다. 공용 Overpass 서버는 쓰지 않는다(이 IP 차단).
- 이 PC는 PowerShell을 쓴다. `.sh`는 Git Bash(`bash <파일>`)로 돈다. 8080은 예약될 때가 있어 로컬 서버는 18090을 쓴다.
- Testcontainers 테스트(`*RepositoryTest`)는 Docker Desktop이 켜져 있어야 돈다.
- 설계 값(그대로 쓴다):
  - 철도 mode: `subway`·`train`·`light_rail`·`tram`·`monorail`, 버스 mode: `bus`
  - 정류장·승강장 역할(제외): `stop`, `platform`, `stop_entry_only`, `stop_exit_only`, `platform_entry_only`, `platform_exit_only`
  - 노선 조회 여유 600m(사각형을 600m 넓혀 탑승·하차 점을 둘 다 품는 노선)
  - 탑승·하차 점에서 노선까지: 철도 600m 이하, 버스 150m 이하
  - 철도는 탑승·하차 직선거리 500m 이상일 때만
  - 가운데 측위 평균 거리: 철도 50m 이하, 버스 30m 이하
  - 가운데 측위는 정확도 25m 이하만, 차도 경유점은 양 끝 포함 최대 25개
  - 점수 = 탑승 거리 + 하차 거리 + 가운데 거리 합(낮을수록 좋음)
  - 차도 OSRM 포트 5003, 설정 `osrm.car-base-urls.KR`(`OSRM_CAR_BASE_URL`)
  - 노선 파일 폴더 `osrm/data-transit/`, 마이그레이션 `V18__transit_route.sql`

## File Structure

서버 `server/src/main/java/com/travelfootsteps/route/`:

| 파일 | 책임 |
|---|---|
| `OsrmProperties.java` (수정) | 차도 주소 `carBaseUrls` |
| `OsrmClient.java` (수정) | `carRoute(country, waypoints)` 기본 메서드 |
| `HttpOsrmClient.java` (수정) | `carRoute` HTTP 구현 |
| `GeoMath.java` (수정) | 점-선분·점-꺾은선 거리 |
| `TransitGraph.java` (새) | 노선 하나의 way → 무방향 그래프, 가까운 노드, 다익스트라 |
| `TransitLine.java` (새) | 조회한 노선 값(osmId, mode, ref, name, ways) |
| `TransitRouteLookup.java` (새) | 두 점 + 여유 → 노선 목록 인터페이스 |
| `TransitMatcher.java` (새) | 탈것 구간 하나에 맞는 노선 고르기 |
| `TransitInfo.java` (새) | 응답 구간의 `transit` 칸 |
| `Reconstructor.java` (수정) | `Piece`에 `transit` |
| `RouteSegment.java` (수정) | `transit` 칸(null이면 JSON에서 빠짐) |
| `TransitReconstructor.java` (새) | 노선 → 차도 → 직선 |
| `TransitRoute.java` (새) | `transit_route` 엔티티 |
| `TransitRouteRepository.java` (새) | 사각형 조회 |
| `JpaTransitRouteLookup.java` (새) | `TransitRouteLookup` 운영 구현 |
| `ReconstructMethod.java` (수정) | `TRANSIT` |
| `RouteReconstructionService.java` (수정) | 기본값 `transit`, 정차 이어 붙이기, 끊김 이어 붙이기 |
| `ReconstructRequest.java` (수정) | 기본값 주석 |
| `TransitImportParser.java` (새) | Overpass JSON → `TransitRoute` |
| `TransitImporter.java` (새) | 폴더의 JSON을 읽어 중복 없이 저장 |
| `TransitImportRunner.java` (새) | `transit-import` 프로필에서 가져오기 후 종료 |

그 밖: `server/src/main/resources/db/migration/V18__transit_route.sql`, `server/src/main/resources/application.yml`, `osrm/docker-compose.yml`, `osrm/setup-car.sh`, `osrm/transit/extract_pbf.py`, `osrm/transit/test_extract_pbf.py`, `osrm/.gitignore`, `osrm/README.md`, `docs/research/route-guide.md`, `app/lib/features/footsteps/trip/route_reconstruct_api.dart`(주석 한 줄), `research/experiments_transit.yaml`, `research/analysis/transit_report.py`, `research/tests/test_transit_report.py`, `docs/research/transit-matching-results.md`.

테스트 `server/src/test/java/com/travelfootsteps/route/`: `HttpOsrmClientTest`(수정), `GeoMathTest`, `TransitGraphTest`, `TransitMatcherTest`, `TransitReconstructorTest`, `TransitRouteRepositoryTest`, `RouteReconstructionServiceTest`(수정), `ReconstructControllerTest`(수정), `TransitImportParserTest`, `TransitImporterTest`.

서버 테스트는 `C:\Users\조영진\OneDrive\Desktop\tf-transit\server`에서 `.\gradlew.bat test --tests "<클래스>"`로 돈다.

---

### Task 1: 차도 OSRM 경유점 경로

**Files:**
- Modify: `server/src/main/java/com/travelfootsteps/route/OsrmProperties.java`
- Modify: `server/src/main/java/com/travelfootsteps/route/OsrmClient.java`
- Modify: `server/src/main/java/com/travelfootsteps/route/HttpOsrmClient.java`
- Modify: `server/src/main/resources/application.yml:43-50`
- Modify: `osrm/docker-compose.yml`, `osrm/.gitignore`, `osrm/README.md`
- Create: `osrm/setup-car.sh`
- Test: `server/src/test/java/com/travelfootsteps/route/HttpOsrmClientTest.java`

**Interfaces:**
- Produces: `OsrmProperties(String profile, Map<String,String> baseUrls, Map<String,String> carBaseUrls)`, `String OsrmProperties.carBaseUrl(String country)`, `default List<GeoPoint> OsrmClient.carRoute(String country, List<GeoPoint> waypoints)`(기본 빈 목록).

- [ ] **Step 1: 기존 테스트의 `OsrmProperties` 생성을 세 인자로 바꾸고 실패하는 테스트를 쓴다**

`HttpOsrmClientTest.java`에서 세 곳을 바꾼다.

```java
    private static final OsrmProperties PROPS =
            new OsrmProperties("foot", Map.of("JP", "http://jp.osrm:5002/", "KR", ""),
                    Map.of("KR", "http://kr.car:5003/"));
```

```java
            OsrmProperties props = new OsrmProperties("foot",
                    Map.of("JP", "http://127.0.0.1:" + slow.getAddress().getPort()), Map.of());
```

```java
        OsrmProperties two = new OsrmProperties("foot", Map.of("JP", "http://jp.osrm:5002/", "KR", "http://kr.osrm:5001/"),
                Map.of());
```

같은 파일의 `route는_GeoJSON_좌표를_lat_lng으로_뒤집어_돌려준다` 테스트 바로 뒤에 더한다.

```java
    @Test
    void carRoute는_차도_주소로_경유점을_모두_보내고_좌표를_lat_lng으로_돌려준다() {
        server.expect(requestTo("http://kr.car:5003/route/v1/driving/"
                        + "127.0000000,37.5000000;127.0100000,37.5100000;127.0200000,37.5200000"
                        + "?overview=full&geometries=geojson"))
                .andRespond(withSuccess("""
                        {"code":"Ok","routes":[{"geometry":{"coordinates":[[127.0,37.5],[127.02,37.52]]}}]}
                        """, MediaType.APPLICATION_JSON));

        List<GeoPoint> route = client.carRoute("KR",
                List.of(new GeoPoint(37.5, 127.0), new GeoPoint(37.51, 127.01), new GeoPoint(37.52, 127.02)));

        assertThat(route).containsExactly(new GeoPoint(37.5, 127.0), new GeoPoint(37.52, 127.02));
        server.verify();
    }

    @Test
    void carRoute는_차도_주소가_없거나_점이_둘_미만이면_부르지_않고_빈_결과다() {
        assertThat(client.carRoute("JP", List.of(new GeoPoint(35.6, 139.7), new GeoPoint(35.61, 139.71)))).isEmpty();
        assertThat(client.carRoute("KR", List.of(new GeoPoint(37.5, 127.0)))).isEmpty();
        server.verify();
    }
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.HttpOsrmClientTest"`
Expected: 컴파일 실패 — `OsrmProperties` 생성자 인자 수가 맞지 않음, `carRoute` 없음.

- [ ] **Step 3: `OsrmProperties`에 차도 주소를 더한다**

`OsrmProperties.java` 전체:

```java
package com.travelfootsteps.route;

import org.springframework.boot.context.properties.ConfigurationProperties;

import java.util.Map;

// application.yml의 osrm 섹션. baseUrls는 국가 ISO 코드(KR, JP)별 OSRM 인스턴스 주소다 —
// 국가마다 다른 OSM extract를 올린 별도 인스턴스를 쓰기 때문이다(osrm/ 디렉터리 참고).
// 주소가 비어 있으면 그 국가는 지원하지 않는 것으로 취급한다.
// carBaseUrls는 같은 나라의 차도(car 프로필) 인스턴스 주소다. 탈것 구간을 노선으로 잇지 못했을 때 차도로 잇는 데만
// 쓴다(설계 2026-12-09 4-4). 비어 있으면 그 단계를 건너뛴다.
// @ConfigurationProperties(prefix = "osrm"): 스프링 부트가 시작할 때 yml의 osrm.* 값을 이 record의 생성자 인자로
// 넣어 빈을 만든다(car-base-urls → carBaseUrls처럼 하이픈 이름을 낙타 표기로 맞춰 준다).
@ConfigurationProperties(prefix = "osrm")
public record OsrmProperties(String profile, Map<String, String> baseUrls, Map<String, String> carBaseUrls) {

    public String baseUrl(String country) {
        return url(baseUrls, country);
    }

    public String carBaseUrl(String country) {
        return url(carBaseUrls, country);
    }

    private static String url(Map<String, String> urls, String country) {
        if (urls == null || country == null) return "";
        String url = urls.getOrDefault(country, "");
        return url == null ? "" : url.replaceAll("/+$", "");
    }
}
```

- [ ] **Step 4: `OsrmClient`에 기본 메서드를 더한다**

`OsrmClient.java`의 마지막 `match(...)` 기본 메서드 뒤(닫는 `}` 앞)에 넣는다.

```java

    /**
     * 차도(car 프로필)로 waypoints를 차례로 지나는 경로 좌표(설계 2026-12-09 4-4). 점이 2개 미만이거나 차도 OSRM이
     * 없거나 실패하면 빈 리스트. 탈것 구간을 OSM 노선으로 잇지 못했을 때만 쓴다.
     */
    default List<GeoPoint> carRoute(String country, List<GeoPoint> waypoints) {
        return List.of();
    }
```

- [ ] **Step 5: `HttpOsrmClient`에 구현을 더한다**

`HttpOsrmClient.java`의 `route(...)` 메서드 바로 뒤에 넣는다.

```java

    // 차도 인스턴스는 도보와 다른 주소(osrm.car-base-urls)라 get()의 차단기도 주소별로 따로 걸린다.
    // OSRM은 URL의 프로필 이름을 보지 않지만(인스턴스마다 프로필 하나) 관례대로 driving을 쓴다.
    @Override
    public List<GeoPoint> carRoute(String country, List<GeoPoint> waypoints) {
        String baseUrl = properties.carBaseUrl(country);
        if (baseUrl.isEmpty() || waypoints.size() < 2) return List.of();

        String coords = waypoints.stream().map(HttpOsrmClient::lngLat).collect(Collectors.joining(";"));
        JsonNode data = get(baseUrl + "/route/v1/driving/" + coords + "?overview=full&geometries=geojson");
        if (data == null || !"Ok".equals(data.path("code").asText())) return List.of();

        return geometry(data.path("routes").path(0).path("geometry"));
    }
```

- [ ] **Step 6: 설정을 더한다**

`application.yml`의 `osrm:` 섹션에서 `JP: ${OSRM_BASE_URL_JP:}` 줄 바로 뒤에 넣는다.

```yaml
  # 탈것 구간을 노선으로 잇지 못했을 때 차도로 잇는 car 프로필 인스턴스(osrm/setup-car.sh, 포트 5003).
  # 비우면 그 단계를 건너뛰고 직선으로 채운다(설계 2026-12-09 4-4).
  car-base-urls:
    KR: ${OSRM_CAR_BASE_URL:}
```

- [ ] **Step 7: 테스트를 통과시킨다**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.HttpOsrmClientTest"`
Expected: PASS

- [ ] **Step 8: 차도 OSRM 컨테이너와 전처리 스크립트를 더한다**

`osrm/docker-compose.yml`의 `osrm-japan` 서비스 뒤에 넣는다.

```yaml

  # 탈것 구간을 노선으로 잇지 못했을 때 차도로 잇는 데 쓴다(설계 2026-12-09). 실행 전 ./setup-car.sh로
  # 같은 한국 데이터를 car 프로필로 한 번 전처리해야 한다 — README.md 참고.
  osrm-car:
    image: osrm/osrm-backend
    command: osrm-routed --algorithm mld /data/south-korea.osrm
    ports:
      - "5003:5000"
    volumes:
      - ./data-car:/data
    restart: unless-stopped
```

`osrm/setup-car.sh`:

```bash
#!/usr/bin/env bash
# 한국 도로 데이터를 OSRM 차도(car) 프로필로 전처리한다(osrm-car, 포트 5003, 설계 2026-12-09).
# 도보용 setup.sh와 같은 PBF를 쓰되 결과는 data-car/에 따로 둔다 — 한 폴더에 두 프로필 결과를 두면 파일 이름이 겹친다.
#
# 실행(osrm/에서): bash setup-car.sh
# data/에 PBF가 있으면 복사하고, 없으면 Geofabrik에서 받는다(약 280MB). 한국 car 전처리는 메모리를 수 GB 쓴다.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_PBF="$SCRIPT_DIR/data/south-korea.osm.pbf"
DATA_DIR="$SCRIPT_DIR/data-car"
PBF_FILE="south-korea.osm.pbf"
OSRM_BASE="south-korea.osrm"
PBF_URL="https://download.geofabrik.de/asia/south-korea-latest.osm.pbf"

mkdir -p "$DATA_DIR"
cd "$DATA_DIR"

if [ -f "$OSRM_BASE" ]; then
  echo "==> 이미 전처리된 data-car/$OSRM_BASE 가 있음. 다시 만들려면 data-car/를 지우고 재실행하세요."
  exit 0
fi

if [ ! -f "$PBF_FILE" ]; then
  if [ -f "$SRC_PBF" ]; then
    echo "==> data/의 PBF를 복사"
    cp "$SRC_PBF" "$PBF_FILE"
  else
    echo "==> 한국 OSM 데이터 다운로드 중..."
    curl -L -o "$PBF_FILE" "$PBF_URL"
  fi
fi

# osrm/osrm-backend 공식 이미지는 /opt/car.lua 프로필을 기본 내장한다.
echo "==> osrm-extract (차도 프로필)"
docker run --rm -v "$DATA_DIR:/data" osrm/osrm-backend \
  osrm-extract -p /opt/car.lua "/data/$PBF_FILE"

echo "==> osrm-partition"
docker run --rm -v "$DATA_DIR:/data" osrm/osrm-backend \
  osrm-partition "/data/$OSRM_BASE"

echo "==> osrm-customize"
docker run --rm -v "$DATA_DIR:/data" osrm/osrm-backend \
  osrm-customize "/data/$OSRM_BASE"

echo "==> 완료. 'docker compose up -d osrm-car'로 서버를 띄우세요 (http://localhost:5003)."
```

`osrm/.gitignore` 끝에 두 줄을 더한다.

```
data-car/
data-transit/
```

`osrm/README.md`의 `## 실서버(Spring)에 연결할 때` 섹션 앞에 넣는다.

```markdown
## 탈것 구간용 차도 서버

탈것 구간을 OSM 노선(지하철·버스)으로 잇지 못하면 차도 최단 경로로 잇는다
(설계 `docs/superpowers/specs/2026-12-09-transit-matching-design.md`). 같은 한국
데이터를 car 프로필로 전처리한 별도 인스턴스다.

```bash
bash setup-car.sh               # 최초 1회 — data-car/에 car 프로필 전처리
docker compose up -d osrm-car   # http://localhost:5003
```

`server/.env`에 `OSRM_CAR_BASE_URL=http://localhost:5003`을 넣는다. 비워 두면 차도
단계를 건너뛰고 직선으로 채운다.

```

- [ ] **Step 9: 커밋한다**

```powershell
git add server/src/main/java/com/travelfootsteps/route/OsrmProperties.java server/src/main/java/com/travelfootsteps/route/OsrmClient.java server/src/main/java/com/travelfootsteps/route/HttpOsrmClient.java server/src/main/resources/application.yml server/src/test/java/com/travelfootsteps/route/HttpOsrmClientTest.java osrm/docker-compose.yml osrm/setup-car.sh osrm/.gitignore osrm/README.md
git commit -m "feat(server): 차도 OSRM 경유점 경로 carRoute를 더한다 - 탈것 구간을 노선으로 잇지 못할 때 쓸 car 프로필 인스턴스(5003) 주소 osrm.car-base-urls와 전처리 스크립트 setup-car.sh. 주소가 비면 부르지 않고 빈 결과"
```

---

### Task 2: 노선 그래프

**Files:**
- Modify: `server/src/main/java/com/travelfootsteps/route/GeoMath.java`
- Create: `server/src/main/java/com/travelfootsteps/route/TransitGraph.java`
- Test: `server/src/test/java/com/travelfootsteps/route/GeoMathTest.java`, `server/src/test/java/com/travelfootsteps/route/TransitGraphTest.java`

**Interfaces:**
- Produces: `static double GeoMath.distanceToSegment(GeoPoint p, GeoPoint a, GeoPoint b)`, `static double GeoMath.distanceToPolyline(GeoPoint p, List<GeoPoint> pts)`(빈 목록이면 무한대), `TransitGraph(List<List<GeoPoint>> ways)`, `int size()`, `GeoPoint point(int node)`, `Optional<TransitGraph.Nearest> nearest(GeoPoint p)`, `record TransitGraph.Nearest(int node, double distanceM)`, `Optional<List<GeoPoint>> shortestPath(int from, int to)`(양 끝 노드 포함).
- 테스트는 기존 `GridOsrm.at(x, y)`(원점 (37.5, 127.0)에서 동쪽 x·북쪽 y 미터)를 쓴다.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`GeoMathTest.java`:

```java
package com.travelfootsteps.route;

import org.junit.jupiter.api.Test;

import java.util.List;

import static com.travelfootsteps.route.GridOsrm.at;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;

class GeoMathTest {

    @Test
    void 선분까지의_거리는_수선의_발이_선분_안이면_수직_거리다() {
        assertThat(GeoMath.distanceToSegment(at(50, 30), at(0, 0), at(100, 0))).isCloseTo(30, within(0.1));
    }

    @Test
    void 수선의_발이_선분_밖이면_가까운_끝점까지의_거리다() {
        assertThat(GeoMath.distanceToSegment(at(-40, 30), at(0, 0), at(100, 0))).isCloseTo(50, within(0.1));
    }

    @Test
    void 꺾은선까지의_거리는_가장_가까운_선분의_거리다() {
        List<GeoPoint> line = List.of(at(0, 0), at(100, 0), at(100, 100));

        assertThat(GeoMath.distanceToPolyline(at(130, 50), line)).isCloseTo(30, within(0.1));
        assertThat(GeoMath.distanceToPolyline(at(3, 4), List.of(at(0, 0)))).isCloseTo(5, within(0.1));
        assertThat(GeoMath.distanceToPolyline(at(0, 0), List.of())).isInfinite();
    }
}
```

`TransitGraphTest.java`:

```java
package com.travelfootsteps.route;

import org.junit.jupiter.api.Test;

import java.util.List;

import static com.travelfootsteps.route.GridOsrm.at;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;

class TransitGraphTest {

    @Test
    void 이웃한_way는_같은_끝점을_한_노드로_이어_한_경로가_된다() {
        TransitGraph g = new TransitGraph(List.of(List.of(at(0, 0), at(100, 0)), List.of(at(100, 0), at(200, 0))));

        assertThat(g.size()).isEqualTo(3);
        int a = g.nearest(at(0, 5)).orElseThrow().node();
        int c = g.nearest(at(200, 5)).orElseThrow().node();
        assertThat(g.shortestPath(a, c)).contains(List.of(at(0, 0), at(100, 0), at(200, 0)));
    }

    @Test
    void 소수_6자리까지_같은_좌표는_한_노드다() {
        GeoPoint b = at(100, 0);
        GeoPoint nearlyB = new GeoPoint(b.lat() + 1e-8, b.lng());

        TransitGraph g = new TransitGraph(List.of(List.of(at(0, 0), b), List.of(nearlyB, at(200, 0))));

        assertThat(g.size()).isEqualTo(3);
    }

    @Test
    void nearest는_가장_가까운_노드와_거리를_준다() {
        TransitGraph g = new TransitGraph(List.of(List.of(at(0, 0), at(100, 0))));

        TransitGraph.Nearest n = g.nearest(at(20, 30)).orElseThrow();

        assertThat(g.point(n.node())).isEqualTo(at(0, 0));
        assertThat(n.distanceM()).isCloseTo(Math.hypot(20, 30), within(0.1));
        assertThat(new TransitGraph(List.of()).nearest(at(0, 0))).isEmpty();
    }

    @Test
    void 두_길이_있으면_짧은_쪽을_고른다() {
        TransitGraph g = new TransitGraph(List.of(
                List.of(at(0, 0), at(100, 0), at(200, 0), at(300, 0)),
                List.of(at(0, 0), at(0, 200), at(300, 200), at(300, 0))));
        int a = g.nearest(at(0, 0)).orElseThrow().node();
        int d = g.nearest(at(300, 0)).orElseThrow().node();

        assertThat(g.shortestPath(a, d)).contains(List.of(at(0, 0), at(100, 0), at(200, 0), at(300, 0)));
    }

    @Test
    void 이어지지_않은_노드_사이는_경로가_없다() {
        TransitGraph g = new TransitGraph(List.of(List.of(at(0, 0), at(100, 0)), List.of(at(500, 0), at(600, 0))));
        int a = g.nearest(at(0, 0)).orElseThrow().node();
        int d = g.nearest(at(600, 0)).orElseThrow().node();

        assertThat(g.shortestPath(a, d)).isEmpty();
    }
}
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.GeoMathTest" --tests "com.travelfootsteps.route.TransitGraphTest"`
Expected: 컴파일 실패 — `distanceToSegment`, `TransitGraph` 없음.

- [ ] **Step 3: `GeoMath`에 거리 함수를 더한다**

`GeoMath.java`의 `polylineLength` 메서드 바로 뒤에 넣는다.

```java

    /**
     * p에서 선분 ab까지의 최단 거리(m). 수백 m 안의 짧은 거리라 p를 원점으로 한 평면(등장방형) 근사로 잰다.
     * 수선의 발이 선분 밖이면 가까운 끝점까지의 거리다.
     */
    static double distanceToSegment(GeoPoint p, GeoPoint a, GeoPoint b) {
        double ky = Math.toRadians(1) * EARTH_RADIUS_M;
        double kx = ky * Math.cos(Math.toRadians(p.lat()));
        double ax = (a.lng() - p.lng()) * kx;
        double ay = (a.lat() - p.lat()) * ky;
        double dx = (b.lng() - a.lng()) * kx;
        double dy = (b.lat() - a.lat()) * ky;
        double len2 = dx * dx + dy * dy;
        double t = len2 == 0 ? 0 : Math.max(0, Math.min(1, -(ax * dx + ay * dy) / len2));
        return Math.hypot(ax + t * dx, ay + t * dy);
    }

    /** p에서 꺾은선 pts까지의 최단 거리(m). 점이 하나면 그 점까지, 비어 있으면 무한대다. */
    static double distanceToPolyline(GeoPoint p, List<GeoPoint> pts) {
        if (pts.isEmpty()) return Double.POSITIVE_INFINITY;
        if (pts.size() == 1) return haversine(p, pts.get(0));
        double best = Double.POSITIVE_INFINITY;
        for (int i = 1; i < pts.size(); i++) {
            best = Math.min(best, distanceToSegment(p, pts.get(i - 1), pts.get(i)));
        }
        return best;
    }
```

- [ ] **Step 4: `TransitGraph`를 만든다**

`TransitGraph.java`:

```java
package com.travelfootsteps.route;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.PriorityQueue;

// 노선 하나(OSM relation)의 선로·도로 way를 이은 무방향 그래프(설계 2026-12-09 4-3). 스프링 빈이 아니라
// TransitMatcher가 노선마다 만들어 쓰고 버리는 보통 자바 객체다.
// 좌표를 소수 6자리(약 10cm)로 반올림해 같은 점을 한 노드로 본다 — OSM에서 이웃한 way는 끝 노드를 같이 쓰므로
// 이렇게 이어진다. 간선 길이는 하버사인 거리(m)다. 일방(방향)은 보지 않는다(설계 범위 밖).
final class TransitGraph {

    /** 어떤 점에서 가장 가까운 노드와 그 거리(m). */
    record Nearest(int node, double distanceM) {
    }

    private record Edge(int to, double lengthM) {
    }

    private record Visit(int node, double distanceM) {
    }

    private final List<GeoPoint> nodes = new ArrayList<>();
    private final List<List<Edge>> edges = new ArrayList<>();
    private final Map<Long, Integer> index = new HashMap<>();

    TransitGraph(List<List<GeoPoint>> ways) {
        for (List<GeoPoint> way : ways) {
            int prev = -1;
            for (GeoPoint p : way) {
                int node = nodeOf(p);
                if (prev >= 0 && prev != node) {
                    double length = GeoMath.haversine(nodes.get(prev), nodes.get(node));
                    edges.get(prev).add(new Edge(node, length));
                    edges.get(node).add(new Edge(prev, length));
                }
                prev = node;
            }
        }
    }

    int size() {
        return nodes.size();
    }

    GeoPoint point(int node) {
        return nodes.get(node);
    }

    /** p에서 가장 가까운 노드. 노드가 없으면 빈 값. */
    Optional<Nearest> nearest(GeoPoint p) {
        Nearest best = null;
        for (int i = 0; i < nodes.size(); i++) {
            double d = GeoMath.haversine(p, nodes.get(i));
            if (best == null || d < best.distanceM()) best = new Nearest(i, d);
        }
        return Optional.ofNullable(best);
    }

    /** from에서 to까지 가장 짧은 경로의 노드 좌표(양 끝 포함, 다익스트라). 이어지지 않으면 빈 값. */
    Optional<List<GeoPoint>> shortestPath(int from, int to) {
        double[] dist = new double[nodes.size()];
        int[] prev = new int[nodes.size()];
        Arrays.fill(dist, Double.POSITIVE_INFINITY);
        Arrays.fill(prev, -1);
        dist[from] = 0;
        PriorityQueue<Visit> queue = new PriorityQueue<>(Comparator.comparingDouble(Visit::distanceM));
        queue.add(new Visit(from, 0));
        while (!queue.isEmpty()) {
            Visit v = queue.poll();
            if (v.distanceM() > dist[v.node()]) continue;   // 더 짧은 길로 이미 다녀간 노드
            if (v.node() == to) break;
            for (Edge e : edges.get(v.node())) {
                double d = v.distanceM() + e.lengthM();
                if (d < dist[e.to()]) {
                    dist[e.to()] = d;
                    prev[e.to()] = v.node();
                    queue.add(new Visit(e.to(), d));
                }
            }
        }
        if (Double.isInfinite(dist[to])) return Optional.empty();
        List<GeoPoint> path = new ArrayList<>();
        for (int n = to; n != -1; n = prev[n]) path.add(nodes.get(n));
        Collections.reverse(path);
        return Optional.of(path);
    }

    private int nodeOf(GeoPoint p) {
        // 위도·경도를 1e6배 해 반올림한 두 정수를 long 하나로 묶는다(경도 정수는 ±1.8억이라 10억 칸 안에 들어간다).
        long key = Math.round(p.lat() * 1e6) * 1_000_000_000L + Math.round(p.lng() * 1e6);
        Integer found = index.get(key);
        if (found != null) return found;
        int node = nodes.size();
        nodes.add(p);
        edges.add(new ArrayList<>());
        index.put(key, node);
        return node;
    }
}
```

- [ ] **Step 5: 테스트를 통과시킨다**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.GeoMathTest" --tests "com.travelfootsteps.route.TransitGraphTest"`
Expected: PASS

- [ ] **Step 6: 커밋한다**

```powershell
git add server/src/main/java/com/travelfootsteps/route/GeoMath.java server/src/main/java/com/travelfootsteps/route/TransitGraph.java server/src/test/java/com/travelfootsteps/route/GeoMathTest.java server/src/test/java/com/travelfootsteps/route/TransitGraphTest.java
git commit -m "feat(server): 노선 그래프 TransitGraph와 점-선 거리를 더한다 - OSM 노선의 way를 소수 6자리로 같은 점을 묶어 무방향 그래프로 잇고, 가까운 노드와 다익스트라 최단 경로를 준다"
```

---

### Task 3: 노선 고르기

**Files:**
- Create: `server/src/main/java/com/travelfootsteps/route/TransitLine.java`
- Create: `server/src/main/java/com/travelfootsteps/route/TransitRouteLookup.java`
- Create: `server/src/main/java/com/travelfootsteps/route/TransitMatcher.java`
- Test: `server/src/test/java/com/travelfootsteps/route/TransitMatcherTest.java`

**Interfaces:**
- Consumes: `TransitGraph`(Task 2), `GeoMath.distanceToPolyline`, `GeoMath.haversine`.
- Produces: `public record TransitLine(long osmId, String mode, String ref, String name, List<List<GeoPoint>> ways)` + `boolean isRail()`; `public interface TransitRouteLookup { List<TransitLine> near(GeoPoint a, GeoPoint b, double marginM); TransitRouteLookup NONE; }`; `TransitMatcher(TransitRouteLookup)`, `Optional<TransitMatcher.Match> match(GeoPoint board, GeoPoint alight, List<GeoPoint> middle)`, `record TransitMatcher.Match(TransitLine line, List<GeoPoint> coords, double score)`(coords = 탑승 점, 노선 경로 노드들, 하차 점).

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`TransitMatcherTest.java`:

```java
package com.travelfootsteps.route;

import org.junit.jupiter.api.Test;

import java.util.List;

import static com.travelfootsteps.route.GridOsrm.at;
import static org.assertj.core.api.Assertions.assertThat;

class TransitMatcherTest {

    private static TransitLine line(long id, String mode, GeoPoint... pts) {
        return new TransitLine(id, mode, String.valueOf(id), mode + " " + id, List.of(List.of(pts)));
    }

    private static TransitMatcher matcher(TransitLine... lines) {
        return new TransitMatcher((a, b, marginM) -> List.of(lines));
    }

    // 지하철: y=0 직선. 버스: y=600으로 돌아가는 길. 둘 다 (0,0)에서 시작해 (4000,0)에서 끝난다.
    private static final TransitLine SUBWAY = line(1, "subway",
            at(0, 0), at(1000, 0), at(2000, 0), at(3000, 0), at(4000, 0));
    private static final TransitLine BUS = line(2, "bus",
            at(0, 0), at(0, 600), at(1000, 600), at(2000, 600), at(3000, 600), at(4000, 600), at(4000, 0));
    private static final GeoPoint BOARD = at(0, 20);
    private static final GeoPoint ALIGHT = at(4000, 20);

    @Test
    void 가운데_측위가_지하철_선로_위면_지하철을_고르고_탑승_노선_하차_순으로_잇는다() {
        TransitMatcher.Match m = matcher(SUBWAY, BUS).match(BOARD, ALIGHT, List.of(at(2000, 10))).orElseThrow();

        assertThat(m.line()).isEqualTo(SUBWAY);
        assertThat(m.coords()).containsExactly(
                BOARD, at(0, 0), at(1000, 0), at(2000, 0), at(3000, 0), at(4000, 0), ALIGHT);
    }

    @Test
    void 가운데_측위가_버스_길_위면_버스를_고른다() {
        TransitMatcher.Match m = matcher(SUBWAY, BUS).match(BOARD, ALIGHT, List.of(at(2000, 590))).orElseThrow();

        assertThat(m.line()).isEqualTo(BUS);
    }

    @Test
    void 가운데_측위가_없으면_양_끝이_더_가까운_노선을_고른다() {
        TransitLine farSubway = line(3, "subway", at(0, -100), at(2000, -100), at(4000, -100));
        TransitLine nearBus = line(4, "bus", at(0, 0), at(2000, 0), at(4000, 0));

        assertThat(matcher(farSubway, nearBus).match(BOARD, ALIGHT, List.of()).orElseThrow().line())
                .isEqualTo(nearBus);
    }

    @Test
    void 버스는_끝이_150m_철도는_600m_넘게_떨어지면_뺀다() {
        TransitLine subway200 = line(5, "subway", at(0, -200), at(2000, -200), at(4000, -200));
        TransitLine bus200 = line(6, "bus", at(0, -200), at(2000, -200), at(4000, -200));
        TransitLine subway700 = line(7, "subway", at(0, -700), at(2000, -700), at(4000, -700));
        GeoPoint board = at(0, 0);
        GeoPoint alight = at(4000, 0);

        assertThat(matcher(bus200, subway200).match(board, alight, List.of()).orElseThrow().line()).isEqualTo(subway200);
        assertThat(matcher(bus200).match(board, alight, List.of())).isEmpty();
        assertThat(matcher(subway700).match(board, alight, List.of())).isEmpty();
    }

    @Test
    void 탑승_하차가_500m_안이면_철도는_보지_않는다() {
        TransitLine shortSubway = line(8, "subway", at(0, 0), at(200, 0), at(400, 0));
        TransitLine shortBus = line(9, "bus", at(0, 0), at(200, 0), at(400, 0));
        GeoPoint board = at(0, 10);
        GeoPoint alight = at(400, 10);

        assertThat(matcher(shortSubway).match(board, alight, List.of())).isEmpty();
        assertThat(matcher(shortSubway, shortBus).match(board, alight, List.of()).orElseThrow().line())
                .isEqualTo(shortBus);
    }

    @Test
    void 후보가_없거나_노선이_끊겨_있으면_빈_값이다() {
        TransitLine broken = new TransitLine(10, "subway", "10", "broken",
                List.of(List.of(at(0, 0), at(1000, 0)), List.of(at(3000, 0), at(4000, 0))));

        assertThat(new TransitMatcher(TransitRouteLookup.NONE).match(BOARD, ALIGHT, List.of())).isEmpty();
        assertThat(matcher(broken).match(BOARD, ALIGHT, List.of())).isEmpty();
    }

    @Test
    void 노선은_두_끝을_600m_여유로_품는지_물어본다() {
        double[] margin = new double[1];
        new TransitMatcher((a, b, m) -> {
            margin[0] = m;
            return List.of();
        }).match(BOARD, ALIGHT, List.of());

        assertThat(margin[0]).isEqualTo(600.0);
    }
}
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.TransitMatcherTest"`
Expected: 컴파일 실패 — `TransitLine`, `TransitMatcher` 없음.

- [ ] **Step 3: 값과 조회 인터페이스를 만든다**

`TransitLine.java`:

```java
package com.travelfootsteps.route;

import java.util.List;
import java.util.Set;

// 노선 하나(OSM relation)의 값(설계 2026-12-09 3-1). DB 행(TransitRoute 엔티티)을 매칭 코드가 쓰기 좋게 옮긴 것이다 —
// 매칭은 JPA를 모르고 이 값만 본다. ways는 way마다 좌표 목록이다. mode는 OSM route 태그 값 그대로다.
public record TransitLine(long osmId, String mode, String ref, String name, List<List<GeoPoint>> ways) {

    private static final Set<String> RAIL = Set.of("subway", "train", "light_rail", "tram", "monorail");

    /** 철도(지하철·철도·경전철·트램·모노레일)인가. 아니면 버스다. */
    public boolean isRail() {
        return RAIL.contains(mode);
    }
}
```

`TransitRouteLookup.java`:

```java
package com.travelfootsteps.route;

import java.util.List;

// 탈것 구간의 양 끝 가까이를 지나는 노선을 찾는다(설계 2026-12-09 4-3). TransitMatcher는 DB를 모르고 이 인터페이스만
// 본다 — 운영은 JpaTransitRouteLookup(transit_route 표), 테스트는 람다로 만든 메모리 목록을 넣는다(OsrmClient와 같은 이유).
// 실패해도 예외를 던지지 않고 빈 목록을 돌려준다. 빈 목록이면 매칭은 차도로 넘어간다.
// @FunctionalInterface: 추상 메서드가 하나뿐이라 람다로 구현할 수 있다는 자바 표시다(스프링과 무관).
@FunctionalInterface
public interface TransitRouteLookup {

    /** 노선 사각형을 marginM만큼 넓혔을 때 a와 b를 둘 다 품는 노선. */
    List<TransitLine> near(GeoPoint a, GeoPoint b, double marginM);

    /** 노선 데이터가 없을 때(노선 저장소 없이 만든 서비스, 테스트). */
    TransitRouteLookup NONE = (a, b, marginM) -> List.of();
}
```

- [ ] **Step 4: `TransitMatcher`를 만든다**

`TransitMatcher.java`:

```java
package com.travelfootsteps.route;

import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

// 탈것 구간 하나에 가장 잘 맞는 노선 하나를 고른다(설계 2026-12-09 4-3). 스프링 빈이 아니라 RouteReconstructionService가
// 직접 만드는 보통 객체다(다른 Reconstructor들과 같다).
//  1) 노선 사각형을 600m 넓혀 탑승·하차 점을 둘 다 품는 노선만 가져온다.
//  2) 노선마다 그래프를 만들고 탑승·하차 점에서 가장 가까운 노드를 찾는다. 너무 멀면(철도 600m, 버스 150m) 뺀다.
//     철도는 탑승·하차 직선거리가 500m 미만이면 보지 않는다(한 정거장은 약 1km, 짧은 탈것은 걷기 판정이 흔들린 경우가 많다).
//  3) 두 노드 사이 최단 경로에서 가운데 측위들의 평균 거리가 크면(철도 50m, 버스 30m) 뺀다 — 버스가 지하철 선로에,
//     지하철이 버스 길에 붙는 것을 막는다.
//  4) 점수(탑승 거리 + 하차 거리 + 가운데 거리 합)가 가장 낮은 노선을 고른다. 철도와 버스를 같은 점수로 비교한다.
final class TransitMatcher {

    static final double LOOKUP_MARGIN_M = 600;
    static final double RAIL_END_MAX_M = 600;
    static final double BUS_END_MAX_M = 150;
    static final double RAIL_MIN_RIDE_M = 500;
    static final double RAIL_MID_MEAN_MAX_M = 50;
    static final double BUS_MID_MEAN_MAX_M = 30;

    /** 고른 노선과 [탑승 점, 노선 경로 노드들…, 하차 점] 좌표, 점수(m). */
    record Match(TransitLine line, List<GeoPoint> coords, double score) {
    }

    private final TransitRouteLookup lookup;

    TransitMatcher(TransitRouteLookup lookup) {
        this.lookup = lookup;
    }

    Optional<Match> match(GeoPoint board, GeoPoint alight, List<GeoPoint> middle) {
        double ride = GeoMath.haversine(board, alight);
        Match best = null;
        for (TransitLine line : lookup.near(board, alight, LOOKUP_MARGIN_M)) {
            if (line.isRail() && ride < RAIL_MIN_RIDE_M) continue;
            double endMax = line.isRail() ? RAIL_END_MAX_M : BUS_END_MAX_M;

            TransitGraph graph = new TransitGraph(line.ways());
            Optional<TransitGraph.Nearest> nb = graph.nearest(board);
            Optional<TransitGraph.Nearest> na = graph.nearest(alight);
            if (nb.isEmpty() || na.isEmpty()) continue;
            if (nb.get().distanceM() > endMax || na.get().distanceM() > endMax) continue;
            if (nb.get().node() == na.get().node()) continue;

            Optional<List<GeoPoint>> path = graph.shortestPath(nb.get().node(), na.get().node());
            if (path.isEmpty()) continue;

            double midSum = 0;
            for (GeoPoint p : middle) midSum += GeoMath.distanceToPolyline(p, path.get());
            double midMeanMax = line.isRail() ? RAIL_MID_MEAN_MAX_M : BUS_MID_MEAN_MAX_M;
            if (!middle.isEmpty() && midSum / middle.size() > midMeanMax) continue;

            double score = nb.get().distanceM() + na.get().distanceM() + midSum;
            if (best == null || score < best.score()) {
                List<GeoPoint> coords = new ArrayList<>(path.get().size() + 2);
                coords.add(board);
                coords.addAll(path.get());
                coords.add(alight);
                best = new Match(line, coords, score);
            }
        }
        return Optional.ofNullable(best);
    }
}
```

- [ ] **Step 5: 테스트를 통과시킨다**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.TransitMatcherTest"`
Expected: PASS

- [ ] **Step 6: 커밋한다**

```powershell
git add server/src/main/java/com/travelfootsteps/route/TransitLine.java server/src/main/java/com/travelfootsteps/route/TransitRouteLookup.java server/src/main/java/com/travelfootsteps/route/TransitMatcher.java server/src/test/java/com/travelfootsteps/route/TransitMatcherTest.java
git commit -m "feat(server): 탈것 구간에 맞는 노선을 고르는 TransitMatcher를 더한다 - 탑승·하차 점이 철도 600m·버스 150m 안이고 가운데 측위 평균이 철도 50m·버스 30m 안인 노선 중 점수가 가장 낮은 것을 고른다. 철도는 500m 넘는 탈것에만"
```

---

### Task 4: 탈것 구간 잇기

**Files:**
- Create: `server/src/main/java/com/travelfootsteps/route/TransitInfo.java`
- Create: `server/src/main/java/com/travelfootsteps/route/TransitReconstructor.java`
- Modify: `server/src/main/java/com/travelfootsteps/route/Reconstructor.java`
- Modify: `server/src/main/java/com/travelfootsteps/route/RouteSegment.java`
- Test: `server/src/test/java/com/travelfootsteps/route/TransitReconstructorTest.java`

**Interfaces:**
- Consumes: `TransitMatcher`, `TransitMatcher.Match`, `TransitRouteLookup.NONE`(Task 3), `OsrmClient.carRoute`(Task 1).
- Produces: `public record TransitInfo(String mode, String ref, String name)` + `static TransitInfo of(TransitLine)`; `Reconstructor.Piece(List<GeoPoint> coords, boolean fallback, TransitInfo transit)`(2인자 생성자 유지); `RouteSegment(SegmentKind kind, List<GeoPoint> coords, boolean fallback, TransitInfo transit)`(3인자 생성자 유지); `TransitReconstructor(TransitMatcher, OsrmClient)`, `static List<GeoPoint> TransitReconstructor.carWaypoints(GeoPoint board, List<GeoPoint> middle, GeoPoint alight)`.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`TransitReconstructorTest.java`:

```java
package com.travelfootsteps.route;

import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

import static com.travelfootsteps.route.GridOsrm.at;
import static org.assertj.core.api.Assertions.assertThat;

class TransitReconstructorTest {

    /** 차도 경로만 흉내 내는 가짜 OSRM. answer를 돌려주고 받은 경유점을 남긴다. */
    private static final class CarOsrm implements OsrmClient {
        private final List<GeoPoint> answer;
        List<GeoPoint> lastWaypoints;

        CarOsrm(List<GeoPoint> answer) {
            this.answer = answer;
        }

        @Override
        public Optional<GeoPoint> nearest(String country, GeoPoint point, double maxDistanceMeters) {
            return Optional.empty();
        }

        @Override
        public List<GeoPoint> route(String country, GeoPoint from, GeoPoint to) {
            return List.of();
        }

        @Override
        public List<GeoPoint> match(String country, List<GeoPoint> points) {
            return List.of();
        }

        @Override
        public List<GeoPoint> carRoute(String country, List<GeoPoint> waypoints) {
            lastWaypoints = waypoints;
            return answer;
        }
    }

    private static Waypoint wp(long seconds, double x, double y, Double accuracy, String state) {
        return new Waypoint(seconds * 1000, seconds * 1000, at(x, y), accuracy, null, state);
    }

    private static final TransitLine SUBWAY = new TransitLine(1L, "subway", "1", "test line",
            List.of(List.of(at(0, 0), at(1000, 0), at(2000, 0), at(3000, 0))));

    private static final List<Waypoint> RIDE = List.of(
            wp(0, 0, 20, 5.0, "walking"),
            wp(60, 1500, 10, 15.0, "vehicle"),
            wp(90, 2000, 50, 40.0, "vehicle"),     // 정확도 25m 초과 — 경유 근거에서 뺀다
            wp(100, 2500, 5, null, "vehicle"),     // 정확도 모름 — 뺀다
            wp(120, 3000, 20, 8.0, "vehicle"));

    @Test
    void 노선이_맞으면_노선을_따라_잇고_노선_정보를_붙인다() {
        CarOsrm osrm = new CarOsrm(List.of(at(0, 0), at(3000, 0)));
        TransitReconstructor r = new TransitReconstructor(new TransitMatcher((a, b, m) -> List.of(SUBWAY)), osrm);

        List<Reconstructor.Piece> pieces = r.reconstruct("KR", RIDE, null);

        assertThat(pieces).hasSize(1);
        Reconstructor.Piece piece = pieces.get(0);
        assertThat(piece.fallback()).isFalse();
        assertThat(piece.transit()).isEqualTo(new TransitInfo("subway", "1", "test line"));
        assertThat(piece.coords()).containsExactly(
                at(0, 20), at(0, 0), at(1000, 0), at(2000, 0), at(3000, 0), at(3000, 20));
        assertThat(osrm.lastWaypoints).isNull();   // 차도는 부르지 않았다
    }

    @Test
    void 노선이_없으면_탑승_좋은_가운데_측위_하차를_지나는_차도로_잇는다() {
        List<GeoPoint> road = List.of(at(0, 0), at(1500, 0), at(3000, 0));
        CarOsrm osrm = new CarOsrm(road);
        TransitReconstructor r = new TransitReconstructor(new TransitMatcher(TransitRouteLookup.NONE), osrm);

        Reconstructor.Piece piece = r.reconstruct("KR", RIDE, null).get(0);

        assertThat(piece.coords()).isEqualTo(road);
        assertThat(piece.fallback()).isFalse();
        assertThat(piece.transit()).isNull();
        assertThat(osrm.lastWaypoints).containsExactly(at(0, 20), at(1500, 10), at(3000, 20));
    }

    @Test
    void 차도도_없으면_받은_점을_직선으로_잇고_fallback을_붙인다() {
        TransitReconstructor r = new TransitReconstructor(
                new TransitMatcher(TransitRouteLookup.NONE), new CarOsrm(List.of()));

        Reconstructor.Piece piece = r.reconstruct("KR", RIDE, null).get(0);

        assertThat(piece.fallback()).isTrue();
        assertThat(piece.transit()).isNull();
        assertThat(piece.coords()).containsExactly(at(0, 20), at(1500, 10), at(2000, 50), at(2500, 5), at(3000, 20));
    }

    @Test
    void 차도_경유점은_양_끝을_포함해_25개로_고르게_솎는다() {
        List<GeoPoint> middle = new ArrayList<>();
        for (int i = 1; i <= 100; i++) middle.add(at(i * 10, 0));

        List<GeoPoint> w = TransitReconstructor.carWaypoints(at(0, 0), middle, at(1010, 0));

        assertThat(w).hasSize(25);
        assertThat(w.get(0)).isEqualTo(at(0, 0));
        assertThat(w.get(1)).isEqualTo(middle.get(0));
        assertThat(w.get(24)).isEqualTo(at(1010, 0));
    }
}
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.TransitReconstructorTest"`
Expected: 컴파일 실패 — `TransitInfo`, `TransitReconstructor`, `Piece.transit()` 없음.

- [ ] **Step 3: `TransitInfo`를 만들고 `Piece`·`RouteSegment`에 칸을 더한다**

`TransitInfo.java`:

```java
package com.travelfootsteps.route;

// 탈것 구간을 이은 노선(설계 2026-12-09 4-1). 응답 JSON 구간에 {"mode","ref","name"}로 나간다. 앱은 아직 쓰지 않고,
// 연구 보고가 어느 종류의 노선에 붙었는지 보는 데 쓴다. 노선이 아닌 차도·직선으로 이었으면 구간의 transit은 null이다.
public record TransitInfo(String mode, String ref, String name) {

    static TransitInfo of(TransitLine line) {
        return new TransitInfo(line.mode(), line.ref(), line.name());
    }
}
```

`Reconstructor.java`의 `Piece` record를 바꾼다.

```java
    record Piece(List<GeoPoint> coords, boolean fallback, TransitInfo transit) {

        /** 노선 정보가 없는 조각(transit 외의 모든 방법). */
        Piece(List<GeoPoint> coords, boolean fallback) {
            this(coords, fallback, null);
        }

        /** 받은 점을 그대로 직선으로 잇는 대체 조각. */
        static Piece straight(List<Waypoint> run) {
            return new Piece(points(run), true);
        }
    }
```

`RouteSegment.java` 전체:

```java
package com.travelfootsteps.route;

import com.fasterxml.jackson.annotation.JsonInclude;

import java.util.List;

// 복원한 경로의 구간 하나. fallback=true면 OSRM이 꺼져 있거나 매칭에 실패해 직선으로 대신 채운 구간이다
// (앱은 "도로 맞춤을 못 했어요"라고 안내한다, 설계 9-4).
// transit은 탈것 구간을 OSM 노선에 붙였을 때만 채운다(설계 2026-12-09). @JsonInclude(NON_NULL)은 Jackson(스프링이
// JSON 변환에 쓰는 라이브러리)에게 이 값이 null이면 JSON에서 아예 빼라고 알린다 — 노선을 쓰지 않은 응답은 예전과 똑같다.
public record RouteSegment(SegmentKind kind, List<GeoPoint> coords, boolean fallback,
                           @JsonInclude(JsonInclude.Include.NON_NULL) TransitInfo transit) {

    public RouteSegment(SegmentKind kind, List<GeoPoint> coords, boolean fallback) {
        this(kind, coords, fallback, null);
    }
}
```

- [ ] **Step 4: `TransitReconstructor`를 만든다**

`TransitReconstructor.java`:

```java
package com.travelfootsteps.route;

import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

// transit 방법의 탈것 구간(설계 2026-12-09 4-4). 노선 → 차도 OSRM → 직선 순서로 잇는다.
//  - 첫 점은 탑승 직전 측위, 끝 점은 마지막 탈것 측위다. 가운데 점은 정확도 25m 이하만 근거로 쓴다
//    (지하철 안에서 잡힌 수백 m짜리 네트워크 위치가 노선 고르기를 흔들지 않게).
//  - 노선을 찾으면 [탑승 점, 노선 경로…, 하차 점]에 노선 정보를 붙인다.
//  - 없으면 차도 OSRM을 [탑승 점, 좋은 가운데 측위…, 하차 점] 경유로 부른다(최대 25점).
//  - 그것도 실패하면 받은 점을 직선으로 잇고 fallback을 붙인다(다른 방법과 같은 약속).
// 스프링 빈이 아니라 RouteReconstructionService가 직접 만든다.
class TransitReconstructor implements Reconstructor {

    static final double GOOD_ACCURACY_M = 25;
    static final int MAX_CAR_WAYPOINTS = 25;

    private final TransitMatcher matcher;
    private final OsrmClient osrmClient;

    TransitReconstructor(TransitMatcher matcher, OsrmClient osrmClient) {
        this.matcher = matcher;
        this.osrmClient = osrmClient;
    }

    @Override
    public List<Piece> reconstruct(String country, List<Waypoint> run, HmmOptions options) {
        GeoPoint board = run.get(0).point();
        GeoPoint alight = run.get(run.size() - 1).point();
        List<GeoPoint> middle = run.subList(1, run.size() - 1).stream()
                .filter(w -> w.accuracy() != null && w.accuracy() <= GOOD_ACCURACY_M)
                .map(Waypoint::point)
                .toList();

        Optional<TransitMatcher.Match> match = matcher.match(board, alight, middle);
        if (match.isPresent()) {
            return List.of(new Piece(match.get().coords(), false, TransitInfo.of(match.get().line())));
        }
        List<GeoPoint> road = osrmClient.carRoute(country, carWaypoints(board, middle, alight));
        if (!road.isEmpty()) return List.of(new Piece(road, false));
        return List.of(Piece.straight(run));
    }

    /** 양 끝 + 가운데 점을 최대 MAX_CAR_WAYPOINTS개로 고르게 솎는다(OSRM /route가 받는 경유점 수를 묶어 둔다). */
    static List<GeoPoint> carWaypoints(GeoPoint board, List<GeoPoint> middle, GeoPoint alight) {
        int room = MAX_CAR_WAYPOINTS - 2;
        List<GeoPoint> out = new ArrayList<>();
        out.add(board);
        if (middle.size() <= room) {
            out.addAll(middle);
        } else {
            for (int i = 0; i < room; i++) out.add(middle.get((int) ((long) i * middle.size() / room)));
        }
        out.add(alight);
        return out;
    }
}
```

- [ ] **Step 5: 테스트를 통과시키고 기존 경로 테스트가 그대로인지 본다**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.*"`
Expected: PASS(기존 테스트 포함 — `Piece`·`RouteSegment`의 기존 생성자가 남아 있다)

- [ ] **Step 6: 커밋한다**

```powershell
git add server/src/main/java/com/travelfootsteps/route/TransitInfo.java server/src/main/java/com/travelfootsteps/route/TransitReconstructor.java server/src/main/java/com/travelfootsteps/route/Reconstructor.java server/src/main/java/com/travelfootsteps/route/RouteSegment.java server/src/test/java/com/travelfootsteps/route/TransitReconstructorTest.java
git commit -m "feat(server): 탈것 구간을 노선 → 차도 → 직선 순서로 잇는 TransitReconstructor를 더한다 - 가운데 측위는 정확도 25m 이하만 근거로 쓰고, 노선에 붙인 구간은 응답에 transit {mode, ref, name}을 싣는다(null이면 JSON에서 빠짐)"
```

---

### Task 5: 노선 저장소

**Files:**
- Create: `server/src/main/resources/db/migration/V18__transit_route.sql`
- Create: `server/src/main/java/com/travelfootsteps/route/TransitRoute.java`
- Create: `server/src/main/java/com/travelfootsteps/route/TransitRouteRepository.java`
- Create: `server/src/main/java/com/travelfootsteps/route/JpaTransitRouteLookup.java`
- Test: `server/src/test/java/com/travelfootsteps/route/TransitRouteRepositoryTest.java`

**Interfaces:**
- Consumes: `TransitLine`, `TransitRouteLookup`(Task 3).
- Produces: 엔티티 `TransitRoute(long osmId, String mode, String ref, String name, double minLat, double maxLat, double minLng, double maxLng, String geometry, OffsetDateTime importedAt)`와 게터 `getOsmId()` 등(Lombok `@Getter`); `TransitRouteRepository extends JpaRepository<TransitRoute, Long>` + `List<TransitRoute> findCovering(double loLat, double hiLat, double loLng, double hiLng)`; `@Component JpaTransitRouteLookup(TransitRouteRepository, ObjectMapper) implements TransitRouteLookup`.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`TransitRouteRepositoryTest.java`(Docker 필요):

```java
package com.travelfootsteps.route;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.jdbc.AutoConfigureTestDatabase;
import org.springframework.boot.test.autoconfigure.orm.jpa.DataJpaTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

import java.time.OffsetDateTime;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Testcontainers
class TransitRouteRepositoryTest {

    @Container
    @ServiceConnection
    static PostgreSQLContainer<?> postgres = new PostgreSQLContainer<>("postgres:16-alpine");

    @DynamicPropertySource
    static void flyway(DynamicPropertyRegistry registry) {
        registry.add("spring.flyway.enabled", () -> "true");
    }

    @Autowired
    TransitRouteRepository repository;

    private static TransitRoute route(long id, String mode, String name, double minLat, double maxLat, String geometry) {
        return new TransitRoute(id, mode, String.valueOf(id), name, minLat, maxLat, 127.00, 127.10, geometry,
                OffsetDateTime.parse("2026-12-09T12:00:00+09:00"));
    }

    @Test
    void 두_점을_600m_여유_안에_품는_노선만_읽고_geometry를_좌표로_푼다() {
        repository.saveAll(List.of(
                route(1, "subway", "a", 37.50, 37.60, "[[[37.5,127.0],[37.6,127.1]]]"),
                // 하차 점 37.58과 0.03°(약 3.3km) 떨어져 600m 여유로도 못 품는다
                route(2, "bus", "b", 37.50, 37.55, "[[[37.5,127.0],[37.55,127.1]]]"),
                // 하차 점 37.58과 0.005°(약 556m) — 600m 여유 안
                route(3, "bus", "c", 37.50, 37.575, "[[[37.5,127.0],[37.575,127.1]]]")));
        JpaTransitRouteLookup lookup = new JpaTransitRouteLookup(repository, new ObjectMapper());

        List<TransitLine> lines = lookup.near(new GeoPoint(37.52, 127.02), new GeoPoint(37.58, 127.08), 600);

        assertThat(lines).extracting(TransitLine::osmId).containsExactlyInAnyOrder(1L, 3L);
        TransitLine subway = lines.stream().filter(l -> l.osmId() == 1L).findFirst().orElseThrow();
        assertThat(subway.mode()).isEqualTo("subway");
        assertThat(subway.ways()).containsExactly(List.of(new GeoPoint(37.5, 127.0), new GeoPoint(37.6, 127.1)));
    }

    @Test
    void 같은_osm_id를_다시_저장하면_한_행을_덮어쓴다() {
        repository.save(route(7, "bus", "old", 37.50, 37.60, "[[[37.5,127.0],[37.6,127.1]]]"));
        repository.save(route(7, "bus", "new", 37.50, 37.60, "[[[37.5,127.0],[37.6,127.1]]]"));

        assertThat(repository.count()).isEqualTo(1);
        assertThat(repository.findById(7L).orElseThrow().getName()).isEqualTo("new");
    }

    @Test
    void geometry가_깨진_행은_건너뛴다() {
        repository.saveAll(List.of(
                route(8, "bus", "ok", 37.50, 37.60, "[[[37.5,127.0],[37.6,127.1]]]"),
                route(9, "bus", "broken", 37.50, 37.60, "not json")));
        JpaTransitRouteLookup lookup = new JpaTransitRouteLookup(repository, new ObjectMapper());

        assertThat(lookup.near(new GeoPoint(37.52, 127.02), new GeoPoint(37.58, 127.08), 600))
                .extracting(TransitLine::osmId).containsExactly(8L);
    }
}
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.TransitRouteRepositoryTest"`
Expected: 컴파일 실패 — `TransitRoute`, `TransitRouteRepository`, `JpaTransitRouteLookup` 없음.

- [ ] **Step 3: 마이그레이션을 쓴다**

`V18__transit_route.sql`:

```sql
-- 탈것 구간 노선 매칭(설계 2026-12-09)에 쓰는 OSM 노선(relation). 한 행이 노선 하나다.
-- TransitImporter가 노선 JSON(osrm/transit/extract_pbf.py가 PBF에서 뽑은 Overpass 응답 모양)을 읽어 채우고,
-- 경로 복원은 읽기만 한다.
-- geometry는 구성 way들의 좌표 JSON([[[lat,lng],…],…])이다. 노선 하나가 수만 점일 수 있어 text로 둔다.
CREATE TABLE transit_route (
    osm_id      BIGINT PRIMARY KEY,
    mode        VARCHAR(16)      NOT NULL,
    ref         VARCHAR(64),
    name        VARCHAR(255),
    min_lat     DOUBLE PRECISION NOT NULL,
    max_lat     DOUBLE PRECISION NOT NULL,
    min_lng     DOUBLE PRECISION NOT NULL,
    max_lng     DOUBLE PRECISION NOT NULL,
    geometry    TEXT             NOT NULL,
    imported_at TIMESTAMPTZ      NOT NULL
);

-- 조회는 "사각형이 탑승·하차 점을 품는 노선"이다(JpaTransitRouteLookup).
CREATE INDEX transit_route_bbox ON transit_route (min_lat, max_lat, min_lng, max_lng);
```

- [ ] **Step 4: 엔티티와 저장소를 만든다**

`TransitRoute.java`:

```java
package com.travelfootsteps.route;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.time.OffsetDateTime;

// @Entity: transit_route 표(V18)의 한 줄 = OSM 노선(relation) 하나(설계 2026-12-09 3-1)와 매핑되는 JPA 엔티티다.
// 노선 데이터는 TransitImporter가 넣고, 경로 복원은 JpaTransitRouteLookup이 TransitLine 값으로 바꿔 읽기만 한다.
// @Getter(Lombok)는 필드마다 getXxx()를 만들고, @NoArgsConstructor(PROTECTED)는 JPA가 리플렉션으로 쓰는 빈 생성자를
// 바깥 코드가 못 쓰게 좁힌다(Country 엔티티와 같은 이유).
@Entity
@Table(name = "transit_route")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class TransitRoute {

    // @Id: 기본키. DB가 만드는 번호가 아니라 OSM이 정한 relation 번호라 @GeneratedValue를 붙이지 않는다.
    // 그래서 같은 노선을 다시 저장하면 Spring Data의 save()가 같은 id의 행을 찾아 고친다(덮어쓰기).
    @Id
    @Column(name = "osm_id")
    private Long osmId;

    // OSM route 태그 값(subway·train·light_rail·tram·monorail·bus).
    @Column(name = "mode", nullable = false, length = 16)
    private String mode;

    @Column(name = "ref", length = 64)
    private String ref;

    @Column(name = "name", length = 255)
    private String name;

    // 노선을 감싸는 사각형. 조회는 이 네 칸만 본다(TransitRouteRepository.findCovering).
    @Column(name = "min_lat", nullable = false)
    private double minLat;

    @Column(name = "max_lat", nullable = false)
    private double maxLat;

    @Column(name = "min_lng", nullable = false)
    private double minLng;

    @Column(name = "max_lng", nullable = false)
    private double maxLng;

    // columnDefinition = "text": DB 칸이 길이 제한 없는 text임을 알린다(ddl-auto=validate가 V18과 비교한다).
    @Column(name = "geometry", nullable = false, columnDefinition = "text")
    private String geometry;

    @Column(name = "imported_at", nullable = false)
    private OffsetDateTime importedAt;

    public TransitRoute(long osmId, String mode, String ref, String name, double minLat, double maxLat,
                        double minLng, double maxLng, String geometry, OffsetDateTime importedAt) {
        this.osmId = osmId;
        this.mode = mode;
        this.ref = ref;
        this.name = name;
        this.minLat = minLat;
        this.maxLat = maxLat;
        this.minLng = minLng;
        this.maxLng = maxLng;
        this.geometry = geometry;
        this.importedAt = importedAt;
    }
}
```

`TransitRouteRepository.java`:

```java
package com.travelfootsteps.route;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;

// Spring Data JPA 저장소. 인터페이스만 선언하면 스프링이 실행 중에 구현체를 만들어 빈으로 등록한다(save·findById 등은
// JpaRepository가 이미 갖고 있다). @Query는 메서드 이름 대신 JPQL(엔티티 기준 SQL)로 조회를 직접 적는 애너테이션이고,
// @Param은 JPQL의 :이름 자리에 메서드 인자를 넣는다.
public interface TransitRouteRepository extends JpaRepository<TransitRoute, Long> {

    /**
     * 사각형이 [loLat, hiLat] × [loLng, hiLng] 범위를 품는 노선. 여유(margin)는 호출하는 쪽(JpaTransitRouteLookup)이
     * 이미 더하고 빼서 넘긴다 — 노선 사각형을 넓히는 대신 찾는 범위를 좁혀도 같은 조건이다.
     */
    @Query("""
            select r from TransitRoute r
            where r.minLat <= :loLat and r.maxLat >= :hiLat
              and r.minLng <= :loLng and r.maxLng >= :hiLng
            """)
    List<TransitRoute> findCovering(@Param("loLat") double loLat, @Param("hiLat") double hiLat,
                                    @Param("loLng") double loLng, @Param("hiLng") double hiLng);
}
```

- [ ] **Step 5: 운영 조회 구현을 만든다**

`JpaTransitRouteLookup.java`:

```java
package com.travelfootsteps.route;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.dao.DataAccessException;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;

// TransitRouteLookup의 운영 구현(설계 2026-12-09 4-3). @Component라 스프링이 빈으로 만들어 RouteReconstructionService
// 생성자에 넣어 준다. @RequiredArgsConstructor(Lombok)가 final 필드를 받는 생성자를 만들고, 스프링은 그 생성자로
// 저장소와 ObjectMapper(스프링 부트가 미리 만들어 둔 JSON 변환 빈)를 넣는다.
// DB 오류나 깨진 geometry는 예외로 올리지 않는다 — 경로 복원은 노선 없이 차도로 넘어가면 되기 때문이다(설계 4-5).
@Slf4j
@Component
@RequiredArgsConstructor
public class JpaTransitRouteLookup implements TransitRouteLookup {

    private static final double M_PER_DEG_LAT = 111_195.0;

    private final TransitRouteRepository repository;
    private final ObjectMapper objectMapper;

    @Override
    public List<TransitLine> near(GeoPoint a, GeoPoint b, double marginM) {
        double dLat = marginM / M_PER_DEG_LAT;
        double maxAbsLat = Math.max(Math.abs(a.lat()), Math.abs(b.lat()));
        double dLng = marginM / (M_PER_DEG_LAT * Math.cos(Math.toRadians(maxAbsLat)));
        List<TransitRoute> rows;
        try {
            rows = repository.findCovering(
                    Math.min(a.lat(), b.lat()) + dLat, Math.max(a.lat(), b.lat()) - dLat,
                    Math.min(a.lng(), b.lng()) + dLng, Math.max(a.lng(), b.lng()) - dLng);
        } catch (DataAccessException e) {
            log.warn("노선 조회 실패 — 노선 없이 잇는다: {}", e.getMessage());
            return List.of();
        }
        List<TransitLine> out = new ArrayList<>(rows.size());
        for (TransitRoute r : rows) {
            try {
                out.add(new TransitLine(r.getOsmId(), r.getMode(), r.getRef(), r.getName(), ways(r.getGeometry())));
            } catch (JsonProcessingException e) {
                log.warn("노선 {}의 geometry를 읽지 못해 건너뛴다", r.getOsmId());
            }
        }
        return out;
    }

    private List<List<GeoPoint>> ways(String json) throws JsonProcessingException {
        double[][][] raw = objectMapper.readValue(json, double[][][].class);
        List<List<GeoPoint>> out = new ArrayList<>(raw.length);
        for (double[][] way : raw) {
            List<GeoPoint> pts = new ArrayList<>(way.length);
            for (double[] p : way) pts.add(new GeoPoint(p[0], p[1]));
            out.add(pts);
        }
        return out;
    }
}
```

- [ ] **Step 6: 테스트를 통과시킨다(Docker Desktop 켜고)**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.TransitRouteRepositoryTest"`
Expected: PASS. `SchemaManagementException`이 나면 엔티티 칸 형식과 V18이 다른 것이다 — 메시지에 나온 칸을 맞춘다.

- [ ] **Step 7: 커밋한다**

```powershell
git add server/src/main/resources/db/migration/V18__transit_route.sql server/src/main/java/com/travelfootsteps/route/TransitRoute.java server/src/main/java/com/travelfootsteps/route/TransitRouteRepository.java server/src/main/java/com/travelfootsteps/route/JpaTransitRouteLookup.java server/src/test/java/com/travelfootsteps/route/TransitRouteRepositoryTest.java
git commit -m "feat(server): OSM 노선 표 transit_route(V18)와 조회 JpaTransitRouteLookup을 더한다 - 사각형을 600m 넓혀 탑승·하차 점을 둘 다 품는 노선만 읽고 geometry JSON을 좌표로 푼다. DB 오류·깨진 행은 예외 없이 건너뛴다"
```

---

### Task 6: 복원 서비스에 transit 연결

**Files:**
- Modify: `server/src/main/java/com/travelfootsteps/route/ReconstructMethod.java`
- Modify: `server/src/main/java/com/travelfootsteps/route/RouteReconstructionService.java`
- Modify: `server/src/main/java/com/travelfootsteps/route/ReconstructRequest.java`
- Modify: `app/lib/features/footsteps/trip/route_reconstruct_api.dart:82`
- Modify: `docs/research/route-guide.md:45,50-62`
- Test: `server/src/test/java/com/travelfootsteps/route/RouteReconstructionServiceTest.java`, `server/src/test/java/com/travelfootsteps/route/ReconstructControllerTest.java`

**Interfaces:**
- Consumes: `TransitRouteLookup`·`TransitLine`(Task 3), `TransitMatcher`·`TransitReconstructor`·`TransitInfo`·`RouteSegment.transit()`(Task 3·4), `JpaTransitRouteLookup` 빈(Task 5 — 전체 컨텍스트 테스트에서 이 빈이 생성자에 들어간다).
- Produces: `ReconstructMethod.TRANSIT`("transit"), 생성자 `RouteReconstructionService(OsrmClient)`(노선 없음)·`RouteReconstructionService(OsrmClient, TransitRouteLookup)`(@Autowired), `static List<List<Waypoint>> splitAtGaps(List<Waypoint>, boolean keepVehicleGaps)`, `static List<SegmentKind> kinds(List<Waypoint> run, boolean bridgeStill)`.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`RouteReconstructionServiceTest.java`에서 `method를_빼면_앱_기본값_osrm_match_radius로_복원한다` 테스트를 아래로 바꾼다.

```java
    @Test
    void method를_빼면_앱_기본값_transit으로_걷기는_직선으로_잇는다() {
        GridOsrm osrm = new GridOsrm();
        RouteReconstructionService service = new RouteReconstructionService(osrm);

        ReconstructResponse response = service.reconstruct(request(null, List.of(walking(0, 0, 0), walking(60, 100, 0)), null));

        assertThat(response.method()).isEqualTo(ReconstructMethod.TRANSIT);
        assertThat(osrm.matchCalls).isZero();
        assertThat(response.segments().get(0).coords()).containsExactly(at(0, 0), at(100, 0));
    }
```

같은 파일 끝(마지막 `}` 앞)에 더한다. 파일 맨 위 import에 `import java.util.ArrayList;`를 더한다.

```java
    private static TransitLine subwayAlongY(double y) {
        List<GeoPoint> pts = new ArrayList<>();
        for (int x = 0; x <= 3000; x += 500) pts.add(at(x, y));
        return new TransitLine(1L, "subway", "1", "test line", List.of(pts));
    }

    // 걷기 → 탈것(역 정차 still 한 번, 12분 끊긴 뒤 첫 점도 탈것) → 걷기
    private static final List<TrackPoint> SUBWAY_DAY = List.of(
            walking(0, 0, 0), walking(60, 300, 0),
            p(120, 800, 20, 0, "vehicle"),
            p(180, 1200, 10, 0, "still"),
            p(240, 1800, 15, 0, "vehicle"),
            p(960, 2500, 10, 0, "vehicle"),
            walking(1020, 2600, 30));

    @Test
    void transit은_걷기를_직선으로_탈것을_노선으로_잇고_정차_still과_탈것_앞_공백을_탈것_구간에_넣는다() {
        RouteReconstructionService service = new RouteReconstructionService(new GridOsrm(),
                (a, b, margin) -> List.of(subwayAlongY(-20)));

        ReconstructResponse response = service.reconstruct(request(ReconstructMethod.TRANSIT, SUBWAY_DAY, List.of()));

        assertThat(response.segments()).extracting(RouteSegment::kind)
                .containsExactly(SegmentKind.WALK, SegmentKind.VEHICLE, SegmentKind.WALK);
        assertThat(response.segments().get(0).coords()).containsExactly(at(0, 0), at(300, 0));
        RouteSegment ride = response.segments().get(1);
        assertThat(ride.fallback()).isFalse();
        assertThat(ride.transit()).isEqualTo(new TransitInfo("subway", "1", "test line"));
        assertThat(ride.coords().get(0)).isEqualTo(at(300, 0));
        assertThat(ride.coords().get(ride.coords().size() - 1)).isEqualTo(at(2500, 10));
        for (GeoPoint c : ride.coords().subList(1, ride.coords().size() - 1)) {
            assertThat(GridOsrm.y(c)).isCloseTo(-20, within(0.5));
        }
    }

    @Test
    void transit이_아닌_방법은_정차_still에서_탈것을_나누고_탈것_앞_공백도_자른다() {
        RouteReconstructionService service = new RouteReconstructionService(new GridOsrm(true));

        List<RouteSegment> segments = service.reconstruct(request(ReconstructMethod.STRAIGHT, SUBWAY_DAY, List.of())).segments();

        assertThat(segments).extracting(RouteSegment::kind).containsExactly(
                SegmentKind.WALK, SegmentKind.VEHICLE, SegmentKind.WALK, SegmentKind.VEHICLE,
                SegmentKind.ESTIMATED, SegmentKind.WALK);
        assertThat(segments).extracting(RouteSegment::transit).containsOnlyNulls();
    }

    @Test
    void kinds는_탈것_사이에_걷기_없이_낀_점만_탈것으로_바꾼다() {
        String[] states = {"still", "vehicle", "still", "unknown", "vehicle", "walking", "still", "vehicle", "still"};
        List<Waypoint> run = new ArrayList<>();
        for (int i = 0; i < states.length; i++) {
            run.add(new Waypoint(i * 1000L, i * 1000L, at(i * 10, 0), 5.0, null, states[i]));
        }
        SegmentKind w = SegmentKind.WALK;
        SegmentKind v = SegmentKind.VEHICLE;

        assertThat(RouteReconstructionService.kinds(run, true)).containsExactly(w, v, v, v, v, w, w, v, w);
        assertThat(RouteReconstructionService.kinds(run, false)).containsExactly(w, v, w, w, v, w, w, v, w);
    }
```

`ReconstructControllerTest.java`의 기본값 테스트를 바꾼다.

```java
    @Test
    void method를_빼면_앱_기본값_transit으로_복원한다() throws Exception {
        send("{\"points\":" + points(2) + "}")
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.method").value("transit"))
                .andExpect(jsonPath("$.segments.length()").value(1))
                .andExpect(jsonPath("$.segments[0].transit").doesNotExist());
    }
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.RouteReconstructionServiceTest" --tests "com.travelfootsteps.route.ReconstructControllerTest"`
Expected: 컴파일 실패 — `ReconstructMethod.TRANSIT`, 두 인자 생성자, `kinds` 없음.

- [ ] **Step 3: `TRANSIT`을 더한다**

`ReconstructMethod.java`에서 `HYBRID("hybrid");`를 아래로 바꾼다.

```java
    HYBRID("hybrid"),
    // 걷기 구간은 straight, 탈것 구간은 OSM 노선(지하철·버스) → 차도 OSRM → 직선 순서로 잇는다(설계 2026-12-09).
    // 앱 기본값이다(요청에 method가 없을 때). hybrid처럼 이미 있는 Reconstructor를 구간 종류에 따라 골라 쓰는 규칙이고,
    // 이 방법에서만 역 정차(still)와 탈것 앞 10분 공백을 탈것 구간에 넣는다(RouteReconstructionService).
    TRANSIT("transit");
```

`ReconstructRequest.java`의 주석 `//  - method : 빠지면 앱 기본값 osrm_match_radius`를 `//  - method : 빠지면 앱 기본값 transit`으로 바꾼다.

- [ ] **Step 4: 서비스를 고친다**

`RouteReconstructionService.java`:

(1) import에 `import org.springframework.beans.factory.annotation.Autowired;`를 더한다.

(2) 클래스 주석의 `<li>남은 구간을 도보·탈것으로 나눠 요청한 방법으로 잇는다. 실패한 조각은 직선 + fallback이다.</li>` 뒤에 넣는다.

```java
 * </ol>
 *
 * <p>transit(앱 기본값, 설계 2026-12-09)은 탈것 구간을 OSM 노선에 붙인다. 이 방법에서만 탈것 구간을 넓힌다 — 두 탈것 점
 * 사이에 걷기 없이 낀 점(역 정차 still 등)은 탈것으로 보고, 10분 넘는 공백도 뒤 점이 탈것이면 자르지 않는다(지하철에서
 * GPS가 오래 끊긴 경우). 다른 방법은 예전 그대로라 지난 연구 결과가 바뀌지 않는다.
```

(기존 `</ol>` 줄은 지우고 위 블록의 `</ol>`로 대신한다.)

(3) 생성자를 바꾼다.

```java
    private final OsrmClient osrmClient;
    private final Map<ReconstructMethod, Reconstructor> reconstructors = new EnumMap<>(ReconstructMethod.class);

    /** 노선 데이터 없이 만든다(테스트용). transit의 탈것 구간은 차도 → 직선으로만 잇는다. */
    public RouteReconstructionService(OsrmClient osrmClient) {
        this(osrmClient, TransitRouteLookup.NONE);
    }

    // @Autowired: 생성자가 둘이라 스프링에게 빈을 만들 때 이 생성자를 쓰라고 알린다. transitLookup에는
    // JpaTransitRouteLookup 빈(transit_route 표 조회)이 들어온다.
    @Autowired
    public RouteReconstructionService(OsrmClient osrmClient, TransitRouteLookup transitLookup) {
        this.osrmClient = osrmClient;
        reconstructors.put(ReconstructMethod.STRAIGHT, new StraightReconstructor());
        reconstructors.put(ReconstructMethod.NEAREST, new NearestReconstructor(osrmClient));
        reconstructors.put(ReconstructMethod.OSRM_MATCH, new OsrmMatchReconstructor(osrmClient, false));
        reconstructors.put(ReconstructMethod.OSRM_MATCH_RADIUS, new OsrmMatchReconstructor(osrmClient, true));
        reconstructors.put(ReconstructMethod.HMM_STEPS, new HmmStepsReconstructor(osrmClient));
        reconstructors.put(ReconstructMethod.TRANSIT,
                new TransitReconstructor(new TransitMatcher(transitLookup), osrmClient));
    }
```

(4) `reconstruct(...)`의 두 줄을 바꾼다.

```java
        ReconstructMethod method = request.method() != null ? request.method() : ReconstructMethod.TRANSIT;
```

```java
        for (List<Waypoint> run : splitAtGaps(waypoints, method == ReconstructMethod.TRANSIT)) {
```

(5) `connect(...)` 안의 `segment = new RouteSegment(segment.kind(), coords, segment.fallback());`를 바꾼다.

```java
                    segment = new RouteSegment(segment.kind(), coords, segment.fallback(), segment.transit());
```

(6) `splitAtGaps`를 바꾼다.

```java
    /** 2단계: 앞 점이 끝난 뒤 다음 점까지 10분 이상 비면 자른다. */
    static List<List<Waypoint>> splitAtGaps(List<Waypoint> waypoints) {
        return splitAtGaps(waypoints, false);
    }

    /**
     * keepVehicleGaps(transit)면 공백 뒤 첫 점이 탈것일 때는 자르지 않는다 — 지하철에서 GPS가 10분 넘게 끊겨도
     * 공백 앞 점(탑승 점)부터 탈것 구간 하나로 노선에 맞춘다(holdout 20261204-135842: 탑승 직후 11분 공백).
     */
    static List<List<Waypoint>> splitAtGaps(List<Waypoint> waypoints, boolean keepVehicleGaps) {
        List<List<Waypoint>> runs = new ArrayList<>();
        List<Waypoint> current = new ArrayList<>();
        for (Waypoint w : waypoints) {
            boolean gap = !current.isEmpty() && w.startT() - current.get(current.size() - 1).endT() >= GAP_MS;
            if (gap && !(keepVehicleGaps && w.isVehicle())) {
                runs.add(current);
                current = new ArrayList<>();
            }
            current.add(w);
        }
        if (!current.isEmpty()) runs.add(current);
        return runs;
    }
```

(7) `reconstructRun`, `methodFor`, `kindOf`를 바꾸고 `kinds`를 더한다.

```java
    /** 3단계: 한 덩어리를 도보·탈것으로 나눠 잇는다. 점 사이의 종류는 도착하는 점의 종류로 정한다. */
    private List<RouteSegment> reconstructRun(ReconstructMethod method, List<Waypoint> run, HmmOptions options) {
        List<SegmentKind> kinds = kinds(run, method == ReconstructMethod.TRANSIT);
        List<RouteSegment> out = new ArrayList<>();
        int from = 0;
        while (from < run.size() - 1) {
            SegmentKind kind = kinds.get(from + 1);
            int to = from + 1;
            while (to + 1 < run.size() && kinds.get(to + 1) == kind) to++;
            Reconstructor reconstructor = reconstructors.get(methodFor(method, kind));
            for (Reconstructor.Piece piece : reconstructor.reconstruct(COUNTRY, run.subList(from, to + 1), options)) {
                out.add(new RouteSegment(kind, piece.coords(), piece.fallback(), piece.transit()));
            }
            from = to;
        }
        return out;
    }

    /**
     * 점마다의 종류(그 점에 도착하는 구간의 종류). 상태가 vehicle이면 탈것, 아니면 도보다.
     * bridgeStill(transit)이면 두 탈것 점 사이에 walking 없이 낀 점(still·unknown·otherMotion·상태 없음)도 탈것으로 본다 —
     * 열차가 역에 선 동안 찍힌 still이 탈것 구간을 둘로 쪼개지 않게 한다(holdout 20261204-090454). 첫 탈것 점 앞과
     * 마지막 탈것 점 뒤의 still(정류장에서 기다림, 내린 뒤)은 그대로 도보다.
     */
    static List<SegmentKind> kinds(List<Waypoint> run, boolean bridgeStill) {
        List<SegmentKind> out = new ArrayList<>(run.size());
        for (Waypoint w : run) out.add(kindOf(w));
        if (!bridgeStill) return out;
        int lastVehicle = -1;
        for (int i = 0; i < run.size(); i++) {
            Waypoint w = run.get(i);
            if (w.isVehicle()) {
                if (lastVehicle >= 0) {
                    for (int k = lastVehicle + 1; k < i; k++) out.set(k, SegmentKind.VEHICLE);
                }
                lastVehicle = i;
            } else if ("walking".equals(w.state())) {
                lastVehicle = -1;
            }
        }
        return out;
    }

    /**
     * 구간 종류에 실제로 쓸 방법. hybrid·transit만 종류에 따라 갈리고(걷기는 둘 다 straight, 탈것은 hmm_steps·transit),
     * 나머지는 요청한 방법 그대로다. 두 규칙 모두 reconstructors 맵의 Reconstructor를 구간마다 골라 쓸 뿐이다.
     */
    private static ReconstructMethod methodFor(ReconstructMethod method, SegmentKind kind) {
        if (method == ReconstructMethod.HYBRID) {
            return kind == SegmentKind.VEHICLE ? ReconstructMethod.HMM_STEPS : ReconstructMethod.STRAIGHT;
        }
        if (method == ReconstructMethod.TRANSIT) {
            return kind == SegmentKind.VEHICLE ? ReconstructMethod.TRANSIT : ReconstructMethod.STRAIGHT;
        }
        return method;
    }

    private static SegmentKind kindOf(Waypoint w) {
        return w.isVehicle() ? SegmentKind.VEHICLE : SegmentKind.WALK;
    }
```

- [ ] **Step 5: 경로 테스트 전체를 통과시킨다**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.*"`
Expected: PASS

- [ ] **Step 6: 앱 주석과 안내 문서를 고친다**

`route_reconstruct_api.dart` 82번 줄:

```dart
/// `POST /api/route/reconstruct`(R5)의 앱 쪽 클라이언트. 방법은 보내지 않아 서버 기본값(`transit` — 걷기 직선, 탈것 노선)을 쓴다(설계 9-4, 2026-12-09).
```

`docs/research/route-guide.md`:
- 45번 줄 `- \`method\`: 빼면 앱 기본값 \`osrm_match_radius\`다.`를 `- \`method\`: 빼면 앱 기본값 \`transit\`이다.`로 바꾼다.
- 55번 줄 `osrm_match_radius` 행 끝의 `(**앱 기본값**)`을 지운다.
- 56번 줄(`hmm_steps` 행) 뒤에 두 행을 더한다.

```markdown
| `hybrid` | 걷기는 `straight`, 탈것은 `hmm_steps` |
| `transit` | 걷기는 `straight`, 탈것은 OSM 노선(지하철·버스, `transit_route` 표) → 차도 OSRM(`osrm.car-base-urls`) → 직선. 노선에 붙인 구간은 `transit: {mode, ref, name}`을 싣는다. 이 방법에서만 역 정차 `still`과 탈것 앞 10분 공백을 탈것 구간에 넣는다(**앱 기본값**, 설계 2026-12-09) |
```

- [ ] **Step 7: 서버 테스트 전체를 돌린다(Docker Desktop 켜고)**

Run: `.\gradlew.bat test`
Expected: PASS(전체 컨텍스트 테스트에서 `JpaTransitRouteLookup`이 `RouteReconstructionService`에 들어간다)

- [ ] **Step 8: 커밋한다**

```powershell
git add server/src/main/java/com/travelfootsteps/route/ReconstructMethod.java server/src/main/java/com/travelfootsteps/route/RouteReconstructionService.java server/src/main/java/com/travelfootsteps/route/ReconstructRequest.java server/src/test/java/com/travelfootsteps/route/RouteReconstructionServiceTest.java server/src/test/java/com/travelfootsteps/route/ReconstructControllerTest.java app/lib/features/footsteps/trip/route_reconstruct_api.dart docs/research/route-guide.md
git commit -m "feat(server): 경로 복원에 transit 방법을 더하고 앱 기본값으로 바꾼다 - 걷기는 직선, 탈것은 노선 → 차도 → 직선. transit에서만 역 정차 still과 탈것 앞 10분 공백을 탈것 구간에 넣는다(holdout 지하철 두 세션). 다른 방법은 그대로"
```

---

### Task 7: 노선 가져오기

**Files:**
- Create: `server/src/main/java/com/travelfootsteps/route/TransitImportParser.java`
- Create: `server/src/main/java/com/travelfootsteps/route/TransitImporter.java`
- Create: `server/src/main/java/com/travelfootsteps/route/TransitImportRunner.java`
- Modify: `server/src/main/resources/application.yml`
- Create: `osrm/transit/extract_pbf.py`, `osrm/transit/test_extract_pbf.py`
- Modify: `osrm/.gitignore`
- Modify: `osrm/README.md`
- Test: `server/src/test/java/com/travelfootsteps/route/TransitImportParserTest.java`, `server/src/test/java/com/travelfootsteps/route/TransitImporterTest.java`

**Interfaces:**
- Consumes: `TransitRoute`, `TransitRouteRepository`(Task 5).
- Produces: `TransitImportParser(ObjectMapper)` + `List<TransitRoute> parse(JsonNode root, OffsetDateTime importedAt)`; `@Component TransitImporter(TransitRouteRepository, ObjectMapper)` + `int importDir(Path dir) throws IOException`; `@Profile("transit-import") TransitImportRunner`; 설정 `transit.import-dir`(`TRANSIT_IMPORT_DIR`, 기본 `../osrm/data-transit`).

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`TransitImportParserTest.java`:

```java
package com.travelfootsteps.route;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.time.OffsetDateTime;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class TransitImportParserTest {

    private static final OffsetDateTime NOW = OffsetDateTime.parse("2026-12-09T12:00:00+09:00");
    private final ObjectMapper mapper = new ObjectMapper();
    private final TransitImportParser parser = new TransitImportParser(mapper);

    private static final String OVERPASS = """
            {"elements":[
              {"type":"relation","id":11,"tags":{"type":"route","route":"subway","ref":"2","name":"2호선"},
               "members":[
                 {"type":"way","ref":1,"role":"","geometry":[{"lat":37.50,"lon":127.00},{"lat":37.51,"lon":127.02}]},
                 {"type":"way","ref":2,"role":"platform","geometry":[{"lat":37.60,"lon":127.10},{"lat":37.61,"lon":127.11}]},
                 {"type":"node","ref":3,"role":"stop","lat":37.50,"lon":127.00},
                 {"type":"way","ref":4,"role":"","geometry":[{"lat":37.51,"lon":127.02},null,{"lat":37.49,"lon":127.03}]}
               ]},
              {"type":"relation","id":12,"tags":{"type":"route","route":"hiking"},
               "members":[{"type":"way","ref":5,"role":"","geometry":[{"lat":37.0,"lon":127.0},{"lat":37.1,"lon":127.1}]}]},
              {"type":"relation","id":13,"tags":{"type":"route","route":"bus","ref":"472"},
               "members":[{"type":"way","ref":6,"role":"","geometry":[{"lat":37.0,"lon":127.0}]}]},
              {"type":"way","id":14,"tags":{"route":"bus"}}
            ]}
            """;

    @Test
    void 노선_relation의_선로_way만_좌표_JSON과_사각형으로_바꾼다() throws Exception {
        List<TransitRoute> routes = parser.parse(mapper.readTree(OVERPASS), NOW);

        // 12는 노선 종류가 아니고(hiking), 13은 좌표 2개 이상인 way가 없고, 14는 relation이 아니다
        assertThat(routes).extracting(TransitRoute::getOsmId).containsExactly(11L);
        TransitRoute r = routes.get(0);
        assertThat(r.getMode()).isEqualTo("subway");
        assertThat(r.getRef()).isEqualTo("2");
        assertThat(r.getName()).isEqualTo("2호선");
        assertThat(r.getMinLat()).isEqualTo(37.49);
        assertThat(r.getMaxLat()).isEqualTo(37.51);
        assertThat(r.getMinLng()).isEqualTo(127.00);
        assertThat(r.getMaxLng()).isEqualTo(127.03);
        // 승강장 way와 정류장 node는 빠지고, null 좌표는 건너뛴다
        assertThat(r.getGeometry()).isEqualTo("[[[37.5,127.0],[37.51,127.02]],[[37.51,127.02],[37.49,127.03]]]");
        assertThat(r.getImportedAt()).isEqualTo(NOW);
    }

    @Test
    void 이름이_칸보다_길면_자르고_없는_ref는_null이다() throws Exception {
        String json = "{\"elements\":[{\"type\":\"relation\",\"id\":21,\"tags\":{\"route\":\"bus\",\"name\":\""
                + "가".repeat(300) + "\"},\"members\":[{\"type\":\"way\",\"role\":\"\",\"geometry\":"
                + "[{\"lat\":37.0,\"lon\":127.0},{\"lat\":37.1,\"lon\":127.1}]}]}]}";

        TransitRoute r = parser.parse(mapper.readTree(json), NOW).get(0);

        assertThat(r.getName()).hasSize(255);
        assertThat(r.getRef()).isNull();
    }
}
```

`TransitImporterTest.java`:

```java
package com.travelfootsteps.route;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.mockito.ArgumentCaptor;

import java.nio.file.Files;
import java.nio.file.Path;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;

class TransitImporterTest {

    @TempDir
    Path dir;

    private static String relation(long id) {
        return "{\"type\":\"relation\",\"id\":" + id + ",\"tags\":{\"route\":\"bus\",\"name\":\"line " + id + "\"},"
                + "\"members\":[{\"type\":\"way\",\"role\":\"\",\"geometry\":"
                + "[{\"lat\":37.0,\"lon\":127.0},{\"lat\":37.1,\"lon\":127.1}]}]}";
    }

    @Test
    @SuppressWarnings("unchecked")
    void 여러_파일에_겹친_노선은_osm_id로_하나만_저장한다() throws Exception {
        Files.writeString(dir.resolve("bus-37-126.json"), "{\"elements\":[" + relation(1) + "," + relation(2) + "]}");
        Files.writeString(dir.resolve("bus-37-127.json"), "{\"elements\":[" + relation(2) + "," + relation(3) + "]}");
        Files.writeString(dir.resolve("notes.txt"), "json이 아니라 건너뛴다");
        TransitRouteRepository repository = mock(TransitRouteRepository.class);

        int count = new TransitImporter(repository, new ObjectMapper()).importDir(dir);

        assertThat(count).isEqualTo(3);
        ArgumentCaptor<Iterable<TransitRoute>> saved = ArgumentCaptor.forClass(Iterable.class);
        verify(repository).saveAll(saved.capture());
        assertThat(saved.getValue()).extracting(TransitRoute::getOsmId).containsExactly(1L, 2L, 3L);
    }
}
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.TransitImportParserTest" --tests "com.travelfootsteps.route.TransitImporterTest"`
Expected: 컴파일 실패 — `TransitImportParser`, `TransitImporter` 없음.

- [ ] **Step 3: 파서를 만든다**

`TransitImportParser.java`:

```java
package com.travelfootsteps.route;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;

// Overpass API 응답(JSON, out geom)을 transit_route 행으로 바꾼다(설계 2026-12-09 3-1·3-2). 스프링 빈이 아니라
// TransitImporter가 만들어 쓰는 보통 객체라, 테스트가 작은 JSON 문자열로 바로 확인한다.
//  - elements 중 type=relation이고 tags.route가 지하철·철도·경전철·트램·모노레일·버스인 것만 쓴다.
//  - 멤버 중 way이고 역할이 정류장·승강장이 아닌 것의 geometry만 쓴다(좌표 2개 이상). 빠진 노드는 null이라 건너뛴다.
//  - geometry 칸에는 [[[lat,lng],…],…] JSON을 쓴다. Overpass는 {"lat","lon"}이다.
final class TransitImportParser {

    static final Set<String> MODES = Set.of("subway", "train", "light_rail", "tram", "monorail", "bus");
    static final Set<String> STOP_ROLES = Set.of("stop", "platform", "stop_entry_only", "stop_exit_only",
            "platform_entry_only", "platform_exit_only");

    private final ObjectMapper objectMapper;

    TransitImportParser(ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
    }

    List<TransitRoute> parse(JsonNode root, OffsetDateTime importedAt) {
        List<TransitRoute> out = new ArrayList<>();
        for (JsonNode el : root.path("elements")) {
            if (!"relation".equals(el.path("type").asText())) continue;
            String mode = el.path("tags").path("route").asText("");
            if (!MODES.contains(mode)) continue;
            List<List<double[]>> ways = new ArrayList<>();
            for (JsonNode m : el.path("members")) {
                if (!"way".equals(m.path("type").asText()) || STOP_ROLES.contains(m.path("role").asText(""))) continue;
                List<double[]> pts = new ArrayList<>();
                for (JsonNode g : m.path("geometry")) {
                    if (g.isNull() || !g.has("lat") || !g.has("lon")) continue;
                    pts.add(new double[]{g.get("lat").asDouble(), g.get("lon").asDouble()});
                }
                if (pts.size() >= 2) ways.add(pts);
            }
            if (ways.isEmpty()) continue;
            out.add(toRoute(el.path("id").asLong(), mode, el.path("tags"), ways, importedAt));
        }
        return out;
    }

    private TransitRoute toRoute(long id, String mode, JsonNode tags, List<List<double[]>> ways, OffsetDateTime at) {
        double minLat = Double.POSITIVE_INFINITY;
        double maxLat = Double.NEGATIVE_INFINITY;
        double minLng = Double.POSITIVE_INFINITY;
        double maxLng = Double.NEGATIVE_INFINITY;
        for (List<double[]> way : ways) {
            for (double[] p : way) {
                minLat = Math.min(minLat, p[0]);
                maxLat = Math.max(maxLat, p[0]);
                minLng = Math.min(minLng, p[1]);
                maxLng = Math.max(maxLng, p[1]);
            }
        }
        String geometry;
        try {
            geometry = objectMapper.writeValueAsString(ways);
        } catch (JsonProcessingException e) {
            throw new IllegalStateException("노선 " + id + "의 좌표를 JSON으로 쓰지 못했다", e);
        }
        return new TransitRoute(id, mode, cut(tags.path("ref").asText(null), 64), cut(tags.path("name").asText(null), 255),
                minLat, maxLat, minLng, maxLng, geometry, at);
    }

    private static String cut(String s, int max) {
        return s == null || s.length() <= max ? s : s.substring(0, max);
    }
}
```

- [ ] **Step 4: 가져오기와 실행기를 만든다**

`TransitImporter.java`:

```java
package com.travelfootsteps.route;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.OffsetDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;

// 폴더의 Overpass JSON 파일들을 읽어 transit_route에 넣는다(설계 2026-12-09 3-2). TransitImportRunner가 transit-import
// 프로필에서 한 번 부른다. @Component라 스프링이 빈으로 만들고, 생성자 인자(저장소, ObjectMapper)를 넣어 준다.
// 버스를 지역 칸으로 나눠 받으면 칸 경계 노선이 여러 파일에 겹치므로 osm_id로 하나만 남긴다. saveAll은 id가 이미 있는
// 행을 고치고 없는 행을 넣는다(덮어쓰기).
@Slf4j
@Component
public class TransitImporter {

    private final TransitRouteRepository repository;
    private final ObjectMapper objectMapper;
    private final TransitImportParser parser;

    public TransitImporter(TransitRouteRepository repository, ObjectMapper objectMapper) {
        this.repository = repository;
        this.objectMapper = objectMapper;
        this.parser = new TransitImportParser(objectMapper);
    }

    /** dir 안의 *.json을 모두 읽어 넣고 넣은 노선 수를 돌려준다. */
    public int importDir(Path dir) throws IOException {
        OffsetDateTime now = OffsetDateTime.now();
        List<Path> files;
        try (Stream<Path> s = Files.list(dir)) {
            files = s.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList();
        }
        Map<Long, TransitRoute> routes = new LinkedHashMap<>();
        for (Path f : files) {
            JsonNode root = objectMapper.readTree(f.toFile());
            for (TransitRoute r : parser.parse(root, now)) routes.put(r.getOsmId(), r);
            log.info("{}: 노선 누적 {}개", f.getFileName(), routes.size());
        }
        repository.saveAll(routes.values());
        return routes.size();
    }
}
```

`TransitImportRunner.java`:

```java
package com.travelfootsteps.route;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.boot.SpringApplication;
import org.springframework.context.ApplicationContext;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Component;

import java.nio.file.Path;

// transit-import 프로필로 서버를 띄우면 노선 파일을 DB에 넣고 끝낸다(설계 2026-12-09 3-2).
//   실행(server/에서): $env:SPRING_PROFILES_ACTIVE="local,transit-import"; .\gradlew.bat bootRun
// @Profile("transit-import"): 그 프로필일 때만 이 빈이 생긴다 — 평소 실행·테스트·배포에서는 아예 없다.
// ApplicationRunner: 스프링 부트가 기동을 마친 뒤 run()을 한 번 불러 준다(DevDataCollectionRunner와 같다).
// 가져오기가 끝나면 SpringApplication.exit로 컨텍스트를 닫고 그 종료 코드로 프로세스를 끝낸다 — 웹 서버를 계속 띄울
// 이유가 없고, 예약 작업 스레드가 남아 있으면 JVM이 저절로 끝나지 않기 때문이다.
@Slf4j
@Component
@Profile("transit-import")
@RequiredArgsConstructor
public class TransitImportRunner implements ApplicationRunner {

    private final TransitImporter importer;
    private final ApplicationContext context;

    // @Value: application.yml의 transit.import-dir 값을 넣는다(Lombok 생성자 밖의 필드라 스프링이 따로 채운다).
    @Value("${transit.import-dir}")
    private String importDir;

    @Override
    public void run(ApplicationArguments args) throws Exception {
        int count = importer.importDir(Path.of(importDir));
        log.info("노선 {}개를 transit_route에 넣었다 ({})", count, importDir);
        System.exit(SpringApplication.exit(context, () -> 0));
    }
}
```

`application.yml`의 `osrm:` 섹션(Task 1에서 더한 `car-base-urls` 포함) 바로 뒤, `server:` 앞에 넣는다.

```yaml

# 노선 가져오기(transit-import 프로필, TransitImportRunner)가 읽는 노선 JSON(Overpass 응답 모양) 폴더.
# osrm/transit/extract_pbf.py가 채운다. 상대 경로는 server/에서 본 것이다.
transit:
  import-dir: ${TRANSIT_IMPORT_DIR:../osrm/data-transit}
```

- [ ] **Step 5: 테스트를 통과시킨다**

Run: `.\gradlew.bat test --tests "com.travelfootsteps.route.TransitImportParserTest" --tests "com.travelfootsteps.route.TransitImporterTest"`
Expected: PASS

- [ ] **Step 6: PBF에서 노선을 뽑는 스크립트를 테스트부터 더한다**

> 계획 변경(2026-12-09, 사용자 승인): 공용 Overpass 서버(overpass-api.de)가 이 IP를 영구 차단해(모든 요청에 HTTP 200 + `"error": "You are permanently banned…"`) Overpass 받기 대신 OSRM이 쓰는 같은 한국 PBF에서 pyosmium으로 뽑는다. 출력은 Overpass 응답 모양이라 위 파서·가져오기는 그대로다. 실제 한국 PBF(약 293MB)에서 약 50초, 철도 318개·버스 3040개, 합계 약 85MB였다.

이 스크립트는 pyosmium(`pip install osmium`, 4.3.2에서 확인)이 필요하다. 원래 폴더의 연구 가상환경에 이미 설치돼 있다. 테스트는 작업 폴더 루트(`C:\Users\조영진\OneDrive\Desktop\tf-transit`)에서 `..\travel-footsteps\research\.venv\Scripts\python.exe -m pytest osrm\transit\test_extract_pbf.py -q -p no:cacheprovider`로 돈다.

`osrm/transit/test_extract_pbf.py`:

```python
import json

import extract_pbf

OSM = """<?xml version='1.0' encoding='UTF-8'?>
<osm version="0.6">
  <node id="1" version="1" lat="37.5" lon="127.0"/>
  <node id="2" version="1" lat="37.51" lon="127.02"/>
  <node id="3" version="1" lat="37.49" lon="127.03"/>
  <way id="10" version="1"><nd ref="1"/><nd ref="2"/></way>
  <way id="11" version="1"><nd ref="2"/><nd ref="99"/><nd ref="3"/></way>
  <way id="12" version="1"><nd ref="1"/><nd ref="3"/></way>
  <relation id="100" version="1">
    <member type="way" ref="10" role=""/>
    <member type="node" ref="1" role="stop"/>
    <member type="way" ref="11" role="platform"/>
    <member type="way" ref="404" role=""/>
    <tag k="type" v="route"/><tag k="route" v="subway"/><tag k="ref" v="2"/><tag k="name" v="2호선"/>
  </relation>
  <relation id="101" version="1">
    <member type="way" ref="12" role=""/>
    <tag k="type" v="route"/><tag k="route" v="bus"/><tag k="ref" v="472"/>
  </relation>
  <relation id="102" version="1">
    <member type="way" ref="12" role=""/>
    <tag k="type" v="route"/><tag k="route" v="hiking"/>
  </relation>
  <relation id="103" version="1">
    <member type="way" ref="12" role=""/>
    <tag k="type" v="route_master"/><tag k="route" v="bus"/>
  </relation>
</osm>
"""


def test_extract_writes_overpass_shaped_rail_and_bus_files(tmp_path):
    # tmp_path는 Windows에서 사용자 이름(한글)이 든 경로라, ASCII 밖 경로를 여는 것도 함께 확인한다
    src = tmp_path / "mini.osm"
    src.write_text(OSM, encoding="utf-8")

    counts = extract_pbf.extract(str(src), tmp_path / "out")

    assert counts == {"rail": 1, "bus": 1}
    rail = json.loads((tmp_path / "out" / "rail.json").read_text(encoding="utf-8"))["elements"]
    bus = json.loads((tmp_path / "out" / "bus.json").read_text(encoding="utf-8"))["elements"]
    assert [r["id"] for r in rail] == [100]
    assert [r["id"] for r in bus] == [101]
    r = rail[0]
    assert r["type"] == "relation"
    assert r["tags"] == {"type": "route", "route": "subway", "ref": "2", "name": "2호선"}
    # 정류장 node 멤버와 PBF에 없는 way(404)는 빠지고, 역할은 그대로 싣는다(승강장 거르기는 서버 파서 몫).
    # PBF에 없는 노드(99)는 Overpass처럼 null이다.
    assert r["members"] == [
        {"type": "way", "ref": 10, "role": "",
         "geometry": [{"lat": 37.5, "lon": 127.0}, {"lat": 37.51, "lon": 127.02}]},
        {"type": "way", "ref": 11, "role": "platform",
         "geometry": [{"lat": 37.51, "lon": 127.02}, None, {"lat": 37.49, "lon": 127.03}]},
    ]
```

실패를 확인한다(Expected: `ModuleNotFoundError: No module named 'extract_pbf'`). 그다음 `osrm/transit/extract_pbf.py`:

```python
"""OSM PBF에서 대중교통 노선(relation)을 뽑아 Overpass JSON(out geom) 모양으로 쓴다(설계 2026-12-09 3-2).

서버를 transit-import 프로필로 띄우면 출력 폴더의 *.json을 읽어 transit_route 표에 넣는다(TransitImportParser는
Overpass 응답 모양을 읽는다). 공용 Overpass 서버 대신 OSRM이 쓰는 것과 같은 PBF에서 뽑으므로 외부 요청이 없고,
노선과 도로 데이터의 날짜가 같다.

사용(osrm/에서): python transit/extract_pbf.py [PBF] [출력 폴더]
  기본: data/south-korea.osm.pbf → data-transit/   (PBF는 setup.sh가 받는다)
필요: pip install osmium   (pyosmium)

출력: rail.json(지하철·철도·경전철·트램·모노레일), bus.json(버스). 각 노선은
  {"type":"relation","id":…,"tags":{…},"members":[{"type":"way","ref":…,"role":…,"geometry":[{"lat":…,"lon":…}|null,…]}]}
way 멤버만 싣는다(정류장 node는 매칭에 쓰지 않는다). PBF에 없는 노드는 Overpass처럼 null이다.
"""
from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path

import osmium

RAIL_MODES = {"subway", "train", "light_rail", "tram", "monorail"}
MODES = RAIL_MODES | {"bus"}


@contextmanager
def _in_dir(path: Path):
    """잠깐 현재 폴더를 path로 바꾼다(끝나면 되돌린다)."""
    old = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(old)


def read_routes(pbf: str) -> list[dict]:
    """1단계: type=route이고 route가 MODES인 relation의 태그와 way 멤버(순서 그대로)."""
    routes = []
    for r in osmium.FileProcessor(pbf, osmium.osm.RELATION):
        if r.tags.get("type") != "route" or r.tags.get("route") not in MODES:
            continue
        members = [{"type": "way", "ref": m.ref, "role": m.role} for m in r.members if m.type == "w"]
        routes.append({"type": "relation", "id": r.id, "tags": dict(r.tags), "members": members})
    return routes


class _WayGeometry(osmium.SimpleHandler):
    """2단계: 필요한 way만 노드 좌표 목록으로. 노드 위치는 pyosmium의 위치 색인이 채운다(locations=True)."""

    def __init__(self, wanted: set[int]):
        super().__init__()
        self.wanted = wanted
        self.geometry: dict[int, list] = {}

    def way(self, w):
        if w.id not in self.wanted:
            return
        self.geometry[w.id] = [
            {"lat": round(n.lat, 7), "lon": round(n.lon, 7)} if n.location.valid() else None for n in w.nodes
        ]


def extract(pbf: str, out_dir: Path) -> dict[str, int]:
    """PBF(.osm.pbf, 테스트는 .osm)에서 노선을 뽑아 out_dir/rail.json, out_dir/bus.json에 쓰고 파일별 노선 수를 돌려준다.

    libosmium은 Windows에서 한글처럼 ASCII 밖 문자가 든 경로를 열지 못한다(파일 이름 자체만 ASCII면 된다). 그래서
    PBF가 있는 폴더로 잠깐 옮겨 가 파일 이름만으로 연다. 메모리 버퍼로 넘기는 방법은 한국 PBF에서 10배 넘게 느렸다.
    """
    src = Path(pbf).resolve()
    out_dir = Path(out_dir).resolve()
    with _in_dir(src.parent):
        routes = read_routes(src.name)
        handler = _WayGeometry({m["ref"] for r in routes for m in r["members"]})
        handler.apply_file(src.name, locations=True)
    for r in routes:
        r["members"] = [dict(m, geometry=handler.geometry[m["ref"]]) for m in r["members"] if m["ref"] in handler.geometry]
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {}
    for name, keep in (("rail", RAIL_MODES), ("bus", {"bus"})):
        part = [r for r in routes if r["tags"]["route"] in keep]
        with open(out_dir / f"{name}.json", "w", encoding="utf-8") as f:
            json.dump({"elements": part}, f, ensure_ascii=False, separators=(",", ":"))
        counts[name] = len(part)
    return counts


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:] if argv is None else argv
    here = Path(__file__).resolve().parent
    pbf = args[0] if len(args) > 0 else str(here.parent / "data" / "south-korea.osm.pbf")
    out_dir = Path(args[1]) if len(args) > 1 else here.parent / "data-transit"
    counts = extract(pbf, out_dir)
    print(f"==> 완료: 철도 {counts['rail']}개, 버스 {counts['bus']}개 → {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

Run: `..\travel-footsteps\research\.venv\Scripts\python.exe -m pytest osrm\transit\test_extract_pbf.py -q -p no:cacheprovider`
Expected: `1 passed`. (`-p no:cacheprovider`는 `osrm/transit/`에 `.pytest_cache`가 생기지 않게 한다. `__pycache__`가 생기면 커밋하지 않는다.)

`osrm/.gitignore` 끝에 `__pycache__/`를 더한다.

`osrm/README.md`의 Task 1에서 더한 `## 탈것 구간용 차도 서버` 섹션 뒤에 넣는다.

```markdown
## 탈것 구간용 노선 데이터

탈것 구간은 OSM 노선(지하철·철도·버스 relation)을 따라 그린다. `setup.sh`가 받은 같은
한국 PBF에서 노선을 뽑아(외부 요청 없음) 서버 DB(`transit_route`)에 넣는다.

```bash
pip install osmium                 # pyosmium, 처음 한 번
python transit/extract_pbf.py      # data/south-korea.osm.pbf → data-transit/rail.json, bus.json (1분 안팎)
```

```powershell
# server/에서 — PostgreSQL이 떠 있어야 한다. 가져오기가 끝나면 저절로 종료된다.
$env:SPRING_PROFILES_ACTIVE = "local,transit-import"; .\gradlew.bat bootRun
```

PBF를 새로 받았으면 다시 뽑아 가져온다. 같은 노선(osm_id)은 덮어쓴다. 공용 Overpass 서버는
쓰지 않는다(연속 요청을 막고, 이 저장소에서 쓰던 IP는 차단됐다).

```

- [ ] **Step 7: 서버 테스트 전체를 돌린다**

Run: `.\gradlew.bat test`
Expected: PASS(`TransitImportRunner`는 `transit-import` 프로필이 아니라 테스트 컨텍스트에 생기지 않는다)

- [ ] **Step 8: 커밋한다**

```powershell
git add server/src/main/java/com/travelfootsteps/route/TransitImportParser.java server/src/main/java/com/travelfootsteps/route/TransitImporter.java server/src/main/java/com/travelfootsteps/route/TransitImportRunner.java server/src/main/resources/application.yml server/src/test/java/com/travelfootsteps/route/TransitImportParserTest.java server/src/test/java/com/travelfootsteps/route/TransitImporterTest.java osrm/transit/extract_pbf.py osrm/transit/test_extract_pbf.py osrm/.gitignore osrm/README.md
git commit -m "feat(server): OSM 노선을 transit_route에 넣는 가져오기를 더한다 - transit-import 프로필로 띄우면 data-transit/의 Overpass 모양 JSON을 읽어 정류장·승강장을 뺀 선로·도로 way만 저장하고 끝난다. 겹친 노선은 osm_id로 하나만. 노선 JSON은 osrm/transit/extract_pbf.py가 OSRM과 같은 한국 PBF에서 뽑는다(공용 Overpass는 이 IP를 차단)"
```

---

### Task 8: 연구 보고

**Files:**
- Create: `research/experiments_transit.yaml`
- Create: `research/analysis/transit_report.py`
- Test: `research/tests/test_transit_report.py`

**Interfaces:**
- Consumes: `analysis.run`이 쓰는 `path_metrics.csv`(열 `session`·`run`·`method`·`vehicle_p95_m`·`walk_p95_m`)와 복원 캐시 `recon/<세션>/<재생 키>/transit.json`(서버 응답 구간 목록, 탈것 구간에 `transit` 칸).
- Produces: `transit_report.Q`, `RUN_KEY`, `METHODS`, `p95_table(pm) -> DataFrame`(행 세션, 열 (지표, 방법)), `vehicle_ways(segments, with_ref=False) -> list[str]`.

Python 테스트는 원래 폴더의 가상환경으로 돈다: `C:\Users\조영진\OneDrive\Desktop\tf-transit\research`에서 `..\..\travel-footsteps\research\.venv\Scripts\python.exe -m pytest tests\test_transit_report.py -q`.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`research/tests/test_transit_report.py`:

```python
import pandas as pd

from analysis import transit_report as tr


def _pm():
    rows = []
    for s, veh in (("s1", 500.0), ("s2", None)):
        for method, k in (("local_straight", 1.0), ("osrm_match_radius", 0.5), ("hybrid", 0.4), ("transit", 0.1)):
            rows.append({"session": s, "run": tr.Q, "method": method,
                         "vehicle_p95_m": None if veh is None else veh * k, "walk_p95_m": 5.0})
        rows.append({"session": s, "run": "fixed_30s", "method": "transit", "vehicle_p95_m": 1.0, "walk_p95_m": 1.0})
    return pd.DataFrame(rows)


def test_p95_table_keeps_only_q_and_orders_methods():
    t = tr.p95_table(_pm())
    assert list(t.columns) == [("vehicle_p95_m", m) for m in tr.METHODS] + [("walk_p95_m", m) for m in tr.METHODS]
    assert t.loc["s1", ("vehicle_p95_m", "transit")] == 50.0
    assert t.loc["s1", ("vehicle_p95_m", "local_straight")] == 500.0
    assert pd.isna(t.loc["s2", ("vehicle_p95_m", "transit")])


def test_vehicle_ways_names_mode_and_hides_route_number_by_default():
    segs = [{"kind": "walk", "coords": [], "fallback": False},
            {"kind": "vehicle", "coords": [], "fallback": False,
             "transit": {"mode": "subway", "ref": "2", "name": "x"}},
            {"kind": "vehicle", "coords": [], "fallback": False},
            {"kind": "vehicle", "coords": [], "fallback": True}]
    assert tr.vehicle_ways(segs) == ["지하철 노선", "차도", "직선"]
    assert tr.vehicle_ways(segs, with_ref=True) == ["지하철 노선 2", "차도", "직선"]
```

- [ ] **Step 2: 실패를 확인한다**

Run: `..\..\travel-footsteps\research\.venv\Scripts\python.exe -m pytest tests\test_transit_report.py -q`
Expected: FAIL — `ImportError: cannot import name 'transit_report'`

- [ ] **Step 3: 보고 모듈을 만든다**

`research/analysis/transit_report.py`:

```python
"""탈것 노선 매칭(transit) 재검증 보고(설계 docs/superpowers/specs/2026-12-09-transit-matching-design.md 5장).

analysis.run --config experiments_transit.yaml이 만든 path_metrics.csv와 transit 복원 캐시를 읽어
- 세션 × 방법(local_straight·osrm_match_radius·hybrid·transit)의 탈것·걷기 P95(m)
- 세션마다 탈것 구간을 이은 방식(지하철·버스 등 노선 / 차도 / 직선)
을 보인다. 노선 번호·이름은 사는 곳과 통학 경로가 드러나므로 --with-ref일 때만 보이고, 문서에는 적지 않는다.

사용(research/에서): python -m analysis.transit_report --results results/transit [--with-ref]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

Q = "q_table[os] table=fixed_since_sq_retry_l0.7_e5"
RUN_KEY = "q_table-os-table=fixed_since_sq_retry_l0.7_e5-ttff0"
METHODS = ["local_straight", "osrm_match_radius", "hybrid", "transit"]
METRICS = ["vehicle_p95_m", "walk_p95_m"]
MODE_KO = {"subway": "지하철", "train": "철도", "light_rail": "경전철", "tram": "트램", "monorail": "모노레일",
           "bus": "버스"}


def p95_table(pm: pd.DataFrame) -> pd.DataFrame:
    """Q 재생만, 행 세션 × 열 (지표, 방법). 열 순서는 METRICS × METHODS다."""
    pm = pm[(pm.run == Q) & pm.method.isin(METHODS)]
    t = pm.pivot_table(index="session", columns="method", values=METRICS, dropna=False)
    cols = pd.MultiIndex.from_tuples([(v, m) for v in METRICS for m in METHODS])
    return t.reindex(columns=cols).sort_index()


def vehicle_ways(segments: list[dict], with_ref: bool = False) -> list[str]:
    """탈것 구간마다 '<종류> 노선', '차도'(노선 없이 이음), '직선'(fallback) 중 하나."""
    out = []
    for s in segments:
        if s.get("kind") != "vehicle":
            continue
        t = s.get("transit")
        if t:
            label = f"{MODE_KO.get(t.get('mode'), t.get('mode'))} 노선"
            ref = t.get("ref") or t.get("name")
            out.append(f"{label} {ref}" if with_ref and ref else label)
        else:
            out.append("직선" if s.get("fallback") else "차도")
    return out


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", default="results/transit", help="analysis.run 결과 폴더")
    ap.add_argument("--with-ref", action="store_true", help="노선 번호·이름도 보인다(문서에는 적지 않는다)")
    a = ap.parse_args(argv)
    results = Path(a.results)
    pm = pd.read_csv(results / "path_metrics.csv")
    with pd.option_context("display.width", 220, "display.max_columns", 20):
        print(p95_table(pm).round(1).to_string())
    for sid in sorted(pm.session.unique()):
        f = results / "recon" / sid / RUN_KEY / "transit.json"
        if not f.exists():
            print(f"{sid}: transit 복원 없음")
            continue
        ways = vehicle_ways(json.loads(f.read_text(encoding="utf-8")), a.with_ref)
        print(f"{sid}: 탈것 구간 {len(ways)}개 — {', '.join(ways) if ways else '없음'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: 테스트를 통과시킨다**

Run: `..\..\travel-footsteps\research\.venv\Scripts\python.exe -m pytest tests\test_transit_report.py -q`
Expected: `2 passed`

- [ ] **Step 5: 평가 설정을 더한다**

`research/experiments_transit.yaml`:

```yaml
# 탈것 노선 매칭(transit) 재검증(docs/superpowers/specs/2026-12-09-transit-matching-design.md 5장).
# holdout 4세션의 Q 재생을 transit·지금 앱 기본값(osrm_match_radius)·지난 평가(hybrid)로 복원해 local_straight와 비교한다.
# holdout 세션 목록과 데이터는 원래 작업 폴더의 research/에만 있으므로, 이 파일을 그 research/로 복사해서 돌린다:
#   1) 서버(이 브랜치) 18090 + 도보 OSRM 5001 + 차도 OSRM 5003 + transit_route 가져오기 완료
#   2) python -m analysis.run --config experiments_transit.yaml
#   3) python -m analysis.transit_report --results results/transit
sessions: sessions.yaml
data_dir: data/sessions
results_dir: results/transit
footstep_core: ../packages/footstep_core

use: [holdout]
ttff: 0

truth:
  max_accuracy_m: 20
  min_hop_m: 10

stays:
  min_truth_stay_s: 600
  min_overlap: 0.5
  max_distance_m: 100

runs:
  - policy: q_table                         # Q 고정 표(발표 20쪽과 같은 재생)
    detector: os
    params: {table: fixed_since_sq_retry_l0.7_e5}

step_detectors: []

local_straight: true

reconstruct:
  enabled: true
  server_url: http://localhost:18090
  token: dev-fake-token
  timeout_s: 120
  skip_all_fallback: true
  methods:
    - osrm_match_radius
    - {name: hybrid, method: hybrid, hmm: {betaM: 50, sigmaMinM: 3}}
    - transit

battery:
  use: []

plots: false
```

- [ ] **Step 6: 커밋한다**

```powershell
git add research/experiments_transit.yaml research/analysis/transit_report.py research/tests/test_transit_report.py
git commit -m "research: transit 재검증 설정과 보고를 더한다 - holdout 4세션 Q 재생을 osrm_match_radius·hybrid·transit으로 복원해 local_straight와 탈것·걷기 P95를 비교하고, 탈것 구간을 이은 방식(노선 종류·차도·직선)을 보인다. 노선 번호는 --with-ref일 때만"
```

---

### Task 9: 실제 데이터로 재검증하고 결과를 남긴다

이 태스크는 외부 다운로드(PBF)와 로컬 서버 실행이 들어 있다. 다운로드 앞에서 사용자에게 파일·출처·크기를 말하고 허락을 받는다(2026-12-09 채팅에서 허락받음). 좌표는 출력하지 않는다.

**Files:**
- Create: `docs/research/transit-matching-results.md`
- 커밋하지 않는 것: `osrm/data*`, 원래 폴더의 `research/results/transit`, 원래 폴더에 복사한 `research/experiments_transit.yaml`

- [ ] **Step 1: (허락 받고) 도보·차도 OSRM을 준비한다**

Docker Desktop을 켠다. 허락 문구 예: "Geofabrik 한국 OSM 추출본(south-korea-latest.osm.pbf, 약 280MB)을 osrm/data/에 받아 도보·차도 프로필로 전처리해도 될까요?"

```powershell
cd C:\Users\조영진\OneDrive\Desktop\tf-transit\osrm
bash setup.sh
bash setup-car.sh
docker compose up -d osrm osrm-car
curl.exe -s "http://localhost:5003/route/v1/driving/126.9780,37.5665;126.9900,37.5700?overview=false"
```

Expected: 마지막 응답에 `"code":"Ok"`.

> 실행 메모(2026-12-09): Docker는 한글 경로 바인드가 불안정해 이 PC에서는 기존 도보 OSRM(`osrm-kr`, 5001)이 `C:\tfbuild\osrm\data`를 쓴다. 차도는 같은 PBF를 `C:\tfbuild\osrm\data-car`에 전처리해 `docker run -d --name osrm-car -p 5003:5000 -v "C:/tfbuild/osrm/data-car:/data" osrm/osrm-backend osrm-routed --algorithm mld /data/south-korea.osrm`로 띄웠다(새 다운로드 없음). 위 명령과 같은 결과다.

- [ ] **Step 2: PBF에서 노선을 뽑는다**

외부 요청 없음(Step 1의 PBF를 쓴다).

```powershell
cd C:\Users\조영진\OneDrive\Desktop\tf-transit\osrm
..\..\travel-footsteps\research\.venv\Scripts\python.exe transit\extract_pbf.py
```

Expected: `==> 완료: 철도 N개, 버스 M개`(2026-12-09 PBF 기준 철도 318·버스 3040). 이 PC에서는 PBF가 `C:\tfbuild\osrm\data`에 있으므로 `transit\extract_pbf.py C:\tfbuild\osrm\data\south-korea.osm.pbf C:\tfbuild\osrm\data-transit`로 뽑고 Step 3에서 `$env:TRANSIT_IMPORT_DIR = "C:/tfbuild/osrm/data-transit"`를 준다.

- [ ] **Step 3: 노선을 DB에 넣는다**

PostgreSQL(5432)이 떠 있어야 한다(route-guide 2절).

```powershell
cd C:\Users\조영진\OneDrive\Desktop\tf-transit\server
$env:SPRING_PROFILES_ACTIVE = "local,transit-import"; .\gradlew.bat bootRun
```

Expected: 로그 `노선 N개를 transit_route에 넣었다`, 그 뒤 프로세스 종료. N이 0이면 Step 2 파일을 확인한다.

- [ ] **Step 4: 서버를 띄운다**

`netsh interface ipv4 show excludedportrange protocol=tcp`로 18090이 예약 범위 밖인지 본다.

```powershell
cd C:\Users\조영진\OneDrive\Desktop\tf-transit\server
$env:SPRING_PROFILES_ACTIVE = "local"; $env:SERVER_PORT = "18090"; $env:OSRM_BASE_URL = "http://localhost:5001"; $env:OSRM_CAR_BASE_URL = "http://localhost:5003"; $env:OSRM_TIMEOUT_SECONDS = "60"; .\gradlew.bat bootRun
```

(백그라운드로 띄우고 `Started ServerApplication` 로그를 기다린다.)

- [ ] **Step 5: holdout 재생을 복원해 잰다**

```powershell
Copy-Item C:\Users\조영진\OneDrive\Desktop\tf-transit\research\experiments_transit.yaml C:\Users\조영진\OneDrive\Desktop\travel-footsteps\research\
cd C:\Users\조영진\OneDrive\Desktop\travel-footsteps\research
.\.venv\Scripts\python.exe -m analysis.run --config experiments_transit.yaml
```

Expected: 오류 없이 끝나고 `results\transit\path_metrics.csv`가 생긴다. `results\transit\skipped.csv`에 행이 있으면 이유를 읽고 서버·OSRM을 확인한 뒤 다시 돈다.

- [ ] **Step 6: 보고를 본다**

```powershell
cd C:\Users\조영진\OneDrive\Desktop\tf-transit\research
..\..\travel-footsteps\research\.venv\Scripts\python.exe -m analysis.transit_report --results C:\Users\조영진\OneDrive\Desktop\travel-footsteps\research\results\transit
..\..\travel-footsteps\research\.venv\Scripts\python.exe -m analysis.transit_report --results C:\Users\조영진\OneDrive\Desktop\travel-footsteps\research\results\transit --with-ref
```

확인할 것(두 번째 출력은 화면으로만 보고 문서에 옮기지 않는다):
- 지하철 두 세션(20261204-090454, 20261204-135842)의 탈것 구간이 `지하철 노선`(또는 철도)으로 이어졌는가, 실제 탄 호선인가(`sessions.yaml`의 course·팀원 메모와 대조)
- 버스 세션(20261203-130325)이 `버스 노선` 또는 `차도`로 이어졌는가
- 걷기만 있는 세션(20261203-072017)의 걷기 P95가 `local_straight`와 같은가(걷기는 직선이므로 같아야 한다)

탈것이 엉뚱한 노선에 붙었으면 여기서 멈추고 사용자와 원인(임계값, 노선 데이터)을 본다. 결과를 보고 임계값을 바꾸면 그 사실을 결과 문서에 적는다.

- [ ] **Step 7: 결과 문서를 쓴다**

`docs/research/transit-matching-results.md`에 Step 6 첫 번째 출력의 숫자를 그대로 옮긴다. 형식:

```markdown
# 탈것 노선 매칭(transit) 재검증 결과 (2026-12-xx)

설계: `docs/superpowers/specs/2026-12-09-transit-matching-design.md` 5장. 설정: `research/experiments_transit.yaml`.
holdout 4세션의 Q 재생(`q_table-os-table=fixed_since_sq_retry_l0.7_e5-ttff0`)을 복원해 정답 경로와 비교했다.
탈것 구간은 모델의 `vehicle` 표시로 나눴다(발표 분석은 사람이 누른 탑승·하차 표시). 노선 번호·이름은 적지 않는다.

## 탈것 P95 (m)

| 세션 | 탈것 | local_straight | osrm_match_radius | hybrid | transit | 이은 방식 |
|---|---|---|---|---|---|---|
| 20261203-130325 | 버스 | … | … | … | … | … |
| 20261204-090454 | 지하철 | … | … | … | … | … |
| 20261204-135842 | 지하철 | … | … | … | … | … |

## 걷기 P95 (m)

(같은 형식, 4세션)

## 발표 20쪽과 비교

- 발표: 지하철 536 → 17m, 버스 14 → 9m(사람 표시 기준 일회성 분석, 세션 각 1개)
- 이번: (위 표의 해당 세션 값)
- 차이와 까닭: (예: 탈것 구간을 모델 표시로 나눔, 노선 고르기 조건)
```

`…` 자리는 모두 실제 출력값으로 채운다. 값이 없는(NaN) 칸은 `—`로 쓰고 까닭을 적는다.

- [ ] **Step 8: 문서를 커밋한다**

```powershell
cd C:\Users\조영진\OneDrive\Desktop\tf-transit
git add docs/research/transit-matching-results.md
git commit -m "docs: 탈것 노선 매칭 holdout 재검증 결과 - Q 재생 4세션의 탈것·걷기 P95를 local_straight·osrm_match_radius·hybrid·transit으로 비교하고 발표 20쪽 숫자와 대조한다"
```

- [ ] **Step 9: 발표 20쪽을 맞춘다(사용자 확인 후)**

결과가 발표 숫자(지하철 536 → 17m, 버스 14 → 9m)와 다르면 바꿀 문구와 숫자를 사용자에게 보이고, 허락을 받은 뒤 아티팩트 덱의 `slides/walkmap`·`slides/vehicle`(20쪽) 원문을 `read_file`로 다시 읽어 고친다(사용자가 페이지에서 고쳤을 수 있다). 같으면 노트에 "앱 서버 transit으로 재확인" 한 줄만 더한다.

- [ ] **Step 10: 정리한다**

서버(18090)를 멈추고, 원래 폴더에 복사한 `research/experiments_transit.yaml`은 그대로 둔다(커밋하지 않는 실행용 사본). `git status`로 `osrm/data*`가 추적되지 않는지 확인한다.

---

## 실행 뒤 남는 일(이 계획 밖)

- 운영 서버 배포: `transit_route` 가져오기와 차도 OSRM(5003)을 운영 환경에 올려야 실제 앱 지도에 보인다(서버 배포는 기존 남은 일).
- 앱 화면에서 노선 종류를 보여 줄지(`transit` 칸 사용)는 따로 정한다.
