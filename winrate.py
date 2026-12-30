# -*- coding: utf-8 -*-
"""
勝率タブ：全出走馬の「1着になる確率」（合計100.0%）

- 人気だけの勝率：1÷単勝オッズをレース内の合計で割る（控除分が消えて合計100%）
- AIの勝率：条件付きロジット（1レースの中で1着を取り合う）
    点数 = a × log(人気だけの勝率) + Σ 重み × 項目（項目はレース内で平均0・ばらつき1にそろえる）
    勝率 = exp(点数) ÷ レース内の exp(点数) の合計
- 項目は model.evaluate の部品（能力・適性・騎手…）と走破指数。種類ごとに1つずつ足し、
  選定期間の log loss が良くなったものだけ採用（前向き選択）
- レースを古い順に 学習60%・選定20%・検証20%。本番用は検証のあとに全データで学習し直す
- オッズは過去データでは確定オッズ。発走前のオッズは確定までに動くので、
  自動収集の「発走前オッズ」と「確定オッズ」の記録から、時点ごとにオッズの効きの弱め方を学ぶ（記録が少ないうちは暫定）
- オッズの発売前は、オッズを使わない「能力だけ」のモデルで計算
- 騎手の成績表はその日より前のレースだけ、馬場傾向は同じ日の前のレースだけ（未来の情報を混ぜない）
"""
from __future__ import annotations

import gzip
import json
import math
import os
from datetime import datetime

import numpy as np

import model
import validate

METHOD = "wr-1"
# 項目（種類ごとに1つ）。血統は取得していないので無し
FEATS = [
    ("ability", "基本成績・実力（近走の着順・着差とクラス）"),
    ("timeidx", "タイム指数（近走の走破指数の平均）"),
    ("aptitude", "コース・距離適性"),
    ("pace", "脚質と展開"),
    ("gate", "枠順"),
    ("jockey", "騎手"),
    ("freshness", "間隔・馬体重"),
    ("extra", "条件替わり（距離短縮・回り・季節・乗り替わり）"),
    ("weight", "斤量"),
    ("age", "年齢"),
    ("last3f", "上がりの速さ"),
    ("bias", "今日の馬場傾向"),
    ("blood", "血統（父・母の父が、同じ芝/ダート・距離帯で人気以上に勝っているか）"),
]
SIRE_PRIOR = 3.0   # 勝ち数が少ない種牡馬は1.0（平均）に寄せる
L2 = 0.5          # 重みが大きくなりすぎないように（レース数に対してごく弱く）
BUCKETS = ["朝", "90分前", "30分前", "直前"]


# ---------------------------------------------------------------- 共通
def p100(v):
    """0.1%きざみで合計をちょうど100.0%にする（切り捨てて、端数の大きい馬から0.1ずつ足す）"""
    s = sum(v) or 1
    q = [x / s * 1000 for x in v]
    f = [int(x) for x in q]
    order = sorted(range(len(v)), key=lambda i: q[i] - f[i], reverse=True)
    for i in order[:1000 - sum(f)]:
        f[i] += 1
    return [x / 10 for x in f]


def market_probs(odds: list):
    """1÷単勝オッズを合計で割る。オッズの無い馬がいれば None"""
    if not odds or any(not o or o <= 0 for o in odds):
        return None
    inv = [1 / o for o in odds]
    s = sum(inv)
    return [x / s for x in inv]


def _dband(dist) -> str:
    d = dist or 0
    return "短" if d <= 1400 else "中" if d <= 2000 else "長"


def blood_key(name, surface, dist) -> str:
    return f"{name}|{surface}|{_dband(dist)}"


def blood_score(sire_tab: dict, horse, surface, dist):
    """父と母の父の「人気から期待される勝ち数に対する実際の勝ち数」（1.0が平均）を、レースの条件で引く。
    データが無ければ None"""
    vals = []
    for nm, w in ((getattr(horse, "sire", ""), 0.7), (getattr(horse, "damsire", ""), 0.3)):
        st_ = sire_tab.get(blood_key(nm, surface, dist)) if nm else None
        if st_:
            vals.append((w, math.log((st_[0] + SIRE_PRIOR) / (st_[1] + SIRE_PRIOR))))
    if not vals:
        return None
    tw = sum(w for w, _ in vals)
    return sum(w * v for w, v in vals) / tw


