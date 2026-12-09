package com.travelfootsteps.route;

// 탈것 구간을 이은 노선(설계 2026-12-09 4-1). 응답 JSON 구간에 {"mode","ref","name"}로 나간다. 앱은 아직 쓰지 않고,
// 연구 보고가 어느 종류의 노선에 붙었는지 보는 데 쓴다. 노선이 아닌 차도·직선으로 이었으면 구간의 transit은 null이다.
public record TransitInfo(String mode, String ref, String name) {

    static TransitInfo of(TransitLine line) {
        return new TransitInfo(line.mode(), line.ref(), line.name());
    }
}