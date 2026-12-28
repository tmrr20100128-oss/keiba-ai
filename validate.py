# -*- coding: utf-8 -*-
"""
予想の要素ごとの効き目を、集めた過去レース（history）で確かめる（ネットへのアクセスなし）

やり方
- オッズは使わない（過去データのオッズはレース後の確定オッズなので、使うと未来の情報が混ざる）
  → AIの「能力値だけ」の評価で比べる
- 騎手の成績表は、そのレースの日より前のレースだけで作る（ウォークフォワード）
- 今日の馬場傾向は、同じ日のそれより前のレースの結果だけで出す
- 要素を1つずつ外した（重み0にした）版と、今の版を比べる
  ◎の勝率・3着内率（高いほど良い）と、勝ち馬に付けた確率の対数損失（低いほど良い）を見る
- 期間の前半と後半に分けても同じ傾向なら「効いている／逆効果」と判断する
"""
from __future__ import annotations

import math
import os
from datetime import datetime

import model


KS = [1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0]
LABEL = {
    "aptitude": "コース・距離適性", "pace": "展開（脚質×ペース）", "jockey": "騎手", "gate": "枠",
    "weight": "斤量", "freshness": "間隔・馬体重", "age": "年齢", "last3f": "上がりの速さ",
    "extra": "条件変化（距離短縮・回り・季節・乗り替わり）", "bias": "今日の馬場傾向",
}


def _softmax(xs, k):
    m = max(xs)
    ex = [math.exp(k * (x - m)) for x in xs]
    s = sum(ex)
    return [x / s for x in ex]


def load_history(data_dir: str, read_json, dict_to_race) -> list:
    """[(日付, RaceInfo, 結果)] 日付順"""
    out = []
    root = os.path.join(data_dir, "history")
    if not os.path.isdir(root):
        return out
    for day in sorted(os.listdir(root)):
        for f in sorted(os.listdir(os.path.join(root, day))):
            try:
                d = read_json(os.path.join(root, day, f))
            except Exception:
                continue
            res = d.get("result")
            if not res or not res.get("order"):
                continue
            try:
                info = dict_to_race(d["race"])
            except Exception:
                continue
            out.append((day, info, res, d["race"]))
    return out


