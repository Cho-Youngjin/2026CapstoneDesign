package com.travelfootsteps.qtable;

import org.springframework.stereotype.Component;

import java.io.IOException;
import java.nio.file.Path;
import java.time.Duration;
import java.util.List;
import java.util.concurrent.TimeUnit;

/**
 * {@link TrainingProcessRunner}의 실제 구현: 운영체제 프로세스로 Python 학습을 돌린다.
 *
 * <p>{@code @Component}: {@code @Service}와 같이 스프링 빈으로 등록하는 표시다(역할 이름만 다르다).
 * 스프링은 {@link QTableTrainingService} 생성자가 {@link TrainingProcessRunner}를 원하면, 그 인터페이스를 구현한
 * 빈이 이것 하나뿐이라 이것을 넣는다.
 *
 * <p>{@link ProcessBuilder}: 자바에서 다른 프로그램을 실행하는 표준 도구다. 출력은 파일로 바로 보내
 * (redirectOutput) 서버 메모리에 쌓이지 않게 하고, 표준 오류도 같은 파일에 섞는다(redirectErrorStream).
 */
@Component
public class ProcessTrainingRunner implements TrainingProcessRunner {

    @Override
    public int run(List<String> command, Path workdir, Path logFile, Duration timeout)
            throws IOException, InterruptedException {
        Process process = new ProcessBuilder(command)
                .directory(workdir.toFile())
                .redirectErrorStream(true)
                .redirectOutput(logFile.toFile())
                .start();
        if (!process.waitFor(timeout.toMillis(), TimeUnit.MILLISECONDS)) {
            process.destroyForcibly();
            throw new IOException("학습이 " + timeout.toMinutes() + "분 안에 끝나지 않아 멈췄습니다");
        }
        return process.exitValue();
    }
}
