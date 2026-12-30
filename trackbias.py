"""
トラックバイアス（その日の馬場の有利不利）の自動検出と、その効き目の検証

映像は使わず、その日に終わったレースの結果（4コーナーの通過順・馬番・人気）だけから出す。
人気から見込める好走率との差（残差）を、位置取り・馬番に対して回帰して「偏り」とする。
4コーナーで前にいた馬はふだんから残りやすいので、過去の日の「ふだんの傾き」を引いて
今日だけの偏りにする。レース数が少ないほど 0 に寄せる（縮小）。

既存の予想（model.py）は変えない。ここで出した補正は、検証で効果が確認できるまで表示だけにする。
内外どちらを通ったかは分からないので、内を通った・外を回したとは判定しない（馬番だけを見る）。
"""
from __future__ import annotations

import math
from datetime import datetime

import model
import validate

SHRINK = 30.0          # 縮小の強さ（頭数換算）
MIN_RACES = 2          # これ未満のレース数では出さない


def _rel(pos, n):
    return 1 - 2 * (pos - 1) / max(n - 1, 1)     # +1=先頭/最内  -1=最後方/大外


def race_points(res: dict, pop_rate: dict) -> list:
    """1レースの結果から [(残差, 前の度合い, 内の度合い)]"""
    order = res.get("order", [])
    n = len(order)
    out = []
    if n < 6:
        return out
    for o in order:
        if not o.get("passing") or not o.get("umaban") or not o.get("pop"):
            continue
        y = 1.0 if str(o.get("rank")) in ("1", "2", "3") else 0.0
        e = pop_rate.get(min(o["pop"], 14), 0.1)
        out.append((y - e, _rel(o["passing"][-1], n), _rel(o["umaban"], n)))
    return out


def _slope(pts, idx, base=0.0, k=SHRINK):
    sxy = sum(p[0] * p[idx] for p in pts)
    sxx = sum(p[idx] ** 2 for p in pts)
    raw = sxy / sxx if sxx else 0.0
    return (raw - base) * sxx / (sxx + k * 0.33)   # 縮小（xの分散≈0.33）


class Normal:
    """ふだんの傾き（過去の日だけで積み上げる）"""

    def __init__(self):
        self.s = {}

    def add(self, key, pts):
        a = self.s.setdefault(key, [0.0, 0.0, 0.0, 0.0, 0])
        for r, f, g in pts:
            a[0] += r * f
            a[1] += f * f
            a[2] += r * g
            a[3] += g * g
            a[4] += 1

    def get(self, key):
        a = self.s.get(key)
        if not a or a[4] < 200:
            return None
        return a[0] / a[1], a[2] / a[3], a[4]


def detect(prev_results: list, pop_rate: dict, normal_front: float, normal_inner: float) -> dict | None:
    """その日・同じ競馬場・同じ芝ダートの終わったレースから今日の偏りを出す"""
    pts, races = [], 0
    for res in prev_results:
        p = race_points(res, pop_rate)
        if p:
            pts += p
            races += 1
    if races < MIN_RACES:
        return None
    front = _slope(pts, 1, normal_front)
    inner = _slope(pts, 2, normal_inner)
    rel = "高" if races >= 6 else "中" if races >= 4 else "低"
    return {"front": front, "inner": inner, "races": races, "horses": len(pts), "rel": rel}


def scores(b: dict | None) -> dict:
    """画面表示用の 0〜100（50=ふつう）"""
    if not b:
        return {}
    f = max(-1, min(1, b["front"] / 0.25))
    g = max(-1, min(1, b["inner"] / 0.25))
    return {"前有利度": round(50 + 50 * f), "差し有利度": round(50 - 50 * f),
            "内枠有利度": round(50 + 50 * g), "外枠有利度": round(50 - 50 * g),
            "信頼度": b["rel"], "分析レース数": b["races"]}


def comment(b: dict | None) -> str:
    if not b:
        return "まだ今日のレースが少ないので、馬場の偏りは判定していません。"
    w = []
    if b["front"] >= 0.075:
        w.append("前に行った馬が人気以上に残っています")
    elif b["front"] <= -0.075:
        w.append("後ろから差した馬が人気以上に来ています")
    if b["inner"] >= 0.075:
        w.append("内寄りの馬番が人気以上に来ています")
    elif b["inner"] <= -0.075:
        w.append("外寄りの馬番が人気以上に来ています")
    if not w:
        return f"今日の{b['races']}レースでは、ふだんと比べて目立った偏りはありません。"
    return "、".join(w) + f"（{b['races']}レース、信頼度{b['rel']}）。内外どちらを通ったかは分からないので、馬番での判定です。"


