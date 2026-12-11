# API 명세서 — 해외여행 발걸음 서버 (Plan A)

> 이 문서는 `server/` 코드(컨트롤러/DTO)를 직접 읽어서 작성했다. 실제 구현과 항상 일치해야 하며, 엔드포인트를 바꾸면 이 문서도 같은 PR에서 함께 갱신한다.
>
> Base URL: 로컬 개발 `http://localhost:8080` (배포 URL 미정 — 아직 배포 전)

## 인증

`/api/health`를 제외한 모든 `/api/**` 엔드포인트는 Firebase ID 토큰이 필요하다.

```
Authorization: Bearer <Firebase ID Token>
```

- 헤더가 없거나 토큰이 유효하지 않으면 **401 Unauthorized**를 응답한다.
- 정의되지 않은 경로는 전부 **403 Forbidden**(`denyAll`)이다.
- 인증된 사용자의 식별자(Firebase `uid`)는 서버가 토큰에서 직접 꺼내 쓴다 — 클라이언트가 별도로 `uid`를 바디/쿼리에 실어 보낼 필요도, 방법도 없다.

## 공통 에러 응답

Spring Boot 기본 에러 바디 형식을 그대로 쓴다:

```json
{
  "timestamp": "2026-09-13T12:00:00.000+00:00",
  "status": 404,
  "error": "Not Found",
  "path": "/api/trips/999"
}
```

| 상태 코드 | 의미 |
|---|---|
| 400 | 요청 값 검증 실패(필수 필드 누락, 형식 오류, 알 수 없는 국가 코드 등) |
| 401 | 인증 토큰 없음/무효 |
| 404 | 리소스 없음, 또는 **다른 사용자 소유의 리소스**(소유권 없으면 403이 아니라 404로 감춘다) |
| 500 | 서버 내부 오류 |

---

## 1. Health

### `GET /api/health`
인증 불필요. 배포/모니터링용 헬스체크.

**응답 200**
```json
{ "status": "UP" }
```

---

## 2. 국가 정보 (Country)

### `GET /api/countries`
여행 목적지 국가 목록(한글 이름 오름차순). 국내 여행용 본국 행(`KR`, V17)은 넣지 않는다 — 앱이 '대한민국(국내 여행)'을 스스로 맨 위에 붙인다(R7).

**응답 200**
```json
[
  { "isoAlpha2": "VN", "nameKo": "베트남", "nameEn": "Vietnam", "continent": "ASIA", "tier": "A" }
]
```

### `GET /api/countries/{iso2}`
국가 상세 정보(플러그 타입, 전압, 통화 등).

**응답 200**
```json
{
  "isoAlpha2": "VN", "isoAlpha3": "VNM", "nameKo": "베트남", "nameEn": "Vietnam",
  "continent": "ASIA", "tier": "A",
  "plugTypes": "A,C", "voltageV": 220, "frequencyHz": 50,
  "currencyCode": "VND", "cardAcceptance": "MEDIUM", "powerBankWhLimit": 160
}
```
**404** — 존재하지 않는 `iso2`.

### `GET /api/countries/{iso2}/checklist`
이 국가에 적용되는 **공통 준비물 템플릿**(읽기 전용, 사용자별 체크 상태 없음). 여행 생성 전 미리보기용.

**응답 200**
```json
[
  { "id": 1, "category": "서류", "title": "여권", "description": "유효기간 6개월 이상", "priority": 1 }
]
```
> 실제로 사용자가 체크하는 화면은 여행 생성 후 `GET/POST /api/trips/{id}/checklist`를 쓴다 (아래 5절).

---

## 3. 여행경보 / 재외공관

### `GET /api/countries/{iso2}/alerts`
외교부 여행경보 목록(최신순). 배치가 미리 채운 캐시를 읽기만 한다.

**응답 200**
```json
[
  { "id": 1, "level": 2, "region": "전 지역", "title": "베트남 여행경보 2단계", "issuedAt": "2026-09-01T00:00:00+09:00" }
]
```
`level`: 1~4단계, 파싱 실패 시 **0**(UNKNOWN — "안전"으로 절대 낙관 처리하지 않는다).

**404** — 존재하지 않는 `iso2`.

### `GET /api/countries/{iso2}/embassies`
재외공관 목록.

**응답 200**
```json
[
  {
    "id": 1, "type": "대사관", "name": "주베트남 대한민국 대사관",
    "lat": 21.0, "lng": 105.8, "phone": "+84-24-...", "emergencyPhone": "+84-90-...",
    "address": "..."
  }
]
```
**404** — 존재하지 않는 `iso2`.

---

## 4. 환율

