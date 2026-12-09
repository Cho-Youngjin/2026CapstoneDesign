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