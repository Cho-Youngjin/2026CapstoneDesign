package com.travelfootsteps.qtable;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Optional;

/**
 * 연구 PC에서 학습한 Q 표 묶음(latest.json)을 서버 디스크에서 읽어 주는 서비스다(2026-12-11, 서버 배포 1단계).
 * 학습은 연구 PC의 {@code python -m analysis.qlearn --json-out}이 하고, 만든 파일을 {@code qtable.dir}에 복사하면
 * 다음 요청부터 앱이 새 표를 받는다. 서버는 표 내용을 해석하지 않고 형식만 확인해 그대로 넘긴다
 * (표를 쓰는 규칙은 앱의 footstep_core에 있고, 앱이 받을 때 상태 수·행동 번호까지 다시 검사한다).
 *
 * <p>{@code @Service}: 스프링이 이 클래스를 빈(스프링이 만들어 들고 있는 객체)으로 등록하게 하는 표시다.
 * 컨트롤러는 생성자 인자로 이 빈을 받는다(의존성 주입). 요청-응답 흐름에서는 컨트롤러 다음, 디스크 앞에 있다.
 *
 * <p>{@code @Value("${qtable.dir:./data/qtables}")}: application.yml의 {@code qtable.dir} 값을 생성자 인자로 넣는다.
 * 콜론 뒤는 값이 없을 때 쓰는 기본값이다. DB를 쓰지 않는 이유: 표는 통째로 바뀌는 작은 파일 하나라
 * 테이블로 나눌 이점이 없고, 다음 단계(서버 학습)도 결과를 같은 디렉터리에 쓰면 된다.
 * 요청마다 파일을 다시 읽는다 — 수십 KB라 부담이 없고, 파일을 바꾸면 서버를 다시 켜지 않아도 바로 반영된다.
 */
@Service
public class QTableBundleService {

    private static final Logger log = LoggerFactory.getLogger(QTableBundleService.class);
    static final String FILE_NAME = "latest.json";

    private final Path file;
    private final ObjectMapper objectMapper;

    // ObjectMapper: JSON을 읽고 쓰는 Jackson 객체. 스프링 부트가 빈으로 만들어 두므로 생성자 인자로 받기만 하면 된다.
    public QTableBundleService(@Value("${qtable.dir:./data/qtables}") String dir, ObjectMapper objectMapper) {
        this.file = Path.of(dir).toAbsolutePath().normalize().resolve(FILE_NAME);
        this.objectMapper = objectMapper;
    }

    /** 형식이 맞는 최신 묶음 JSON. 파일이 없거나 틀리면 비어 있다(앱은 캐시해 둔 표를 계속 쓴다). */
    public Optional<String> latestJson() {
        if (!Files.isRegularFile(file)) {
            return Optional.empty();
        }
        try {
            String json = Files.readString(file, StandardCharsets.UTF_8);
            if (!isValid(objectMapper.readTree(json))) {
                log.warn("Q 표 묶음 형식이 틀려 내려주지 않습니다: {}", file);
                return Optional.empty();
            }
            return Optional.of(json);
        } catch (IOException e) {
            log.warn("Q 표 묶음을 읽지 못했습니다: {} ({})", file, e.getMessage());
            return Optional.empty();
        }
    }

    /** version(빈 문자열 아님), default(tables에 있는 이름), low(없거나 null이거나 tables에 있는 이름), tables(객체)를 확인한다. */
    static boolean isValid(JsonNode root) {
        if (root == null || !root.isObject()) {
            return false;
        }
        JsonNode version = root.get("version");
        JsonNode def = root.get("default");
        JsonNode tables = root.get("tables");
        if (version == null || !version.isTextual() || version.asText().isBlank()) {
            return false;
        }
        if (def == null || !def.isTextual() || tables == null || !tables.isObject() || !tables.has(def.asText())) {
            return false;
        }
        JsonNode low = root.get("low");
        return low == null || low.isNull() || (low.isTextual() && tables.has(low.asText()));
    }
}