### `GET /api/exchange-rates/{currencyCode}`
한국수출입은행 고시환율 캐시 조회(일 1회 배치 갱신). `currencyCode`는 대소문자 무관(대문자로 정규화).

**응답 200**
```json
{ "currencyCode": "VND", "krwRate": 0.0546, "baseDate": "2026-09-13" }
```
**404** — 캐시에 없는 통화 코드.

---

## 5. 여행 계획 (Trip) — 비자 판정 + 역산 일정 + 준비물

> **설계 핵심: 스냅샷 + 명시적 새로고침.** `POST`가 비자 판정을 **한 번만** 계산해서 `trip`에 그대로 저장한다. 이후 `GET`은 그 저장된 값만 읽고, 원본 데이터(`visa_requirement`)가 바뀌어도 절대 재계산하지 않는다 — 대신 `judgementStale`로 "기준이 바뀌었다"는 사실만 알려주고, 실제 재계산은 사용자가 `POST /refresh`로 명시적으로 동의할 때만 일어난다. 이미 확정된 여행 일정과 로컬 알람이 조용히 어긋나는 것을 막기 위한 설계다.

### `POST /api/trips`
여행을 생성하고, 비자 판정 + 역산 준비 일정 + 준비물 체크리스트(스냅샷)를 한 번에 만든다.

`countryIso2`가 `KR`(대소문자 무관)이면 **국내 여행**이다(R7): 비자 판정을 건너뛰고 `verdict: "DOMESTIC"`으로 저장하며, 준비 일정과 체크리스트를 만들지 않는다. 앱은 이 여행의 발걸음만 기록한다.

**요청**
```json
{
  "countryIso2": "VN",
  "departDate": "2026-12-20",
  "returnDate": "2026-12-25",
  "passportExpiry": "2027-06-01"
}
```
| 필드 | 검증 |
|---|---|
| `countryIso2` | 필수 |
| `departDate`, `returnDate` | 필수, `returnDate`는 `departDate`보다 앞설 수 없음(위반 시 400) |
| `passportExpiry` | 해외 여행은 필수(없으면 400). 국내 여행(`KR`)은 빼도 되고, 보내도 저장하지 않는다(응답은 `null`) |

**응답 200** — 아래 "TripResponse" 참고.
**404** — 존재하지 않는 국가.
**400** — 필수 필드 누락(해외 여행의 `passportExpiry` 포함) / `returnDate < departDate`.

### `GET /api/trips/{id}`
저장된 스냅샷 그대로 조회.

**응답 200 (TripResponse 공통 형태 — POST/GET/refresh 동일)**
```json
{
  "id": 1,
  "countryIso2": "VN",
  "countryNameKo": "베트남",
  "departDate": "2026-12-20",
  "returnDate": "2026-12-25",
  "passportExpiry": "2027-06-01",
  "visaResult": {
    "verdict": "VISA_FREE_OK",
    "stayDays": 5,
    "visaFreeDays": 45,
    "passportOk": true,
    "passportValidityMonths": null,
    "passportShortfallDays": null
  },
  "tasks": [
    { "id": 1, "title": "여권 유효기간 확인", "dueDate": "2026-12-13", "done": false }
  ],
  "judgementStale": false
}
```

`verdict` 값 (5가지, **문자열 그대로 클라이언트-바인딩 고정값** — 임의 변경 금지):
| 값 | 의미 |
|---|---|
| `VISA_FREE_OK` | 무비자 체류일 이내 |
| `VISA_FREE_EXCEEDED` | 무비자지만 체류일 초과 → 비자 필요 |
| `VISA_REQUIRED` | 원래부터 비자 필요 |
| `UNVERIFIED` | 데이터 미수집/파싱 실패 — 영사관 확인 필요 (절대 "무비자 OK"로 낙관 처리하지 않음) |
| `DOMESTIC` | 국내 여행(대한민국) — 판정하지 않는다. `passportOk: true`, 허용 일수·여권 요건은 `null`, 준비 일정 없음, `judgementStale`은 언제나 `false` (R7) |

`judgementStale: true`이면 여행 생성 이후 원본 비자 요건 데이터가 바뀌었다는 뜻 — 화면에서 "최신 정보로 새로고침하시겠어요?" 안내에 사용.

**404** — 존재하지 않거나 **다른 사용자 소유**의 여행(구분 없이 404).

### `POST /api/trips/{id}/refresh`
사용자가 명시적으로 동의했을 때만 호출. 판정을 다시 계산해 스냅샷을 덮어쓰고, 기존 준비 일정을 전부 지운 뒤 새로 만든다. 국내 여행(`DOMESTIC`)은 아무것도 바꾸지 않고 지금 값을 그대로 돌려준다.