def horse_front(h) -> float | None:
    """過去5走の4コーナー位置から、前に行く度合い（+1=先頭 −1=最後方）"""
    rels = [_rel(p.passing[-1], p.field_size) for p in h.past[:5]
            if p.passing and p.field_size and p.field_size >= 6]
    return sum(rels) / len(rels) if rels else None


def fit(h, n: int, b: dict | None) -> float:
    """今日の偏りにどれだけ合うか（＋＝合う）"""
    if not b or not h.umaban:
        return 0.0
    hf = horse_front(h)
    v = b["inner"] * _rel(h.umaban, n)
    if hf is not None:
        v += b["front"] * hf
    return v


def today_bias(target: dict, races: list, fetch, params: dict) -> dict | None:
    """画面用：対象レースより前に終わった同じ競馬場・同じ芝ダートのレースから今日の偏り
    target / races: get_race_list() の要素、fetch: race_id → 結果、params: stats/trackbias.json"""
    if not params or not params.get("pop_rate"):
        return None
    surf = (target.get("course") or "")[:1]
    t0 = target.get("time") or "99:99"
    res = []
    for r in races:
        if (r["venue"] == target["venue"] and (r.get("course") or "")[:1] == surf
                and (r.get("time") or "99:99") < t0 and r["race_id"] != target["race_id"]):
            try:
                x = fetch(r["race_id"])
            except Exception:
                x = None
            if x:
                res.append(x)
    pr = {int(k): v for k, v in params["pop_rate"].items()}
    nm = params.get("normal", {})
    base = nm.get(f"{target['venue']}|{surf}") or nm.get(surf) or [0.0, 0.0]
    return detect(res, pr, base[0], base[1])


def reasons(h, n: int, b: dict | None) -> list:
    """今日の偏りに合う理由（画面用）"""
    out = []
    if not b or not h.umaban:
        return out
    hf = horse_front(h)
    if hf is not None and b["front"] * hf >= 0.03:
        out.append("前に行く馬で、今日は前が残っている" if hf > 0 else "後ろから行く馬で、今日は差しが届いている")
    g = _rel(h.umaban, n)
    if b["inner"] * g >= 0.03:
        out.append("内寄りの馬番で、今日は内寄りが来ている" if g > 0 else "外寄りの馬番で、今日は外寄りが来ている")
    return out


