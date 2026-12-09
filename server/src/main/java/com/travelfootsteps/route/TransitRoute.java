package com.travelfootsteps.route;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.time.OffsetDateTime;

// @Entity: transit_route 표(V18)의 한 줄 = OSM 노선(relation) 하나(설계 2026-12-09 3-1)와 매핑되는 JPA 엔티티다.
// 노선 데이터는 TransitImporter가 넣고, 경로 복원은 JpaTransitRouteLookup이 TransitLine 값으로 바꿔 읽기만 한다.
// @Getter(Lombok)는 필드마다 getXxx()를 만들고, @NoArgsConstructor(PROTECTED)는 JPA가 리플렉션으로 쓰는 빈 생성자를
// 바깥 코드가 못 쓰게 좁힌다(Country 엔티티와 같은 이유).
@Entity
@Table(name = "transit_route")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class TransitRoute {

    // @Id: 기본키. DB가 만드는 번호가 아니라 OSM이 정한 relation 번호라 @GeneratedValue를 붙이지 않는다.
    // 그래서 같은 노선을 다시 저장하면 Spring Data의 save()가 같은 id의 행을 찾아 고친다(덮어쓰기).
    @Id
    @Column(name = "osm_id")
    private Long osmId;

    // OSM route 태그 값(subway·train·light_rail·tram·monorail·bus).
    @Column(name = "mode", nullable = false, length = 16)
    private String mode;

    @Column(name = "ref", length = 64)
    private String ref;

    @Column(name = "name", length = 255)
    private String name;

    // 노선을 감싸는 사각형. 조회는 이 네 칸만 본다(TransitRouteRepository.findCovering).
    @Column(name = "min_lat", nullable = false)
    private double minLat;

    @Column(name = "max_lat", nullable = false)
    private double maxLat;

    @Column(name = "min_lng", nullable = false)
    private double minLng;

    @Column(name = "max_lng", nullable = false)
    private double maxLng;

    // columnDefinition = "text": DB 칸이 길이 제한 없는 text임을 알린다(ddl-auto=validate가 V18과 비교한다).
    @Column(name = "geometry", nullable = false, columnDefinition = "text")
    private String geometry;

    @Column(name = "imported_at", nullable = false)
    private OffsetDateTime importedAt;

    public TransitRoute(long osmId, String mode, String ref, String name, double minLat, double maxLat,
                        double minLng, double maxLng, String geometry, OffsetDateTime importedAt) {
        this.osmId = osmId;
        this.mode = mode;
        this.ref = ref;
        this.name = name;
        this.minLat = minLat;
        this.maxLat = maxLat;
        this.minLng = minLng;
        this.maxLng = maxLng;
        this.geometry = geometry;
        this.importedAt = importedAt;
    }
}