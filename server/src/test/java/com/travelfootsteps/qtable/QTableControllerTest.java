package com.travelfootsteps.qtable;

import com.travelfootsteps.auth.SecurityConfig;
import com.travelfootsteps.auth.TokenVerifier;
import com.travelfootsteps.support.StubTokenVerifier;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

import java.io.InputStream;
import java.time.Instant;
import java.util.List;
import java.util.Optional;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.reset;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

// DB를 쓰지 않는 컨트롤러라 PlacesControllerTest와 같이 @WebMvcTest + @Import(SecurityConfig.class)만 띄운다.
@WebMvcTest(QTableController.class)
@ActiveProfiles("test")
@Import({SecurityConfig.class, QTableControllerTest.TestBeans.class})
class QTableControllerTest {

    static final String AUTH = "Bearer valid-token";

    @TestConfiguration
    static class TestBeans {
        @Bean
        TokenVerifier tokenVerifier() {
            StubTokenVerifier stub = new StubTokenVerifier();
            stub.register("valid-token", "uid-123");
            return stub;
        }

        @Bean
        QTableBundleService qTableBundleService() {
            return mock(QTableBundleService.class);
        }

        @Bean
        TrainingSessionStore trainingSessionStore() {
            return mock(TrainingSessionStore.class);
        }

        @Bean
        QTableTrainingService qTableTrainingService() {
            return mock(QTableTrainingService.class);
        }
    }

    @Autowired MockMvc mockMvc;
    @Autowired QTableBundleService service;
    @Autowired TrainingSessionStore sessions;
    @Autowired QTableTrainingService training;

    @BeforeEach
    void resetMock() {
        reset(service, sessions, training);
    }

    @Test
    void 최신_묶음을_JSON으로_내려준다() throws Exception {
        when(service.latestJson()).thenReturn(Optional.of("{\"version\":\"v1\",\"default\":\"a\",\"tables\":{}}"));
        mockMvc.perform(get("/api/qtables/latest").header("Authorization", AUTH))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.version").value("v1"));
    }

    @Test
    void 묶음이_없으면_404() throws Exception {
        when(service.latestJson()).thenReturn(Optional.empty());
        mockMvc.perform(get("/api/qtables/latest").header("Authorization", AUTH))
                .andExpect(status().isNotFound());
    }

    @Test
    void 토큰이_없으면_막는다() throws Exception {
        mockMvc.perform(get("/api/qtables/latest")).andExpect(status().isUnauthorized());
        mockMvc.perform(post("/api/qtables/train")).andExpect(status().isUnauthorized());
        mockMvc.perform(multipart("/api/qtables/sessions").file(zip())).andExpect(status().isUnauthorized());
    }

    static MockMultipartFile zip() {
        return new MockMultipartFile("file", "s.zip", "application/zip", new byte[] {1, 2, 3});
    }

    @Test
    void 세션을_새로_저장하면_201_이미_있으면_200이고_올린_사람_uid를_넘긴다() throws Exception {
        when(sessions.save(any(InputStream.class), eq("uid-123")))
                .thenReturn(new TrainingSessionStore.Saved("20261120-090823-groundTruth", true))
                .thenReturn(new TrainingSessionStore.Saved("20261120-090823-groundTruth", false));
        mockMvc.perform(multipart("/api/qtables/sessions").file(zip()).header("Authorization", AUTH))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.sessionId").value("20261120-090823-groundTruth"))
                .andExpect(jsonPath("$.created").value(true));
        mockMvc.perform(multipart("/api/qtables/sessions").file(zip()).header("Authorization", AUTH))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.created").value(false));
    }

    @Test
    void 세션_형식이_틀리면_400과_이유() throws Exception {
        when(sessions.save(any(InputStream.class), any()))
                .thenThrow(new TrainingSessionStore.InvalidSessionException("정답 기록(groundTruth) 세션만 받습니다"));
        mockMvc.perform(multipart("/api/qtables/sessions").file(zip()).header("Authorization", AUTH))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("정답 기록(groundTruth) 세션만 받습니다"));
    }

    @Test
    void 세션_목록() throws Exception {
        when(sessions.list()).thenReturn(List.of("a", "b"));
        mockMvc.perform(get("/api/qtables/sessions").header("Authorization", AUTH))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.sessionIds[1]").value("b"));
    }

    @Test
    void 학습_시작은_202_학습_중이면_409_꺼져_있으면_503() throws Exception {
        when(training.start())
                .thenReturn(new QTableTrainingService.Status(QTableTrainingService.State.RUNNING,
                        Instant.parse("2026-12-11T10:00:00Z"), null, null, null, null))
                .thenThrow(new QTableTrainingService.TrainingBusyException())
                .thenThrow(new QTableTrainingService.TrainingDisabledException());
        mockMvc.perform(post("/api/qtables/train").header("Authorization", AUTH))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.state").value("RUNNING"))
                .andExpect(jsonPath("$.startedAt").value("2026-12-11T10:00:00Z"));
        mockMvc.perform(post("/api/qtables/train").header("Authorization", AUTH))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.message").value("이미 학습 중입니다"));
        mockMvc.perform(post("/api/qtables/train").header("Authorization", AUTH))
                .andExpect(status().isServiceUnavailable());
    }

    @Test
    void 학습_상태() throws Exception {
        when(training.status()).thenReturn(new QTableTrainingService.Status(QTableTrainingService.State.PUBLISHED,
                Instant.parse("2026-12-11T10:00:00Z"), Instant.parse("2026-12-11T10:04:00Z"), "v2", "ok", null));
        mockMvc.perform(get("/api/qtables/train").header("Authorization", AUTH))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.state").value("PUBLISHED"))
                .andExpect(jsonPath("$.version").value("v2"))
                .andExpect(jsonPath("$.finishedAt").value("2026-12-11T10:04:00Z"));
    }
}
