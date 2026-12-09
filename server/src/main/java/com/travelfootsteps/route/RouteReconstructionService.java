package com.travelfootsteps.route;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;

/**
 * 드문 측위 점과 머문 곳으로 하루 경로를 복원한다(설계 2026-11-07 6장, 모듈 C-2).
 *
 * <p>@Service: 스프링이 시작할 때 이 클래스의 객체를 하나 만들어(빈) 컨테이너에 넣고, 필요한 곳(ReconstructController)에
 * 넣어 준다. 생성자가 하나뿐이면 스프링이 그 생성자의 파라미터(OsrmClient)에 맞는 빈을 찾아 자동으로 넘긴다 —
 * 실행 중에는 HttpOsrmClient, test 프로필에서는 StubOsrmClient다. 방법별 Reconstructor는 이 서비스만 쓰는 보통
 * 객체라 빈으로 만들지 않고 여기서 직접 만든다. 그래서 테스트는 가짜 OsrmClient 하나로 서비스 전체를 만든다.
 *
 * <p>처리 순서(설계 6-2):
 * <ol>
 *   <li>정확도가 {@link #MAX_ACCURACY_M}보다 나쁜 측위 점은 버리고, 그 점의 걸음 수는 다음 남은 점에 더한다.</li>
 *   <li>머문 곳 시간 범위 안의 점을 그 머문 곳 중심 하나로 바꾼다.</li>
 *   <li>10분 이상의 공백(측위 실패·걸음 없는 이동)에서 자르고, 공백 양 끝은 /route로 이어 estimated로 표시한다.</li>
 *   <li>남은 구간을 도보·탈것으로 나눠 요청한 방법으로 잇는다. 실패한 조각은 직선 + fallback이다.</li>
 * </ol>
 *
 * <p>transit(앱 기본값, 설계 2026-12-09)은 탈것 구간을 OSM 노선에 붙인다. 이 방법에서만 탈것 구간을 넓힌다 — 두 탈것 점
 * 사이에 걷기 없이 낀 점(역 정차 still 등, 머문 곳은 제외)은 탈것으로 보고, 10분 넘는 공백도 1시간 미만이고 뒤 점이
 * 탈것이면 자르지 않는다(지하철에서 GPS가 오래 끊긴 경우). 다른 방법은 예전 그대로라 지난 연구 결과가 바뀌지 않는다.
 */
@Service
public class RouteReconstructionService {

    // 대상 국가는 KR 고정이다(설계 6-1). 해외 이동은 연구 범위 밖이다.
    static final String COUNTRY = "KR";
    static final long GAP_MS = 10 * 60 * 1000L;

    // transit이 탈것 앞 공백을 자르지 않고 이어 붙이는 상한(2026-12-09 결정). 밤새 폰이 꺼졌다가 아침 버스에서 첫 측위가
    // 잡히면 공백이 몇 시간이라 집에서 버스까지 탈것 선이 그려진다 — 그래서 1시간 이상 공백은 다른 방법처럼 자른다.
    static final long MAX_VEHICLE_GAP_MS = 60 * 60 * 1000L;

    // 머문 곳 중심은 건물 안일 때가 많아 도로에서 수십 m 떨어져 있다. 정확도를 비워 두면 osrm_match_radius가 최소
    // 반경(5m)으로 보내 OSRM이 그 점을 버리고, 경로가 머문 곳에서 시작·끝나지 않는다. 그래서 반경 상한(50m)을 준다
    // (hmm_steps에서는 방사 확률이 넓어져 가장 가까운 도로에 덜 끌린다).
    static final double STAY_CENTER_ACCURACY_M = 50.0;

    // 측위 정확도(m)가 이 값보다 나쁜 점은 복원 전에 버린다(앱의 오차 예산 E와 같은 50m). 폰이 SIM·인터넷 없이 네트워크
    // 위치로 잰 점은 정확도가 49~68m로 보고되는데 실제로는 1.2~1.5km 어긋나, 경로를 튀게 하고 매칭 입력을 망친다.
    // 이 요청을 받는 서버에서 한 번 거르면 앱과 연구 분석이 같은 규칙을 쓴다. 정확도를 모르는(null) 점은 버리지 않는다.
    // static final 상수는 스프링과 무관한 자바 문법이다. 이름을 붙여 두면 테스트와 문서가 같은 숫자를 가리킬 수 있다.
    static final double MAX_ACCURACY_M = 50.0;

    // 앞 구간의 끝과 다음 구간의 시작이 이 거리(m) 안이면 같은 점으로 본다(좌표 반올림 오차는 잇지 않는다).
    static final double CONNECT_TOLERANCE_M = 0.5;

