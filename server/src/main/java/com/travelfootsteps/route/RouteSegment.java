package com.travelfootsteps.route;

import com.fasterxml.jackson.annotation.JsonInclude;

import java.util.List;

// 복원한 경로의 구간 하나. fallback=true면 OSRM이 꺼져 있거나 매칭에 실패해 직선으로 대신 채운 구간이다
// (앱은 "도로 맞춤을 못 했어요"라고 안내한다, 설계 9-4).
// transit은 탈것 구간을 OSM 노선에 붙였을 때만 채운다(설계 2026-12-09). @JsonInclude(NON_NULL)은 Jackson(스프링이
// JSON 변환에 쓰는 라이브러리)에게 이 값이 null이면 JSON에서 아예 빼라고 알린다 — 노선을 쓰지 않은 응답은 예전과 똑같다.
public record RouteSegment(SegmentKind kind, List<GeoPoint> coords, boolean fallback,
                           @JsonInclude(JsonInclude.Include.NON_NULL) TransitInfo transit) {

    public RouteSegment(SegmentKind kind, List<GeoPoint> coords, boolean fallback) {
        this(kind, coords, fallback, null);
    }
}