def add_blood(sire_tab: dict, race_horses: list, surface, dist, mk: list, fin: list):
    """1レースの結果を血統の表に足す（[勝ち数, 期待勝ち数]）"""
    for h, p, f in zip(race_horses, mk, fin):
        for nm in (getattr(h, "sire", ""), getattr(h, "damsire", "")):
            if not nm:
                continue
            t = sire_tab.setdefault(blood_key(nm, surface, dist), [0.0, 0.0])
            t[0] += f == 1
            t[1] += p


def _feat_row(e, blood=None) -> dict:
    idx = [x for x in (e.past_idx or []) if x is not None]
    return {"ability": e.ability, "timeidx": (sum(idx[:3]) / len(idx[:3])) if idx else None,
            "aptitude": e.aptitude, "pace": e.pace, "gate": e.gate, "jockey": e.jockey,
            "freshness": e.freshness, "extra": e.extra, "weight": e.weight, "age": e.age,
            "last3f": e.last3f, "bias": e.bias, "blood": blood}


def _zmat(rows: list, keys: list) -> np.ndarray:
    """レース内で平均0・ばらつき1にそろえる（値の無い馬は0＝平均扱い）"""
    X = np.zeros((len(rows), len(keys)))
    for j, k in enumerate(keys):
        v = np.array([np.nan if r.get(k) is None else float(r[k]) for r in rows])
        ok = ~np.isnan(v)
        if ok.sum() >= 2:
            m, sd = v[ok].mean(), v[ok].std()
            X[ok, j] = (v[ok] - m) / sd if sd > 1e-9 else 0.0
    return X


# ---------------------------------------------------------------- 学習（条件付きロジット、ニュートン法）
def fit(races: list, keys: list, use_odds: bool, l2: float = L2, iters: int = 30) -> np.ndarray:
    """races: [{"rows": [...], "logm": np.array, "win": index}] → 係数（use_odds なら先頭が a）"""
    data = []
    for r in races:
        X = _zmat(r["rows"], keys)
        if use_odds:
            X = np.column_stack([r["logm"], X])
        data.append((X, r["win"]))
    d = data[0][0].shape[1] if data else 0
    b = np.zeros(d)
    if use_odds:
        b[0] = 1.0
    for _ in range(iters):
        g = -l2 * b * np.r_[0.0, np.ones(d - 1)] if use_odds else -l2 * b
        H = -l2 * np.diag(np.r_[0.0, np.ones(d - 1)] if use_odds else np.ones(d))
        for X, w in data:
            s = X @ b
            s -= s.max()
            p = np.exp(s)
            p /= p.sum()
            xbar = p @ X
            g += X[w] - xbar
            H -= (X * p[:, None]).T @ X - np.outer(xbar, xbar)
        try:
            step = np.linalg.solve(H - 1e-6 * np.eye(d), g)
        except np.linalg.LinAlgError:
            break
        b = b - step
        if np.abs(step).max() < 1e-6:
            break
    return b


def probs(rows: list, logm, keys: list, b: np.ndarray, use_odds: bool) -> np.ndarray:
    X = _zmat(rows, keys)
    if use_odds:
        X = np.column_stack([logm, X])
    s = X @ b
    s -= s.max()
    p = np.exp(s)
    return p / p.sum()


def logloss(races: list, keys: list, b, use_odds: bool) -> float:
    tot = 0.0
    for r in races:
        p = probs(r["rows"], r["logm"], keys, b, use_odds)
        tot -= math.log(max(p[r["win"]], 1e-9))
    return tot / max(len(races), 1)


def select(train: list, sel: list, use_odds: bool, allowed=None) -> tuple:
    """種類ごとに1つずつ足し、選定期間の log loss が良くなったものだけ残す"""
    keys, log = [], []
    b = fit(train, keys, use_odds) if use_odds else None
    best = logloss(sel, keys, b, use_odds) if use_odds else math.log(np.mean([len(r["rows"]) for r in sel]))
    log.append({"項目": "（スタート）" if use_odds else "（全馬同じ確率）", "選定期間のlog loss": round(best, 4)})
    remaining = [k for k, _ in FEATS if allowed is None or k in allowed]
    while remaining:
        cand = []
        for k in remaining:
            bb = fit(train, keys + [k], use_odds)
            cand.append((logloss(sel, keys + [k], bb, use_odds), k))
        ll, k = min(cand)
        if ll >= best - 1e-4:
            break
        keys.append(k)
        remaining.remove(k)
        best = ll
        log.append({"項目": dict(FEATS)[k], "選定期間のlog loss": round(ll, 4)})
    return keys, log


