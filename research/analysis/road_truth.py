"""정답도 도로에 맞춘 경로 지표(2026-11-27).

경로 오차의 정답은 폰 GPS 1초 점이다. 사람은 인도·건물 옆을 걸으므로 정답 점은 도로 중심선에서 몇 m 떨어져 있고,
도로에 맞춰 복원한 경로(osrm_match_radius·hmm_steps)는 그만큼 정답과 멀어 보인다. 그래서 정답 점도 같은 도로망
(OSRM 도보 프로필)에 맞춘 뒤 복원 경로와 견준 값을 road_* 열로 함께 낸다.

- 정답 점을 시각순으로 chunk개씩(OSRM --max-matching-size) /match에 넣고, 점마다 돌려준 도로 위 위치(tracepoints)를
  쓴다. 시각이 그대로 남아 도보·탈것 구분이 기존 지표와 같다.
- 반경은 점 정확도를 5~50m로 자른 값, 시각은 초 단위(같은 초가 겹치면 1초씩 민다)다.
- 맞추지 못한 점(지하·도로가 없는 곳 등)은 뺀다. 그 비율이 road_matched_share다.
- 도보 프로필이라 버스 구간 정답도 걸을 수 있는 길에 붙는다(설계 10장 위험 5와 같다).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import pandas as pd

from .path_metrics import path_metrics
from .session import Interval

ROAD_KEYS = ("mean_m", "p95_m", "walk_p95_m", "vehicle_p95_m")


class RoadTruthUnavailable(RuntimeError):
    """OSRM에 닿지 않는다(꺼져 있음)."""


def _http_get(url: str, params: dict, timeout: float) -> dict:
    import requests
    try:
        resp = requests.get(url, params=params, timeout=timeout)
    except requests.RequestException as e:
        raise RoadTruthUnavailable(f"OSRM에 연결하지 못했다: {e}") from e
    try:
        return resp.json()
    except ValueError:
        return {"code": f"HTTP {resp.status_code}"}


class OsrmMatcher:
    """points([{t_ms, lat, lng, accuracy_m}])를 OSRM /match로 도로에 맞춘다. 점마다 {lat, lng} 또는 None."""

    def __init__(self, base_url: str, profile: str = "foot", timeout_s: float = 30,
                 get: Callable[[str, dict, float], dict] = _http_get):
        self.base_url = base_url.rstrip("/")
        self.profile = profile
        self.timeout_s = timeout_s
        self.get = get

    def __call__(self, points: list[dict]) -> list[dict | None]:
        coords = ";".join(f"{p['lng']},{p['lat']}" for p in points)
        stamps, last = [], None
        for p in points:
            s = int(p["t_ms"]) // 1000
            s = s if last is None or s > last else last + 1
            stamps.append(s)
            last = s
        radii = [min(max(float(p.get("accuracy_m") or 5.0), 5.0), 50.0) for p in points]
        params = {"timestamps": ";".join(str(s) for s in stamps), "radiuses": ";".join(str(r) for r in radii),
                  "overview": "false"}
        body = self.get(f"{self.base_url}/match/v1/{self.profile}/{coords}", params, self.timeout_s)
        if body.get("code") != "Ok":
            return [None] * len(points)
        tps = body.get("tracepoints") or []
        return [{"lat": float(tp["location"][1]), "lng": float(tp["location"][0])} if tp else None
                for tp in (tps + [None] * (len(points) - len(tps)))[:len(points)]]


def snap_truth(truth: pd.DataFrame, match: Callable[[list[dict]], list[dict | None]],
               chunk: int = 100) -> pd.DataFrame:
    """정답 점을 도로 위 위치로 바꾼 표(t_ms·lat·lng, 시각순). 맞춘 비율은 attrs['matched_share']."""
    t = truth.sort_values("t_ms", kind="stable").reset_index(drop=True)
    rows = []
    for i in range(0, len(t), chunk):
        part = t.iloc[i:i + chunk]
        points = [{"t_ms": int(r.t_ms), "lat": float(r.lat), "lng": float(r.lng),
                   "accuracy_m": float(r.accuracy_m) if "accuracy_m" in part and pd.notna(r.accuracy_m) else None}
                  for r in part.itertuples()]
        for p, s in zip(points, match(points)):
            if s is not None:
                rows.append({"t_ms": p["t_ms"], "lat": s["lat"], "lng": s["lng"]})
    out = pd.DataFrame(rows, columns=["t_ms", "lat", "lng"])
    out.attrs["matched_share"] = len(rows) / len(t) if len(t) else None
    return out


def road_truth(truth: pd.DataFrame, match, cache: Path, force: bool = False, chunk: int = 100) -> pd.DataFrame:
    """세션 하나의 도로 정답. cache(CSV, 맞춘 비율은 옆의 .json)에 남겨 다음 실행에서 다시 부르지 않는다."""
    meta = cache.with_suffix(".json")
    if cache.exists() and meta.exists() and not force:
        out = pd.read_csv(cache)
        out.attrs["matched_share"] = json.loads(meta.read_text(encoding="utf-8")).get("matched_share")
        return out
    out = snap_truth(truth, match, chunk)
    cache.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(cache, index=False)
    meta.write_text(json.dumps({"matched_share": out.attrs["matched_share"]}), encoding="utf-8")
    return out


def road_metrics(road: pd.DataFrame | None, segments: list[dict], vehicles: list[Interval]) -> dict:
    """도로 정답 ↔ 복원 경로. path_metrics의 오차 열 몇 개를 road_ 를 붙여 낸다. 도로 정답이 없으면 모두 None."""
    row = {f"road_{k}": None for k in ROAD_KEYS}
    row["road_matched_share"] = None
    if road is None:
        return row
    row["road_matched_share"] = road.attrs.get("matched_share")
    if road.empty:
        return row
    m = path_metrics(road, segments, vehicles)
    row.update({f"road_{k}": m[k] for k in ROAD_KEYS})
    return row
