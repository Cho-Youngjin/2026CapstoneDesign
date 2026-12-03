"""표 대신 함수 근사로 배우는 오프라인 강화학습 — Fitted Q Iteration(Ernst, Geurts & Wehenkel 2005, extra-trees판).
연구 4번(2026-12-02).

표 Q-학습은 상태를 칸으로 자르므로 특징을 더하면 칸이 곱으로 늘어 칸마다 표본이 모자랐다(활동 인식·꺾임을 넣으면
나빠짐). FQI는 연속 특징 8개(RAW_FEATURES: 60초 걸음, 설명 안 되는 속도, 마지막 오차, 연속 실패, 마지막 성공 뒤 초,
꺾임 각, 구글 활동, 마지막 측위 뒤 걸음)와 행동(대기 초의 로그, 걸음 예산)을 그대로 넣고, 회귀 나무 묶음으로
Q(특징, 행동)을 맞춘다. 보상·비용·안전장치(retry)는 표 Q-학습과 같다.

- 자료 모으기: 1차는 무작위 행동, 2차는 1차 FQI 정책의 ε-탐욕(0.2) 행동으로 학습 세션마다 여러 번 돈다.
- 반복: y = r + γ · max_a' Q_k(x', a') (끝이면 r), Q_{k+1} = 나무 묶음(x, a) → y. 25번.
- 평가: 한 세션씩 빼는 평가(LOSO). 외부 라이브러리 없이 numpy로만 짠 extra-trees.

사용(research/에서): python -m analysis.fqi --jobs 5 --out results/qlearn/fqi.csv
"""
from __future__ import annotations

import argparse
import math
import random
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import qlearn as ql

VARIANT, LAM = "fixed", 0.7
OPTS = ql.Options(extra=("since",), reward="square", retry=True)
GAMMA = 0.9
ITERS = 25
PASSES = 4


class ExtraTrees:
    """회귀용 extra-trees(각 노드에서 특징마다 무작위 경계 하나를 뽑아 분산이 가장 많이 주는 것을 고른다)."""

    def __init__(self, n_trees: int = 20, n_min: int = 20, seed: int = 0):
        self.n_trees, self.n_min, self.rng = n_trees, n_min, np.random.default_rng(seed)
        self.trees: list[tuple[np.ndarray, ...]] = []

    def _build(self, x: np.ndarray, y: np.ndarray):
        feat, thr, left, right, val = [], [], [], [], []
        stack = [(np.arange(len(y)), None, False)]
        while stack:
            idx, parent, is_right = stack.pop()
            node = len(val)
            feat.append(-1); thr.append(0.0); left.append(-1); right.append(-1); val.append(float(y[idx].mean()))
            if parent is not None:
                (right if is_right else left)[parent] = node
            if len(idx) < self.n_min or np.ptp(y[idx]) == 0:
                continue
            xs, ys = x[idx], y[idx]
            lo, hi = xs.min(axis=0), xs.max(axis=0)
            cand = np.flatnonzero(hi > lo)
            if len(cand) == 0:
                continue
            cuts = self.rng.uniform(lo[cand], hi[cand])
            masks = xs[:, cand] <= cuts                       # (n, k)
            nl = masks.sum(axis=0)
            nr = len(idx) - nl
            sl = (ys[:, None] * masks).sum(axis=0)
            sr = ys.sum() - sl
            ok = (nl > 0) & (nr > 0)
            if not ok.any():
                continue
            # 분산 감소 = 왼쪽·오른쪽 합의 제곱/개수의 합 — 클수록 좋다
            score = np.where(ok, sl ** 2 / np.maximum(nl, 1) + sr ** 2 / np.maximum(nr, 1), -np.inf)
            j = int(np.argmax(score))
            feat[node], thr[node] = int(cand[j]), float(cuts[j])
            m = masks[:, j]
            stack.append((idx[~m], node, True))
            stack.append((idx[m], node, False))
        return tuple(np.array(a) for a in (feat, thr, left, right, val))

    def fit(self, x: np.ndarray, y: np.ndarray) -> "ExtraTrees":
        self.trees = [self._build(x, y) for _ in range(self.n_trees)]
        return self

    def predict(self, x: np.ndarray) -> np.ndarray:
        out = np.zeros(len(x))
        rows = np.arange(len(x))
        for feat, thr, left, right, val in self.trees:
            node = np.zeros(len(x), dtype=int)
            while True:
                f = feat[node]
                inner = f >= 0
                if not inner.any():
                    break
                go_left = x[rows, np.where(inner, f, 0)] <= thr[node]
                node = np.where(inner, np.where(go_left, left[node], right[node]), node)
            out += val[node]
        return out / len(self.trees)