> ⚠️ 이미 완료 체크한 준비 일정(`tasks[].done`)은 새로고침 시 초기화된다 — 앱에서 확인 다이얼로그로 미리 안내할 것.

**응답 200** — TripResponse (위와 동일 형태).
**404** — 존재하지 않거나 다른 사용자 소유.

### `POST /api/trips/{id}/tasks/{taskId}/done`
역산 준비 일정 항목 하나를 완료 처리한다. 되돌리려면 아래 `DELETE`를 쓴다.

**응답 200**
```json
{ "id": 1, "title": "여권 유효기간 확인", "dueDate": "2026-12-13", "done": true }
```
**404** — 여행 없음/소유권 없음, 또는 해당 여행에 그 taskId가 없음.

### `DELETE /api/trips/{id}/tasks/{taskId}/done`
완료를 취소한다(잘못 눌렀을 때). 이미 완료가 아니어도 오류 없이 같은 응답을 준다(멱등).

**응답 200**
```json
{ "id": 1, "title": "여권 유효기간 확인", "dueDate": "2026-12-13", "done": false }
```
**404** — 여행 없음/소유권 없음, 또는 해당 여행에 그 taskId가 없음.

### `GET /api/trips/{id}/checklist`
이 여행 생성 시점에 스냅샷으로 복사된 준비물 체크리스트(우선순위순).

**응답 200**
```json
[
  { "id": 1, "category": "서류", "title": "여권", "description": "유효기간 6개월 이상", "priority": 1, "checked": false }
]
```
> 진행률(%)은 서버가 계산해 내려주지 않는다 — 클라이언트가 `checked` 개수를 세어 계산한다.

**404** — 여행 없음/소유권 없음.

### `POST /api/trips/{id}/checklist/{itemId}/check`
체크리스트 항목 하나를 체크/체크 해제(양방향, 요청 바디의 `checked` 값을 그대로 반영).

**요청**
```json
{ "checked": true }
```
`checked` 필드 누락 시 400.

**응답 200**
```json
{ "id": 1, "category": "서류", "title": "여권", "description": "유효기간 6개월 이상", "priority": 1, "checked": true }
```
**404** — 여행 없음/소유권 없음, 또는 해당 여행에 그 itemId가 없음.

---

## 6. 주변 정보 (Places 프록시)

### `GET /api/places/nearby`
Google Places API 프록시(서버가 키를 대신 들고 있어 앱에 키가 노출되지 않는다).

**쿼리 파라미터**
| 이름 | 필수 | 기본값 | 설명 |
|---|---|---|---|
| `lat` | ✓ | - | 위도 |
| `lng` | ✓ | - | 경도 |
| `radius` | - | 1000 | 반경(m) |
| `category` | ✓ | - | `TOURIST` \| `RESTAURANT` \| `PHARMACY` \| `ATM` |

**응답 200**
```json
[
  { "id": "p1", "name": "○○ 사원", "category": "TOURIST", "address": "...", "lat": 21.0, "lng": 105.8 }
]
```
**400** — `category`에 정의되지 않은 값.

---

## 7. 번역 (Translate 프록시)

### `POST /api/translate`
Google Cloud Translation API 프록시.

**요청**
```json
{ "text": "화장실이 어디예요?", "targetLanguage": "vi", "sourceLanguage": null }
```
`sourceLanguage`를 `null`로 보내면 서버(번역 엔진)가 자동 감지한다. `text`/`targetLanguage`는 필수.

**응답 200**
```json
{ "translatedText": "Nhà vệ sinh ở đâu?", "detectedSourceLanguage": "ko" }
```
**400** — `text`/`targetLanguage` 누락 또는 공백.
**502** — Google API 재시도(1회) 후에도 실패.

---

## 8. 발걸음 체크인 · 걸음수 동기화 (다기기 복원 지원)

클라이언트 로컬 drift DB에 쌓인 기록을 배치로 서버에 올리고(`POST`), 기기 변경/재설치 시 되찾아온다(`GET`).

### `POST /api/checkins`
체크인(방문 기록) 배치 업로드. 배열로 여러 건을 한 번에 보낸다.

**요청**
```json
[
  { "localId": 1, "lat": 10.8, "lng": 106.6, "countryIso": "VN",
    "recordedAt": "2026-12-20T09:00:00.000Z", "source": "AUTO" }
]
```
| 필드 | 검증 |
|---|---|
| `localId` | 클라이언트 로컬 PK(응답 매칭용, 서버는 저장 안 함) |
| `countryIso` | 필수 |
| `recordedAt` | 필수, ISO-8601 instant |
| `source` | 필수, `AUTO` \| `MANUAL` \| `IMPORT` |

