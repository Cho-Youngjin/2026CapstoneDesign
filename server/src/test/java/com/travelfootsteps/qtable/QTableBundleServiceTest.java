package com.travelfootsteps.qtable;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.file.Files;
import java.nio.file.Path;

import static org.assertj.core.api.Assertions.assertThat;

class QTableBundleServiceTest {

    static final String VALID = """
            {"version":"v1","default":"a","low":"b","tables":{"a":{"actions":[1]},"b":{"actions":[2]}}}""";

    @TempDir Path dir;

    QTableBundleService service() {
        return new QTableBundleService(dir.toString(), new ObjectMapper());
    }

    @Test
    void 파일이_없으면_비어_있다() {
        assertThat(service().latestJson()).isEmpty();
    }

    @Test
    void 형식이_맞으면_파일을_그대로_돌려준다() throws Exception {
        Files.writeString(dir.resolve("latest.json"), VALID);
        assertThat(service().latestJson()).contains(VALID);
    }

    @Test
    void low가_없거나_null이어도_된다() throws Exception {
        String noLow = "{\"version\":\"v1\",\"default\":\"a\",\"low\":null,\"tables\":{\"a\":{}}}";
        Files.writeString(dir.resolve("latest.json"), noLow);
        assertThat(service().latestJson()).contains(noLow);
    }

    @Test
    void 형식이_틀리면_비어_있다() throws Exception {
        Path file = dir.resolve("latest.json");
        Files.writeString(file, "{not json");
        assertThat(service().latestJson()).isEmpty();
        Files.writeString(file, "{\"version\":\"v1\",\"default\":\"zz\",\"tables\":{\"a\":{}}}");
        assertThat(service().latestJson()).isEmpty();
        Files.writeString(file, "{\"version\":\"\",\"default\":\"a\",\"tables\":{\"a\":{}}}");
        assertThat(service().latestJson()).isEmpty();
        Files.writeString(file, "{\"version\":\"v1\",\"default\":\"a\",\"low\":\"zz\",\"tables\":{\"a\":{}}}");
        assertThat(service().latestJson()).isEmpty();
        Files.writeString(file, "[1,2]");
        assertThat(service().latestJson()).isEmpty();
    }
}
