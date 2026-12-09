package com.travelfootsteps.route;

import org.springframework.boot.context.properties.ConfigurationProperties;

import java.util.Map;

// application.yml의 osrm 섹션. baseUrls는 국가 ISO 코드(KR, JP)별 OSRM 인스턴스 주소다 —
// 국가마다 다른 OSM extract를 올린 별도 인스턴스를 쓰기 때문이다(osrm/ 디렉터리 참고).
// 주소가 비어 있으면 그 국가는 지원하지 않는 것으로 취급한다.
// carBaseUrls는 같은 나라의 차도(car 프로필) 인스턴스 주소다. 탈것 구간을 노선으로 잇지 못했을 때 차도로 잇는 데만
// 쓴다(설계 2026-12-09 4-4). 비어 있으면 그 단계를 건너뛴다.
// @ConfigurationProperties(prefix = "osrm"): 스프링 부트가 시작할 때 yml의 osrm.* 값을 이 record의 생성자 인자로
// 넣어 빈을 만든다(car-base-urls → carBaseUrls처럼 하이픈 이름을 낙타 표기로 맞춰 준다).
@ConfigurationProperties(prefix = "osrm")
public record OsrmProperties(String profile, Map<String, String> baseUrls, Map<String, String> carBaseUrls) {

    public String baseUrl(String country) {
        return url(baseUrls, country);
    }

    public String carBaseUrl(String country) {
        return url(carBaseUrls, country);
    }

    private static String url(Map<String, String> urls, String country) {
        if (urls == null || country == null) return "";
        String url = urls.getOrDefault(country, "");
        return url == null ? "" : url.replaceAll("/+$", "");
    }
}
