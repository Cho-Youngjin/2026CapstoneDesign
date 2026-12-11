package com.travelfootsteps.qtable;

import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.io.InputStream;
import java.util.List;
import java.util.Map;

/**
 * Q 표 API(docs/api-spec.md 11절).
 * <ul>
 *   <li>1단계(2026-12-11): 앱이 최신 Q 표 묶음을 받아 간다 — {@code GET /latest}.</li>
 *   <li>2단계(2026-12-11): 앱이 정답 기록 세션을 올리고({@code /sessions}), 서버가 그 세션들로 다시 학습한다
 *       ({@code /train}). 학습이 통과하면 {@code /latest}가 새 표를 내려준다.</li>
 * </ul>
 *
 * <p>{@code @RestController}: 메서드 반환값을 화면(HTML)이 아니라 응답 본문(JSON)으로 바로 쓰는 컨트롤러라는 표시다.
 * 요청은 먼저 FirebaseAuthFilter(인증 필터)를 지나고, 토큰이 맞을 때만 이 메서드까지 온다 — 컨트롤러는 인증을 모른다.
 * {@code @RequestMapping("/api/qtables")}: 이 클래스 메서드들의 공통 경로 앞부분이다.
 * {@code @RequiredArgsConstructor}(lombok): final 필드를 받는 생성자를 만들어 주어, 스프링이 서비스 빈을 넣는다.
 */
@RestController
@RequestMapping("/api/qtables")
@RequiredArgsConstructor
public class QTableController {

    private final QTableBundleService service;
    private final TrainingSessionStore sessions;
    private final QTableTrainingService training;

    // produces = JSON: 응답 Content-Type을 application/json으로 둔다. 본문은 파일 문자열 그대로라
    // 객체로 바꿨다가 다시 JSON으로 쓰는 과정이 없다(숫자 표기 등이 바뀌지 않는다).
    // ResponseEntity: 상태 코드까지 직접 고르는 응답. 묶음이 없으면 404로 알려 앱이 캐시를 계속 쓰게 한다.
    @GetMapping(value = "/latest", produces = MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<String> latest() {
        return service.latestJson()
                .map(ResponseEntity::ok)
                .orElseGet(() -> ResponseEntity.notFound().build());
    }

    /**
     * 세션 폴더 zip 하나를 받는다. {@code @RequestPart("file")}: multipart/form-data 요청에서 이름이 "file"인 부분.
     * 크기 한도(application.yml의 spring.servlet.multipart)를 넘으면 이 메서드에 오기 전에 413으로 막힌다.
     * {@link Authentication}: 인증 필터가 넣어 둔 "누가 요청했는가". getName()이 Firebase uid다.
     * 새로 저장하면 201, 이미 있던 세션이면 200.
     */
    @PostMapping(value = "/sessions", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public ResponseEntity<TrainingSessionStore.Saved> uploadSession(@RequestPart("file") MultipartFile file,
                                                                    Authentication authentication) throws IOException {
        try (InputStream in = file.getInputStream()) {
            TrainingSessionStore.Saved saved = sessions.save(in, authentication.getName());
            return ResponseEntity.status(saved.created() ? HttpStatus.CREATED : HttpStatus.OK).body(saved);
        }
    }

    /** 서버에 있는 학습용 세션 id 목록. 앱은 이것으로 이미 올린 세션을 표시한다. */
    @GetMapping("/sessions")
    public Map<String, List<String>> listSessions() throws IOException {
        return Map.of("sessionIds", sessions.list());
    }

    /** 학습을 시작한다. 바로 202(Accepted: "받았고 처리 중")로 답하고, 결과는 GET /train으로 본다. */
    @PostMapping("/train")
    public ResponseEntity<QTableTrainingService.Status> train() {
        return ResponseEntity.accepted().body(training.start());
    }

    @GetMapping("/train")
    public QTableTrainingService.Status trainStatus() {
        return training.status();
    }

    // @ExceptionHandler: 이 컨트롤러의 메서드가 던진 예외를 응답으로 바꾼다. 서비스는 HTTP를 모르고 예외만 던지며,
    // 어떤 상태 코드로 알릴지는 여기서 정한다. 본문에 이유를 담아 앱이 화면에 보여 준다.
    @ExceptionHandler(TrainingSessionStore.InvalidSessionException.class)
    ResponseEntity<Map<String, String>> invalidSession(RuntimeException e) {
        return error(HttpStatus.BAD_REQUEST, e);
    }

    @ExceptionHandler(QTableTrainingService.TrainingBusyException.class)
    ResponseEntity<Map<String, String>> busy(RuntimeException e) {
        return error(HttpStatus.CONFLICT, e);
    }

    @ExceptionHandler(QTableTrainingService.TrainingDisabledException.class)
    ResponseEntity<Map<String, String>> disabled(RuntimeException e) {
        return error(HttpStatus.SERVICE_UNAVAILABLE, e);
    }

    private static ResponseEntity<Map<String, String>> error(HttpStatus status, RuntimeException e) {
        return ResponseEntity.status(status).body(Map.of("message", e.getMessage()));
    }
}
