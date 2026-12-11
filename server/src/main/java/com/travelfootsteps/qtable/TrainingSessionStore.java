package com.travelfootsteps.qtable;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/**
 * 폰이 올린 정답 기록 세션(zip)을 검사해 학습용 폴더에 풀어 두는 서비스다(2026-12-11, 서버 학습 2단계).
 * 풀어 둔 폴더는 {@link QTableTrainingService}가 학습 프로세스에 넘긴다.
 *
 * <p>{@code @Service}: 스프링이 이 클래스를 빈(스프링이 만들어 들고 있는 객체)으로 등록한다. 컨트롤러는 생성자로
 * 이 빈을 받아 쓴다. 요청-응답 흐름에서는 컨트롤러 다음, 디스크 앞에 있다.
 *
 * <p>DB를 쓰지 않는 이유: 세션은 CSV 여러 개가 든 폴더이고, 학습 코드(research/analysis)가 폴더를 그대로 읽는다.
 * 폴더 이름(세션 id)이 곧 열쇠라 따로 표를 둘 이유가 없다.
 *
 * <p>검사 규칙:
 * <ul>
 *   <li>zip 안의 파일은 세션 파일 이름 7개만 받는다. 다른 파일·더 깊은 경로는 버린다(경로를 조작해 폴더 밖에 쓰는
 *       "zip slip"을 원천적으로 막는다 — 쓰는 이름은 늘 아래 목록 중 하나다).</li>
 *   <li>meta.json의 mode가 groundTruth이고 sessionId가 "날짜-시각-groundTruth" 꼴이어야 한다. 학습 시뮬레이터는
 *       1초 GPS가 있어야 아무 행동이나 시험해 볼 수 있다.</li>
 *   <li>압축을 푼 크기가 {@link #MAX_UNZIPPED_BYTES}를 넘으면 멈춘다(작은 zip이 거대하게 풀리는 공격 대비).</li>
 * </ul>
 */
@Service
public class TrainingSessionStore {

    static final Pattern SESSION_ID = Pattern.compile("\\d{8}-\\d{6}-groundTruth");
    static final Set<String> FILES = Set.of(
            "meta.json", "gps.csv", "accel.csv", "os_steps.csv", "activity.csv", "battery.csv", "marks.csv");
    static final Set<String> REQUIRED = Set.of("meta.json", "gps.csv", "os_steps.csv");
    static final long MAX_UNZIPPED_BYTES = 512L * 1024 * 1024;
    static final String UPLOAD_FILE = "upload.json";

    /** 저장 결과. 같은 세션이 이미 있으면 created=false(다시 올려도 한 번만 저장된다). */
    public record Saved(String sessionId, boolean created) {}

    /** 올린 파일이 세션 형식이 아닐 때. 컨트롤러가 400으로 바꾼다. */
    public static class InvalidSessionException extends RuntimeException {
        public InvalidSessionException(String message) {
            super(message);
        }
    }

    private final Path root;
    private final ObjectMapper objectMapper;
    private final long maxUnzippedBytes;

    // @Value("${qtable.sessions-dir:...}"): application.yml 값을 생성자 인자로 넣는다. 콜론 뒤는 기본값이다.
    @Autowired
    public TrainingSessionStore(@Value("${qtable.sessions-dir:./data/qtables/sessions}") String dir,
                                ObjectMapper objectMapper) {
        this(Path.of(dir), objectMapper, MAX_UNZIPPED_BYTES);
    }

    // 테스트가 작은 크기 한도로 만들 때 쓰는 생성자. 생성자가 둘이면 스프링이 어느 것을 쓸지 모르므로
    // 위 생성자에 @Autowired를 붙여 알려 준다.
    TrainingSessionStore(Path dir, ObjectMapper objectMapper, long maxUnzippedBytes) {
        this.root = dir.toAbsolutePath().normalize();
        this.objectMapper = objectMapper;
        this.maxUnzippedBytes = maxUnzippedBytes;
    }

    public Path root() {
        return root;
    }