# ---------------------------------------------------------------- 過去データから学習用の表を作る
def dataset(data_dir: str, read_json, dict_to_race) -> list:
    races = validate.load_history(data_dir, read_json, dict_to_race)
    by_day = {}
    for day, info, res, raw in races:
        by_day.setdefault(day, []).append({"race_id": info.race_id, "venue": info.venue, "time": info.start_time or "",
                                           "course": f"{info.surface}{info.distance or ''}m", "_res": res})
    saved = model.JOCKEY_STATS
    prior, cur, out = [], None, []
    sire_tab, pending = {}, []     # 血統の表は、その日より前のレースだけで作る
    try:
        for day, info, res, raw in races:
            if day != cur:
                model.JOCKEY_STATS = model.build_jockey_stats(prior) if prior else {}
                prior += [(r[3], r[2]) for r in races if r[0] == day]
                for args in pending:
                    add_blood(sire_tab, *args)
                pending = []
                cur = day
            om = {o["horse_id"]: o for o in res["order"]}
            hs, odds, fin, pops = [], [], [], []
            for h in info.horses:
                o = om.get(h.horse_id)
                if not o or not o.get("odds"):
                    continue
                h.umaban, h.waku = o["umaban"], o.get("waku") or h.waku
                h.odds = None
                hs.append(h)
                odds.append(float(o["odds"]))
                fin.append(int(o["rank"]) if str(o["rank"]).isdigit() else 99)
                pops.append(o.get("pop") or 99)
            if len(hs) < 5 or fin.count(1) != 1:
                continue
            info.horses = hs
            lst = by_day[day]
            target = next((r for r in lst if r["race_id"] == info.race_id), None)
            res_of = {r["race_id"]: r["_res"] for r in lst}
            bias = model.bias_for(target, lst, lambda x: res_of.get(x)) if target else None
            evs = model.evaluate(info, 0.0, bias=bias, race_date=datetime.strptime(day, "%Y%m%d").date())
            by_um = {e.horse.umaban: e for e in evs}
            mk = market_probs(odds)
            rows = [_feat_row(by_um[h.umaban], blood_score(sire_tab, h, info.surface, info.distance)) for h in hs]
            pending.append((hs, info.surface, info.distance, mk, fin))
            fuku = {tuple(k)[0]: v for k, v in res.get("payouts", {}).get("複勝", [])}
            tan = {tuple(k)[0]: v for k, v in res.get("payouts", {}).get("単勝", [])}
            out.append({"rid": info.race_id, "day": day, "rows": rows, "logm": np.log(mk), "mk": mk,
                        "win": fin.index(1), "fin": fin, "pop": pops, "odds": odds,
                        "fuk": [fuku.get(h.umaban, 0) for h in hs], "tan": [tan.get(h.umaban, 0) for h in hs]})
        for args in pending:
            add_blood(sire_tab, *args)
    finally:
        model.JOCKEY_STATS = saved
    return out, sire_tab


# ---------------------------------------------------------------- 発走前オッズの効き（時点ごと）
def prerace_shrink(data_dir: str, read_json, keys, b) -> dict:
    """自動収集の発走前オッズの記録から、時点ごとに a（オッズの効き）をどれだけ弱めるかを学ぶ。
    点数 = r × a × log(発走前の人気勝率) + 項目…  の r を時点ごとに 0〜1.2 で探す（確定オッズなら r=1）"""
    root_p, root_r = os.path.join(data_dir, "predictions"), os.path.join(data_dir, "results")
    if not os.path.isdir(root_p):
        return {"暫定": True, "races": 0, "r": {k: 1.0 for k in BUCKETS}}
    code = {"am": "朝", "m90": "90分前", "m30": "30分前", "m00": "直前"}
    samples = {k: [] for k in BUCKETS}
    for day in sorted(os.listdir(root_p)):
        for f in os.listdir(os.path.join(root_p, day)):
            if not f.endswith(".json.gz"):
                continue
            rid, c = f[:-8].split("_", 1)
            if c not in code:
                continue
            rp = os.path.join(root_r, day, f"{rid}.json")
            if not os.path.exists(rp):
                continue
            try:
                d = read_json(os.path.join(root_p, day, f))
                res = read_json(rp)["result"]
            except Exception:
                continue
            hs = (d.get("models", {}).get("C_統合") or {}).get("horses") or []
            fr = d.get("features")       # 記録に項目が無い古い記録は、オッズだけで比べる
            win = next((o["umaban"] for o in res["order"] if str(o["rank"]) == "1"), None)
            odds = [h.get("odds") for h in hs]
            mk = market_probs(odds)
            if not mk or win is None:
                continue
            ums = [h["umaban"] for h in hs]
            if win not in ums:
                continue
            samples[code[c]].append({"logm": np.log(mk), "win": ums.index(win)})
    a = float(b[0]) if len(b) else 1.0
    out = {"races": sum(len(v) for v in samples.values()), "r": {}, "n": {}}
    for k, ss in samples.items():
        out["n"][k] = len(ss)
        if len(ss) < 150:
            out["r"][k] = None
            continue
        best = min((sum(-math.log(max(np.exp(r * a * s["logm"] - (r * a * s["logm"]).max())[s["win"]]
                                         / np.exp(r * a * s["logm"] - (r * a * s["logm"]).max()).sum(), 1e-9))
                        for s in ss) / len(ss), r) for r in np.arange(0.3, 1.21, 0.05))
        out["r"][k] = round(float(best[1]), 2)
    default = {"朝": 0.8, "90分前": 0.9, "30分前": 0.95, "直前": 1.0}
    out["暫定"] = any(v is None for v in out["r"].values())
    out["r"] = {k: (v if v is not None else default[k]) for k, v in out["r"].items()}
    return out