**응답 200** — `localId` 순서 그대로, 서버가 부여한 id와 매핑:
```json
[ { "localId": 1, "serverId": "42" } ]
```
> **재전송해도 안전(멱등)**: 같은 사용자의 같은 `recordedAt`이면 새로 만들지 않고 기존 행을 그대로 반환한다.

**400** — 검증 실패 또는 알 수 없는 `countryIso`.

### `GET /api/checkins`
로그인한 사용자의 전체 체크인 복원 조회(페이지네이션 없음).

**응답 200**
```json
[
  { "id": 42, "lat": 10.8, "lng": 106.6, "countryIso": "VN",
    "recordedAt": "2026-12-20T09:00:00Z", "source": "AUTO" }
]
```

### `POST /api/daily-steps`
일별 걸음 수 배치 업로드.

**요청**
```json
[ { "localId": 1, "date": "2026-12-20", "countryIso": "VN", "stepCount": 8000 } ]
```
| 필드 | 검증 |
|---|---|
| `date` | 필수. **`yyyy-MM-dd` 순수 날짜 문자열만** — 시각/타임존 없음. 서버는 어떤 타임존 변환도 하지 않으므로, "사용자의 로컬 달력 날짜"를 정확히 클라이언트가 계산해서 보내야 한다(자정 근처 UTC instant를 그대로 보내면 하루 밀릴 수 있다). |
| `countryIso` | 필수 |
| `stepCount` | 0 이상 |

**응답 200** — checkins와 동일한 `{localId, serverId}` 매핑.
> **재전송하면 덮어씀(upsert)**: 같은 사용자·같은 날짜·같은 국가 조합이면 `stepCount`를 최신값으로 갱신한다(체크인과 반대 — 하루의 최종 걸음수를 반영해야 하므로).

**400** — 검증 실패 또는 알 수 없는 `countryIso`.

### `GET /api/daily-steps`
로그인한 사용자의 전체 일별 걸음 수 복원 조회(페이지네이션 없음).

**응답 200**
```json
[ { "id": 7, "date": "2026-12-20", "countryIso": "VN", "stepCount": 8000 } ]
```

---

## 9. 실시간 그룹 위치공유 (WebSocket / STOMP)

REST가 아니라 STOMP-over-WebSocket. 좌표는 **서버에 저장하지 않는다** — 같은 방을 구독 중인 클라이언트에게 즉시 중계만 한다.

### 연결
```
WS /ws
```
- SockJS 미사용, 순수 WebSocket.
- HTTP 핸드셰이크 자체는 인증 없이 통과하지만(`/ws/**`), **STOMP `CONNECT` 프레임의 네이티브 헤더**에 Firebase ID 토큰을 실어야 한다:
  ```
  Authorization: Bearer <Firebase ID Token>
  ```
  토큰이 없거나 무효하면 연결이 즉시 끊긴다. 이후 같은 세션의 모든 SEND/SUBSCRIBE는 이 시점에 고정된 사용자로 처리된다.

### 위치 전송
```
SEND /app/location
```
```json
{ "roomId": "12", "lat": 37.5, "lng": 127.0, "ts": 1700000000000 }
```
`roomId`는 **채팅방 id**(10절 `chat_room.id`)를 문자열로 보낸다. `ts`는 클라이언트 로컬 epoch millis. **`uid` 필드는 보내지 않는다** — 보내도 무시된다(서버가 CONNECT 시점의 인증된 사용자로만 채운다, 위조 불가).

보낸 사람이 그 방의 멤버가 아니거나 `roomId`가 숫자가 아니면 **조용히 버린다**(STOMP SEND에는 응답이 없고, 5초마다 오는 좌표라 하나를 버려도 영향이 없다).

### 위치 구독
```
SUBSCRIBE /topic/group/{roomId}/location
```
```json
{ "uid": "firebase-uid-abc", "lat": 37.5, "lng": 127.0, "ts": 1700000000000 }
```
`uid`는 발신자의 실제 인증된 uid(서버가 채움).

**그룹 멤버만 구독할 수 있다** (Plan D Task 2에서 추가). SUBSCRIBE 시점에 서버가 그 방의 멤버인지 확인하고, 아니면 ERROR 프레임을 보내고 연결을 끊는다. 채팅방 멤버 테이블이 생기기 전에는 "로그인 + roomId를 아는 사람"까지만 보장했는데, 그 잔여 리스크를 닫았다.

---

## 10. 채팅 (Plan D)

