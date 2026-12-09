package com.travelfootsteps.route;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.annotation.JsonValue;

// 경로 복원 방법(설계 2026-11-07 6-2 표). JSON에서는 소문자 이름(osrm_match_radius 등)으로 주고받는다.
// @JsonValue는 Jackson(스프링이 JSON 변환에 쓰는 라이브러리)이 이 enum을 JSON으로 쓸 때 쓰는 값을,
// @JsonCreator는 JSON 문자열에서 enum을 만들 때 부르는 메서드를 정한다. 모르는 이름이면 예외가 나고,
// 스프링 MVC가 그것을 "요청 본문을 읽을 수 없음"으로 받아 400 Bad Request로 돌려준다.
public enum ReconstructMethod {
    STRAIGHT("straight"),
    NEAREST("nearest"),
    OSRM_MATCH("osrm_match"),
    OSRM_MATCH_RADIUS("osrm_match_radius"),
    HMM_STEPS("hmm_steps"),
    // 걷기 구간은 straight, 탈것 구간은 hmm_steps로 잇는다. 걷기는 도로 맞춤이 오히려 오차를 키우고(골목·건물 사이를
    // 도로로 돌림), 탈것은 직선이 도로를 가로질러 지도에서 어색하기 때문이다(2026-11-30 평가용 14세션 비교).
    HYBRID("hybrid"),
    // 걷기 구간은 straight, 탈것 구간은 OSM 노선(지하철·버스) → 차도 OSRM → 직선 순서로 잇는다(설계 2026-12-09).
    // 앱 기본값이다(요청에 method가 없을 때). hybrid처럼 이미 있는 Reconstructor를 구간 종류에 따라 골라 쓰는 규칙이고,
    // 이 방법에서만 역 정차(still)와 탈것 앞 10분 공백을 탈것 구간에 넣는다(RouteReconstructionService).
    TRANSIT("transit");

    private final String wireName;

    ReconstructMethod(String wireName) {
        this.wireName = wireName;
    }

    @JsonValue
    public String wireName() {
        return wireName;
    }

    @JsonCreator
    public static ReconstructMethod from(String value) {
        for (ReconstructMethod method : values()) {
            if (method.wireName.equals(value)) return method;
        }
        throw new IllegalArgumentException("알 수 없는 복원 방법: " + value);
    }
}