ACTS = ql.actions_for(VARIANT)
ACT_X = np.array([[math.log(w), 0.0 if math.isinf(b) else 1.0, 0.0 if math.isinf(b) else b] for w, b in ACTS])


def _xa(raw: np.ndarray, a: np.ndarray) -> np.ndarray:
    return np.hstack([raw, ACT_X[a]])


def q_all(model: ExtraTrees | None, raw: np.ndarray) -> np.ndarray:
    """(n, 8) → (n, 행동 수) Q 값."""
    n = len(raw)
    if model is None:
        return np.zeros((n, len(ACTS)))
    big = np.repeat(raw, len(ACTS), axis=0)
    a = np.tile(np.arange(len(ACTS)), n)
    return model.predict(_xa(big, a)).reshape(n, len(ACTS))


def collect(sessions, chooser_factory, passes: int, seed: int) -> list:
    data = []
    q0 = np.zeros((OPTS.n_states, len(ACTS)))
    for p in range(passes):
        for ss in sessions:
            rng = random.Random(seed * 1000 + p)
            ql.run_episode(ss, q0, VARIANT, LAM, opts=OPTS, chooser=chooser_factory(rng), transitions=data)
    return data


def fit_fqi(data: list, seed: int) -> ExtraTrees:
    x = np.array([d[0] for d in data])
    a = np.array([d[1] for d in data])
    r = np.array([d[2] for d in data])
    xn = np.array([d[3] for d in data])
    done = np.array([d[4] for d in data])
    xa = _xa(x, a)
    model = None
    for k in range(ITERS):
        target = r + np.where(done, 0.0, GAMMA * q_all(model, xn).max(axis=1))
        model = ExtraTrees(seed=seed * 100 + k).fit(xa, target)
    return model


def greedy(model):
    return lambda raw: int(np.argmax(q_all(model, raw[None])[0]))


def _fold(job):
    k, seed = job
    ev, pilot = ql.load_all()
    test = ev[k]
    train = [s for i, s in enumerate(ev) if i != k] + pilot
    data = collect(train, lambda rng: (lambda raw: rng.randrange(len(ACTS))), PASSES, seed)
    model = fit_fqi(data, seed)
    pol = greedy(model)

    def eps_greedy(rng):
        return lambda raw: rng.randrange(len(ACTS)) if rng.random() < 0.2 else pol(raw)

    data += collect(train, eps_greedy, PASSES, seed + 7)
    model = fit_fqi(data, seed)
    q0 = np.zeros((OPTS.n_states, len(ACTS)))
    res = ql.run_episode(test, q0, VARIANT, LAM, opts=OPTS, chooser=greedy(model))
    idx = np.array(res.fixes, dtype=int)
    w = ql.walk_error(test, test.gps_t[idx], test.gps_xy[idx])
    return {"session": test.sid, "seed": seed, "fixes_per_hour": len(idx) / test.hours, **w, "n_transitions": len(data)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--seeds", type=int, default=1)
    ap.add_argument("--only", type=int, default=None, help="세션 번호 하나만(시험용)")
    ap.add_argument("--out", default=str(ql.ROOT / "results/qlearn/fqi.csv"))
    a = ap.parse_args(argv)
    ev, _ = ql.load_all()
    ks = [a.only] if a.only is not None else range(len(ev))
    with ProcessPoolExecutor(a.jobs) as pool:
        rows = list(pool.map(_fold, [(k, s) for k in ks for s in range(a.seeds)]))
    df = pd.DataFrame(rows)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    g = df.groupby("session")[["fixes_per_hour", "walk_p95_m"]].mean()
    print(f"FQI LOSO: 측위/h {g.fixes_per_hour.mean():.1f}, 걷기 P95 평균 {g.walk_p95_m.mean():.1f} "
          f"중앙 {g.walk_p95_m.median():.1f} 최대 {g.walk_p95_m.max():.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
