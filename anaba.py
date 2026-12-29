# -*- coding: utf-8 -*-
"""
新AI（試験）と穴馬発掘AI。今までの予想（model.py）とは独立していて、model.py の計算や印は変えない。

考え方
- 人気（単勝オッズ）を出発点にして、過去のレースで効いた分だけ各馬の材料で上げ下げする（ロジスティック回帰）
  ＝人気が低いだけでは評価は上がらない
- 新AI：1着・2着以内・3着以内の確率を別々に学習
- 穴馬発掘AI：4番人気以下の馬だけで3着以内を学習し、6番人気以下の馬を評価する
  穴馬候補＝3着以内の見込みが20%以上で、人気から期待される確率を上回る馬
  2026-12-29の検証では、人気だけで同じ頭数を選んだ場合を上回れなかった → 画面には出さず、記録と毎晩の検証だけ続ける
- 騎手の成績などは、そのレースの日より前のレースだけで作る。検証は時系列（過去で学習→その後のレースで採点）
- 正則化の強さや候補の条件は固定（同じデータで何度も調整しない）

使えないデータ：不利・進路・出遅れの記録、調教、当日の時計。推測で埋めず、使っていない。
（前走の位置取りは通過順から「いつもより後ろだった」ことだけ分かる）
"""
from __future__ import annotations

import json
import math
import os
from collections import defaultdict
from datetime import datetime

import numpy as np

import model

METHOD = "ana-1"                 # 作り方の版（特徴量や条件を変えたら上げる）
MIN_POP, TRAIN_POP = 6, 4        # 穴馬の対象／学習に使う人気
CAND_P = 0.20                    # 穴馬候補の下限（3着以内の見込み）
C_REG = 0.01
BUNDLED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ana_model.json")

GROUPS = {
    "基礎能力": ["ability", "best", "pA", "tot", "cls"],
    "前走内容": ["last", "m1", "fin1", "hidden", "disap", "lateLast", "up", "last3f"],
    "展開": ["front", "hi", "lone", "bias", "pace"],
    "距離・コース": ["aptitude", "short", "long", "surfchg", "ven", "turn"],
    "騎手": ["jockey", "jkch"],
    "枠順": ["gate", "num"],
    "状態": ["weight", "freshness", "age", "rest", "quick", "extra", "fem", "old"],
    "経験": ["new", "np", "n"],
}
ANA_FEATS = [k for g in GROUPS.values() for k in g]
NEW_FEATS = ANA_FEATS + ["popfall", "lod"]


def _lg(p):
    p = min(max(p, 1e-4), 0.9999)
    return math.log(p / (1 - p))


