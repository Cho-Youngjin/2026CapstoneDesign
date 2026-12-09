package com.travelfootsteps.route;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.jdbc.AutoConfigureTestDatabase;
import org.springframework.boot.test.autoconfigure.orm.jpa.DataJpaTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

import java.time.OffsetDateTime;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Testcontainers
class TransitRouteRepositoryTest {

    @Container
    @ServiceConnection
    static PostgreSQLContainer<?> postgres = new PostgreSQLContainer<>("postgres:16-alpine");

    @DynamicPropertySource
    static void flyway(DynamicPropertyRegistry registry) {
        registry.add("spring.flyway.enabled", () -> "true");
    }

    @Autowired
    TransitRouteRepository repository;

    private static TransitRoute route(long id, String mode, String name, double minLat, double maxLat, String geometry) {
        return new TransitRoute(id, mode, String.valueOf(id), name, minLat, maxLat, 127.00, 127.10, geometry,
                OffsetDateTime.parse("2026-12-09T12:00:00+09:00"));
    }

    @Test
    void 두_점을_600m_여유_안에_품는_노선만_읽고_geometry를_좌표로_푼다() {
        repository.saveAll(List.of(
                route(1, "subway", "a", 37.50, 37.60, "[[[37.5,127.0],[37.6,127.1]]]"),
                // 하차 점 37.58과 0.03°(약 3.3km) 떨어져 600m 여유로도 못 품는다
                route(2, "bus", "b", 37.50, 37.55, "[[[37.5,127.0],[37.55,127.1]]]"),
                // 하차 점 37.58과 0.005°(약 556m) — 600m 여유 안
                route(3, "bus", "c", 37.50, 37.575, "[[[37.5,127.0],[37.575,127.1]]]")));
        JpaTransitRouteLookup lookup = new JpaTransitRouteLookup(repository, new ObjectMapper());

        List<TransitLine> lines = lookup.near(new GeoPoint(37.52, 127.02), new GeoPoint(37.58, 127.08), 600);

        assertThat(lines).extracting(TransitLine::osmId).containsExactlyInAnyOrder(1L, 3L);
        TransitLine subway = lines.stream().filter(l -> l.osmId() == 1L).findFirst().orElseThrow();
        assertThat(subway.mode()).isEqualTo("subway");
        assertThat(subway.ways()).containsExactly(List.of(new GeoPoint(37.5, 127.0), new GeoPoint(37.6, 127.1)));
    }

    @Test
    void 같은_osm_id를_다시_저장하면_한_행을_덮어쓴다() {
        repository.save(route(7, "bus", "old", 37.50, 37.60, "[[[37.5,127.0],[37.6,127.1]]]"));
        repository.save(route(7, "bus", "new", 37.50, 37.60, "[[[37.5,127.0],[37.6,127.1]]]"));

        assertThat(repository.count()).isEqualTo(1);
        assertThat(repository.findById(7L).orElseThrow().getName()).isEqualTo("new");
    }

    @Test
    void geometry가_깨진_행은_건너뛴다() {
        repository.saveAll(List.of(
                route(8, "bus", "ok", 37.50, 37.60, "[[[37.5,127.0],[37.6,127.1]]]"),
                route(9, "bus", "broken", 37.50, 37.60, "not json")));
        JpaTransitRouteLookup lookup = new JpaTransitRouteLookup(repository, new ObjectMapper());

        assertThat(lookup.near(new GeoPoint(37.52, 127.02), new GeoPoint(37.58, 127.08), 600))
                .extracting(TransitLine::osmId).containsExactly(8L);
    }
}