    /**
     * zip을 임시 폴더(이름이 '.'으로 시작해 학습이 보지 않는다)에 풀고 검사한 뒤 세션 id 폴더로 옮긴다.
     * 검사에서 떨어지면 임시 폴더를 지우고 {@link InvalidSessionException}을 던진다.
     */
    public Saved save(InputStream zip, String uploaderUid) throws IOException {
        Files.createDirectories(root);
        Path temp = root.resolve(".incoming-" + UUID.randomUUID());
        Files.createDirectory(temp);
        try {
            Set<String> written = unzip(zip, temp);
            for (String name : REQUIRED) {
                if (!written.contains(name)) {
                    throw new InvalidSessionException("세션에 " + name + " 파일이 없습니다");
                }
            }
            String sessionId = checkMeta(temp.resolve("meta.json"));
            Path target = root.resolve(sessionId);
            if (Files.exists(target)) {
                return new Saved(sessionId, false);
            }
            Files.writeString(temp.resolve(UPLOAD_FILE), objectMapper.writeValueAsString(
                    Map.of("uploaderUid", uploaderUid, "uploadedAt", Instant.now().toString())), StandardCharsets.UTF_8);
            try {
                Files.move(temp, target);
            } catch (FileAlreadyExistsException e) {
                // 같은 세션 두 요청이 동시에 위의 exists 검사를 지났다. 먼저 옮긴 쪽이 저장한 것이므로 중복으로 답한다.
                return new Saved(sessionId, false);
            }
            return new Saved(sessionId, true);
        } finally {
            deleteQuietly(temp); // 옮겼으면 이미 없다
        }
    }

    /** 저장된 세션 id 목록(이름순 = 시작 시각순). 임시 폴더는 뺀다. */
    public List<String> list() throws IOException {
        if (!Files.isDirectory(root)) {
            return List.of();
        }
        try (Stream<Path> dirs = Files.list(root)) {
            return dirs.filter(Files::isDirectory)
                    .map(p -> p.getFileName().toString())
                    .filter(n -> SESSION_ID.matcher(n).matches())
                    .sorted()
                    .toList();
        }
    }

    private Set<String> unzip(InputStream in, Path dir) throws IOException {
        Set<String> written = new HashSet<>();
        long total = 0;
        byte[] buffer = new byte[64 * 1024];
        try (ZipInputStream zip = new ZipInputStream(in)) {
            ZipEntry entry;
            while ((entry = zip.getNextEntry()) != null) {
                String name = acceptedName(entry);
                // 버릴 항목도 다음 항목으로 넘어가려면 끝까지 풀어야 한다. 그래서 버리는 항목도 끝까지 읽으며
                // 크기 한도에 센다 — 세지 않으면 모르는 이름의 거대한 항목으로 한도를 피해 갈 수 있다.
                boolean keep = name != null && written.add(name);
                try (OutputStream out = keep ? Files.newOutputStream(dir.resolve(name)) : OutputStream.nullOutputStream()) {
                    int n;
                    while ((n = zip.read(buffer)) > 0) {
                        total += n;
                        if (total > maxUnzippedBytes) {
                            throw new InvalidSessionException("압축을 푼 크기가 한도를 넘습니다");
                        }
                        out.write(buffer, 0, n);
                    }
                }
            }
        } catch (java.util.zip.ZipException e) {
            throw new InvalidSessionException("zip 파일이 아닙니다");
        }
        if (written.isEmpty()) {
            throw new InvalidSessionException("세션 파일이 하나도 없습니다");
        }
        return written;
    }

    /** "gps.csv" 또는 "세션폴더/gps.csv"만 받는다. 앱의 zip은 폴더 없이, 손으로 만든 zip은 폴더 하나 아래에 둔다. */
    private static String acceptedName(ZipEntry entry) {
        if (entry.isDirectory()) {
            return null;
        }
        String[] parts = entry.getName().replace('\\', '/').split("/");
        if (parts.length > 2) {
            return null;
        }
        String name = parts[parts.length - 1];
        return FILES.contains(name) ? name : null;
    }

    private String checkMeta(Path meta) throws IOException {
        JsonNode root;
        try {
            root = objectMapper.readTree(Files.readString(meta, StandardCharsets.UTF_8));
        } catch (IOException e) {
            throw new InvalidSessionException("meta.json을 읽지 못했습니다");
        }
        if (root == null || !"groundTruth".equals(root.path("mode").asText())) {
            throw new InvalidSessionException("정답 기록(groundTruth) 세션만 받습니다");
        }
        String id = root.path("sessionId").asText();
        if (!SESSION_ID.matcher(id).matches()) {
            throw new InvalidSessionException("sessionId 형식이 아닙니다: " + id);
        }
        return id;
    }

    private static void deleteQuietly(Path dir) {
        if (!Files.exists(dir)) {
            return;
        }
        try (Stream<Path> walk = Files.walk(dir)) {
            List<Path> paths = new ArrayList<>(walk.toList());
            paths.sort(Comparator.reverseOrder());
            for (Path p : paths) {
                Files.deleteIfExists(p);
            }
        } catch (IOException ignored) {
            // 임시 폴더가 남아도 이름이 '.'으로 시작해 학습·목록에서 빠진다.
        }
    }
}