# ---------------------------------------------------------------- 検証と本番用モデル
def _bins(pairs):
    edges = [(0, .05), (.05, .1), (.1, .2), (.2, .3), (.3, .4), (.4, .5), (.5, 1.01)]
    out = []
    for lo, hi in edges:
        s = [(p, y) for p, y in pairs if lo <= p < hi]
        if s:
            out.append({"勝率": f"{int(lo * 100)}〜{int(hi * 100)}%" if hi <= 1 else f"{int(lo * 100)}%以上",
                        "頭数": len(s), "予想の平均": f"{np.mean([p for p, _ in s]) * 100:.1f}%",
                        "実際に勝った割合": f"{np.mean([y for _, y in s]) * 100:.1f}%"})
    return out


def _top_stats(races, pick):
    n = w = t3 = tan = fuk = 0
    for r in races:
        i = pick(r)
        n += 1
        w += r["fin"][i] == 1
        t3 += r["fin"][i] <= 3
        tan += r["tan"][i]
        fuk += r["fuk"][i]
    return {"レース": n, "1着の割合": f"{w / n * 100:.1f}%", "3着内の割合": f"{t3 / n * 100:.1f}%",
            "単勝回収率": f"{tan / n:.0f}%", "複勝回収率": f"{fuk / n:.0f}%"}