> **설계 핵심: 보내기는 REST, 받기는 STOMP.** 메시지 전송은 REST로 하고(응답으로 저장 성공과 메시지 id를 확실히 받는다), 실시간 수신은 9절과 같은 `/ws` 연결의 STOMP 구독으로 한다. 이 절은 Plan D Task 단위로 채워진다 — 현재 **Task 5(1:1 DM)**까지 반영.
>
> **권한 원칙**: 내가 멤버가 아닌 방에 대한 요청은 전부 **404**다(방이 없을 때와 구분하지 않음 — 방의 존재 여부를 흘리지 않는다).

### `PUT /api/me/profile`
내 프로필(채팅 화면에 표시할 이름·사진)을 올린다. 처음이면 만들고 있으면 덮어쓴다. 앱이 로그인할 때마다 Firebase 계정의 현재 값을 올린다.

**요청**
```json
{ "displayName": "성주", "photoUrl": "https://..." }
```
| 필드 | 검증 |
|---|---|
| `displayName` | 선택, 100자 이하 |
| `photoUrl` | 선택, 500자 이하 |

**응답 204** (바디 없음). 프로필을 한 번도 올리지 않은 사용자는 멤버 목록에서 `displayName`, `photoUrl`이 `null`로 나온다.

### `POST /api/rooms`
그룹 방을 만든다. 만든 사람이 첫 멤버가 되고, 6자리 초대 코드가 발급된다.

**요청**
```json
{ "name": "도쿄 여행" }
```
| 필드 | 검증 |
|---|---|
| `name` | 필수, 앞뒤 공백을 자른 뒤 1~50자 (공백만 있으면 400) |

**응답 201** — 아래 "RoomDetail" 참고.
**400** — 이름이 비었거나 50자 초과.

### `POST /api/rooms/join`
초대 코드로 방에 참여한다. **이미 멤버면 오류가 아니라 200**으로 그 방을 그대로 돌려준다(멤버 중복 없음).

**요청**
```json
{ "inviteCode": "ABC234" }
```
코드는 대소문자를 구분하지 않고 앞뒤 공백도 무시한다(`" abc234"` → `ABC234`).

**응답 200** — RoomDetail.
**404** — 없는 초대 코드.

### `POST /api/rooms/dm`
같은 그룹 멤버와 1:1 DM을 연다(Plan D Task 5). **이미 있으면 그 방을 그대로 돌려준다** — 누가 먼저 열든, 몇 번을 열든, 두 사람이 동시에 열든 같은 두 사람의 DM은 하나다. 앱은 "처음인지"를 따지지 않고 매번 이것을 부르면 된다.

**요청**
```json
{ "peerUid": "firebase-uid-b" }
```
| 필드 | 검증 |
|---|---|
| `peerUid` | 필수, 앞뒤 공백 제거 |

**응답 200** — RoomDetail. DM은 `type: "DM"`, `name`·`inviteCode`가 `null`이고(코드로 참여할 수 없다) 멤버는 두 사람뿐이다. 두 사람이 같은 순간에 들어가므로 멤버 순서는 정해져 있지 않다.
**400** — 자기 자신에게 열거나 `peerUid`가 비어 있음.
**404** — 같은 **그룹** 방에 함께 있지 않은 상대(없는 사용자 포함). 스펙 §6-④의 "낯선 사용자 연락 제외" 규칙이다. 이미 DM을 튼 사이라는 것만으로는 새 DM 권한이 생기지 않는다.

DM 방의 메시지·실시간 수신은 그룹과 똑같다(`/api/rooms/{id}/messages`, `/topic/rooms/{id}/messages`). 위치공유(9절)는 그룹 방 기능이라 앱이 DM에서는 열지 않는다.

### `GET /api/rooms`
내가 멤버인 방 목록, **최근 활동순**. 마지막 메시지가 최근인 방이 위로 오고, 메시지가 아직 없는 방은 만든 시각을 기준으로 한다(방금 만든 빈 방도 맨 위에 보인다).

**응답 200**
```json
[
  {
    "id": 12,
    "type": "GROUP",
    "name": "도쿄 여행",
    "inviteCode": "ABC234",
    "memberCount": 3,
    "lastMessagePreview": null,
    "lastMessageAt": null,
    "unreadCount": 0,
    "dmPeer": null
  }
]
```
| 필드 | 비고 |
|---|---|
| `lastMessagePreview`, `lastMessageAt` | 마지막 메시지(미리보기는 최대 100자). 메시지가 없는 방은 `null` |
| `unreadCount` | 내 읽음 위치보다 뒤의, **남이 보낸** 메시지 수(Task 7). 방이 몇 개든 서버는 쿼리 한 번으로 센다 |
| `dmPeer` | 그룹 방은 `null`. DM 방이면 상대(나 아닌 쪽) `{uid, displayName, photoUrl, lastReadMessageId}` — 앱은 DM을 이 이름·사진으로 표시한다. DM의 `name`·`inviteCode`는 `null` |

