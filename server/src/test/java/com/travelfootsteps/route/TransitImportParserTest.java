package com.travelfootsteps.route;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.time.OffsetDateTime;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class TransitImportParserTest {

    private static final OffsetDateTime NOW = OffsetDateTime.parse("2026-12-09T12:00:00+09:00");
    private final ObjectMapper mapper = new ObjectMapper();
    private final TransitImportParser parser = new TransitImportParser(mapper);

    private static final String OVERPASS = """
            {"elements":[
              {"type":"relation","id":11,"tags":{"type":"route","route":"subway","ref":"2","name":"2호선"},
               "members":[
                 {"type":"way","ref":1,"role":"","geometry":[{"lat":37.50,"lon":127.00},{"lat":37.51,"lon":127.02}]},
                 {"type":"way","ref":2,"role":"platform","geometry":[{"lat":37.60,"lon":127.10},{"lat":37.61,"lon":127.11}]},
                 {"type":"node","ref":3,"role":"stop","lat":37.50,"lon":127.00},
                 {"type":"way","ref":4,"role":"","geometry":[{"lat":37.51,"lon":127.02},null,{"lat":37.49,"lon":127.03}]}
               ]},
              {"type":"relation","id":12,"tags":{"type":"route","route":"hiking"},
               "members":[{"type":"way","ref":5,"role":"","geometry":[{"lat":37.0,"lon":127.0},{"lat":37.1,"lon":127.1}]}]},
              {"type":"relation","id":13,"tags":{"type":"route","route":"bus","ref":"472"},
               "members":[{"type":"way","ref":6,"role":"","geometry":[{"lat":37.0,"lon":127.0}]}]},
              {"type":"way","id":14,"tags":{"route":"bus"}}
            ]}
            """;

    @Test
    void 노선_relation의_선로_way만_좌표_JSON과_사각형으로_바꾼다() throws Exception {
        List<TransitRoute> routes = parser.parse(mapper.readTree(OVERPASS), NOW);

        // 12는 노선 종류가 아니고(hiking), 13은 좌표 2개 이상인 way가 없고, 14는 relation이 아니다
        assertThat(routes).extracting(TransitRoute::getOsmId).containsExactly(11L);
        TransitRoute r = routes.get(0);
        assertThat(r.getMode()).isEqualTo("subway");
        assertThat(r.getRef()).isEqualTo("2");
        assertThat(r.getName()).isEqualTo("2호선");
        assertThat(r.getMinLat()).isEqualTo(37.49);
        assertThat(r.getMaxLat()).isEqualTo(37.51);
        assertThat(r.getMinLng()).isEqualTo(127.00);
        assertThat(r.getMaxLng()).isEqualTo(127.03);
        // 승강장 way와 정류장 node는 빠지고, null 좌표는 건너뛴다
        assertThat(r.getGeometry()).isEqualTo("[[[37.5,127.0],[37.51,127.02]],[[37.51,127.02],[37.49,127.03]]]");
        assertThat(r.getImportedAt()).isEqualTo(NOW);
    }

    @Test
    void 이름이_칸보다_길면_자르고_없는_ref는_null이다() throws Exception {
        String json = "{\"elements\":[{\"type\":\"relation\",\"id\":21,\"tags\":{\"route\":\"bus\",\"name\":\""
                + "가".repeat(300) + "\"},\"members\":[{\"type\":\"way\",\"role\":\"\",\"geometry\":"
                + "[{\"lat\":37.0,\"lon\":127.0},{\"lat\":37.1,\"lon\":127.1}]}]}]}";

        TransitRoute r = parser.parse(mapper.readTree(json), NOW).get(0);

        assertThat(r.getName()).hasSize(255);
        assertThat(r.getRef()).isNull();
    }
}
