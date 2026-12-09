package com.travelfootsteps.route;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;

// Spring Data JPA 저장소. 인터페이스만 선언하면 스프링이 실행 중에 구현체를 만들어 빈으로 등록한다(save·findById 등은
// JpaRepository가 이미 갖고 있다). @Query는 메서드 이름 대신 JPQL(엔티티 기준 SQL)로 조회를 직접 적는 애너테이션이고,
// @Param은 JPQL의 :이름 자리에 메서드 인자를 넣는다.
public interface TransitRouteRepository extends JpaRepository<TransitRoute, Long> {

    /**
     * 사각형이 [loLat, hiLat] × [loLng, hiLng] 범위를 품는 노선. 여유(margin)는 호출하는 쪽(JpaTransitRouteLookup)이
     * 이미 더하고 빼서 넘긴다 — 노선 사각형을 넓히는 대신 찾는 범위를 좁혀도 같은 조건이다.
     */
    @Query("""
            select r from TransitRoute r
            where r.minLat <= :loLat and r.maxLat >= :hiLat
              and r.minLng <= :loLng and r.maxLng >= :hiLng
            """)
    List<TransitRoute> findCovering(@Param("loLat") double loLat, @Param("hiLat") double hiLat,
                                    @Param("loLng") double loLng, @Param("hiLng") double hiLng);
}