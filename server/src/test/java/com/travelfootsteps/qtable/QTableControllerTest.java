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
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

import java.util.Optional;

import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.reset;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

// DB를 쓰지 않는 컨트롤러라 PlacesControllerTest와 같이 @WebMvcTest + @Import(SecurityConfig.class)만 띄운다.
@WebMvcTest(QTableController.class)
@ActiveProfiles("test")
@Import({SecurityConfig.class, QTableControllerTest.TestBeans.class})
class QTableControllerTest {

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
    }

    @Autowired MockMvc mockMvc;
    @Autowired QTableBundleService service;

    @BeforeEach
    void resetMock() {
        reset(service);
    }

    @Test
    void 최신_묶음을_JSON으로_내려준다() throws Exception {
        when(service.latestJson()).thenReturn(Optional.of("{\"version\":\"v1\",\"default\":\"a\",\"tables\":{}}"));
        mockMvc.perform(get("/api/qtables/latest").header("Authorization", "Bearer valid-token"))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.version").value("v1"));
    }

    @Test
    void 묶음이_없으면_404() throws Exception {
        when(service.latestJson()).thenReturn(Optional.empty());
        mockMvc.perform(get("/api/qtables/latest").header("Authorization", "Bearer valid-token"))
                .andExpect(status().isNotFound());
    }

    @Test
    void 토큰이_없으면_막는다() throws Exception {
        mockMvc.perform(get("/api/qtables/latest")).andExpect(status().isUnauthorized());
    }
}
