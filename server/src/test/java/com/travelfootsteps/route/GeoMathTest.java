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
