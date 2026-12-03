"""복원 경로를 실제 지도(OSM 도로·Esri 위성) 위에 그리는 발표용 HTML과 Google Earth용 KML을 만든다(2026-12-01 교수님 피드백).

- 집 근처는 가린다: 집 중심에서 mask_m 안의 점은 모두 빼고, 선은 그 경계에서 끊는다. 학교는 가리지 않는다.
- 좌표가 그대로 들어간 파일이므로 저장소에 커밋하지 않는 폴더(docs/presentation/ 등)에 쓴다. 외부 LLM·서비스에 보내지 않는다.
  다만 HTML을 브라우저로 열면 지도 타일을 받으면서 보이는 지역이 타일 서버(OSM·Esri)에 드러난다.

사용(research/에서):
  python -m analysis.route_map --out ../docs/presentation/map --mask-m 300 \
      --layer "정답:truth:<세션>" --layer "Q 복원:recon:<복원 JSON>" --home-from <집 정지 세션> ...
"""
from __future__ import annotations

import argparse
import html
import json
import math
import re
from pathlib import Path

import pandas as pd

from .qlearn import haversine_m

# 구간 종류별 색(걷기·탈것·추정). 정답은 회색.
COLORS = {"walk": "#2563eb", "vehicle": "#dc2626", "estimated": "#9ca3af", "truth": "#111827", "fixes": "#f59e0b"}


def load_truth(session_dir: Path, max_acc: float = 20.0) -> list[list[tuple[float, float]]]:
    g = pd.read_csv(session_dir / "gps.csv")
    g = g[g.accuracy_m <= max_acc]
    return [list(zip(g.lat.astype(float), g.lng.astype(float)))]


def load_recon(path: Path) -> list[dict]:
    """서버 복원 응답 구간 [{kind, coords:[{lat,lng}]|[[lat,lng]], fallback}]을 (kind, 점 목록)으로."""
    segs = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for s in segs:
        pts = [(c["lat"], c["lng"]) if isinstance(c, dict) else (c[0], c[1]) for c in s["coords"]]
        out.append({"kind": str(s.get("kind", "walk")).lower(), "pts": pts})
    return out


def load_fixes(path: Path, max_acc: float = 50.0) -> list[tuple[float, float]]:
    f = pd.read_csv(path)
    f = f[f.accuracy_m <= max_acc]
    return list(zip(f.lat.astype(float), f.lng.astype(float)))


def home_center(session_dirs: list[Path]) -> tuple[float, float]:
    """집에서 밤새 켜 둔 정책 회차들의 측위 중앙값."""
    fx = pd.concat([pd.read_csv(d / "fixes.csv") for d in session_dirs])
    return float(fx.lat.median()), float(fx.lng.median())


def _xy(home, p) -> tuple[float, float]:
    """집 중심 기준 평면 좌표(m). 반경 수백 m 판정에만 쓴다."""
    k = math.cos(math.radians(home[0]))
    return (p[1] - home[1]) * 111_320.0 * k, (p[0] - home[0]) * 110_540.0


def _segment_hits(a, b, home, mask_m: float) -> bool:
    """두 점을 잇는 선분이 집 반경 안을 지나는가(두 끝이 모두 밖이어도 가운데가 지날 수 있다)."""
    ax, ay = _xy(home, a)
    bx, by = _xy(home, b)
    dx, dy = bx - ax, by - ay
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / n))
    return math.hypot(ax + t * dx, ay + t * dy) < mask_m


def mask_line(pts: list[tuple[float, float]], home, mask_m: float) -> list[list[tuple[float, float]]]:
    """집 반경 안 점을 빼고, 빠진 곳에서 선을 끊어 여러 조각으로 돌려준다. 두 끝이 밖이어도 반경 안을 지나는
    선분(드문 측위 사이 직선)은 그리지 않고 거기서 끊는다."""
    pieces, cur = [], []
    for p in pts:
        inside = home is not None and haversine_m(home[0], home[1], p[0], p[1]) < mask_m
        if inside or (home is not None and cur and _segment_hits(cur[-1], p, home, mask_m)):
            if len(cur) > 1:
                pieces.append(cur)
            cur = [] if inside else [p]
        else:
            cur.append(p)
    if len(cur) > 1:
        pieces.append(cur)
    return pieces