### `GET /api/rooms/{id}`
방 상세. 멤버는 **참여한 순서**(만든 사람이 맨 앞).

**응답 200 (RoomDetail 공통 형태 — 만들기·참여·상세 동일)**
```json
{
  "id": 12,
  "type": "GROUP",
  "name": "도쿄 여행",
  "inviteCode": "ABC234",
  "members": [
    { "uid": "firebase-uid-a", "displayName": "성주", "photoUrl": "https://...", "lastReadMessageId": null },
    { "uid": "firebase-uid-b", "displayName": null, "photoUrl": null, "lastReadMessageId": null }
  ]
}
```
**404** — 없는 방, 또는 내가 멤버가 아닌 방.

### `POST /api/rooms/{roomId}/messages`
텍스트 메시지를 보낸다. 저장이 끝나면(트랜잭션 커밋 후) 같은 내용이 `/topic/rooms/{roomId}/messages` 구독자에게 실시간으로 전달된다 — **보낸 사람 자신도 구독 중이면 받는다**. 앱은 REST 응답과 실시간 수신으로 같은 메시지를 두 번 받을 수 있으므로 `id`로 중복을 걸러야 한다.

**요청**
```json
{ "text": "지금 공항 도착!" }
```
| 필드 | 검증 |
|---|---|
| `text` | 필수, 앞뒤 공백을 자른 뒤 1~1000자 (공백만 있으면 400) |

**응답 201 (Message 공통 형태 — 보내기·목록·실시간 수신 동일)**
```json
{
  "id": 345,
  "roomId": 12,
  "senderUid": "firebase-uid-a",
  "type": "TEXT",
  "text": "지금 공항 도착!",
  "imageUrl": null,
  "createdAt": "2026-10-14T19:40:12.345+09:00"
}
```
`imageUrl`은 사진 메시지(`type: "IMAGE"`)의 내려받기 주소(아래 `GET .../images/{messageId}`, 서버 기준 상대 경로)이고, 글자 메시지는 `null`. 사진 메시지는 `text`가 `null`이다.
**400** — 빈 메시지 또는 1000자 초과. **404** — 없는 방 또는 멤버가 아닌 방.

### `POST /api/rooms/{roomId}/images`
사진을 보낸다(Plan D Task 6). `multipart/form-data`의 `file` 부분에 그림 바이트를 넣는다. 저장되면 글자 메시지와 똑같이 `/topic/rooms/{roomId}/messages`로 실시간 전달되고, 방 목록 미리보기는 `"사진"`이 된다.

| 검사 | 실패 시 |
|---|---|
| JPEG·PNG·WEBP만. **파일 앞부분 바이트(매직 넘버)로 판정**한다 — 파일 이름·`Content-Type`은 보지 않는다 | **415** |
| 5MB 이하 (요청 전체 6MB) | **413** |
| `file`이 없거나 빈 파일 | **400** |
| 방 멤버 | **404** |

**선택 필드 `clientId`** — 앱이 사진마다 정하는 업로드 id(영문·숫자·하이픈 64자 이하, 형식이 틀리면 400). 같은 사람이 같은 방에 같은 `clientId`로 다시 보내면 **새로 저장하지 않고 처음 메시지를 그대로 돌려준다**(실시간 전송도 다시 하지 않는다). 서버는 저장했는데 응답이 끊겨 앱이 [다시 시도]해도 사진이 두 장 올라가지 않게 하려는 것이다.

**응답 201** — Message (`type: "IMAGE"`, `imageUrl` 채워짐).

서버는 파일을 `chat.image-dir`(환경변수 `CHAT_IMAGE_DIR`, 기본 `./data/chat-images`)에 **서버가 만든 UUID 이름**으로 저장한다. 보낸 파일 이름은 쓰지 않는다. 앱은 고를 때 긴 변 1600px·품질 80으로 줄여 올린다. **배포 메모**: Nginx 기본 `client_max_body_size`가 1MB라 그대로면 413으로 막힌다 — 6m 이상으로 올린다.

### `GET /api/rooms/{roomId}/images/{messageId}`
사진 바이트를 내려받는다. 멤버만 받을 수 있어 **로그인 토큰이 필요하다**(앱은 API 클라이언트로 받아 그린다).

