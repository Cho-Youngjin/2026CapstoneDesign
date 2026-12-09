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