def run(data_dir: str, read_json, dict_to_race) -> dict:
    races = load_history(data_dir, read_json, dict_to_race)
    if not races:
        return {"races": 0}
    dates = sorted({r[0] for r in races})
    half = dates[len(dates) // 2] if len(dates) > 1 else dates[0]

    # 同じ日のレース一覧（馬場傾向用）と結果
    by_day = {}
    for day, info, res, raw in races:
        by_day.setdefault(day, []).append({
            "race_id": info.race_id, "venue": info.venue, "time": info.start_time or "",
            "course": f"{info.surface}{info.distance or ''}m", "_res": res})

    variants = ([("現在の予想", None)] + [(f"{LABEL[k]}なし", k) for k in LABEL if model.W.get(k, 0) > 0]
                + [("騎手成績表なし（騎手ランクだけ）", "jstats")]
                + [("近走を着順だけで評価", "pos:1.0"), ("近走を着順7：着差3", "pos:0.7"),
                   ("近走を着順2：着差8", "pos:0.2"), ("近走を着差だけで評価", "pos:0.0")]
                + [("展開を加えた版（前の0.25）", "add:pace:0.25"),
                   ("道悪の得意不得意を加えた版", "add:going"), ("回りの苦手×外枠を加えた版", "add:turngate"),
                   ("騎手の強化・弱化を加えた版", "add:jchange:0.15")])
    acc = {name: {"n": 0, "win": 0, "top3": 0, "ll": {k: 0.0 for k in KS},
                  "h": {"前半": [0, 0, 0], "後半": [0, 0, 0]}, "per": []} for name, _ in variants}
    fav = {"n": 0, "win": 0, "top3": 0}
    base_w = dict(model.W)
    base_pos = model.PERF_POS_W
    saved_stats = model.JOCKEY_STATS
    prior_pairs = []
    cur_day = None
    try:
        for day, info, res, raw in races:
            if day != cur_day:
                # その日より前のレースだけで騎手の成績表を作る
                model.JOCKEY_STATS = model.build_jockey_stats(prior_pairs) if prior_pairs else {}
                prior_pairs += [(r[3], r[2]) for r in races if r[0] == day]
                cur_day = day
                day_stats = model.JOCKEY_STATS
            rank = {o["umaban"]: o["rank"] for o in res["order"]}
            ids = {o["horse_id"]: o for o in res["order"]}
            horses = []
            for h in info.horses:
                o = ids.get(h.horse_id)
                if not o:
                    continue
                h.umaban, h.waku = o["umaban"], o.get("waku") or h.waku
                h.odds = None          # オッズは使わない
                horses.append(h)
            info.horses = horses
            if len(horses) < 5 or not any(str(rank.get(h.umaban)) == "1" for h in horses):
                continue
            lst = by_day[day]
            target = next((r for r in lst if r["race_id"] == info.race_id), None)
            res_of = {r["race_id"]: r["_res"] for r in lst}
            bias = model.bias_for(target, lst, lambda x: res_of.get(x)) if target else None
            rdate = datetime.strptime(day, "%Y%m%d").date()
            part = "前半" if day < half else "後半"
            for p in res["order"]:
                if p.get("pop") == 1 and str(p.get("rank")).isdigit():
                    fav["n"] += 1
                    fav["win"] += int(p["rank"]) == 1
                    fav["top3"] += int(p["rank"]) <= 3
                    break
            for name, key in variants:
                model.W.clear()
                model.W.update(base_w)
                model.JOCKEY_STATS = day_stats
                model.PERF_POS_W = base_pos
                if key == "jstats":
                    model.JOCKEY_STATS = {}
                elif key and key.startswith("pos:"):
                    model.PERF_POS_W = float(key[4:])
                elif key and key.startswith("add:"):
                    _, k2, *wv = key.split(":")
                    model.W[k2] = float(wv[0]) if wv else 0.6
                elif key:
                    model.W[key] = 0.0
                evs = model.evaluate(info, 0.0, bias=bias, race_date=rdate)
                tot = [e.total for e in evs]
                hon = max(range(len(evs)), key=lambda i: tot[i])
                r_hon = str(rank.get(evs[hon].horse.umaban, ""))
                w_idx = next(i for i, e in enumerate(evs) if str(rank.get(e.horse.umaban)) == "1")
                a = acc[name]
                a["n"] += 1
                a["win"] += r_hon == "1"
                a["top3"] += r_hon in ("1", "2", "3")
                for k in KS:
                    a["ll"][k] += -math.log(max(_softmax(tot, k)[w_idx], 1e-9))
                hh = a["h"][part]
                l3 = -math.log(max(_softmax(tot, 3.0)[w_idx], 1e-9))
                hh[0] += 1
                hh[1] += r_hon in ("1", "2", "3")
                hh[2] += l3
                a["per"].append((part, l3))
    finally:
        model.W.clear()
        model.W.update(base_w)
        model.PERF_POS_W = base_pos
        model.JOCKEY_STATS = saved_stats

    rows = []
    for name, _ in variants:
        a = acc[name]
        if not a["n"]:
            continue
        bk = min(KS, key=lambda k: a["ll"][k])
        rows.append({
            "版": name, "レース数": a["n"],
            "◎勝率": round(a["win"] / a["n"] * 100, 1),
            "◎3着内率": round(a["top3"] / a["n"] * 100, 1),
            "対数損失": round(a["ll"][bk] / a["n"], 4),
            "前半◎3着内率": round(a["h"]["前半"][1] / a["h"]["前半"][0] * 100, 1) if a["h"]["前半"][0] else None,
            "後半◎3着内率": round(a["h"]["後半"][1] / a["h"]["後半"][0] * 100, 1) if a["h"]["後半"][0] else None,
            "前半対数損失": round(a["h"]["前半"][2] / a["h"]["前半"][0], 4) if a["h"]["前半"][0] else None,
            "後半対数損失": round(a["h"]["後半"][2] / a["h"]["後半"][0], 4) if a["h"]["後半"][0] else None,
        })
    base = rows[0] if rows else None
    base_per = acc[variants[0][0]]["per"]
    for r in rows[1:]:
        # レースごとに「外した版 − 今の版」の損失の差をとり、偶然でない差（約2標準誤差以上）か、
        # さらに前半・後半で向きがそろっているかを見る。マイナス＝外すと良くなる
        per = acc[r["版"]]["per"]
        diffs = [b[1] - a[1] for a, b in zip(base_per, per)]
        n = len(diffs)
        mean = sum(diffs) / n if n else 0.0
        sd = (sum((x - mean) ** 2 for x in diffs) / (n - 1)) ** 0.5 if n > 1 else 0.0
        se = sd / n ** 0.5 if n else 0.0
        halves = []
        for p in ("前半", "後半"):
            ds = [b[1] - a[1] for a, b in zip(base_per, per) if a[0] == p]
            halves.append(sum(ds) / len(ds) if ds else 0.0)
        r["差（外した版−今）"] = round(mean, 4)
        r["標準誤差"] = round(se, 4)
        change = "近走を" in r["版"] or "加えた版" in r["版"]
        if se > 0 and mean < -2 * se and all(h < 0 for h in halves):
            r["判定"] = "こちらのほうが良い" if change else "逆効果の疑い（外すと良くなる）"
        elif se > 0 and mean > 2 * se and all(h > 0 for h in halves):
            r["判定"] = "今のほうが良い" if change else "効いている（外すと悪くなる）"
        else:
            r["判定"] = "はっきりしない（差が偶然の範囲）"
    return {
        "races": base["レース数"] if base else 0, "days": len(dates), "from": dates[0], "to": dates[-1],
        "rows": rows,
        "favorite": {"レース数": fav["n"], "勝率": round(fav["win"] / fav["n"] * 100, 1) if fav["n"] else None,
                     "3着内率": round(fav["top3"] / fav["n"] * 100, 1) if fav["n"] else None},
        "note": "オッズを使わないAI単独の評価。1番人気は確定オッズでの人気（参考）。対数損失は低いほど良い。",
    }
