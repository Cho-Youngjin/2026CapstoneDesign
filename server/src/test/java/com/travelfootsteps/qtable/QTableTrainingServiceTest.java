package com.travelfootsteps.qtable;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Executor;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class QTableTrainingServiceTest {

    static final String OLD = "{\"version\":\"old:v1\",\"default\":\"a\",\"tables\":{\"a\":{}}}";
    static final String NEW = "{\"version\":\"new-v2\",\"default\":\"a\",\"low\":\"b\",\"tables\":{\"a\":{},\"b\":{}}}";

    @TempDir Path dir;

    /** 학습 프로세스 흉내: 받은 명령을 남기고, 정해 둔 보고서·묶음을 쓴 뒤 정해 둔 코드를 돌려준다. */
    static class FakeRunner implements TrainingProcessRunner {
        final List<List<String>> commands = new ArrayList<>();
        int code = 0;
        String report;
        String candidate;

        @Override
        public int run(List<String> command, Path workdir, Path logFile, Duration timeout) throws IOException {
            commands.add(command);
            Files.writeString(logFile, "log");
            if (report != null) {
                Files.writeString(Path.of(command.get(command.indexOf("--report") + 1)), report);
            }
            if (candidate != null) {
                Files.writeString(Path.of(command.get(command.indexOf("--out") + 1)), candidate);
            }
            return code;
        }
    }

    FakeRunner runner = new FakeRunner();

    QTableTrainingService service(String python, Executor executor) {
        return new QTableTrainingService(dir, dir.resolve("sessions"), python, dir, "--seeds 1  --epochs 2",
                Duration.ofMinutes(1), new ObjectMapper().findAndRegisterModules(), runner, executor);
    }

    QTableTrainingService service() {
        return service("python", Runnable::run);
    }

    static String report(boolean accepted, String reason) {
        return "{\"version\":\"new-v2\",\"accepted\":" + accepted + ",\"reason\":\"" + reason + "\",\"sessions\":[\"s\"]}";
    }

    @Test
    void 처음에는_IDLE이고_파이썬이_없으면_시작하지_않는다() {
        QTableTrainingService off = service(" ", Runnable::run);
        assertThat(off.enabled()).isFalse();
        assertThat(off.status().state()).isEqualTo(QTableTrainingService.State.IDLE);
        assertThatThrownBy(off::start).isInstanceOf(QTableTrainingService.TrainingDisabledException.class);
        assertThat(runner.commands).isEmpty();
    }

    @Test
    void 명령줄에_세션_지금_표_새_묶음_보고서_경로와_추가_인자가_들어간다() {
        List<String> cmd = service().command();
        assertThat(cmd.subList(0, 3)).containsExactly("python", "-m", "analysis.server_train");
        assertThat(cmd).containsSubsequence("--sessions", dir.resolve("sessions").toString());
        assertThat(cmd).containsSubsequence("--current", dir.resolve("latest.json").toString());
        assertThat(cmd).containsSubsequence("--out", dir.resolve("candidate.json").toString());
        assertThat(cmd).containsSubsequence("--report", dir.resolve("train-report.json").toString());
        assertThat(cmd.subList(cmd.size() - 4, cmd.size())).containsExactly("--seeds", "1", "--epochs", "2");
    }

    @Test
    void 통과하면_latest를_바꾸고_이전_표는_history에_남긴다() throws Exception {
        Files.writeString(dir.resolve("latest.json"), OLD);
        runner.report = report(true, "ok");
        runner.candidate = NEW;
        QTableTrainingService service = service();
        service.start();
        var status = service.status();
        assertThat(status.state()).isEqualTo(QTableTrainingService.State.PUBLISHED);
        assertThat(status.version()).isEqualTo("new-v2");
        assertThat(status.report().path("sessions").get(0).asText()).isEqualTo("s");
        assertThat(status.finishedAt()).isNotNull();
        assertThat(dir.resolve("latest.json")).hasContent(NEW);
        assertThat(dir.resolve("history").resolve("old_v1.json")).hasContent(OLD);
        assertThat(dir.resolve("candidate.json")).doesNotExist();
    }

    @Test
    void 지금_표가_없어도_통과하면_latest를_만든다() throws Exception {
        runner.report = report(true, "first");
        runner.candidate = NEW;
        QTableTrainingService service = service();
        service.start();
        assertThat(service.status().state()).isEqualTo(QTableTrainingService.State.PUBLISHED);
        assertThat(dir.resolve("latest.json")).hasContent(NEW);
        assertThat(dir.resolve("history")).doesNotExist();
    }

    @Test
    void 떨어지면_latest를_그대로_두고_이유를_남긴다() throws Exception {
        Files.writeString(dir.resolve("latest.json"), OLD);
        runner.report = report(false, "worse");
        runner.candidate = NEW;
        QTableTrainingService service = service();
        service.start();
        assertThat(service.status().state()).isEqualTo(QTableTrainingService.State.REJECTED);
        assertThat(service.status().message()).isEqualTo("worse");
        assertThat(dir.resolve("latest.json")).hasContent(OLD);
    }

    @Test
    void 종료_코드가_0이_아니거나_보고서가_없거나_묶음이_틀리면_FAILED() throws Exception {
        Files.writeString(dir.resolve("latest.json"), OLD);
        QTableTrainingService service = service();

        runner.code = 2;
        service.start();
        assertThat(service.status().state()).isEqualTo(QTableTrainingService.State.FAILED);
        assertThat(service.status().message()).contains("코드 2");

        runner.code = 0;
        service.start();
        assertThat(service.status().message()).contains("보고서");

        runner.report = report(true, "ok");
        runner.candidate = "{\"version\":\"x\",\"default\":\"missing\",\"tables\":{}}";
        service.start();
        assertThat(service.status().state()).isEqualTo(QTableTrainingService.State.FAILED);
        assertThat(service.status().message()).contains("형식");
        assertThat(dir.resolve("latest.json")).hasContent(OLD);
    }

    @Test
    void 지난_학습의_결과_파일은_지우고_시작한다() throws Exception {
        Files.writeString(dir.resolve("candidate.json"), NEW);
        Files.writeString(dir.resolve("train-report.json"), report(true, "stale"));
        QTableTrainingService service = service();
        service.start(); // 가짜 프로세스가 아무것도 쓰지 않는다
        assertThat(service.status().state()).isEqualTo(QTableTrainingService.State.FAILED);
        assertThat(dir.resolve("latest.json")).doesNotExist();
    }

    @Test
    void 학습_중에_다시_시작하면_거절한다() {
        List<Runnable> queued = new ArrayList<>();
        QTableTrainingService service = service("python", queued::add);
        assertThat(service.start().state()).isEqualTo(QTableTrainingService.State.RUNNING);
        assertThatThrownBy(service::start).isInstanceOf(QTableTrainingService.TrainingBusyException.class);
        runner.report = report(false, "no");
        queued.get(0).run();
        assertThat(service.status().state()).isEqualTo(QTableTrainingService.State.REJECTED);
        service.start();
        assertThat(queued).hasSize(2);
    }
}