def build(layers: list[dict], home, mask_m: float, title: str) -> tuple[str, str]:
    """(HTML, KML) 문자열. layers: [{name, kind:'truth'|'recon'|'fixes', data}]"""
    feats = []   # (레이어 이름, 색, 굵기, 점선, 조각들, 점으로?)
    for lay in layers:
        if lay["kind"] == "truth":
            for line in lay["data"]:
                feats.append((lay["name"], COLORS["truth"], 3, "4 6", mask_line(line, home, mask_m), False))
        elif lay["kind"] == "recon":
            for s in lay["data"]:
                kind = s["kind"] if s["kind"] in COLORS else "walk"
                feats.append((lay["name"], COLORS[kind], 5, None, mask_line(s["pts"], home, mask_m), False))
        elif lay["kind"] == "fixes":
            pts = [p for p in lay["data"]
                   if home is None or haversine_m(home[0], home[1], p[0], p[1]) >= mask_m]
            feats.append((lay["name"], COLORS["fixes"], 4, None, [pts], True))
    return render(feats, mask_m, title)


def render(feats: list, mask_m: float, title: str) -> tuple[str, str]:
    """feats [(레이어 이름, 색, 굵기, 점선, 조각들, 점으로?)] → (HTML, KML)."""
    groups: dict[str, list] = {}
    for name, color, weight, dash, pieces, as_points in feats:
        groups.setdefault(name, []).append({"color": color, "weight": weight, "dash": dash, "points": as_points,
                                            "pieces": [[[round(a, 6), round(b, 6)] for a, b in pc] for pc in pieces]})
    data = json.dumps(groups, ensure_ascii=False)
    page = HTML_TEMPLATE.replace("__TITLE__", html.escape(title)).replace("__DATA__", data).replace(
        "__MASK__", str(int(mask_m)))

    # KML(Google Earth 3D 건물 위에 겹쳐 보기). 색은 aabbggrr.
    def kcolor(hexc: str) -> str:
        r, g, b = hexc[1:3], hexc[3:5], hexc[5:7]
        return f"ff{b}{g}{r}"
    pm = []
    for name, color, weight, dash, pieces, as_points in feats:
        for pc in pieces:
            if as_points:
                for a, b in pc:
                    pm.append(f"<Placemark><name>{html.escape(name)}</name><Style><IconStyle><color>{kcolor(color)}</color>"
                              f"<scale>0.5</scale></IconStyle></Style><Point><coordinates>{b:.6f},{a:.6f},0</coordinates>"
                              f"</Point></Placemark>")
            else:
                coords = " ".join(f"{b:.6f},{a:.6f},0" for a, b in pc)
                pm.append(f"<Placemark><name>{html.escape(name)}</name><Style><LineStyle><color>{kcolor(color)}</color>"
                          f"<width>{weight}</width></LineStyle></Style><LineString><tessellate>1</tessellate>"
                          f"<coordinates>{coords}</coordinates></LineString></Placemark>")
    kml = ('<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
           f"<name>{html.escape(title)}</name>{''.join(pm)}</Document></kml>")
    return page, kml