**응답 200** — 그림 바이트, `Content-Type: image/jpeg|png|webp`, `Cache-Control: max-age=86400, private`(이 기기에만 하루 보관, 공용 캐시 금지).
**404** — 멤버가 아님, 다른 방의 메시지 id, 사진이 아닌 메시지, 없는 메시지(내가 두 방 모두의 멤버여도 경로의 방과 메시지의 방이 다르면 404).

### `GET /api/rooms/{roomId}/messages?before={messageId}&size={n}`
메시지 목록, **최신순(id 내림차순)**. 페이지 번호 대신 **커서(`before`)** 방식이다.

| 파라미터 | 설명 |
|---|---|
| `before` | 선택. 없으면 가장 최근 메시지부터, 있으면 그 id보다 오래된 메시지부터 |
| `size` | 선택, 기본 30. 1~50 범위를 벗어나면 그 범위로 맞춘다(오류 아님) |

**사용 흐름**: 채팅방에 들어오면 `before` 없이 최근 30개 → 위로 스크롤하면 받은 것 중 **가장 작은 id**를 `before`로 넘겨 다음 30개. 빈 배열이 오면 더 이상 없다.

**응답 200** — `[Message, ...]` (위 형태). **404** — 없는 방 또는 멤버가 아닌 방.

### `POST /api/rooms/{roomId}/read`
이 방에서 어디까지 읽었는지 알린다(Plan D Task 7). 메시지마다 쓰지 않고 멤버 행의 `lastReadMessageId` 하나만 옮긴다. 앱은 채팅방이 화면에 보이는 동안 가장 최근 메시지 id를 보내되, 메시지가 잇따라 오면 마지막으로 온 뒤 1초 조용할 때 한 번만 보낸다.

**요청**
```json
{ "lastReadMessageId": 345 }
```
| 필드 | 검증 |
|---|---|
| `lastReadMessageId` | 필수, 1 이상, **그 방의 메시지 id** (다른 방·없는 메시지면 400) |

**응답 204**. 위치는 **앞으로만** 옮겨진다 — 지금 값보다 작거나 같으면 아무것도 바꾸지 않고 실시간 전달도 하지 않는다(늦게 도착한 옛 요청). 옮겨졌으면 커밋 뒤 `/topic/rooms/{roomId}/read`로 `{roomId, uid, lastReadMessageId}`를 보낸다.
**400** — 위 검증 실패. **404** — 멤버가 아닌 방.

**메시지마다 "안 읽은 사람 수"**: 앱이 계산한다 — 보낸 사람을 뺀 멤버 중 읽음 위치(`RoomDetail.members[].lastReadMessageId`와 실시간으로 받은 값 중 큰 쪽)가 그 메시지 id보다 작은 사람 수.

### 실시간 수신 (STOMP)
9절과 같은 `/ws` 연결을 그대로 쓴다(CONNECT 시 `Authorization: Bearer <ID Token>`).

```
SUBSCRIBE /topic/rooms/{roomId}/messages
```
바디는 위의 Message 형태와 같다.

**구독 권한**: 그 방의 멤버만 구독할 수 있다. 멤버가 아니거나 없는 방이면 서버가 ERROR 프레임을 보내고 **연결을 끊는다**. 구독 가능한 경로는 아래 세 가지뿐이고, 그 외 경로를 구독해도 같은 이유로 끊긴다.

| 경로 | 내용 |
|---|---|
| `/topic/rooms/{roomId}/messages` | 새 메시지 |
| `/topic/rooms/{roomId}/read` | 읽음 위치 갱신 `{roomId, uid, lastReadMessageId}` — 위치가 실제로 앞으로 옮겨졌을 때만 온다(아래 `POST .../read`) |
| `/topic/group/{roomId}/location` | 실시간 위치 (9절) |

**보내기 제한**: 클라이언트가 SEND할 수 있는 경로는 `/app/**`(예: `/app/location`)뿐이다. `/topic/**`에 직접 SEND하면 서버가 ERROR 프레임을 보내고 연결을 끊는다 — 브로커 토픽에 직접 쓰면 서버 검증 없이 구독자에게 배달되기 때문이다. 메시지는 반드시 REST로 보낸다.

**재연결 시 주의**: 연결이 끊긴 동안 온 메시지는 실시간으로 다시 오지 않는다. 재연결 후에는 REST 목록으로 마지막으로 받은 id 이후를 다시 받아 빈 구간을 메워야 한다.

---

## 11. Q 표 묶음 (발걸음 측위 점수표)

### GET /api/qtables/latest

