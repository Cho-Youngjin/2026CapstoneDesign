package com.travelfootsteps.qtable;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class TrainingSessionStoreTest {

    static final String ID = "20261120-090823-groundTruth";

    @TempDir Path dir;

    TrainingSessionStore store() {
        return new TrainingSessionStore(dir, new ObjectMapper(), 1024 * 1024);
    }

    static String meta(String mode, String id) {
        return "{\"sessionId\":\"" + id + "\",\"mode\":\"" + mode + "\"}";
    }

    static Map<String, String> files(String prefix, String meta) {
        Map<String, String> files = new LinkedHashMap<>();
        files.put(prefix + "meta.json", meta);
        files.put(prefix + "gps.csv", "t_ms,lat\n1,2\n");
        files.put(prefix + "os_steps.csv", "t_ms,kind,value\n");
        return files;
    }

    static ByteArrayInputStream zip(Map<String, String> files) throws IOException {
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        try (ZipOutputStream zip = new ZipOutputStream(bytes)) {
            for (Map.Entry<String, String> f : files.entrySet()) {
                zip.putNextEntry(new ZipEntry(f.getKey()));
                zip.write(f.getValue().getBytes(StandardCharsets.UTF_8));
                zip.closeEntry();
            }
        }
        return new ByteArrayInputStream(bytes.toByteArray());
    }

    @Test
    void 평평한_zip을_세션_id_폴더에_풀고_올린_사람을_남긴다() throws Exception {
        var saved = store().save(zip(files("", meta("groundTruth", ID))), "uid-1");
        assertThat(saved).isEqualTo(new TrainingSessionStore.Saved(ID, true));
        assertThat(dir.resolve(ID).resolve("gps.csv")).hasContent("t_ms,lat\n1,2\n");
        assertThat(Files.readString(dir.resolve(ID).resolve("upload.json"))).contains("uid-1");
        try (var left = Files.list(dir)) {
            assertThat(left.map(p -> p.getFileName().toString())).containsExactly(ID);
        }
    }

    @Test
    void 폴더_하나_아래의_zip도_받고_모르는_파일과_깊은_경로는_버린다() throws Exception {
        Map<String, String> f = files(ID + "/", meta("groundTruth", ID));
        f.put(ID + "/notes.txt", "x");
        f.put("a/b/accel.csv", "x");
        f.put("../battery.csv", "x");
        store().save(zip(f), "uid-1");
        try (var left = Files.list(dir.resolve(ID))) {
            assertThat(left.map(p -> p.getFileName().toString()))
                    .containsExactlyInAnyOrder("meta.json", "gps.csv", "os_steps.csv", "battery.csv", "upload.json");
        }
        assertThat(dir.getParent().resolve("battery.csv")).doesNotExist();
    }

    @Test
    void 같은_세션을_두_번_올리면_한_번만_저장한다() throws Exception {
        store().save(zip(files("", meta("groundTruth", ID))), "uid-1");
        var again = store().save(zip(files("", meta("groundTruth", ID))), "uid-2");
        assertThat(again.created()).isFalse();
        assertThat(Files.readString(dir.resolve(ID).resolve("upload.json"))).contains("uid-1");
    }

    @Test
    void 형식이_틀리면_거절하고_임시_폴더를_남기지_않는다() throws Exception {
        TrainingSessionStore store = store();
        assertThatThrownBy(() -> store.save(zip(files("", meta("policy", "20261120-090823-policy"))), "u"))
                .isInstanceOf(TrainingSessionStore.InvalidSessionException.class).hasMessageContaining("groundTruth");
        assertThatThrownBy(() -> store.save(zip(files("", meta("groundTruth", "../evil"))), "u"))
                .isInstanceOf(TrainingSessionStore.InvalidSessionException.class).hasMessageContaining("sessionId");
        Map<String, String> noSteps = files("", meta("groundTruth", ID));
        noSteps.remove("os_steps.csv");
        assertThatThrownBy(() -> store.save(zip(noSteps), "u"))
                .isInstanceOf(TrainingSessionStore.InvalidSessionException.class).hasMessageContaining("os_steps.csv");
        assertThatThrownBy(() -> store.save(zip(files("", "{broken")), "u"))
                .isInstanceOf(TrainingSessionStore.InvalidSessionException.class);
        assertThatThrownBy(() -> store.save(new ByteArrayInputStream("not a zip".getBytes()), "u"))
                .isInstanceOf(TrainingSessionStore.InvalidSessionException.class);
        try (var left = Files.list(dir)) {
            assertThat(left).isEmpty();
        }
    }

    @Test
    void 압축을_푼_크기가_한도를_넘으면_거절한다() throws Exception {
        Map<String, String> big = files("", meta("groundTruth", ID));
        big.put("accel.csv", "0".repeat(2 * 1024 * 1024));
        assertThatThrownBy(() -> store().save(zip(big), "u"))
                .isInstanceOf(TrainingSessionStore.InvalidSessionException.class).hasMessageContaining("한도");
        assertThat(store().list()).isEmpty();

        Map<String, String> bigUnknown = files("", meta("groundTruth", ID));
        bigUnknown.put("junk.bin", "0".repeat(2 * 1024 * 1024));
        assertThatThrownBy(() -> store().save(zip(bigUnknown), "u"))
                .isInstanceOf(TrainingSessionStore.InvalidSessionException.class).hasMessageContaining("한도");
        assertThat(store().list()).isEmpty();
    }

    @Test
    void 목록은_세션_폴더만_이름순이다() throws Exception {
        assertThat(store().list()).isEmpty();
        store().save(zip(files("", meta("groundTruth", "20261121-000000-groundTruth"))), "u");
        store().save(zip(files("", meta("groundTruth", ID))), "u");
        Files.createDirectory(dir.resolve(".incoming-x"));
        Files.createDirectory(dir.resolve("other"));
        assertThat(store().list()).containsExactly(ID, "20261121-000000-groundTruth");
    }
}
