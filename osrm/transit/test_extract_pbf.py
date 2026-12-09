import json

import extract_pbf

OSM = """<?xml version='1.0' encoding='UTF-8'?>
<osm version="0.6">
  <node id="1" version="1" lat="37.5" lon="127.0"/>
  <node id="2" version="1" lat="37.51" lon="127.02"/>
  <node id="3" version="1" lat="37.49" lon="127.03"/>
  <way id="10" version="1"><nd ref="1"/><nd ref="2"/></way>
  <way id="11" version="1"><nd ref="2"/><nd ref="99"/><nd ref="3"/></way>
  <way id="12" version="1"><nd ref="1"/><nd ref="3"/></way>
  <relation id="100" version="1">
    <member type="way" ref="10" role=""/>
    <member type="node" ref="1" role="stop"/>
    <member type="way" ref="11" role="platform"/>
    <member type="way" ref="404" role=""/>
    <tag k="type" v="route"/><tag k="route" v="subway"/><tag k="ref" v="2"/><tag k="name" v="2호선"/>
  </relation>
  <relation id="101" version="1">
    <member type="way" ref="12" role=""/>
    <tag k="type" v="route"/><tag k="route" v="bus"/><tag k="ref" v="472"/>
  </relation>
  <relation id="102" version="1">
    <member type="way" ref="12" role=""/>
    <tag k="type" v="route"/><tag k="route" v="hiking"/>
  </relation>
  <relation id="103" version="1">
    <member type="way" ref="12" role=""/>
    <tag k="type" v="route_master"/><tag k="route" v="bus"/>
  </relation>
</osm>
"""


def test_extract_writes_overpass_shaped_rail_and_bus_files(tmp_path):
    # tmp_path는 Windows에서 사용자 이름(한글)이 든 경로라, ASCII 밖 경로를 여는 것도 함께 확인한다
    src = tmp_path / "mini.osm"
    src.write_text(OSM, encoding="utf-8")

    counts = extract_pbf.extract(str(src), tmp_path / "out")

    assert counts == {"rail": 1, "bus": 1}
    rail = json.loads((tmp_path / "out" / "rail.json").read_text(encoding="utf-8"))["elements"]
    bus = json.loads((tmp_path / "out" / "bus.json").read_text(encoding="utf-8"))["elements"]
    assert [r["id"] for r in rail] == [100]
    assert [r["id"] for r in bus] == [101]
    r = rail[0]
    assert r["type"] == "relation"
    assert r["tags"] == {"type": "route", "route": "subway", "ref": "2", "name": "2호선"}
    # 정류장 node 멤버와 PBF에 없는 way(404)는 빠지고, 역할은 그대로 싣는다(승강장 거르기는 서버 파서 몫).
    # PBF에 없는 노드(99)는 Overpass처럼 null이다.
    assert r["members"] == [
        {"type": "way", "ref": 10, "role": "",
         "geometry": [{"lat": 37.5, "lon": 127.0}, {"lat": 37.51, "lon": 127.02}]},
        {"type": "way", "ref": 11, "role": "platform",
         "geometry": [{"lat": 37.51, "lon": 127.02}, None, {"lat": 37.49, "lon": 127.03}]},
    ]
