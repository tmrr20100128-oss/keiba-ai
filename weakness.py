# -*- coding: utf-8 -*-
"""
予想の弱点分析と、穴馬の選び方の検証（毎晩、集めた過去レースで実行。ネットへのアクセスなし）

- validate.py と同じウォークフォワード：騎手の成績表はその日より前のレースだけ、馬場傾向は同じ日の前のレースだけ
- AIの確率はオッズを使わない評価（過去データのオッズはレース後の確定オッズなので）
- 穴馬の選び方は「人気薄（6番人気以下）から1レース1頭」を、いくつかの方法で選んで比べる
  （人気薄の中で一番人気の馬・AIの確率が一番高い馬・確定オッズ×AIの組み合わせ）
  市場（オッズ）より良い選び方が見つかったときだけ、穴馬AIとして画面に出すことを検討する
"""
from __future__ import annotations

import collections
import math
from datetime import datetime

import model
import validate


def _rows(races: list) -> list:
    by_day = {}
    for day, info, res, raw in races:
        by_day.setdefault(day, []).append({
            "race_id": info.race_id, "venue": info.venue, "time": info.start_time or "",
            "course": f"{info.surface}{info.distance or ''}m", "_res": res})
    saved = model.JOCKEY_STATS
    prior, cur, rows = [], None, []
    try:
        for day, info, res, raw in races:
            if day != cur:
                model.JOCKEY_STATS = model.build_jockey_stats(prior) if prior else {}
                prior += [(r[3], r[2]) for r in races if r[0] == day]
                cur = day
            om = {o["horse_id"]: o for o in res["order"]}
            hs = []
            for h in info.horses:
                o = om.get(h.horse_id)
                if not o:
                    continue
                h.umaban, h.waku = o["umaban"], o.get("waku") or h.waku
                h.odds = None
                hs.append(h)
            info.horses = hs
            if len(hs) < 5:
                continue
            lst = by_day[day]
            target = next((r for r in lst if r["race_id"] == info.race_id), None)
            res_of = {r["race_id"]: r["_res"] for r in lst}
            bias = model.bias_for(target, lst, lambda x: res_of.get(x)) if target else None
            evs = model.evaluate(info, 0.0, bias=bias, race_date=datetime.strptime(day, "%Y%m%d").date())
            tot = [e.total for e in evs]
            p = validate._softmax(tot, 3.0)
            order = sorted(range(len(evs)), key=lambda i: -tot[i])
            airank = {evs[i].horse.umaban: k + 1 for k, i in enumerate(order)}
            fuku = {tuple(k)[0]: v for k, v in res.get("payouts", {}).get("複勝", [])}
            tan = {tuple(k)[0]: v for k, v in res.get("payouts", {}).get("単勝", [])}
            for i, e in enumerate(evs):
                o = om.get(e.horse.horse_id)
                if not o or not o.get("pop"):
                    continue
                rows.append({"rid": info.race_id, "day": day, "surf": info.surface, "dist": info.distance or 0,
                             "N": len(evs), "cls": raw.get("class_text", ""), "pop": o["pop"], "odds": o.get("odds"),
                             "fin": int(o["rank"]) if str(o["rank"]).isdigit() else 99,
                             "fuk": fuku.get(e.horse.umaban, 0), "tan": tan.get(e.horse.umaban, 0),
                             "airank": airank[e.horse.umaban], "p": p[i]})
    finally:
        model.JOCKEY_STATS = saved
    return rows


