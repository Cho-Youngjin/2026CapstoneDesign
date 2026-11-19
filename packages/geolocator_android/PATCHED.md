# 이 폴더는 geolocator_android 5.0.1+1을 고친 사본이다

pub.dev의 `geolocator_android` 5.0.1+1(MIT, Baseflow)을 그대로 복사하고 파일 하나만 고쳤다. 앱은
`app/pubspec.yaml`의 `dependency_overrides`로 이 사본을 쓴다. 예제·테스트 폴더는 뺐다.

## 고친 곳

`android/src/main/java/com/baseflow/geolocator/location/FusedLocationClient.java`

- 원본은 `startPositionUpdates`에서 위치 설정 확인(`checkLocationSettings`, 비동기)이 끝난 뒤에야 위치 요청을 등록한다.
  그 사이에 `stopPositionUpdates`가 먼저 오면(스트림을 듣자마자 몇 ms 안에 끊는 경우) 지울 요청이 아직 없어 아무 일도
  하지 않고, 확인이 끝나면 요청이 뒤늦게 등록된다. 그 요청을 지울 참조는 이미 버려져서 앱 프로세스가 죽을 때까지 남는다.
- 남은 요청은 앱이 백그라운드일 때는 위치 서비스가 10분 간격으로 눌러 두지만, 앱이 앞으로 오거나 포그라운드 서비스(기록
  서비스)가 켜지면 1초 고정밀 요청으로 되살아나 GPS를 계속 켠다.
- 고친 내용: `active` 플래그를 두고, 확인이 끝났을 때 이미 멈춘 클라이언트면 등록하지 않는다.

## 이 문제를 확인한 근거 (2026-11-19, Galaxy S23)

- `dumpsys batterystats` 기록: 정책 실행 배터리 회차(fixed_30s·activity_gated·step_budget) 동안 시스템 GPS가 처음부터
  끝까지 켜져 있었다(앱이 잰 GPS 켜짐은 회차의 20% 안팎).
- `dumpsys activity service ...GoogleLocationManagerService`: 기록하지 않는 동안에도 앱의 위치 요청 4개
  (1초·10m 3개, 5초·10m 1개)가 남아 있었고, 앱이 앞으로 오면 `@1s HIGH_ACCURACY`로 바뀌었다. 앱을 강제 종료하자 사라졌다.
- 새는 조건과 맞는 동작: activity_gated 회차에서 연속 측위를 수 ms 안에 켰다 끈 일이 11번, 앱 시작 때 탭 화면이 위치
  스트림을 열고 권한 확인 직후 다시 연다(`router.dart`의 `ref.invalidate(liveRouteProvider)`).

## 버전을 올릴 때

geolocator를 올리면 이 사본도 같은 버전으로 다시 복사하고 위 수정을 다시 적용한다. 업스트림이 같은 문제를 고쳤으면
`dependency_overrides`와 이 폴더를 지운다.
