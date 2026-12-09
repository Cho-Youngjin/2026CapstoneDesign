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