서버 `qtable.dir`(환경변수 `QTABLE_DIR`, 기본 `./data/qtables`)의 `latest.json`을 그대로 내려준다(2026-12-11).
연구 PC가 `python -m analysis.qlearn --export ... --json-out <파일>`(또는 `dart run footstep_core:qtable_bundle export ...`)로 만든다.
사용법은 `docs/research/qtable-server-guide.md`.

- 200: `{"version": "...", "default": "<기본 표 이름>", "low": "<배터리 부족 표 이름>" 또는 null, "tables": {"<이름>": {"variant", "lam", "waitsS", "budgetsM"(무한대는 null), "actions", "extra", "retry"}}}`
- 404: 파일이 없거나 형식이 틀림(앱은 마지막으로 받은 표를 계속 쓴다)
- 인증: Firebase ID Token(다른 `/api/**`와 같음)

서버 학습(2단계, 2026-12-11)이 통과하면 이 파일이 새 묶음으로 바뀐다(아래).

### POST /api/qtables/sessions

정답 기록 세션 폴더 zip 하나를 올린다(multipart, 부분 이름 `file`, 최대 64MB). 서버는 `qtable.sessions-dir`(기본 `./data/qtables/sessions`)의 `<sessionId>/`에 푼다.

- 받는 파일: `meta.json`, `gps.csv`, `accel.csv`, `os_steps.csv`, `activity.csv`, `battery.csv`, `marks.csv`(zip 바로 아래 또는 폴더 하나 아래). 다른 파일은 버린다.
- 필수: `meta.json`(`mode`가 `groundTruth`, `sessionId`가 `yyyyMMdd-HHmmss-groundTruth`), `gps.csv`, `os_steps.csv`
- 201: `{"sessionId": "...", "created": true}` · 200: 이미 있던 세션(`created: false`, 다시 저장하지 않음)
- 400: `{"message": "<이유>"}` · 413: 64MB 초과

### GET /api/qtables/sessions

- 200: `{"sessionIds": ["20261120-090823-groundTruth", ...]}`(이름순)

### POST /api/qtables/train

올라온 세션으로 Q 표를 다시 배운다. 서버가 `qtable.train.workdir`(기본 `../research`)에서 `python -m analysis.server_train`을 돌린다. 약 4분 걸리며 한 번에 하나만 돈다.

- 202: 학습 상태(아래, `state: RUNNING`)
- 409: 이미 학습 중 · 503: 학습이 꺼져 있음(`QTABLE_TRAIN_PYTHON` 없음). 본문 `{"message": "..."}`

### GET /api/qtables/train

- 200: `{"state", "startedAt", "finishedAt", "version", "message", "report"}`
  - `state`: `IDLE`(서버 켠 뒤 학습 없음), `RUNNING`, `PUBLISHED`(새 표로 바꿈), `REJECTED`(지금 표보다 나빠 그대로 둠), `FAILED`
  - `report`: `train-report.json` 그대로 — `sessions`(쓴 세션), `skipped`(빠진 세션과 이유), `candidate`·`current`(`walkP95Median`, `fixesPerHour`), `accepted`, `reason`, `seconds`
- 상태는 서버 메모리에만 있어 서버를 다시 켜면 `IDLE`이다(보고서 파일은 남는다).

## 부록: 국가 코드/enum 참고

- `PlaceCategory`: `TOURIST`, `RESTAURANT`, `PHARMACY`, `ATM`
- `source`(체크인): `AUTO`, `MANUAL`, `IMPORT`
- `VisaVerdict`: `VISA_FREE_OK`, `VISA_FREE_EXCEEDED`, `VISA_REQUIRED`, `UNVERIFIED`, `DOMESTIC`(국내 여행, R7)
- `RoomType`(채팅방): `GROUP`, `DM`
- `MessageType`(채팅 메시지): `TEXT`, `IMAGE`
- 여행경보 `level`: 1~4 (실제 등급), 0 (파싱 실패/UNKNOWN)

## 미구현 / 알려진 제약

- 배포된 서버 URL 없음(로컬 개발 전용, 배포는 별도 작업 필요).
- 한국수출입은행 API 키(`KOREA_EXIM_API_KEY`) 미발급 — 환율 필드명 실 API 미검증(TODO 주석 있음).
- 환전 알림(FCM) 기능 없음 — 이번 범위 밖.
- 실시간 브로커가 서버 메모리 안에서 동작한다(인메모리 간이 브로커). 서버가 한 대일 때만 정상 동작하며, 여러 대로 늘리려면 외부 브로커(RabbitMQ 등)가 필요하다.
- 방에서 나가기·강퇴 기능이 없다(Plan D 제외 범위). 그래서 "구독 이후 멤버에서 빠진 사람"을 끊는 처리도 없다.
