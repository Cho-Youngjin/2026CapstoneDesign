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