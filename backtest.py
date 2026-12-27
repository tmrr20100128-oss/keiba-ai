# -*- coding: utf-8 -*-
"""
成績集計：終わったレースをAIに予想させ、実際の結果と突き合わせて記録する
記録は records.json に保存（Streamlit Cloud では再起動で消えるので、CSVで保存しておくと安心）
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Callable, Optional

import scraper
import model

RECORD_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "records.json")
# 買い目の種類（フォーメーション単位）
GROUPS = [("fuku", "◎の複勝"), ("ana_fuku", "☆の複勝"), ("main", "三連単 本線"), ("rival", "三連単 対抗"),
          ("trio", "三連複 本線"), ("ana", "三連複 穴"), ("jiku", "三連複 軸向き流し")]


# ---------------------------------------------------------------- 的中判定
def ticket_hit(t, result) -> bool:
    if not result:
        return False
    if t.kind == "三連単":
        return any(c == tuple(t.combo) for c, _ in result["payouts"].get("3連単", []))
    return any(tuple(sorted(c)) == tuple(sorted(t.combo)) for c, _ in result["payouts"].get("3連複", []))


def ticket_payout(t, result) -> int:
    """100円あたりの払戻"""
    key = "3連単" if t.kind == "三連単" else "3連複"
    for c, yen in result["payouts"].get(key, []):
        same = (c == tuple(t.combo)) if t.kind == "三連単" else (tuple(sorted(c)) == tuple(sorted(t.combo)))
        if same:
            return yen
    return 0


def trifecta_row(pred, result):
    """「結果」タブ用：三連単を確率の高い順にN点、100円ずつ買った場合
    [結果の組番, 払戻, 予想の順位, 3点の払戻, 6点の払戻, 10点の払戻]。不成立ならNone"""
    evs = pred.evals
    nums = [e.horse.umaban for e in evs]
    if len(nums) < 3:
        return None
    tri = {tuple(nums[i] for i in c): q for c, q in model.trifecta_probs([e.p_win for e in evs]).items()}
    top = sorted(tri, key=tri.get, reverse=True)
    wins = sorted((top.index(tuple(c)) + 1 if tuple(c) in tri else len(top) + 1, "-".join(map(str, c)), int(y))
                  for c, y in result["payouts"].get("3連単", []))
    if not wins:
        return None
    out = {o["umaban"] for o in result["order"] if str(o.get("rank", ""))[:1] in ("取", "除")}   # 出走取消・除外は返還
    back = [100 if out & set(c) else 0 for c in top[:10]]
    return [wins[0][1], wins[0][2], wins[0][0]] + [sum(y for k, _, y in wins if k <= n) + sum(back[:n]) for n in (3, 6, 10)]


def evaluate(pred, result, date_str: str, budget: int = 3000) -> dict:
    """1レース分の成績（画面に出しているフォーメーションどおりに買った場合）"""
    info = pred.info
    rec = {
        "race_id": info.race_id, "date": date_str, "venue": info.venue, "race_no": info.race_no,
        "name": info.name, "conf": pred.confidence[:1], "spent": 0, "ret": 0, "hit": False,
    }
    forms = model.build_formations(pred, {}, {}, budget)
    for f in forms:
        hit, ret = model.formation_hit(f, result)
        rec[f"{f.key}_spent"], rec[f"{f.key}_ret"], rec[f"{f.key}_hit"] = f.total, ret, hit
        rec["spent"] += f.total
        rec["ret"] += ret
        rec["hit"] = rec["hit"] or hit
    order = {o["umaban"]: o["rank"] for o in result["order"]}
    hon = max(pred.evals, key=lambda e: e.p_win)
    rec["honmei_rank"] = order.get(hon.horse.umaban, "-")
    favs = [e for e in pred.evals if e.horse.odds]
    if favs:
        fav = min(favs, key=lambda e: e.horse.odds)
        rec["fav_rank"] = order.get(fav.horse.umaban, "-")
    rec["model_version"] = getattr(model, "MODEL_VERSION", "")
    rec["t3"] = trifecta_row(pred, result)
    return rec


# ---------------------------------------------------------------- 保存
def load_records() -> dict:
    try:
        with open(RECORD_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_record(rec: dict) -> None:
    recs = load_records()
    recs[rec["race_id"]] = rec
    try:
        with open(RECORD_FILE, "w", encoding="utf-8") as f:
            json.dump(recs, f, ensure_ascii=False)
    except Exception:
        pass


def clear_records() -> None:
    try:
        os.remove(RECORD_FILE)
    except FileNotFoundError:
        pass


def import_records(rows: list[dict]) -> int:
    recs = load_records()
    for r in rows:
        if r.get("race_id"):
            recs[str(r["race_id"])] = r
    with open(RECORD_FILE, "w", encoding="utf-8") as f:
        json.dump(recs, f, ensure_ascii=False)
    return len(rows)


# ---------------------------------------------------------------- 1日分をまとめて集計
def run_day(date_str: str, venues: Optional[list] = None, budget: int = 3000, mw: float = 0.5,
            progress: Optional[Callable[[float, str], None]] = None) -> list[dict]:
    races = scraper.get_race_list(date_str)
    if venues:
        races = [r for r in races if r["venue"] in venues]
    out = []
    for i, r in enumerate(races):
        if progress:
            progress(i / max(len(races), 1), f'{r["venue"]}{r["race_no"]}R {r["name"]}')
        try:
            info, trio, tri = scraper.get_race(r["race_id"], with_combo_odds=False, light=True)
            result = scraper.get_result(r["race_id"])
            if not result or len(info.horses) < 3:
                continue
            bias = model.bias_for(r, races, scraper.get_result)
            pred = model.predict(info, trio, tri, market_weight=mw, budget=budget, bias=bias,
                                 race_date=datetime.strptime(date_str, "%Y%m%d").date())
            rec = evaluate(pred, result, date_str, budget)
            save_record(rec)
            out.append(rec)
        except Exception:
            continue
    if progress:
        progress(1.0, "完了")
    return out
