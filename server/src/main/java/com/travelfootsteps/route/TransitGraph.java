package com.travelfootsteps.route;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.PriorityQueue;

// 노선 하나(OSM relation)의 선로·도로 way를 이은 무방향 그래프(설계 2026-12-09 4-3). 스프링 빈이 아니라
// TransitMatcher가 노선마다 만들어 쓰고 버리는 보통 자바 객체다.
// 좌표를 소수 6자리(약 10cm)로 반올림해 같은 점을 한 노드로 본다 — OSM에서 이웃한 way는 끝 노드를 같이 쓰므로
// 이렇게 이어진다. 간선 길이는 하버사인 거리(m)다. 일방(방향)은 보지 않는다(설계 범위 밖).
final class TransitGraph {

    /** 어떤 점에서 가장 가까운 노드와 그 거리(m). */
    record Nearest(int node, double distanceM) {
    }

    private record Edge(int to, double lengthM) {
    }

    private record Visit(int node, double distanceM) {
    }

    private final List<GeoPoint> nodes = new ArrayList<>();
    private final List<List<Edge>> edges = new ArrayList<>();
    private final Map<Long, Integer> index = new HashMap<>();

    TransitGraph(List<List<GeoPoint>> ways) {
        for (List<GeoPoint> way : ways) {
            int prev = -1;
            for (GeoPoint p : way) {
                int node = nodeOf(p);
                if (prev >= 0 && prev != node) {
                    double length = GeoMath.haversine(nodes.get(prev), nodes.get(node));
                    edges.get(prev).add(new Edge(node, length));
                    edges.get(node).add(new Edge(prev, length));
                }
                prev = node;
            }
        }
    }

    int size() {
        return nodes.size();
    }

    GeoPoint point(int node) {
        return nodes.get(node);
    }

    /** p에서 가장 가까운 노드. 노드가 없으면 빈 값. */
    Optional<Nearest> nearest(GeoPoint p) {
        Nearest best = null;
        for (int i = 0; i < nodes.size(); i++) {
            double d = GeoMath.haversine(p, nodes.get(i));
            if (best == null || d < best.distanceM()) best = new Nearest(i, d);
        }
        return Optional.ofNullable(best);
    }

    /** from에서 to까지 가장 짧은 경로의 노드 좌표(양 끝 포함, 다익스트라). 이어지지 않으면 빈 값. */
    Optional<List<GeoPoint>> shortestPath(int from, int to) {
        double[] dist = new double[nodes.size()];
        int[] prev = new int[nodes.size()];
        Arrays.fill(dist, Double.POSITIVE_INFINITY);
        Arrays.fill(prev, -1);
        dist[from] = 0;
        PriorityQueue<Visit> queue = new PriorityQueue<>(Comparator.comparingDouble(Visit::distanceM));
        queue.add(new Visit(from, 0));
        while (!queue.isEmpty()) {
            Visit v = queue.poll();
            if (v.distanceM() > dist[v.node()]) continue;   // 더 짧은 길로 이미 다녀간 노드
            if (v.node() == to) break;
            for (Edge e : edges.get(v.node())) {
                double d = v.distanceM() + e.lengthM();
                if (d < dist[e.to()]) {
                    dist[e.to()] = d;
                    prev[e.to()] = v.node();
                    queue.add(new Visit(e.to(), d));
                }
            }
        }
        if (Double.isInfinite(dist[to])) return Optional.empty();
        List<GeoPoint> path = new ArrayList<>();
        for (int n = to; n != -1; n = prev[n]) path.add(nodes.get(n));
        Collections.reverse(path);
        return Optional.of(path);
    }

    private int nodeOf(GeoPoint p) {
        // 위도·경도를 1e6배 해 반올림한 두 정수를 long 하나로 묶는다(경도 정수는 ±1.8억이라 10억 칸 안에 들어간다).
        long key = Math.round(p.lat() * 1e6) * 1_000_000_000L + Math.round(p.lng() * 1e6);
        Integer found = index.get(key);
        if (found != null) return found;
        int node = nodes.size();
        nodes.add(p);
        edges.add(new ArrayList<>());
        index.put(key, node);
        return node;
    }
}
