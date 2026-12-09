package com.travelfootsteps.route;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.boot.SpringApplication;
import org.springframework.context.ApplicationContext;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Component;

import java.nio.file.Path;

// transit-import 프로필로 서버를 띄우면 노선 파일을 DB에 넣고 끝낸다(설계 2026-12-09 3-2).
//   실행(server/에서): $env:SPRING_PROFILES_ACTIVE="local,transit-import"; .\gradlew.bat bootRun
// @Profile("transit-import"): 그 프로필일 때만 이 빈이 생긴다 — 평소 실행·테스트·배포에서는 아예 없다.
// ApplicationRunner: 스프링 부트가 기동을 마친 뒤 run()을 한 번 불러 준다(DevDataCollectionRunner와 같다).
// 가져오기가 끝나면 SpringApplication.exit로 컨텍스트를 닫고 그 종료 코드로 프로세스를 끝낸다 — 웹 서버를 계속 띄울
// 이유가 없고, 예약 작업 스레드가 남아 있으면 JVM이 저절로 끝나지 않기 때문이다.
@Slf4j
@Component
@Profile("transit-import")
@RequiredArgsConstructor
public class TransitImportRunner implements ApplicationRunner {

    private final TransitImporter importer;
    private final ApplicationContext context;

    // @Value: application.yml의 transit.import-dir 값을 넣는다(Lombok 생성자 밖의 필드라 스프링이 따로 채운다).
    @Value("${transit.import-dir}")
    private String importDir;

    @Override
    public void run(ApplicationArguments args) throws Exception {
        int count = importer.importDir(Path.of(importDir));
        log.info("노선 {}개를 transit_route에 넣었다 ({})", count, importDir);
        System.exit(SpringApplication.exit(context, () -> 0));
    }
}
