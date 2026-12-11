package com.travelfootsteps.qtable;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.Executor;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicReference;

/**
 * 서버에서 Q 표를 다시 배우는 작업을 돌리고, 결과가 통과면 앱이 받는 latest.json을 바꾸는 서비스다
 * (2026-12-11, 서버 학습 2단계).
 *
 * <p>학습 알고리즘은 자바로 다시 짜지 않고 research의 Python 코드({@code python -m analysis.server_train})를
 * 하위 프로세스로 부른다. 그 코드는 앱의 재생기와 결과가 완전히 같다는 것이 검증돼 있어서, 다시 짜면 그 검증을
 * 처음부터 해야 한다. 서버가 맡는 일은 "언제 돌리고, 결과를 내보내도 되는지 확인하고, 파일을 바꾸는 것"이다.
 *
 * <p>흐름: 컨트롤러가 {@link #start()}를 부르면 상태를 RUNNING으로 바꾸고 곧바로 돌아온다(학습은 약 4분 걸려서
 * HTTP 요청을 그동안 붙잡아 둘 수 없다). 실제 학습은 별도 스레드({@link Executor})에서 돈다. 앱은
 * {@link #status()}를 다시 물어 끝났는지 본다.
 *
 * <p>{@code @Service}: 스프링 빈으로 등록한다. 빈은 기본이 싱글턴(서버에 하나)이라 상태 필드가 요청 사이에
 * 유지된다 — 그래서 여러 요청 스레드가 동시에 만질 수 있는 상태는 {@link AtomicReference}와
 * {@code synchronized}로 지킨다.
 */
@Service
public class QTableTrainingService {

    private static final Logger log = LoggerFactory.getLogger(QTableTrainingService.class);

    static final String CANDIDATE_FILE = "candidate.json";
    static final String REPORT_FILE = "train-report.json";
    static final String LOG_FILE = "train.log";
    static final String HISTORY_DIR = "history";

    public enum State { IDLE, RUNNING, PUBLISHED, REJECTED, FAILED }

    /**
     * 앱에 보여 줄 학습 상태. report는 Python이 쓴 보고서(train-report.json) 그대로다 — 세션 수, 빠진 세션과 이유,
     * 새 표와 지금 표의 점수가 들어 있다. record는 자바의 불변 데이터 클래스이고, Jackson이 필드 이름 그대로 JSON으로 쓴다.
     */
    public record Status(State state, Instant startedAt, Instant finishedAt, String version, String message,
                         JsonNode report) {
        static Status idle() {
            return new Status(State.IDLE, null, null, null, null, null);
        }
    }

    /** 학습이 꺼져 있을 때(QTABLE_TRAIN_PYTHON 없음). 컨트롤러가 503으로 바꾼다. */
    public static class TrainingDisabledException extends RuntimeException {
        public TrainingDisabledException() {
            super("서버 학습이 꺼져 있습니다(QTABLE_TRAIN_PYTHON을 설정하세요)");
        }
    }

    /** 이미 학습 중일 때. 컨트롤러가 409로 바꾼다. */
    public static class TrainingBusyException extends RuntimeException {
        public TrainingBusyException() {
            super("이미 학습 중입니다");
        }
    }

    private final Path qtableDir;
    private final Path sessionsDir;
    private final String python;
    private final Path workdir;
    private final List<String> extraArgs;
    private final Duration timeout;
    private final ObjectMapper objectMapper;
    private final TrainingProcessRunner runner;
    private final Executor executor;
    private final AtomicReference<Status> status = new AtomicReference<>(Status.idle());

    /**
     * 스프링이 쓰는 생성자. {@code @Value}로 application.yml의 qtable.* 값을 받는다.
     * 학습 스레드는 하나뿐인 실행기(newSingleThreadExecutor)라 학습이 겹쳐 돌 일이 없다. 데몬 스레드로 만들어
     * 서버가 꺼질 때 이 스레드 때문에 종료가 막히지 않게 한다.
     */
    @Autowired
    public QTableTrainingService(@Value("${qtable.dir:./data/qtables}") String qtableDir,
                                 TrainingSessionStore sessions,
                                 @Value("${qtable.train.python:}") String python,
                                 @Value("${qtable.train.workdir:../research}") String workdir,
                                 @Value("${qtable.train.args:}") String extraArgs,
                                 @Value("${qtable.train.timeout-minutes:30}") long timeoutMinutes,
                                 ObjectMapper objectMapper,
                                 TrainingProcessRunner runner) {
        this(Path.of(qtableDir), sessions.root(), python, Path.of(workdir), extraArgs,
                Duration.ofMinutes(timeoutMinutes), objectMapper, runner, Executors.newSingleThreadExecutor(r -> {
                    Thread t = new Thread(r, "qtable-training");
                    t.setDaemon(true);
                    return t;
                }));
    }

