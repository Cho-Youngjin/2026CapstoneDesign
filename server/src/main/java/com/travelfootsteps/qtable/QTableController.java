package com.travelfootsteps.qtable;

import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 앱이 최신 Q 표 묶음을 받아 가는 엔드포인트다(2026-12-11, 서버 배포 1단계).
 *
 * <p>{@code @RestController}: 메서드 반환값을 화면(HTML)이 아니라 응답 본문으로 바로 쓰는 컨트롤러라는 표시다.
 * 요청은 먼저 FirebaseAuthFilter(인증 필터)를 지나고, 토큰이 맞을 때만 이 메서드까지 온다 — 컨트롤러는 인증을 모른다.
 * {@code @RequestMapping("/api/qtables")}: 이 클래스 메서드들의 공통 경로 앞부분이다.
 * {@code @RequiredArgsConstructor}(lombok): final 필드를 받는 생성자를 만들어 주어, 스프링이 서비스 빈을 넣는다.
 */
@RestController
@RequestMapping("/api/qtables")
@RequiredArgsConstructor
public class QTableController {

    private final QTableBundleService service;

    // produces = JSON: 응답 Content-Type을 application/json으로 둔다. 본문은 파일 문자열 그대로라
    // 객체로 바꿨다가 다시 JSON으로 쓰는 과정이 없다(숫자 표기 등이 바뀌지 않는다).
    // ResponseEntity: 상태 코드까지 직접 고르는 응답. 묶음이 없으면 404로 알려 앱이 캐시를 계속 쓰게 한다.
    @GetMapping(value = "/latest", produces = MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<String> latest() {
        return service.latestJson()
                .map(ResponseEntity::ok)
                .orElseGet(() -> ResponseEntity.notFound().build());
    }
}
