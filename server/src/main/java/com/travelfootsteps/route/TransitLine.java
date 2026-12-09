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
