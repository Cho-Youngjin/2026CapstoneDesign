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