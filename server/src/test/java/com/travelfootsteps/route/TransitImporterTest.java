package com.travelfootsteps.route;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.mockito.ArgumentCaptor;

import java.nio.file.Files;
import java.nio.file.Path;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;

class TransitImporterTest {

    @TempDir
    Path dir;

    private static String relation(long id) {
        return "{\"type\":\"relation\",\"id\":" + id + ",\"tags\":{\"route\":\"bus\",\"name\":\"line " + id + "\"},"
                + "\"members\":[{\"type\":\"way\",\"role\":\"\",\"geometry\":"
                + "[{\"lat\":37.0,\"lon\":127.0},{\"lat\":37.1,\"lon\":127.1}]}]}";
    }

    @Test
    @SuppressWarnings("unchecked")
    void 여러_파일에_겹친_노선은_osm_id로_하나만_저장한다() throws Exception {
        Files.writeString(dir.resolve("bus-37-126.json"), "{\"elements\":[" + relation(1) + "," + relation(2) + "]}");
        Files.writeString(dir.resolve("bus-37-127.json"), "{\"elements\":[" + relation(2) + "," + relation(3) + "]}");
        Files.writeString(dir.resolve("notes.txt"), "json이 아니라 건너뛴다");
        TransitRouteRepository repository = mock(TransitRouteRepository.class);

        int count = new TransitImporter(repository, new ObjectMapper()).importDir(dir);

        assertThat(count).isEqualTo(3);
        ArgumentCaptor<Iterable<TransitRoute>> saved = ArgumentCaptor.forClass(Iterable.class);
        verify(repository).saveAll(saved.capture());
        assertThat(saved.getValue()).extracting(TransitRoute::getOsmId).containsExactly(1L, 2L, 3L);
    }
}
