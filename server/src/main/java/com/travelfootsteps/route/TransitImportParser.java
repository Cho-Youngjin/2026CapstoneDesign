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
