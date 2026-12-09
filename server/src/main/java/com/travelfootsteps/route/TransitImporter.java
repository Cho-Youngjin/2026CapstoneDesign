package com.travelfootsteps.route;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.OffsetDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;

// 폴더의 Overpass JSON 파일들을 읽어 transit_route에 넣는다(설계 2026-12-09 3-2). TransitImportRunner가 transit-import
// 프로필에서 한 번 부른다. @Component라 스프링이 빈으로 만들고, 생성자 인자(저장소, ObjectMapper)를 넣어 준다.
// 버스를 지역 칸으로 나눠 받으면 칸 경계 노선이 여러 파일에 겹치므로 osm_id로 하나만 남긴다. saveAll은 id가 이미 있는
// 행을 고치고 없는 행을 넣는다(덮어쓰기).
@Slf4j
@Component
public class TransitImporter {

    private final TransitRouteRepository repository;
    private final ObjectMapper objectMapper;
    private final TransitImportParser parser;

    public TransitImporter(TransitRouteRepository repository, ObjectMapper objectMapper) {
        this.repository = repository;
        this.objectMapper = objectMapper;
        this.parser = new TransitImportParser(objectMapper);
    }

    /** dir 안의 *.json을 모두 읽어 넣고 넣은 노선 수를 돌려준다. */
    public int importDir(Path dir) throws IOException {
        OffsetDateTime now = OffsetDateTime.now();
        List<Path> files;
        try (Stream<Path> s = Files.list(dir)) {
            files = s.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList();
        }
        Map<Long, TransitRoute> routes = new LinkedHashMap<>();
        for (Path f : files) {
            JsonNode root = objectMapper.readTree(f.toFile());
            for (TransitRoute r : parser.parse(root, now)) routes.put(r.getOsmId(), r);
            log.info("{}: 노선 누적 {}개", f.getFileName(), routes.size());
        }
        repository.saveAll(routes.values());
        return routes.size();
    }
}