    // 테스트용: 실행기를 바꿔 끼워(같은 스레드에서 바로 실행) 학습이 끝난 뒤 결과를 바로 확인한다.
    QTableTrainingService(Path qtableDir, Path sessionsDir, String python, Path workdir, String extraArgs,
                          Duration timeout, ObjectMapper objectMapper, TrainingProcessRunner runner,
                          Executor executor) {
        this.qtableDir = qtableDir.toAbsolutePath().normalize();
        this.sessionsDir = sessionsDir.toAbsolutePath().normalize();
        this.python = python == null ? "" : python.trim();
        this.workdir = workdir.toAbsolutePath().normalize();
        this.extraArgs = extraArgs == null || extraArgs.isBlank()
                ? List.of() : Arrays.asList(extraArgs.trim().split("\\s+"));
        this.timeout = timeout;
        this.objectMapper = objectMapper;
        this.runner = runner;
        this.executor = executor;
    }

    public boolean enabled() {
        return !python.isEmpty();
    }

    public Status status() {
        return status.get();
    }

    /**
     * 학습을 시작한다. 이미 학습 중이면 {@link TrainingBusyException}, 꺼져 있으면 {@link TrainingDisabledException}.
     * {@code synchronized}: 두 요청이 동시에 와도 "학습 중인지 보고 RUNNING으로 바꾸기"를 한 번에 하나만 하게 한다.
     */
    public synchronized Status start() {
        if (!enabled()) {
            throw new TrainingDisabledException();
        }
        if (status.get().state() == State.RUNNING) {
            throw new TrainingBusyException();
        }
        Status running = new Status(State.RUNNING, Instant.now(), null, null, null, null);
        status.set(running);
        executor.execute(() -> status.set(runJob(running.startedAt())));
        return running;
    }

    List<String> command() {
        List<String> cmd = new ArrayList<>(List.of(python, "-m", "analysis.server_train",
                "--sessions", sessionsDir.toString(),
                "--current", qtableDir.resolve(QTableBundleService.FILE_NAME).toString(),
                "--out", qtableDir.resolve(CANDIDATE_FILE).toString(),
                "--report", qtableDir.resolve(REPORT_FILE).toString()));
        cmd.addAll(extraArgs);
        return cmd;
    }

    private Status runJob(Instant startedAt) {
        try {
            Files.createDirectories(qtableDir);
            Path candidate = qtableDir.resolve(CANDIDATE_FILE);
            Path reportFile = qtableDir.resolve(REPORT_FILE);
            Files.deleteIfExists(candidate);
            Files.deleteIfExists(reportFile);
            log.info("Q 표 학습 시작: {}", command());
            int code = runner.run(command(), workdir, qtableDir.resolve(LOG_FILE), timeout);
            if (code != 0) {
                return failed(startedAt, "학습 프로세스가 코드 " + code + "로 끝났습니다(" + LOG_FILE + " 참고)", null);
            }
            if (!Files.isRegularFile(reportFile)) {
                return failed(startedAt, "학습 보고서가 없습니다", null);
            }
            JsonNode report = objectMapper.readTree(Files.readString(reportFile, StandardCharsets.UTF_8));
            String reason = report.path("reason").asText();
            if (!report.path("accepted").asBoolean(false)) {
                return new Status(State.REJECTED, startedAt, Instant.now(), report.path("version").asText(null),
                        reason, report);
            }
            JsonNode bundle = Files.isRegularFile(candidate)
                    ? objectMapper.readTree(Files.readString(candidate, StandardCharsets.UTF_8)) : null;
            if (!QTableBundleService.isValid(bundle)) {
                return failed(startedAt, "새 묶음의 형식이 틀립니다", report);
            }
            publish(candidate);
            String version = bundle.path("version").asText();
            log.info("Q 표 묶음을 {}로 바꿨습니다: {}", version, reason);
            return new Status(State.PUBLISHED, startedAt, Instant.now(), version, reason, report);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return failed(startedAt, "학습이 중단됐습니다", null);
        } catch (IOException | RuntimeException e) {
            return failed(startedAt, e.getMessage(), null);
        }
    }

    /** 지금 latest.json을 history/<버전>.json에 남기고 새 묶음으로 바꾼다. 앱은 다음 요청부터 새 표를 받는다. */
    private void publish(Path candidate) throws IOException {
        Path latest = qtableDir.resolve(QTableBundleService.FILE_NAME);
        if (Files.isRegularFile(latest)) {
            String old;
            try {
                old = objectMapper.readTree(Files.readString(latest, StandardCharsets.UTF_8)).path("version").asText("");
            } catch (IOException e) {
                old = "";
            }
            String name = (old.isBlank() ? "unknown-" + System.currentTimeMillis() : old)
                    .replaceAll("[^A-Za-z0-9._-]", "_");
            Path history = qtableDir.resolve(HISTORY_DIR);
            Files.createDirectories(history);
            Files.copy(latest, history.resolve(name + ".json"), StandardCopyOption.REPLACE_EXISTING);
        }
        // 원자적 이동: 앱 요청이 반쯤 쓴 파일을 읽지 않게 한 번에 바꾼다. 파일 시스템이 지원하지 않으면 보통 이동.
        try {
            Files.move(candidate, latest, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } catch (AtomicMoveNotSupportedException e) {
            Files.move(candidate, latest, StandardCopyOption.REPLACE_EXISTING);
        }
    }

    private Status failed(Instant startedAt, String message, JsonNode report) {
        log.warn("Q 표 학습 실패: {}", message);
        return new Status(State.FAILED, startedAt, Instant.now(), null, message, report);
    }
}
