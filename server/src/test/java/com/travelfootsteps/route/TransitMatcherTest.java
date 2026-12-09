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

    @Test
    void 가운데_측위_평균이_철도_50m_버스_30m를_넘으면_후보에서_뺀다() {
        TransitLine subway = line(11, "subway", at(0, 0), at(2000, 0), at(4000, 0));
        TransitLine bus = line(12, "bus", at(0, 0), at(2000, 0), at(4000, 0));

        // 후보가 하나뿐이라 점수 순서로는 갈리지 않는다. 가운데 측위 평균 거리 규칙만이 결과를 정한다.
        assertThat(matcher(subway).match(BOARD, ALIGHT, List.of(at(2000, 60)))).isEmpty();
        assertThat(matcher(subway).match(BOARD, ALIGHT, List.of(at(2000, 45)))).isPresent();
        assertThat(matcher(bus).match(BOARD, ALIGHT, List.of(at(2000, 40)))).isEmpty();
        assertThat(matcher(bus).match(BOARD, ALIGHT, List.of(at(2000, 25)))).isPresent();
    }
}