def run(data_dir: str, read_json, dict_to_race) -> dict:
    races = validate.load_history(data_dir, read_json, dict_to_race)
    if not races:
        return {"races": 0}
    rows = _rows(races)
    days = sorted({r["day"] for r in rows})
    half = days[len(days) // 2]
    by_race = collections.defaultdict(list)
    for r in rows:
        by_race[r["rid"]].append(r)
    by_race = {k: v for k, v in by_race.items() if any(h["fin"] == 1 for h in v)}
    n = len(by_race)

    # 1) 外れ方の分類
    c = collections.Counter()
    cond = collections.defaultdict(lambda: [0, 0])
    for hs in by_race.values():
        hon = min(hs, key=lambda h: h["airank"])
        top3 = [h for h in hs if h["fin"] <= 3]
        c["◎が1着"] += hon["fin"] == 1
        c["◎が3着以内"] += hon["fin"] <= 3
        c["◎が6着以下に大敗"] += hon["fin"] >= 6
        for h in top3:
            if h["airank"] > 5:
                c[f"{h['fin']}着馬をAIが6番手以下にしていた"] += 1
            if h["pop"] >= 6:
                c["人気薄（6番人気以下）の好走：AIも6番手以下" if h["airank"] > 5 else "人気薄の好走：AIが5番手以内で拾えた"] += 1
        if {h["airank"] for h in top3} == {1, 2, 3}:
            c["AIの上位3頭がそのまま3着以内（順番違い含む）"] += 1
        h0 = hs[0]
        keys = ["芝" if h0["surf"] == "芝" else "ダート" if h0["surf"] == "ダ" else "障害",
                "短距離（〜1400m）" if h0["dist"] <= 1400 else "中距離（〜2000m）" if h0["dist"] <= 2000 else "長距離（2100m〜）",
                "新馬・未勝利" if ("新馬" in h0["cls"] or "未勝利" in h0["cls"]) else "それ以外のクラス",
                "10頭以下" if h0["N"] <= 10 else "11〜14頭" if h0["N"] <= 14 else "15頭以上"]
        for k in keys:
            cond[k][0] += 1
            cond[k][1] += hon["fin"] <= 3
    misses = [{"項目": k, "件数": v, "割合": f"{v / n * 100:.1f}%"} for k, v in c.most_common()]
    by_cond = [{"条件": k, "レース": a, "◎の3着内率": f"{b / a * 100:.1f}%"} for k, (a, b) in cond.items()]

    # 2) 人気別・オッズ帯別（AIの◎）と、確率の当たり具合
    pop_tab = collections.defaultdict(lambda: [0, 0, 0])
    for hs in by_race.values():
        hon = min(hs, key=lambda h: h["airank"])
        g = "1番人気" if hon["pop"] == 1 else "2〜3番人気" if hon["pop"] <= 3 else "4〜6番人気" if hon["pop"] <= 6 else "7番人気以下"
        t = pop_tab[g]
        t[0] += 1
        t[1] += hon["fin"] <= 3
        t[2] += hon["fuk"]
    by_pop = [{"◎の人気": k, "レース": v[0], "3着内率": f"{v[1] / v[0] * 100:.1f}%", "複勝回収率": f"{v[2] / v[0]:.0f}%"}
              for k, v in sorted(pop_tab.items())]
    cal = collections.defaultdict(lambda: [0, 0.0, 0])
    for r in rows:
        b = min(int(r["p"] * 100 // 5) * 5, 40)
        cal[b][0] += 1
        cal[b][1] += r["p"]
        cal[b][2] += r["fin"] == 1
    calib = [{"AIの勝率": f"{b}〜{b + 5}%" if b < 40 else "40%〜", "頭数": v[0],
              "AIの予想（平均）": f"{v[1] / v[0] * 100:.1f}%", "実際の勝率": f"{v[2] / v[0] * 100:.1f}%"}
             for b, v in sorted(cal.items())]

    # 3) 穴馬の選び方（人気薄から1レース1頭）
    def pick(fn, label):
        out = {"前半": [0, 0, 0], "後半": [0, 0, 0]}
        for hs in by_race.values():
            cand = [h for h in hs if h["pop"] >= 6 and h["fin"] < 99 and h["odds"]]
            if not cand:
                continue
            h = max(cand, key=fn)
            o = out["前半" if h["day"] < half else "後半"]
            o[0] += 1
            o[1] += h["fin"] <= 3
            o[2] += h["fuk"]
        row = {"選び方": label}
        for part, v in out.items():
            row[f"{part} 3着内率"] = f"{v[1] / v[0] * 100:.1f}%" if v[0] else "-"
            row[f"{part} 複勝回収率"] = f"{v[2] / v[0]:.0f}%" if v[0] else "-"
        return row, out
    tests = [(lambda h: -h["pop"], "人気薄の中で一番人気の馬（市場の評価）"),
             (lambda h: h["p"], "AIの確率が一番高い人気薄"),
             (lambda h: (1 / h["odds"]) * h["p"] ** 0.25, "オッズ×AI（AIを少し足す）"),
             (lambda h: (1 / h["odds"]) * h["p"] ** 0.5, "オッズ×AI（AIを半分足す）")]
    ana, raw = [], {}
    for fn, label in tests:
        row, o = pick(fn, label)
        ana.append(row)
        raw[label] = o
    base = raw[tests[0][1]]
    better = [lab for lab, o in raw.items() if lab != tests[0][1] and all(
        o[p][0] and base[p][0] and o[p][1] / o[p][0] > base[p][1] / base[p][0] and o[p][2] / o[p][0] > base[p][2] / base[p][0]
        for p in ("前半", "後半"))]
    return {"races": n, "from": days[0], "to": days[-1], "misses": misses, "by_cond": by_cond, "by_pop": by_pop,
            "calibration": calib, "ana_picks": ana, "ana_better_than_market": better,
            "note": "AIの確率はオッズを使わない評価。穴馬の比較はレース後の確定オッズを使うので、実際より市場がやや有利。"
                    "市場の選び方を前半・後半とも3着内率と複勝回収率で上回った選び方だけが『採用候補』。"}
