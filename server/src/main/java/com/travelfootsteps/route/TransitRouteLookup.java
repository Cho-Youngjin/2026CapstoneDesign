package com.travelfootsteps.route;

import java.util.List;

// 탈것 구간의 양 끝 가까이를 지나는 노선을 찾는다(설계 2026-12-09 4-3). TransitMatcher는 DB를 모르고 이 인터페이스만
// 본다 — 운영은 JpaTransitRouteLookup(transit_route 표), 테스트는 람다로 만든 메모리 목록을 넣는다(OsrmClient와 같은 이유).
// 실패해도 예외를 던지지 않고 빈 목록을 돌려준다. 빈 목록이면 매칭은 차도로 넘어간다.
// @FunctionalInterface: 추상 메서드가 하나뿐이라 람다로 구현할 수 있다는 자바 표시다(스프링과 무관).
@FunctionalInterface
public interface TransitRouteLookup {

    /** 노선 사각형을 marginM만큼 넓혔을 때 a와 b를 둘 다 품는 노선. */
    List<TransitLine> near(GeoPoint a, GeoPoint b, double marginM);

    /** 노선 데이터가 없을 때(노선 저장소 없이 만든 서비스, 테스트). */
    TransitRouteLookup NONE = (a, b, marginM) -> List.of();
}
