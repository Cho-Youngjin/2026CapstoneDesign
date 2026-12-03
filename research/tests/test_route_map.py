"""발표용 지도: 집 반경 안 점은 HTML·KML 어디에도 남지 않고, 선은 그 경계에서 끊긴다."""
from analysis.geo import offset
from analysis.qlearn import haversine_m
from analysis.route_map import build, mask_line
from conftest import LAT0, LNG0


def _line(n=30, step_m=20.0):
    # 집(LAT0, LNG0)에서 북쪽으로 20m씩 → 600m까지
    return [offset(LAT0, LNG0, 0.0, k * step_m) for k in range(n + 1)]


def test_집_반경_안의_점은_빠지고_선은_끊긴다():
    home = (LAT0, LNG0)
    pieces = mask_line(_line(), home, 300.0)
    assert len(pieces) == 1
    assert all(haversine_m(home[0], home[1], a, b) >= 300.0 for a, b in pieces[0])
    # 집을 사이에 두고 지나가면 두 조각이 된다
    south = [offset(LAT0, LNG0, 0.0, -k * 20.0) for k in range(30, 0, -1)]
    assert len(mask_line(south + _line(), home, 300.0)) == 2


def test_두_끝이_밖이어도_집을_지나는_선분은_끊는다():
    # 드문 측위 사이 직선: 남쪽 400m → 북쪽 400m 한 번에 이으면 두 점 모두 밖이지만 집 위를 지난다
    home = (LAT0, LNG0)
    far_s, far_n = offset(LAT0, LNG0, 0.0, -400.0), offset(LAT0, LNG0, 0.0, 400.0)
    more_n = offset(LAT0, LNG0, 0.0, 450.0)
    assert mask_line([far_s, far_n, more_n], home, 300.0) == [[far_n, more_n]]
    # 옆으로 비껴가면(동쪽 350m) 그대로 둔다
    e1, e2 = offset(LAT0, LNG0, 350.0, -400.0), offset(LAT0, LNG0, 350.0, 400.0)
    assert mask_line([e1, e2], home, 300.0) == [[e1, e2]]


def test_다시_가림은_기존_지도에서도_지나는_선분을_뺀다(tmp_path):
    from analysis.route_map import remask
    home = (LAT0, LNG0)
    far_s, far_n = offset(LAT0, LNG0, 0.0, -400.0), offset(LAT0, LNG0, 0.0, 400.0)
    more_n = offset(LAT0, LNG0, 0.0, 450.0)
    # 예전 규칙(점만 봄)으로 만든 지도: 집을 지나는 선분이 남아 있다
    page, _ = build([{"name": "복원", "kind": "recon", "data": [{"kind": "walk", "pts": [far_s, far_n, more_n]}]}],
                    None, 300.0, "t")
    f = tmp_path / "m.html"
    f.write_text(page, encoding="utf-8")
    dropped, cuts = remask(f, [home], 300.0)
    kml = f.with_suffix(".kml").read_text(encoding="utf-8")
    assert dropped == 1 and f"{far_s[1]:.6f},{far_s[0]:.6f}" not in kml and f"{far_n[1]:.6f},{far_n[0]:.6f}" in kml


def test_만든_HTML과_KML에_집_근처_좌표가_없다():
    home = (LAT0, LNG0)
    line = _line()
    layers = [{"name": "정답", "kind": "truth", "data": [line]},
              {"name": "복원", "kind": "recon", "data": [{"kind": "vehicle", "pts": line}]},
              {"name": "측위", "kind": "fixes", "data": line}]
    page, kml = build(layers, home, 300.0, "t")
    inside = [(a, b) for a, b in line if haversine_m(home[0], home[1], a, b) < 300.0]
    outside = [(a, b) for a, b in line if (a, b) not in inside]
    assert inside and outside
    for a, b in inside:
        assert f"{round(a, 6)}, {round(b, 6)}" not in page
        assert f"{b:.6f},{a:.6f}" not in kml
    for a, b in outside:
        assert f"{b:.6f},{a:.6f}" in kml
