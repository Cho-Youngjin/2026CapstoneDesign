package com.travelfootsteps.qtable;

import java.io.IOException;
import java.nio.file.Path;
import java.time.Duration;
import java.util.List;

/**
 * 학습 프로세스 하나를 돌리고 끝날 때까지 기다리는 부분(2026-12-11, 서버 학습 2단계).
 *
 * <p>인터페이스로 둔 이유: 실제 구현({@link ProcessTrainingRunner})은 Python을 4분쯤 돌린다.
 * {@link QTableTrainingService} 테스트는 가짜 구현을 넣어 "결과 파일을 쓰고 0을 돌려준다" 같은 상황만 흉내 낸다 —
 * Firebase 토큰 검증을 TokenVerifier 뒤에 둔 것과 같은 이유다.
 */
public interface TrainingProcessRunner {

    /**
     * {@code command}를 {@code workdir}에서 돌리고 표준 출력·오류를 {@code logFile}에 쓴다.
     *
     * @return 프로세스 종료 코드
     * @throws IOException 실행하지 못했거나 {@code timeout} 안에 끝나지 않았을 때(이때는 프로세스를 강제로 끝낸다)
     */
    int run(List<String> command, Path workdir, Path logFile, Duration timeout) throws IOException, InterruptedException;
}
