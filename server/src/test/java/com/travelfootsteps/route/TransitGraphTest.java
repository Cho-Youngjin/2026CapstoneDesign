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