# ---------------------------------------------------------------- 材料
def features(info, evals: list, p_ability: list) -> list:
    """1頭ごとの材料。evals は model.evaluate の結果、p_ability は能力だけで計算した3着以内の確率"""
    n, cur = len(evals), model.race_class_level(info)
    front = [model._runstyle(e.horse)[1] for e in evals]
    nf, nl = sum(s < .15 for s in front), sum(s < .35 for s in front)
    out = []
    for i, e in enumerate(evals):
        h, past = e.horse, e.horse.past
        p = past[0] if past else None
        f = {k: getattr(e, k) for k in ("ability", "aptitude", "jockey", "weight", "freshness", "age",
                                        "last3f", "extra", "bias", "gate", "pace")}
        f["tot"], f["pA"] = e.total, _lg(p_ability[i])
        perf = [v for v in (model._race_perf(q, cur) for q in past[:5]) if v is not None]
        f["best"], f["last"], f["new"] = (max(perf) if perf else -.2), (perf[0] if perf else 0.), (0. if past else 1.)
        f["m1"] = min(p.margin, 4) if p and p.margin is not None else 1.5
        fs1 = max((p.field_size or 12) - 1, 1) if p else 11
        f["fin1"] = (p.finish - 1) / fs1 if p and p.finish else .5
        f["hidden"] = 1. if p and p.finish and p.finish >= 6 and p.margin is not None and p.margin <= .7 else 0.
        f["popfall"] = max(-10, min(10, (h.popularity or 9) - p.popularity)) if p and p.popularity else 0.
        f["disap"] = (p.finish - p.popularity) / max(p.field_size or 12, 1) if p and p.finish and p.popularity else 0.
        dd = info.distance - p.distance if p and p.distance and info.distance and p.surface == info.surface else 0
        f["short"], f["long"] = max(0, -dd) / 400, max(0, dd) / 400
        f["surfchg"] = 1. if p and p.surface != info.surface else 0.
        sv = [q for q in past if q.venue == info.venue and q.surface == info.surface and q.finish]
        f["ven"] = sum(q.finish <= 3 for q in sv) / (len(sv) + 2) if sv else 0.
        f["turn"] = e.turn_diff if e.turn_diff is not None else 0.
        f["cls"] = model.past_class_level(p.grade, cur) - cur if p else 0.
        f["jkch"], f["front"] = e.jk_change, front[i]
        f["hi"] = front[i] if (nf >= 3 or nl >= max(5, n * .4)) else 0.
        f["lone"] = 1 - front[i] if nf <= 1 else 0.
        old = sorted((q.passing[0] - 1) / (q.field_size - 1) for q in past[1:5]
                     if q.passing and q.field_size and q.field_size > 1)
        ok = bool(p and p.passing and p.field_size and p.field_size > 1)
        f["lateLast"] = max(0., (p.passing[0] - 1) / (p.field_size - 1) - old[len(old) // 2] - .25) if ok and len(old) >= 2 else 0.
        f["up"] = (p.passing[0] - p.passing[-1]) / (p.field_size - 1) if ok else 0.
        iw = h.interval_weeks
        f["rest"], f["quick"] = (1. if iw and iw >= 12 else 0.), (1. if iw is not None and iw <= 2 and past else 0.)
        f["fem"], f["old"] = (1. if h.sex == "牝" else 0.), float(max(0, (h.age or 4) - 6))
        f["n"], f["num"] = n / 18, ((h.umaban or 1) - 1) / max(n - 1, 1)
        f["lod"], f["np"] = math.log(h.odds), min(len(past), 5) / 5
        out.append(f)
    return out


def _prepare(info, bias, race_date):
    """人気順をそろえて、能力だけの評価と人気からの確率を出す"""
    for i, h in enumerate(sorted(info.horses, key=lambda x: x.odds), 1):
        if h.popularity is None:
            h.popularity = i
    ev = model.evaluate(info, 0.0, bias=bias, race_date=race_date)
    pm = [e.p_market for e in ev]
    m2, m3 = model.place_probs(pm)
    return ev, features(info, ev, [e.p_top3 for e in ev]), list(zip(pm, m2, m3))


# ---------------------------------------------------------------- 学習（L2つきロジスティック回帰）
def _fit(X, y, c):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    S = (X - mu) / sd
    S[:, -1] *= 10                       # 最後の列＝人気からの確率。ここは縮めない
    A = np.column_stack([S, np.ones(len(S))])
    w = np.zeros(A.shape[1])
    reg = np.full(A.shape[1], 1.0)
    reg[-1] = 0.0
    for _ in range(60):
        p = 1 / (1 + np.exp(-np.clip(A @ w, -30, 30)))
        g = c * (A.T @ (p - y)) + reg * w
        hess = c * (A.T * (p * (1 - p))) @ A + np.diag(reg) + 1e-9 * np.eye(len(w))
        d = np.linalg.solve(hess, g)
        w -= d
        if np.abs(d).max() < 1e-8:
            break
    return {"mu": mu.round(6).tolist(), "sd": sd.round(6).tolist(), "w": w.round(7).tolist()}


def _score(m, X):
    S = (X - np.array(m["mu"])) / np.array(m["sd"])
    S[:, -1] *= 10
    z = S * np.array(m["w"][:-1])
    return 1 / (1 + np.exp(-(z.sum(1) + m["w"][-1]))), z


def _norm(p, k):
    return np.clip(p * k / p.sum(), 1e-4, .99)


def _train(rows, days=None):
    """rows（1頭1行）から4つのモデルを作る"""
    F, mk, rk, pop = rows["F"], rows["M"], rows["rank"], rows["pop"]
    ix = np.ones(len(rk), bool) if days is None else days
    lgm = np.log(np.clip(mk, 1e-4, .9999) / (1 - np.clip(mk, 1e-4, .9999)))
    new = [_fit(np.column_stack([F[ix], lgm[ix, t]]), (rk[ix] <= t + 1) * 1.0, C_REG) for t in range(3)]
    a = ix & (pop >= TRAIN_POP)
    cols = [NEW_FEATS.index(k) for k in ANA_FEATS]
    return {"new": new, "ana": _fit(np.column_stack([F[a][:, cols], lgm[a, 2]]), (rk[a] <= 3) * 1.0, C_REG)}


def _apply(mdl, F, M):
    """1レース分 → 1着・2着以内・3着以内の確率、穴AIの3着以内の確率、穴AIの項目ごとの寄与"""
    lgm = np.log(np.clip(M, 1e-4, .9999) / (1 - np.clip(M, 1e-4, .9999)))
    new = np.column_stack([_norm(_score(mdl["new"][t], np.column_stack([F, lgm[:, t]]))[0], min(t + 1, len(F)))
                           for t in range(3)])
    new[:, 1] = np.maximum(new[:, 1], new[:, 0])
    new[:, 2] = np.maximum(new[:, 2], new[:, 1])
    cols = [NEW_FEATS.index(k) for k in ANA_FEATS]
    pa, z = _score(mdl["ana"], np.column_stack([F[:, cols], lgm[:, 2]]))
    return new, pa, z


# ---------------------------------------------------------------- レースの分析（画面・記録用）
_MODEL = None


def set_model(m) -> None:
    global _MODEL
    if m and m.get("method") == METHOD and m.get("models"):
        _MODEL = m


def get_model():
    global _MODEL
    if _MODEL is None:
        try:
            with open(BUNDLED, encoding="utf-8") as f:
                _MODEL = json.load(f)
        except Exception:
            return None
    return _MODEL


def score100(p: float) -> int:
    """穴馬発掘スコア（0〜100）。3着以内の見込み40%で100点。人気薄の40%は滅多にない"""
    return int(round(min(p / 0.40, 1.0) * 100))


def analyze(info, bias=None, race_date=None):
    """
    return None（オッズが無い・頭数不足などで計算できない）または
    {"version", "horses": [馬番順でなく新AIの3着以内の確率順]}
    """
    mdl = get_model()
    if mdl is None or len(info.horses) < 5 or not all(h.odds and h.umaban for h in info.horses):
        return None
    ev, fs, mk = _prepare(info, bias, race_date)
    F = np.array([[f[k] for k in NEW_FEATS] for f in fs], float)
    new, pa, z = _apply(mdl["models"], F, np.array(mk))
    out = []
    for i, e in enumerate(ev):
        h, m3 = e.horse, mk[i][2]
        grp = {g: float(sum(z[i][ANA_FEATS.index(k)] for k in ks)) for g, ks in GROUPS.items()}
        x = {"umaban": h.umaban, "name": h.name, "odds": h.odds, "pop": h.popularity,
             "p1": float(new[i][0]), "p2": float(new[i][1]), "p3": float(new[i][2]), "market3": float(m3),
             "ana": None, "score": None, "cand": False}
        if (h.popularity or 0) >= MIN_POP:
            x.update(ana=float(pa[i]), score=score100(pa[i]), cand=bool(pa[i] >= CAND_P and pa[i] > m3), groups=grp)
            x["reasons"], x["conds"], x["risks"] = _explain(info, e, fs[i], grp, pa[i], m3)
        out.append(x)
    out.sort(key=lambda x: -x["p3"])
    return {"version": f'{mdl["method"]}/{mdl["trained_to"]}', "trained_to": mdl["trained_to"], "horses": out}


def _explain(info, e, f, g, p, m3):
    """理由は、実際のデータにあって、しかも計算でプラスに働いた項目のものだけを書く"""
    h = e.horse
    last = h.past[0] if h.past else None
    R, K, N = [], [], []
    if p > m3:
        R.append(f"3着以内の見込み{p * 100:.0f}%（人気から期待される確率は{m3 * 100:.0f}%）")
    if last:
        if f["hidden"] and g["前走内容"] > 0:
            R.append(f"前走{last.finish}着でも、勝ち馬とは{last.margin:.1f}秒差")
        if f["lateLast"] > 0.05 and g["前走内容"] > 0:
            R.append("前走はいつもより後ろの位置取りだった（通過順から）")
        if last.finish and last.finish <= 3 and g["前走内容"] > 0:
            R.append(f"前走{last.finish}着（{last.popularity}番人気）" if last.popularity else f"前走{last.finish}着")
        if f["cls"] >= .5 and g["基礎能力"] > 0:
            R.append("前走は今回より格上のレース")
        if f["short"] >= .5 and g["距離・コース"] > 0:
            R.append(f"前走から{last.distance - info.distance}mの距離短縮")
    if f["last3f"] >= .3 and g["前走内容"] > 0:
        R.append("今回と近い条件での上がり3Fがメンバー上位")
    if g["距離・コース"] > 0 and e.same_cond_record:
        a, b = map(int, e.same_cond_record.split("/"))
        if a:
            R.append(f"今回と同じ馬場・近い距離で3着以内{a}回（{b}戦）")
    if f["ven"] > 0 and g["距離・コース"] > 0:
        R.append(f"{info.venue}で3着以内の実績あり")
    if g["騎手"] > 0 and e.jk_change == 1:
        R.append(f"人気以上に持ってくる騎手（{h.jockey}）への乗り替わり")
    elif g["騎手"] > 0.03 and e.jk_rank in ("S", "A"):
        R.append(f"騎手ランク{e.jk_rank}（{h.jockey}）")
    if g["状態"] > 0.03 and h.interval_weeks is not None and h.interval_weeks < 12:
        R.append("間隔・斤量・年齢の組み合わせがプラス")
    up = [k for k, v in sorted(g.items(), key=lambda t: -t[1]) if v > 0.03 and k != "経験"][:2]
    if up:
        R.append("計算でプラスが大きい項目：" + "・".join(up))

    if f["front"] < .35:
        K.append("前のほうの位置を取れること（近走は先行タイプ）")
    elif h.past:
        K.append("前が速くなって差しが届くこと（近走は後ろから行くタイプ）")
    if e.going_runs and e.going_fit >= .05 and not e.wet_today:
        K.append(f"雨で馬場が重くなること（重・不良{e.going_runs}戦の内容が良馬場より上）")

    if len(h.past) < 3:
        N.append(f"過去のレースが{len(h.past)}戦分しかなく、評価がぶれやすい")
    if h.interval_weeks and h.interval_weeks >= 12:
        N.append(f"休み明け（{h.interval_weeks}週ぶり）")
    if f["surfchg"]:
        N.append(f"前走と違う{'芝' if info.surface == '芝' else 'ダート'}のレース")
    if f["long"] >= .75 and last:
        N.append(f"前走から{info.distance - last.distance}mの距離延長")
    if last and last.margin is not None and last.margin >= 2:
        N.append(f"前走は勝ち馬から{last.margin:.1f}秒差の負け")
    if e.jk_change == -1:
        N.append(f"騎手の弱化（{last.jockey}→{h.jockey}）")
    if (h.age or 0) >= 7:
        N.append(f"{h.age}歳で年齢の影響が出やすい")
    dn = [k for k, v in sorted(g.items(), key=lambda t: t[1]) if v < -0.05 and k != "経験"][:2]
    if dn:
        N.append("計算でマイナスの項目：" + "・".join(dn))
    N.append(f"見込みどおりでも、{100 - p * 100:.0f}%は4着以下")
    return R[:5], K, N[:5]


# ---------------------------------------------------------------- 過去レースから表を作る
def dataset(data_dir: str, read_json, dict_to_race) -> dict:
    """集めた過去レースを1頭1行の表にする（日付順。騎手の成績は、その日より前のレースだけで作る）"""
    import validate
    races = validate.load_history(data_dir, read_json, dict_to_race)
    have = {r[1].race_id for r in races}
    root = os.path.join(data_dir, "results")          # 開催日に自分で記録したレースも足す
    for day in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        for fn in sorted(os.listdir(os.path.join(root, day))):
            rid = fn[:12]
            ent = next((q for q in (os.path.join(data_dir, "entries", day, f"{rid}_{s}.json.gz") for s in ("morning", "eve"))
                        if os.path.exists(q)), None)
            if rid in have or not ent:
                continue
            try:
                res, raw = read_json(os.path.join(root, day, fn))["result"], read_json(ent)["race"]
                if res and res.get("order"):
                    races.append((day, dict_to_race(raw), res, raw))
            except Exception:
                continue
    races.sort(key=lambda r: r[0])
    by_day = defaultdict(list)
    for r in races:
        by_day[r[0]].append(r)
    F, M, meta, keep = [], [], [], model.JOCKEY_STATS
    prior, nr = [], 0
    try:
        for day in sorted(by_day):
            model.JOCKEY_STATS = model.build_jockey_stats(prior) if prior else {}
            prior += [(r[3], r[2]) for r in by_day[day]]
            lst = [{"race_id": i.race_id, "venue": i.venue, "time": i.start_time or "",
                    "course": f"{i.surface}{i.distance or ''}m", "_res": s} for _, i, s, _ in by_day[day]]
            res_of = {x["race_id"]: x["_res"] for x in lst}
            for (_, info, res, _), t in zip(by_day[day], lst):
                ids = {o["horse_id"]: o for o in res["order"]}
                hs = []
                for h in info.horses:
                    o = ids.get(h.horse_id)
                    if o and o.get("odds"):
                        h.umaban, h.waku, h.odds, h.popularity = o["umaban"], o.get("waku") or h.waku, o["odds"], o.get("pop")
                        hs.append(h)
                # 結果に上位の馬しか入っていないレース（確定直後の取得）は使わない。
                # 負けた馬が消えて成績が良く見えてしまうため
                if len(hs) < 0.75 * len(info.horses):
                    continue
                info.horses = hs
                if len(hs) < 5 or info.surface not in ("芝", "ダ"):
                    continue
                bias, rd = model.bias_for(t, lst, res_of.get), datetime.strptime(day, "%Y%m%d").date()
                _, fs, mk = _prepare(info, bias, rd)
                cur = model.predict(info, {}, {}, market_weight=0.5, bias=bias, race_date=rd).evals   # 今のAI
                fuku = {c[0]: y for c, y in res["payouts"].get("複勝", [])}
                for h, f, m, e in zip(hs, fs, mk, cur):
                    r = str(ids[h.horse_id]["rank"])
                    F.append([f[k] for k in NEW_FEATS])
                    M.append(m)
                    meta.append((nr, int(day), int(r) if r.isdigit() else 99, h.popularity or 99, h.odds, e.p_win, e.p_top2,
                                 e.p_top3, e.mark == "☆", fuku.get(h.umaban, 0) / 100))
                nr += 1
    finally:
        model.JOCKEY_STATS = keep
    a = np.array(meta, float)
    return {"F": np.array(F, float), "M": np.array(M, float), "race": a[:, 0].astype(int), "day": a[:, 1].astype(int),
            "rank": a[:, 2], "pop": a[:, 3], "odds": a[:, 4], "C": a[:, 5:8], "star": a[:, 8] > 0, "fuku": a[:, 9]}


# ---------------------------------------------------------------- 時系列の検証
def _ll(p, y):
    p = np.clip(p, 1e-4, .9999)
    return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())


def backtest(rows: dict) -> dict:
    """最初の約35%で学習→次の期間で採点、を4回くり返す（学習に使うのは必ず採点より前の日）"""
    days = sorted(set(rows["day"].tolist()))
    cnt = {d: len(set(rows["race"][rows["day"] == d].tolist())) for d in days}
    total, acc, cuts, need = sum(cnt.values()), 0, [], [.36, .52, .68, .84]
    for d in days:
        if need and acc >= total * need[0]:
            cuts.append(d)
            need.pop(0)
        acc += cnt[d]
    edges = cuts + [99999999]
    N, A = np.full((len(rows["day"]), 3), np.nan), np.full(len(rows["day"]), np.nan)
    for lo, hi in zip(edges, edges[1:]):
        m = _train(rows, rows["day"] < lo)
        for r in np.unique(rows["race"][(rows["day"] >= lo) & (rows["day"] < hi)]):
            ix = np.where(rows["race"] == r)[0]
            N[ix], A[ix], _ = _apply(m, rows["F"][ix], rows["M"][ix])
    te = np.where(~np.isnan(A))[0]
    race, rk, pop, od, fuku = (rows[k][te] for k in ("race", "rank", "pop", "odds", "fuku"))
    M, C, star, N, A = rows["M"][te], rows["C"][te], rows["star"][te], N[te], A[te]
    y3, uniq = (rk <= 3) * 1.0, np.unique(race)
    groups = [np.where(race == r)[0] for r in uniq]
    last = rows["day"][te] >= edges[-2]                 # 一番新しい期間（採用の判定に使う）
    pct = lambda v: round(float(v) * 100, 1)

    def honmei(P):
        w, b = [g[np.argmax(P[g, 0])] for g in groups], [g[np.argmax(P[g, 2])] for g in groups]
        return {"1着的中率": pct((rk[w] == 1).mean()), "3着内的中率": pct(y3[b].mean()), "複勝回収率": pct(fuku[b].mean()),
                "外れ度": round(_ll(P[:, 2], y3), 4), "外れ度_1着": round(_ll(P[:, 0], (rk == 1) * 1.0), 4),
                "外れ度_2着内": round(_ll(P[:, 1], (rk <= 2) * 1.0), 4), "_b": np.array(b)}
    H = {"今のAI": honmei(C), "人気だけ": honmei(M), "新AI": honmei(N)}
    d = y3[H["新AI"]["_b"]] - y3[H["今のAI"]["_b"]]
    diff = {"差": pct(d.mean()), "誤差": pct(d.std() / len(d) ** .5)}
    d2 = y3[H["新AI"]["_b"]] - y3[H["人気だけ"]["_b"]]
    diff_m = {"差": pct(d2.mean()), "誤差": pct(d2.std() / len(d2) ** .5)}

    def pack(q):
        q = np.asarray(q)
        q = np.where(q)[0] if q.dtype == bool else q
        if not len(q):
            return {"頭数": 0}
        return {"頭数": int(len(q)), "3着内率": pct(y3[q].mean()), "人気からの期待": pct(M[q, 2].mean()),
                "複勝回収率": pct(fuku[q].mean()), "誤差": pct(fuku[q].std() / len(q) ** .5)}
    low = pop >= MIN_POP
    cand = low & (A >= CAND_P) & (A > M[:, 2])
    # 公平な比較：人気だけ（オッズが低い順）で、候補と同じ頭数を選んだ場合
    li = np.where(low)[0]
    same = np.zeros(len(te), bool)
    same[li[np.argsort(-M[li, 2])][:int(cand.sum())]] = True
    found = lambda q: pct(y3[q].sum() / max(y3[low].sum(), 1))
    ana = {"新しい穴馬候補": {**pack(cand), "発見率": found(cand), "レース数": int(len(np.unique(race[cand])))},
           "人気だけで同じ頭数": {**pack(same), "発見率": found(same), "レース数": int(len(np.unique(race[same])))},
           "今の☆": {**pack(star), "発見率": found(star & low), "レース数": int(len(np.unique(race[star])))},
           "6番人気以下すべて": {**pack(low), "発見率": 100.0, "レース数": len(uniq)}}
    rng, cd = np.random.default_rng(0), []          # レース単位で引き直して、差の誤差を見積もる
    tab = np.array([[y3[g[cand[g]]].sum(), cand[g].sum(), y3[g[same[g]]].sum(), same[g].sum()] for g in groups])
    for _ in range(500):
        t = tab[rng.integers(0, len(tab), len(tab))].sum(0)
        cd.append(t[0] / max(t[1], 1) - t[2] / max(t[3], 1))
    t = tab.sum(0)
    ana_diff = {"差": pct(t[0] / max(t[1], 1) - t[2] / max(t[3], 1)), "誤差": pct(np.std(cd))}
    band = lambda v, es, f: [{"区分": f(a, b), **pack(low & (v >= a) & (v < b))} for a, b in zip(es, es[1:])]
    calib = []
    for a in range(0, 10):
        row = {"見込み": f"{a * 10}〜{a * 10 + 10}%"}
        for nm, P in (("今のAI", C[:, 2]), ("新AI", N[:, 2])):
            q = (P >= a / 10) & (P < a / 10 + .1)
            row[nm] = f"{P[q].mean() * 100:.0f}% → {y3[q].mean() * 100:.0f}%" if q.sum() >= 20 else "-"
        calib.append(row)
    by = lambda v, es, f, P: [{"区分": f(a, b), **pack(np.array([i for i in P if a <= v[i] < b], int))} for a, b in zip(es, es[1:])]
    pf, of = lambda a, b: f"{a}番人気" if b == a + 1 else f"{a}〜{b - 1}番人気" if b < 99 else f"{a}番人気〜", \
        lambda a, b: f"{a}〜{b}倍" if b < 9999 else f"{a}倍〜"
    out = {"method": METHOD, "races": len(uniq), "from": int(rows["day"][te].min()), "to": int(rows["day"].max()),
           "train_from": int(rows["day"].min()),
           "honmei": {k: {a: b for a, b in v.items() if a != "_b"} for k, v in H.items()}, "diff": diff, "diff_market": diff_m,
           "ana": ana, "ana_diff": ana_diff,
           # 人気だけで選ぶより、誤差の2倍以上はっきり良いときだけ画面に穴馬候補を出す
           "ana_ok": bool(cand.sum() >= 500 and ana_diff["差"] > 2 * ana_diff["誤差"]), "score": band(A, [0, .05, .1, .15, .2, .25, .3, 1.01], lambda a, b: f"{score100(a)}〜{score100(b) if b <= .4 else 100}点"),
           "ana_pop": band(np.where(cand, pop, -1), [6, 8, 10, 99], pf), "ana_odds": band(np.where(cand, od, -1), [1, 15, 20, 30, 9999], of),
           "pop": {k: by(pop, [1, 2, 3, 4, 6, 99], pf, H[k]["_b"]) for k in ("今のAI", "新AI")},
           "odds": {k: by(od, [1, 2, 3, 5, 10, 9999], of, H[k]["_b"]) for k in ("今のAI", "新AI")}, "calib": calib,
           "last": {"今のAI": round(_ll(C[last, 2], y3[last]), 4), "人気だけ": round(_ll(M[last, 2], y3[last]), 4),
                    "新AI": round(_ll(N[last, 2], y3[last]), 4), "穴AI": round(_ll(A[last & low], y3[last & low]), 4),
                    "穴_人気だけ": round(_ll(M[last & low, 2], y3[last & low]), 4),
                    "穴_今のAI": round(_ll(C[last & low, 2], y3[last & low]), 4)},
           "note": "オッズはレース確定後の最終オッズ。実戦では締切前のオッズなので、少し下がることがある。"}
    lt = out["last"]
    out["ok"] = lt["新AI"] < lt["今のAI"] and lt["新AI"] <= lt["人気だけ"] + .001 and lt["穴AI"] <= lt["穴_人気だけ"] + .001
    return out


def build(data_dir: str, read_json, dict_to_race) -> tuple:
    """学習して (モデル, 検証結果) を返す"""
    rows = dataset(data_dir, read_json, dict_to_race)
    bt = backtest(rows)
    mdl = {"method": METHOD, "trained_from": int(rows["day"].min()), "trained_to": int(rows["day"].max()),
           "races": int(rows["race"].max()) + 1, "models": _train(rows)}
    return mdl, bt