HTML_TEMPLATE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>html,body,#map{height:100%;margin:0}body{font-family:Pretendard,system-ui,sans-serif}
.legend{background:#fff;padding:8px 10px;border-radius:6px;font-size:13px;line-height:1.6;box-shadow:0 1px 4px #0003}
.legend i{display:inline-block;width:18px;height:4px;margin-right:6px;vertical-align:middle}</style></head>
<body><div id="map"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const groups = __DATA__;
const map = L.map('map', {preferCanvas: true});
const osm = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',
  {maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'});
const sat = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
  {maxZoom: 19, attribution: 'Tiles &copy; Esri'});
sat.addTo(map);
const overlays = {}; const all = [];
for (const [name, feats] of Object.entries(groups)) {
  const g = L.layerGroup();
  for (const f of feats) for (const pc of f.pieces) {
    if (f.points) pc.forEach(p => { L.circleMarker(p, {radius: 3, color: f.color, weight: 1, fillOpacity: .9}).addTo(g); all.push(p); });
    else { L.polyline(pc, {color: f.color, weight: f.weight, dashArray: f.dash, opacity: .9}).addTo(g); all.push(...pc); }
  }
  g.addTo(map); overlays[name] = g;
}
L.control.layers({'위성': sat, '지도': osm}, overlays, {collapsed: false}).addTo(map);
if (all.length) map.fitBounds(all, {padding: [30, 30]});
const lg = L.control({position: 'bottomleft'});
lg.onAdd = () => { const d = L.DomUtil.create('div', 'legend'); d.innerHTML =
  '<i style="background:#2563eb"></i>걷기(직선)<br><i style="background:#dc2626"></i>탈것(도로 맞춤)<br>' +
  '<i style="background:#111827"></i>정답 GPS(점선)<br><i style="background:#f59e0b;height:8px;width:8px;border-radius:50%"></i>측위 점<br>' +
  '<small>집 주변 __MASK__m는 가림</small>'; return d; };
lg.addTo(map);
</script></body></html>
"""


def remask(html_path: Path, homes: list, mask_m: float) -> tuple[int, int]:
    """이미 만든 지도(HTML 안의 groups 자료)에 집 가림을 다시 적용해 HTML·KML을 새로 쓴다(2026-12-03, 반경 안을 지나는
    선분도 끊도록 고친 뒤 기존 지도를 고치려고). homes 여러 개면 모두 가린다. (지운 점 수, 끊은 곳 수)를 돌려준다."""
    text = html_path.read_text(encoding="utf-8")
    m = re.search(r"const groups = (\{.*?\});\n", text, re.S)
    title = html.unescape(re.search(r"<title>(.*?)</title>", text).group(1))
    groups = json.loads(m.group(1))
    feats, dropped, cuts = [], 0, 0
    for name, items in groups.items():
        for it in items:
            pieces = [[tuple(p) for p in pc] for pc in it["pieces"]]
            before_pts, before_pieces = sum(len(p) for p in pieces), len(pieces)
            for home in homes:
                if it["points"]:
                    pieces = [[p for p in pc if haversine_m(home[0], home[1], p[0], p[1]) >= mask_m] for pc in pieces]
                else:
                    pieces = [q for pc in pieces for q in mask_line(pc, home, mask_m)]
            dropped += before_pts - sum(len(p) for p in pieces)
            cuts += max(0, len(pieces) - before_pieces)
            feats.append((name, it["color"], it["weight"], it["dash"], pieces, it["points"]))
    page, kml = render(feats, mask_m, title)
    html_path.write_text(page, encoding="utf-8")
    html_path.with_suffix(".kml").write_text(kml, encoding="utf-8")
    return dropped, cuts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--remask", nargs="*", default=None,
                    help="이미 만든 HTML 지도들에 집 가림만 다시 적용(--home-from/--home-end로 집 중심)")
    ap.add_argument("--out", help="출력 폴더(커밋하지 않는 곳)")
    ap.add_argument("--name", help="파일 이름(확장자 없이)")
    ap.add_argument("--title", default="발걸음 복원 경로")
    ap.add_argument("--mask-m", type=float, default=300.0)
    ap.add_argument("--home-from", nargs="*", default=[], help="집 중심을 잡을 집 정지 세션 폴더들")
    ap.add_argument("--home-end", default=None, help="집 중심 = 이 세션 정답의 마지막 점(팀원 세션처럼 집 정지 회차가 없을 때)")
    ap.add_argument("--layer", action="append", default=[], help="'이름:truth|recon|fixes:경로'")
    a = ap.parse_args(argv)

    home = None
    if a.home_from:
        home = home_center([Path(p) for p in a.home_from])
    elif a.home_end:
        g = pd.read_csv(Path(a.home_end) / "gps.csv")
        g = g[g.accuracy_m <= 20]
        home = (float(g.lat.iloc[-30:].median()), float(g.lng.iloc[-30:].median()))
    if a.remask is not None:
        if home is None:
            ap.error("--remask에는 --home-from이나 --home-end가 필요합니다")
        for f in a.remask:
            dropped, cuts = remask(Path(f), [home], a.mask_m)
            print(f"다시 가림: {Path(f).name} (지운 점 {dropped}, 끊은 곳 {cuts}, 반경 {a.mask_m:g}m)")
        return 0
    if not a.out or not a.name:
        ap.error("--out과 --name이 필요합니다")
    layers = []
    for spec in a.layer:
        name, kind, path = spec.split(":", 2)
        p = Path(path)
        data = load_truth(p) if kind == "truth" else load_recon(p) if kind == "recon" else load_fixes(p)
        layers.append({"name": name, "kind": kind, "data": data})
    page, kml = build(layers, home, a.mask_m, a.title)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{a.name}.html").write_text(page, encoding="utf-8")
    (out / f"{a.name}.kml").write_text(kml, encoding="utf-8")
    print(f"썼다: {out / (a.name + '.html')}, .kml (집 가림 {'있음' if home else '없음'}, 반경 {a.mask_m:g}m)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