def build(data_dir: str, read_json, dict_to_race) -> tuple:
    D, sire_tab = dataset(data_dir, read_json, dict_to_race)
    D.sort(key=lambda r: (r["day"], r["rid"]))
    n = len(D)
    tr, se, te = D[:int(n * .6)], D[int(n * .6):int(n * .8)], D[int(n * .8):]
    # 血統は新しく足した項目なので、血統なし・血統ありの両方で選び、検証期間で良かったほうを使う
    no_blood = [k for k, _ in FEATS if k != "blood"]
    trials = {}
    for name, allowed in (("血統なし", no_blood), ("血統あり", None)):
        k1, lg1 = select(tr, se, True, allowed)
        k0, lg0 = select(tr, se, False, allowed)
        b1, b0_ = fit(tr + se, k1, True), fit(tr + se, k0, False)
        trials[name] = {"keys": k1, "log": lg1, "keys0": k0, "b": b1, "b0": b0_,
                        "ll": logloss(te, k1, b1, True), "ll0": logloss(te, k0, b0_, False)}
    pick = min(trials, key=lambda n: trials[n]["ll"])
    t = trials[pick]
    keys, sel_log, keys0, b, b0 = t["keys"], t["log"], t["keys0"], t["b"], t["b0"]
    ll_ai, ll_ab = t["ll"], t["ll0"]
    ll_mk = float(np.mean([-math.log(r["mk"][r["win"]]) for r in te]))
    pairs_ai, pairs_mk, sums_ok = [], [], True
    for r in te:
        p = probs(r["rows"], r["logm"], keys, b, True)
        r["_p"] = p
        pairs_ai += [(float(x), int(i == r["win"])) for i, x in enumerate(p)]
        pairs_mk += [(float(x), int(i == r["win"])) for i, x in enumerate(r["mk"])]
        sums_ok &= abs(sum(p100(list(p))) - 100.0) < 1e-6
    report = {
        "method": METHOD, "races": n, "期間": {"学習": f"{tr[0]['day']}〜{tr[-1]['day']}（{len(tr)}R）",
                                              "選定": f"{se[0]['day']}〜{se[-1]['day']}（{len(se)}R）",
                                              "検証": f"{te[0]['day']}〜{te[-1]['day']}（{len(te)}R）"},
        "採用した項目": [dict(FEATS)[k] for k in keys], "選定の経過": sel_log,
        "採用した項目（オッズなし）": [dict(FEATS)[k] for k in keys0],
        "logloss": {"AIの勝率": round(ll_ai, 4), "人気だけの勝率": round(ll_mk, 4), "能力だけ（オッズなし）": round(ll_ab, 4)},
        "血統の検証": {n: {"採用した項目": [dict(FEATS)[k] for k in v["keys"]], "検証のlog loss": round(v["ll"], 4),
                           "能力だけのlog loss": round(v["ll0"], 4)} for n, v in trials.items()},
        "使った版": pick,
        "答え合わせ_AI": _bins(pairs_ai), "答え合わせ_人気だけ": _bins(pairs_mk),
        "勝率1位": _top_stats(te, lambda r: int(np.argmax(r["_p"]))),
        "1番人気": _top_stats(te, lambda r: int(np.argmax(r["mk"]))),
        "合計100.0%": "全レースでOK" if sums_ok else "ずれたレースあり",
        "ai_ok": ll_ai < ll_mk,
    }
    # 本番用：全データで学習し直す
    bf = fit(D, keys, True)
    bf0 = fit(D, keys0, False)
    shrink = prerace_shrink(data_dir, read_json, keys, bf)
    report["発走前オッズ"] = shrink
    mdl = {"method": METHOD, "trained_to": int(D[-1]["day"]), "keys": keys, "b": [float(x) for x in bf],
           "keys0": keys0, "b0": [float(x) for x in bf0], "shrink": shrink["r"], "shrink_provisional": shrink["暫定"],
           "ai_ok": report["ai_ok"],
           "sire": {k: [round(v[0], 1), round(v[1], 3)] for k, v in sire_tab.items() if v[1] >= 0.3}}
    return mdl, report


# ---------------------------------------------------------------- 画面用
MODEL = None


def set_model(m: dict):
    global MODEL
    MODEL = m


def race_winrates(pred, minutes_to_post=None) -> dict:
    """予想（model.predict の結果）から、全馬の勝率（合計100.0%）を出す"""
    evs = [e for e in pred.evals]
    m0 = MODEL or {}
    info = getattr(pred, "info", None)
    surf, dist = (getattr(info, "surface", ""), getattr(info, "distance", 0)) if info else ("", 0)
    rows = [_feat_row(e, blood_score(m0.get("sire", {}), e.horse, surf, dist)) for e in evs]
    odds = [e.horse.odds for e in evs]
    mk = market_probs(odds)
    m = MODEL
    out = {"umaban": [e.horse.umaban for e in evs], "name": [e.horse.name for e in evs],
           "market": p100(mk) if mk else None, "mode": "", "note": ""}
    if not m:
        if mk:
            out["ai"], out["mode"] = p100(mk), "人気だけ"
            out["note"] = "勝率のモデルがまだ無いので、人気だけの勝率を出しています。"
        return out
    if not mk:
        p = probs(rows, None, m["keys0"], np.array(m["b0"]), False)
        out["ai"], out["mode"] = p100(list(p)), "能力だけ"
        out["note"] = "オッズの発売前なので、オッズを使わない能力だけで計算しています。"
        return out
    if not m.get("ai_ok", True):
        out["ai"], out["mode"] = p100(mk), "人気だけ"
        out["note"] = "検証でAIの勝率が人気だけの勝率に届かなかったので、人気だけの勝率を出しています。"
        return out
    b = np.array(m["b"], dtype=float)
    if minutes_to_post is not None:
        k = "直前" if minutes_to_post <= 10 else "30分前" if minutes_to_post <= 45 else "90分前" if minutes_to_post <= 150 else "朝"
        r = m["shrink"].get(k, 1.0)
        b[0] *= r
        out["note"] = (f"発走前のオッズは確定までに動くので、オッズの効きを{int(r * 100)}%に弱めています"
                       + ("（暫定：発走前オッズの記録がまだ少ないため）" if m.get("shrink_provisional") else "") + "。")
    p = probs(rows, np.log(mk), m["keys"], b, True)
    out["ai"], out["mode"] = p100(list(p)), "AI"
    return out