    private final OsrmClient osrmClient;
    private final Map<ReconstructMethod, Reconstructor> reconstructors = new EnumMap<>(ReconstructMethod.class);

    /** 노선 데이터 없이 만든다(테스트용). transit의 탈것 구간은 차도 → 직선으로만 잇는다. */
    public RouteReconstructionService(OsrmClient osrmClient) {
        this(osrmClient, TransitRouteLookup.NONE);
    }

    // @Autowired: 생성자가 둘이라 스프링에게 빈을 만들 때 이 생성자를 쓰라고 알린다. transitLookup에는
    // JpaTransitRouteLookup 빈(transit_route 표 조회)이 들어온다.
    @Autowired
    public RouteReconstructionService(OsrmClient osrmClient, TransitRouteLookup transitLookup) {
        this.osrmClient = osrmClient;
        reconstructors.put(ReconstructMethod.STRAIGHT, new StraightReconstructor());
        reconstructors.put(ReconstructMethod.NEAREST, new NearestReconstructor(osrmClient));
        reconstructors.put(ReconstructMethod.OSRM_MATCH, new OsrmMatchReconstructor(osrmClient, false));
        reconstructors.put(ReconstructMethod.OSRM_MATCH_RADIUS, new OsrmMatchReconstructor(osrmClient, true));
        reconstructors.put(ReconstructMethod.HMM_STEPS, new HmmStepsReconstructor(osrmClient));
        reconstructors.put(ReconstructMethod.TRANSIT,
                new TransitReconstructor(new TransitMatcher(transitLookup), osrmClient));
    }

    public ReconstructResponse reconstruct(ReconstructRequest request) {
        ReconstructMethod method = request.method() != null ? request.method() : ReconstructMethod.TRANSIT;
        HmmOptions options = HmmOptions.orDefaults(request.hmm());
        List<Waypoint> waypoints = waypoints(request.points(), request.stays() != null ? request.stays() : List.of());

        List<RouteSegment> segments = new ArrayList<>();
        if (waypoints.size() == 1) {
            // 점 하나뿐인 날도 어디 있었는지는 보여 줄 수 있게 좌표 하나짜리 구간으로 돌려준다.
            segments.add(new RouteSegment(SegmentKind.WALK, List.of(waypoints.get(0).point()), false));
            return new ReconstructResponse(method, segments);
        }

        GeoPoint previousEnd = null;
        for (List<Waypoint> run : splitAtGaps(waypoints, method == ReconstructMethod.TRANSIT)) {
            List<RouteSegment> runSegments = reconstructRun(method, run, options);
            GeoPoint start = runSegments.isEmpty() ? run.get(0).point() : runSegments.get(0).coords().get(0);
            if (previousEnd != null) segments.add(estimated(previousEnd, start));
            segments.addAll(runSegments);
            previousEnd = runSegments.isEmpty() ? run.get(run.size() - 1).point() : lastCoord(runSegments);
        }
        return new ReconstructResponse(method, connect(segments));
    }

    /**
     * 구간이 서로 이어지게 다듬는다. 구간마다 따로 복원하므로 같은 측위 점을 한 구간은 도로 위 A로, 다음 구간은 B로
     * 붙일 수 있다(예: 걸음 근거로 고른 후보가 구간마다 다르다). 그러면 지도에 두 점 사이가 끊긴 채 그려진다.
     * 앞 구간의 끝과 다음 구간의 시작이 {@link #CONNECT_TOLERANCE_M} 넘게 벌어져 있으면 앞 구간의 끝 좌표를
     * 다음 구간 맨 앞에 붙여 이어 준다. 구간의 종류와 fallback 표시는 바꾸지 않는다(앞 구간에 이어지는 선만 늘어난다).
     */
    private static List<RouteSegment> connect(List<RouteSegment> segments) {
        List<RouteSegment> out = new ArrayList<>();
        for (RouteSegment segment : segments) {
            if (!out.isEmpty() && !segment.coords().isEmpty()) {
                GeoPoint previousEnd = lastCoord(out);
                if (GeoMath.haversine(previousEnd, segment.coords().get(0)) > CONNECT_TOLERANCE_M) {
                    List<GeoPoint> coords = new ArrayList<>(segment.coords().size() + 1);
                    coords.add(previousEnd);
                    coords.addAll(segment.coords());
                    segment = new RouteSegment(segment.kind(), coords, segment.fallback(), segment.transit());
                }
            }
            out.add(segment);
        }
        return out;
    }

