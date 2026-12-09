"""OSM PBF에서 대중교통 노선(relation)을 뽑아 Overpass JSON(out geom) 모양으로 쓴다(설계 2026-12-09 3-2).

서버를 transit-import 프로필로 띄우면 출력 폴더의 *.json을 읽어 transit_route 표에 넣는다(TransitImportParser는
Overpass 응답 모양을 읽는다). 공용 Overpass 서버 대신 OSRM이 쓰는 것과 같은 PBF에서 뽑으므로 외부 요청이 없고,
노선과 도로 데이터의 날짜가 같다.

사용(osrm/에서): python transit/extract_pbf.py [PBF] [출력 폴더]
  기본: data/south-korea.osm.pbf → data-transit/   (PBF는 setup.sh가 받는다)
필요: pip install osmium   (pyosmium)

출력: rail.json(지하철·철도·경전철·트램·모노레일), bus.json(버스). 각 노선은
  {"type":"relation","id":…,"tags":{…},"members":[{"type":"way","ref":…,"role":…,"geometry":[{"lat":…,"lon":…}|null,…]}]}
way 멤버만 싣는다(정류장 node는 매칭에 쓰지 않는다). PBF에 없는 노드는 Overpass처럼 null이다.
"""
from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path

import osmium

RAIL_MODES = {"subway", "train", "light_rail", "tram", "monorail"}
MODES = RAIL_MODES | {"bus"}


@contextmanager
def _in_dir(path: Path):
    """잠깐 현재 폴더를 path로 바꾼다(끝나면 되돌린다)."""
    old = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(old)


def read_routes(pbf: str) -> list[dict]:
    """1단계: type=route이고 route가 MODES인 relation의 태그와 way 멤버(순서 그대로)."""
    routes = []
    for r in osmium.FileProcessor(pbf, osmium.osm.RELATION):
        if r.tags.get("type") != "route" or r.tags.get("route") not in MODES:
            continue
        members = [{"type": "way", "ref": m.ref, "role": m.role} for m in r.members if m.type == "w"]
        routes.append({"type": "relation", "id": r.id, "tags": dict(r.tags), "members": members})
    return routes


class _WayGeometry(osmium.SimpleHandler):
    """2단계: 필요한 way만 노드 좌표 목록으로. 노드 위치는 pyosmium의 위치 색인이 채운다(locations=True)."""

    def __init__(self, wanted: set[int]):
        super().__init__()
        self.wanted = wanted
        self.geometry: dict[int, list] = {}

    def way(self, w):
        if w.id not in self.wanted:
            return
        self.geometry[w.id] = [
            {"lat": round(n.lat, 7), "lon": round(n.lon, 7)} if n.location.valid() else None for n in w.nodes
        ]


def extract(pbf: str, out_dir: Path) -> dict[str, int]:
    """PBF(.osm.pbf, 테스트는 .osm)에서 노선을 뽑아 out_dir/rail.json, out_dir/bus.json에 쓰고 파일별 노선 수를 돌려준다.

    libosmium은 Windows에서 한글처럼 ASCII 밖 문자가 든 경로를 열지 못한다(파일 이름 자체만 ASCII면 된다). 그래서
    PBF가 있는 폴더로 잠깐 옮겨 가 파일 이름만으로 연다. 메모리 버퍼로 넘기는 방법은 한국 PBF에서 10배 넘게 느렸다.
    """
    src = Path(pbf).resolve()
    out_dir = Path(out_dir).resolve()
    with _in_dir(src.parent):
        routes = read_routes(src.name)
        handler = _WayGeometry({m["ref"] for r in routes for m in r["members"]})
        handler.apply_file(src.name, locations=True)
    for r in routes:
        r["members"] = [dict(m, geometry=handler.geometry[m["ref"]]) for m in r["members"] if m["ref"] in handler.geometry]
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {}
    for name, keep in (("rail", RAIL_MODES), ("bus", {"bus"})):
        part = [r for r in routes if r["tags"]["route"] in keep]
        with open(out_dir / f"{name}.json", "w", encoding="utf-8") as f:
            json.dump({"elements": part}, f, ensure_ascii=False, separators=(",", ":"))
        counts[name] = len(part)
    return counts


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:] if argv is None else argv
    here = Path(__file__).resolve().parent
    pbf = args[0] if len(args) > 0 else str(here.parent / "data" / "south-korea.osm.pbf")
    out_dir = Path(args[1]) if len(args) > 1 else here.parent / "data-transit"
    counts = extract(pbf, out_dir)
    print(f"==> 완료: 철도 {counts['rail']}개, 버스 {counts['bus']}개 → {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