# ---------------------------------------------------------------- 検証
def run(data_dir: str, read_json, dict_to_race) -> dict:
    races = validate.load_history(data_dir, read_json, dict_to_race)
    days = sorted({r[0] for r in races})
    half = days[len(days) // 2]
    by_day = {}
    for r in races:
        by_day.setdefault(r[0], []).append(r)

    pop_cnt = {}
    normal = Normal()
    dayb = {}
    last_day = {}        # (場, 芝ダ) → (日付, その日の結果リスト)            # (日付, 場, 芝ダ) → その日全体の偏り（後の「逆行好走」用）
    rows = []
    saved = model.JOCKEY_STATS
    prior = []
    try:
        for day in days:
            model.JOCKEY_STATS = model.build_jockey_stats(prior) if prior else {}
            pop_rate = {k: v[1] / v[0] for k, v in pop_cnt.items() if v[0] >= 30}
            todays = sorted(by_day[day], key=lambda r: r[1].start_time or "")
            for d, info, res, raw in todays:
                vs = (info.venue, info.surface)
                nm = normal.get(vs) or normal.get(info.surface) or (0.0, 0.0, 0)
                prev = [r[2] for r in todays if (r[1].venue, r[1].surface) == vs
                        and (r[1].start_time or "") < (info.start_time or "")]
                b = detect(prev, pop_rate, nm[0], nm[1]) if pop_rate else None
                # 前日（同じ開催の土曜など）の結果も合わせた版：1日ぶんは偶然の偏りが大きいため
                pday = last_day.get(vs)
                b2 = detect(pday[1] + prev, pop_rate, nm[0], nm[1]) if (pop_rate and pday and
                     (datetime.strptime(day, "%Y%m%d") - datetime.strptime(pday[0], "%Y%m%d")).days <= 2) else None
                om = {o["horse_id"]: o for o in res["order"]}
                hs = []
                for h in info.horses:
                    o = om.get(h.horse_id)
                    if o:
                        h.umaban, h.waku, h.odds = o["umaban"], o.get("waku") or h.waku, None
                        hs.append(h)
                info.horses = hs
                if len(hs) < 5 or not any(str(o.get("rank")) == "1" for o in res["order"]):
                    continue
                lst = [{"race_id": r[1].race_id, "venue": r[1].venue, "time": r[1].start_time or "",
                        "course": f"{r[1].surface}{r[1].distance or ''}m", "_res": r[2]} for r in todays]
                tgt = next(x for x in lst if x["race_id"] == info.race_id)
                ob = model.bias_for(tgt, lst, lambda x: next((y["_res"] for y in lst if y["race_id"] == x), None))
                evs = model.evaluate(info, 0.0, bias=ob, race_date=datetime.strptime(day, "%Y%m%d").date())
                n = len(evs)
                fuku = {tuple(k)[0]: v for k, v in res.get("payouts", {}).get("複勝", [])}
                for e in evs:
                    o = om[e.horse.horse_id]
                    if not o.get("pop") or not o.get("odds"):
                        continue
                    # 前走の「逆行好走」：前走の日の偏りに逆らって5着以内・0.5秒差以内
                    rev = None
                    p0 = e.horse.past[0] if e.horse.past else None
                    if p0 and p0.passing and p0.field_size and p0.field_size >= 6:
                        k = (p0.date.replace(".", "") if isinstance(p0.date, str) else str(p0.date), p0.venue, p0.surface)
                        pb = dayb.get(k)
                        if pb:
                            f0 = pb["front"] * _rel(p0.passing[-1], p0.field_size) + pb["inner"] * _rel(p0.gate or 1, p0.field_size)
                            good = (p0.finish or 99) <= 5 or (p0.margin is not None and p0.margin <= 0.5)
                            rev = (f0, good)
                    rows.append({"day": day, "rid": info.race_id, "part": "前半" if day < half else "後半",
                                 "venue": info.venue, "surf": info.surface, "dist": info.distance or 0,
                                 "n": n, "tot": e.total, "pop": o["pop"], "odds": o["odds"],
                                 "fin": int(o["rank"]) if str(o["rank"]).isdigit() else 99,
                                 "fuk": fuku.get(o["umaban"], 0), "fit": fit(e.horse, n, b),
                                 "fit2": fit(e.horse, n, b2), "has_b2": b2 is not None,
                                 "b2": (round(b2["front"], 3), round(b2["inner"], 3)) if b2 else None,
                                 "hf": horse_front(e.horse), "has_b": b is not None, "rel": b["rel"] if b else "", "rev": rev,
                                 "bstr": max(abs(b["front"]), abs(b["inner"])) if b else 0.0,
                                 "kday": int(info.race_id[8:10]) if info.race_id[8:10].isdigit() else 0})
            # その日が終わったら：ふだんの傾き・人気別好走率・その日全体の偏りを更新
            for d, info, res, raw in todays:
                pts = race_points(res, {k: v[1] / v[0] for k, v in pop_cnt.items() if v[0] >= 30} or {})
                normal.add((info.venue, info.surface), pts)
                normal.add(info.surface, pts)
            for vs in {(r[1].venue, r[1].surface) for r in todays}:
                nm = normal.get(vs) or normal.get(vs[1]) or (0.0, 0.0, 0)
                b = detect([r[2] for r in todays if (r[1].venue, r[1].surface) == vs], pop_rate or {1: .6}, nm[0], nm[1])
                if b:
                    dayb[(day, vs[0], vs[1])] = b
            for vs in {(r[1].venue, r[1].surface) for r in todays}:
                last_day[vs] = (day, [r[2] for r in todays if (r[1].venue, r[1].surface) == vs])
            for d, info, res, raw in todays:
                for o in res["order"]:
                    if o.get("pop"):
                        c = pop_cnt.setdefault(min(o["pop"], 14), [0, 0])
                        c[0] += 1
                        c[1] += str(o.get("rank")) in ("1", "2", "3")
            prior += [(r[3], r[2]) for r in todays]
    finally:
        model.JOCKEY_STATS = saved
    params = {"pop_rate": {str(k): round(v[1] / v[0], 4) for k, v in pop_cnt.items() if v[0] >= 30},
              "normal": {("|".join(k) if isinstance(k, tuple) else k): [round(x, 4) for x in normal.get(k)[:2]]
                         for k in normal.s if normal.get(k)}}
    return {"rows": rows, "half": half, "params": params}


def _ll_test(rows, fkey, hkey, src, g=2.0):
    by = {}
    for r in rows:
        by.setdefault(r["rid"], []).append(r)
    diffs, parts = [], {"前半": [], "後半": []}
    for rs in by.values():
        if not rs[0][hkey] or not any(x["fin"] == 1 for x in rs):
            continue
        w = next(i for i, x in enumerate(rs) if x["fin"] == 1)
        ls = []
        for gg in (0.0, g):
            s = [(3 * x["tot"] if src == "ai" else math.log(1 / x["odds"])) + gg * x[fkey] for x in rs]
            m = max(s)
            ls.append(-(s[w] - m - math.log(sum(math.exp(v - m) for v in s))))
        diffs.append(ls[1] - ls[0])
        parts[rs[0]["part"]].append(ls[1] - ls[0])
    n = len(diffs)
    if n < 30:
        return None
    mu = sum(diffs) / n
    se = (sum((x - mu) ** 2 for x in diffs) / (n - 1)) ** 0.5 / n ** 0.5
    return {"レース数": n, "差（補正あり−なし）": round(mu, 4), "標準誤差": round(se, 4),
            "前半": round(sum(parts["前半"]) / max(1, len(parts["前半"])), 4),
            "後半": round(sum(parts["後半"]) / max(1, len(parts["後半"])), 4),
            "判定": ("補正で良くなる" if mu < -2 * se and all(sum(p) < 0 for p in parts.values())
                   else "補正で悪くなる" if mu > 2 * se else "はっきりしない")}


FREEZE = "20261230"     # この日までで条件を探し、翌日以降のデータで確かめる（別期間での再検証）


def _dist_band(d):
    return "短距離〜1400m" if d <= 1400 else "マイル1401〜1800m" if d <= 1800 else "中距離1801〜2200m" if d <= 2200 else "長距離2201m〜"


def _stage(k):
    return "開催1〜2日目" if k <= 2 else "開催3〜6日目" if k <= 6 else "開催7日目以降"


def _stats(seg, pc):
    n = len(seg)
    if not n:
        return None
    t3 = sum(r["fin"] <= 3 for r in seg)
    ex = sum(pc[min(r["pop"], 14)][1] / pc[min(r["pop"], 14)][0] for r in seg)
    exr = sum(pc[min(r["pop"], 14)][2] / pc[min(r["pop"], 14)][0] for r in seg) / n
    fk = [r["fuk"] for r in seg]
    roi = sum(fk) / n
    sd = (sum((x - roi) ** 2 for x in fk) / max(n - 1, 1)) ** 0.5
    var = sum((pc[min(r["pop"], 14)][1] / pc[min(r["pop"], 14)][0]) * (1 - pc[min(r["pop"], 14)][1] / pc[min(r["pop"], 14)][0]) for r in seg)
    return {"頭数": n, "1着率": round(sum(r["fin"] == 1 for r in seg) / n * 100, 1),
            "複勝率": round(t3 / n * 100, 1), "人気からの見込み複勝率": round(ex / n * 100, 1),
            "複勝回収率": round(roi), "回収率の標準誤差": round(sd / n ** 0.5),
            "同じ人気のふつうの回収率": round(exr),
            "上振れ（標準誤差の何倍）": round((t3 - ex) / var ** 0.5, 2) if var > 0 else 0.0}


def subgroups(rows: list, fkey="fit", hkey="has_b", thr=0.05) -> dict:
    """条件別に「偏りに合う馬」の成績を出し、探す期間と確かめる期間の両方で上回るかを見る"""
    pc = {}
    for r in rows:
        c = pc.setdefault(min(r["pop"], 14), [0, 0, 0])
        c[0] += 1
        c[1] += r["fin"] <= 3
        c[2] += r["fuk"]
    days = sorted({r["day"] for r in rows})
    post = [d for d in days if d > FREEZE]
    if len(post) >= 8:           # 凍結日の後のデータが8開催日以上あれば、それを確かめる期間にする
        split, how = FREEZE, f"{FREEZE}までで探し、それより後で確認"
    else:
        split, how = days[len(days) // 2], "期間の前半で探し、後半で確認（凍結日後のデータが足りないため）"
    def popband(p):
        return "1〜2番人気" if p <= 2 else "3〜5番人気" if p <= 5 else "6〜9番人気" if p <= 9 else "10番人気以下"
    keys = {
        "競馬場": lambda r: r["venue"], "芝ダート": lambda r: r["surf"],
        "距離": lambda r: _dist_band(r["dist"]), "開催の時期": lambda r: _stage(r["kday"]),
        "偏りの強さ": lambda r: "強い" if r["bstr"] >= 0.12 else "中くらい" if r["bstr"] >= 0.06 else "弱い",
        "人気": lambda r: popband(r["pop"]),
        "6番人気以下×芝ダート": lambda r: (r["surf"] if r["pop"] >= 6 else None),
        "6番人気以下×偏りの強さ": lambda r: (("強い" if r["bstr"] >= 0.12 else "中くらい" if r["bstr"] >= 0.06 else "弱い") if r["pop"] >= 6 else None),
        "6番人気以下×距離": lambda r: (_dist_band(r["dist"]) if r["pop"] >= 6 else None),
    }
    out, tested = [], 0
    for kname, fn in keys.items():
        grp = {}
        for r in rows:
            if r[hkey] and r[fkey] >= thr:
                g = fn(r)
                if g is not None:
                    grp.setdefault(g, []).append(r)
        for g, seg in sorted(grp.items(), key=lambda x: str(x[0])):
            a = _stats([r for r in seg if r["day"] <= split], pc)
            b = _stats([r for r in seg if r["day"] > split], pc)
            allx = _stats(seg, pc)
            if not allx or allx["頭数"] < 30:
                continue
            tested += 1
            ok = bool(a and b and a["頭数"] >= 30 and b["頭数"] >= 30
                      and a["上振れ（標準誤差の何倍）"] >= 2 and b["上振れ（標準誤差の何倍）"] >= 1.5
                      and b["複勝回収率"] > b["同じ人気のふつうの回収率"])
            out.append({"区分": kname, "条件": str(g), "全体": allx, "探す期間": a, "確かめる期間": b,
                        "再現": "再現した（導入候補）" if ok else "再現せず"})
    return {"分け方": how, "調べた条件の数": tested,
            "注意": f"{tested}個の条件を調べると、偶然だけでも1〜2個は『探す期間』で標準誤差の2倍を超えます。"
                    "確かめる期間でも上回った条件だけを候補にしています。",
            "条件": out}


def build(data_dir: str, read_json, dict_to_race) -> tuple:
    """夜の検証用：画面で使うパラメータ（stats/trackbias.json）と検証結果"""
    out = run(data_dir, read_json, dict_to_race)
    rows = out["rows"]
    pc = {}
    for r in rows:
        c = pc.setdefault(min(r["pop"], 14), [0, 0, 0])
        c[0] += 1
        c[1] += r["fin"] <= 3
        c[2] += r["fuk"]

    def grp(name, seg):
        if not seg:
            return {"条件": name, "頭数": 0}
        ex = sum(pc[min(r["pop"], 14)][1] / pc[min(r["pop"], 14)][0] for r in seg)
        exr = sum(pc[min(r["pop"], 14)][2] / pc[min(r["pop"], 14)][0] for r in seg) / len(seg)
        return {"条件": name, "頭数": len(seg), "3着内": sum(r["fin"] <= 3 for r in seg),
                "人気からの見込み": round(ex, 1), "複勝回収率": round(sum(r["fuk"] for r in seg) / len(seg)),
                "同じ人気のふつうの回収率": round(exr)}
    rep = {
        "対数損失": {
            "AI＋今日の偏り": _ll_test(rows, "fit", "has_b", "ai"),
            "AI＋前日と今日の偏り": _ll_test(rows, "fit2", "has_b2", "ai"),
            "人気＋今日の偏り": _ll_test(rows, "fit", "has_b", "mkt"),
            "人気＋前日と今日の偏り": _ll_test(rows, "fit2", "has_b2", "mkt")},
        "人気薄": [
            grp("6番人気以下・今日の偏りに合う", [r for r in rows if r["has_b"] and r["pop"] >= 6 and r["fit"] >= 0.05]),
            grp("6番人気以下・今日の偏りに逆らう", [r for r in rows if r["has_b"] and r["pop"] >= 6 and r["fit"] <= -0.05]),
            grp("6番人気以下・前日と今日の偏りに合う", [r for r in rows if r["has_b2"] and r["pop"] >= 6 and r["fit2"] >= 0.05]),
            grp("前走で偏りに逆らって好走", [r for r in rows if r["rev"] and r["rev"][0] <= -0.04 and r["rev"][1]]),
            grp("前走で偏りに逆らって凡走", [r for r in rows if r["rev"] and r["rev"][0] <= -0.08 and not r["rev"][1]]),
            grp("前走で偏りに助けられて好走", [r for r in rows if r["rev"] and r["rev"][0] >= 0.08 and r["rev"][1]])],
        "レース数": len({r["rid"] for r in rows}),
        "条件別（今日の偏り）": subgroups(rows),
        "条件別（前日と今日の偏り）": subgroups(rows, "fit2", "has_b2"),
    }
    return out["params"], rep