    /**
     * 0단계: 정확도가 {@link #MAX_ACCURACY_M}보다 나쁜 점을 버리고 시각순으로 돌려준다.
     * 버린 점의 '직전 이후 걸음 수'는 다음에 남는 점의 걸음 수에 더해, hmm_steps가 걸은 거리를 제대로 보게 한다.
     * 뒤따르는 남은 점이 없으면 그 걸음은 그냥 사라진다. 걸음 수를 모르는(null) 점끼리만 이어지면 null로 둔다.
     */
    static List<TrackPoint> dropLowAccuracy(List<TrackPoint> points) {
        List<TrackPoint> kept = new ArrayList<>(points.size());
        int carried = 0;
        for (TrackPoint p : points.stream().sorted(Comparator.comparing(TrackPoint::t)).toList()) {
            if (p.accuracy() != null && p.accuracy() > MAX_ACCURACY_M) {
                if (p.stepsSincePrev() != null) carried += p.stepsSincePrev();
                continue;
            }
            if (carried > 0) {
                int steps = (p.stepsSincePrev() != null ? p.stepsSincePrev() : 0) + carried;
                p = new TrackPoint(p.t(), p.lat(), p.lng(), p.accuracy(), steps, p.state());
                carried = 0;
            }
            kept.add(p);
        }
        return kept;
    }

    /** 1단계: 점을 시각순으로 놓고, 머문 곳 범위 안의 점은 빼고 머문 곳마다 중심 하나를 넣는다. */
    static List<Waypoint> waypoints(List<TrackPoint> allPoints, List<StayInput> stays) {
        List<TrackPoint> points = dropLowAccuracy(allPoints);
        List<StayInput> sortedStays = stays.stream().sorted(Comparator.comparing(StayInput::arrive)).toList();
        // 머문 곳에 처음 든 점. 머문 곳 중심이 그 점의 '직전 이후 걸음 수'와 상태를 이어받는다(걸어 들어온 몫).
        TrackPoint[] firstInside = new TrackPoint[sortedStays.size()];

        List<Waypoint> out = new ArrayList<>();
        for (TrackPoint p : points) {
            int stay = stayContaining(sortedStays, p.t());
            if (stay < 0) {
                out.add(new Waypoint(p.t(), p.t(), new GeoPoint(p.lat(), p.lng()),
                        p.accuracy(), p.stepsSincePrev(), p.state()));
            } else if (firstInside[stay] == null) {
                firstInside[stay] = p;
            }
        }
        for (int k = 0; k < sortedStays.size(); k++) {
            StayInput s = sortedStays.get(k);
            TrackPoint first = firstInside[k];
            out.add(new Waypoint(s.arrive(), s.leave(), new GeoPoint(s.lat(), s.lng()), STAY_CENTER_ACCURACY_M,
                    first == null ? null : first.stepsSincePrev(), first == null ? null : first.state()));
        }
        // List.sort는 안정 정렬이라 시각이 같으면 넣은 순서(측위 점, 머문 곳)를 지킨다.
        out.sort(Comparator.comparingLong(Waypoint::startT));
        return out;
    }

    private static int stayContaining(List<StayInput> stays, long t) {
        for (int k = 0; k < stays.size(); k++) {
            if (stays.get(k).arrive() <= t && t <= stays.get(k).leave()) return k;
        }
        return -1;
    }

    /** 2단계: 앞 점이 끝난 뒤 다음 점까지 10분 이상 비면 자른다. */
    static List<List<Waypoint>> splitAtGaps(List<Waypoint> waypoints) {
        return splitAtGaps(waypoints, false);
    }

    /**
     * keepVehicleGaps(transit)면 공백 뒤 첫 점이 탈것일 때는 자르지 않는다 — 지하철에서 GPS가 10분 넘게 끊겨도
     * 공백 앞 점(탑승 점)부터 탈것 구간 하나로 노선에 맞춘다(holdout 20261204-135842: 탑승 직후 10분 공백).
     * 다만 공백이 1시간(MAX_VEHICLE_GAP_MS) 이상이면 다른 방법처럼 자른다 — 밤새 폰이 꺼졌다가 아침 탈것에서 첫 측위가
     * 잡히는 경우에 집에서 탈것까지 선을 긋지 않기 위해서다.
     */
    static List<List<Waypoint>> splitAtGaps(List<Waypoint> waypoints, boolean keepVehicleGaps) {
        List<List<Waypoint>> runs = new ArrayList<>();
        List<Waypoint> current = new ArrayList<>();
        for (Waypoint w : waypoints) {
            long gapMs = current.isEmpty() ? 0 : w.startT() - current.get(current.size() - 1).endT();
            boolean gap = !current.isEmpty() && gapMs >= GAP_MS;
            boolean keep = keepVehicleGaps && w.isVehicle() && gapMs < MAX_VEHICLE_GAP_MS;
            if (gap && !keep) {
                runs.add(current);
                current = new ArrayList<>();
            }
            current.add(w);
        }
        if (!current.isEmpty()) runs.add(current);
        return runs;
    }

    /** 3단계: 한 덩어리를 도보·탈것으로 나눠 잇는다. 점 사이의 종류는 도착하는 점의 상태로 정한다. */
    private List<RouteSegment> reconstructRun(ReconstructMethod method, List<Waypoint> run, HmmOptions options) {
        List<SegmentKind> kinds = kinds(run, method == ReconstructMethod.TRANSIT);
        List<RouteSegment> out = new ArrayList<>();
        int from = 0;
        while (from < run.size() - 1) {
            SegmentKind kind = kinds.get(from + 1);
            int to = from + 1;
            while (to + 1 < run.size() && kinds.get(to + 1) == kind) to++;
            Reconstructor reconstructor = reconstructors.get(methodFor(method, kind));
            for (Reconstructor.Piece piece : reconstructor.reconstruct(COUNTRY, run.subList(from, to + 1), options)) {
                out.add(new RouteSegment(kind, piece.coords(), piece.fallback(), piece.transit()));
            }
            from = to;
        }
        return out;
    }

    /**
     * 점마다의 종류(그 점에 도착하는 구간의 종류). 상태가 vehicle이면 탈것, 아니면 도보다.
     * bridgeStill(transit)이면 두 탈것 점 사이에 walking 없이 낀 점(still·unknown·otherMotion·상태 없음)도 탈것으로 본다 —
     * 열차가 역에 선 동안 찍힌 still이 탈것 구간을 둘로 쪼개지 않게 한다(holdout 20261204-090454). 첫 탈것 점 앞과
     * 마지막 탈것 점 뒤의 still(정류장에서 기다림, 내린 뒤)은 그대로 도보다.
     * 머문 곳 중심(endT > startT)은 경계다 — 바꾸지 않고 이어 붙이기도 거기서 끊는다(walking과 같다). 중심의 정확도가
     * 50m라 transit이 중간 점으로 쓰지 않아, 탈것으로 바꾸면 노선이 머문 곳을 건너뛰고 앞뒤 탈것 점을 바로 잇기 때문이다.
     */
    static List<SegmentKind> kinds(List<Waypoint> run, boolean bridgeStill) {
        List<SegmentKind> out = new ArrayList<>(run.size());
        for (Waypoint w : run) out.add(kindOf(w));
        if (!bridgeStill) return out;
        int lastVehicle = -1;
        for (int i = 0; i < run.size(); i++) {
            Waypoint w = run.get(i);
            if (w.endT() > w.startT()) {
                lastVehicle = -1;
            } else if (w.isVehicle()) {
                if (lastVehicle >= 0) {
                    for (int k = lastVehicle + 1; k < i; k++) out.set(k, SegmentKind.VEHICLE);
                }
                lastVehicle = i;
            } else if ("walking".equals(w.state())) {
                lastVehicle = -1;
            }
        }
        return out;
    }

    /**
     * 구간 종류에 실제로 쓸 방법. hybrid·transit만 종류에 따라 갈리고(걷기는 둘 다 straight, 탈것은 hmm_steps·transit),
     * 나머지는 요청한 방법 그대로다. 두 규칙 모두 reconstructors 맵의 Reconstructor를 구간마다 골라 쓸 뿐이다.
     */
    private static ReconstructMethod methodFor(ReconstructMethod method, SegmentKind kind) {
        if (method == ReconstructMethod.HYBRID) {
            return kind == SegmentKind.VEHICLE ? ReconstructMethod.HMM_STEPS : ReconstructMethod.STRAIGHT;
        }
        if (method == ReconstructMethod.TRANSIT) {
            return kind == SegmentKind.VEHICLE ? ReconstructMethod.TRANSIT : ReconstructMethod.STRAIGHT;
        }
        return method;
    }

    private static SegmentKind kindOf(Waypoint w) {
        return w.isVehicle() ? SegmentKind.VEHICLE : SegmentKind.WALK;
    }

    private RouteSegment estimated(GeoPoint from, GeoPoint to) {
        List<GeoPoint> route = osrmClient.route(COUNTRY, from, to);
        return route.isEmpty()
                ? new RouteSegment(SegmentKind.ESTIMATED, List.of(from, to), true)
                : new RouteSegment(SegmentKind.ESTIMATED, route, false);
    }

    private static GeoPoint lastCoord(List<RouteSegment> segments) {
        List<GeoPoint> coords = segments.get(segments.size() - 1).coords();
        return coords.get(coords.size() - 1);
    }
}
