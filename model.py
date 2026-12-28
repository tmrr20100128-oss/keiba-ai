# -*- coding: utf-8 -*-
"""
予想エンジン

考え方（プロの馬券師が使う定番の手法をまとめたもの）
 1. 近走から「能力値」を作る（着順・着差・クラス・距離/馬場の近さ・新しさで重み付け）
 2. コース適性・距離適性・展開（脚質×ペース）・枠・騎手・斤量・間隔・年齢で補正
 3. 能力値 → 勝率に変換し、オッズ（市場の評価）とブレンドして最終勝率を推定
    （香港のベンター氏などが使った「ファンダメンタル×市場」モデルの考え方）
 4. 勝率から 3着以内の確率・三連単/三連複の的中確率を計算（Harville＋補正）
 5. 期待値 = 的中確率 × オッズ。1.0を超える買い目が「理論上プラス」
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from typing import Optional

from scraper import RaceInfo, Horse

# ---------------------------------------------------------------- 定数
CLASS_LEVEL = {
    "新馬": 1, "未出走": 1, "未勝利": 1, "1勝": 2, "2勝": 3, "3勝": 4,
    "OP": 5, "L": 5.5, "重賞": 5.5, "GIII": 6, "G3": 6, "JpnIII": 5.5,
    "GII": 7, "G2": 7, "JpnII": 6.5, "GI": 8, "G1": 8, "JpnI": 7.5,
}
# 小回り・直線が短い（前が残りやすい）
FRONT_FRIENDLY = {"中山", "福島", "小倉", "函館", "札幌"}
# 直線が長い（差しが届きやすい）
CLOSER_FRIENDLY = {"東京", "新潟", "京都", "阪神", "中京"}

JOCKEY_TIER1 = ["ルメール", "ルメー", "川田", "モレイラ", "レーン", "ムーア", "Ｃ．デム", "Ｍ．デム"]
JOCKEY_TIER2 = ["戸崎", "坂井", "武豊", "松山", "岩田望", "横山武", "西村淳", "鮫島克",
                "北村友", "佐々木", "団野", "菅原明", "横山和", "岩田康", "池添", "幸",
                "田口", "丹内", "津村", "三浦", "吉田隼", "浜中", "藤岡佑"]

# 予想ロジックの版（自動記録に残して、版ごとに成績を比べられるようにする）
MODEL_VERSION = "2026-12-25"

# 近走の評価で「着順」と「着差」をどれだけ混ぜるか（着順の割合。残りが着差）。検証で見直す
PERF_POS_W = 0.35

# 着順以外の重み
W = dict(
    ability=1.00, aptitude=0.35, pace=0.0, jockey=0.20, gate=0.10,
    weight=0.10, freshness=0.20, age=0.10, last3f=0.25,
    # pace（展開）は 2026-12-25 に 0.25→0 にした。900レースの検証で、外したほうが前半・後半とも良かった（差−0.0095、誤差0.0034）。
    # 計算と表示は残し、毎晩の検証で「展開を加えた版」と比べ続ける
    going=0.0,    # 道悪の得意不得意（今は表示だけ＝0。検証で効けば重みを付ける）
    turngate=0.0, # 回りが苦手な馬の外枠（今は表示だけ＝0）
    jchange=0.0,  # 乗り替わりで騎手が上手く/下手になった（今は表示だけ＝0。検証中）
    extra=0.50,   # 試験導入のファクター（距離変化・回り・季節・乗り替わり）。機械学習の検証で見直す
    bias=0.60,    # 今日の馬場傾向
)
# 競馬場の回り
DIRECTION = {"札幌": "右", "函館": "右", "福島": "右", "中山": "右", "京都": "右", "阪神": "右", "小倉": "右",
             "東京": "左", "新潟": "左", "中京": "左"}


# 騎手の成績表（過去データから自動で作る。app/collector がセットする）
# {"base": 全体の3着内率, "jockeys": {名前: {"rides", "win", "top3", "exp_top3"}}}
JOCKEY_STATS: dict = {}
JOCKEY_PRIOR_RIDES = 30   # 騎乗数が少ないうちは、元の騎手ランクの値に寄せる


def jockey_stat(name: str) -> Optional[dict]:
    if not name or not JOCKEY_STATS:
        return None
    js = JOCKEY_STATS.get("jockeys", {})
    if name in js:
        return js[name]
    for k, v in js.items():   # 表記ゆれ（▲☆などの記号・短縮）
        if k.lstrip("▲△☆◇★") == name.lstrip("▲△☆◇★"):
            return v
    return None


def find_jockey(name: str):
    """騎手の成績を名前で探す。過去走の騎手はフルネーム（内田博幸）、出馬表は短縮（内田博）なので前方一致でも探す"""
    if not name or not JOCKEY_STATS:
        return None, None
    js = JOCKEY_STATS.get("jockeys", {})
    n = name.lstrip("▲△☆◇★")
    if n in js:
        return n, js[n]
    for k, v in js.items():
        if k.lstrip("▲△☆◇★") == n:
            return k, v
    cand = [k for k in js if len(k) >= 2 and n.startswith(k.lstrip("▲△☆◇★"))]
    if cand:
        k = max(cand, key=len)
        return k, js[k]
    return None, None


def jockey_skill(name: str):
    """人気から期待される以上に3着以内へ持ってくる力（1.0が平均）。乗り数が少ないうちは1.0に寄せる"""
    _, st_ = find_jockey(name)
    if not st_ or st_.get("exp_top3") is None:
        return None
    return (st_["top3"] + 20) / (st_["exp_top3"] + 20)


_RANK_CACHE = {}


def jockey_rank(name: str):
    """騎手ランク（S/A/B/C/D）。3着内率（乗り数が少ないうちは平均に寄せた値）の順位で、
    30回以上乗った騎手の上位10%がS、次の20%がA、真ん中40%がB、次の20%がC、下位10%がD"""
    _, st_ = find_jockey(name)
    if not st_ or not st_.get("rides"):
        return None
    key = id(JOCKEY_STATS)
    if key not in _RANK_CACHE:
        base = JOCKEY_STATS.get("base", 0.22)
        rates = sorted((v["top3"] + base * JOCKEY_PRIOR_RIDES) / (v["rides"] + JOCKEY_PRIOR_RIDES)
                       for v in JOCKEY_STATS.get("jockeys", {}).values() if v.get("rides", 0) >= 30)
        if len(rates) < 10:
            return None
        q = lambda f: rates[min(len(rates) - 1, int(len(rates) * f))]
        _RANK_CACHE.clear()
        _RANK_CACHE[key] = (base, q(0.9), q(0.7), q(0.3), q(0.1))
    base, s_, a_, b_, c_ = _RANK_CACHE[key]
    r = (st_["top3"] + base * JOCKEY_PRIOR_RIDES) / (st_["rides"] + JOCKEY_PRIOR_RIDES)
    return "S" if r >= s_ else "A" if r >= a_ else "B" if r >= b_ else "C" if r >= c_ else "D"


def jockey_score(name: str) -> float:
    """騎手の上積み（-0.2〜+0.5）。過去データの3着内率を、少ないうちは騎手ランクの想定値に寄せて使う"""
    tier = jockey_tier(name)
    base = JOCKEY_STATS.get("base", 0.22) if JOCKEY_STATS else 0.22
    prior = base + {2: 0.15, 1: 0.06, 0: 0.0}[tier]
    st_ = jockey_stat(name)
    if st_ and st_.get("rides"):
        rate = (st_["top3"] + prior * JOCKEY_PRIOR_RIDES) / (st_["rides"] + JOCKEY_PRIOR_RIDES)
    else:
        rate = prior
    return max(-0.2, min(0.5, (rate - base) * 2.3))


def jockey_tier(name: str) -> int:
    if not name:
        return 0
    if any(name.startswith(t) or t in name for t in JOCKEY_TIER1):
        return 2
    if any(name.startswith(t) for t in JOCKEY_TIER2):
        return 1
    return 0


def bias_for(target: dict, races: list, fetch) -> Optional[dict]:
    """対象レースより前に行われた、同じ競馬場・同じ芝/ダートのレース結果から馬場傾向を出す
    target / races: get_race_list() の要素、fetch: race_id → 結果（無ければ None）"""
    surf = (target.get("course") or "")[:1]
    t0 = target.get("time") or "99:99"
    prev = [r for r in races if r["venue"] == target["venue"] and (r.get("course") or "")[:1] == surf
            and (r.get("time") or "99:99") < t0 and r["race_id"] != target["race_id"]]
    results = []
    for r in prev:
        try:
            x = fetch(r["race_id"])
        except Exception:
            x = None
        if x:
            results.append(x)
    return day_bias(results)


def day_bias(results: list) -> Optional[dict]:
    """
    その日に終わったレース（同じ競馬場・同じ芝/ダート）の結果から馬場傾向を出す
    results: get_result() の戻り値のリスト
    return {"front": -1〜+1（+で前有利）, "inner": -1〜+1（+で内有利）, "n": レース数, "text": 説明}
    """
    fr, gt = [], []
    for res in results:
        order = res.get("order", [])
        n = len(order)
        if n < 6:
            continue
        for o in order:
            if o.get("rank") in ("1", "2", "3"):
                if o.get("passing"):
                    fr.append((o["passing"][0] - 1) / (n - 1))
                if o.get("umaban"):
                    gt.append((o["umaban"] - 1) / (n - 1))
    races = len([r for r in results if len(r.get("order", [])) >= 6])
    if races < 3 or len(fr) < 6:
        return None
    front = max(-1.0, min(1.0, (0.45 - sum(fr) / len(fr)) / 0.2))
    inner = max(-1.0, min(1.0, (0.5 - sum(gt) / len(gt)) / 0.2)) if gt else 0.0
    words = []
    if front >= 0.4:
        words.append("前に行った馬が残りやすい（前残り）")
    elif front <= -0.4:
        words.append("後ろから差す馬が届きやすい（差し有利）")
    if inner >= 0.4:
        words.append("内枠が有利")
    elif inner <= -0.4:
        words.append("外枠が有利")
    text = "、".join(words) if words else "目立った偏りなし"
    return {"front": front, "inner": inner, "n": races, "text": text}
SOFTMAX_K = 3.2           # 能力差を勝率差に変換する強さ
TAKEOUT = {"win": 0.80, "trio": 0.75, "trifecta": 0.725}   # 払戻率
LAMBDA2, LAMBDA3 = 0.81, 0.65   # 2着・3着確率の補正（Lo & Bacon-Shone）


def race_class_level(info: RaceInfo) -> float:
    if info.grade in CLASS_LEVEL:
        return CLASS_LEVEL[info.grade]
    t = info.class_text + " " + info.name
    for k in ["新馬", "未勝利", "1勝", "2勝", "3勝"]:
        if k in t:
            return CLASS_LEVEL[k]
    if "500万" in t:
        return 2
    if "1000万" in t:
        return 3
    if "1600万" in t:
        return 4
    if "オープン" in t:
        return 5
    return 3


def past_class_level(grade: str, cur: float) -> float:
    return CLASS_LEVEL.get(grade, cur)


# ---------------------------------------------------------------- 結果
@dataclass
class HorseEval:
    horse: Horse
    ability: float = 0.0
    aptitude: float = 0.0
    pace: float = 0.0
    jockey: float = 0.0
    gate: float = 0.0
    weight: float = 0.0
    freshness: float = 0.0
    age: float = 0.0
    last3f: float = 0.0
    extra: float = 0.0
    bias: float = 0.0
    total: float = 0.0
    p_model: float = 0.0
    p_market: float = 0.0
    p_win: float = 0.0
    p_top2: float = 0.0
    p_top3: float = 0.0
    value: float = 1.0               # 最終勝率 / 市場勝率（1以上＝過小評価されている）
    mark: str = ""
    runstyle: str = ""
    comments: list = field(default_factory=list)
    data_count: int = 0
    same_cond_record: str = ""
    # オリジナル指数（このツール独自。高いほど強い。未検証）
    idx_ability: float = 0.0      # 能力指数：近走の内容とクラスから。レースをまたいで比べられる
    idx_ai: float = 0.0           # AI指数：能力指数に今回の条件（適性・展開・騎手など）を加えたもの
    past_idx: list = field(default_factory=list)   # 近走ごとの走破指数（近い順、無いレースは None）
    # スタートの特徴（今は表示だけ。予想には入れていない）
    jk_rank: Optional[str] = None # 騎手ランク S〜D
    jk_change: int = 0            # 乗り替わり：+1＝騎手強化、-1＝騎手弱化（表示だけ）
    going_fit: float = 0.0        # 道悪（重・不良）での走りが良馬場より良いほど＋（表示だけ）
    going_runs: int = 0           # 道悪で走ったレース数
    wet_today: bool = False       # 今回が稍重〜不良か
    turn_diff: Optional[float] = None   # 今回の回りでの成績−反対回りでの成績（＋で得意）
    turngate: float = 0.0         # 回りが苦手で外枠ならマイナス（表示だけ）
    late_starts: int = 0          # 出遅れたと思われるレース数
    makuri: int = 0               # 道中で大きく位置を上げたレース数
    start_runs: int = 0           # 判定に使えたレース数


@dataclass
class Ticket:
    kind: str                         # 三連単 / 三連複
    combo: tuple
    prob: float
    odds: Optional[float]
    odds_estimated: bool
    ev: float
    stake: int = 0
    rank: str = "B"                   # 自信度 S / A / B


@dataclass
class Prediction:
    info: RaceInfo
    evals: list
    pace_forecast: str
    pace_comment: str
    main: list            # 本線
    rival: list           # 対抗
    longshot: list        # 穴
    trio_value: list      # 期待値の高い三連複
    confidence: str
    summary: str


# ---------------------------------------------------------------- 特徴量
def _runstyle(h: Horse) -> tuple[str, float]:
    """脚質判定と平均先行度（0=先頭 1=最後方）"""
    rels = []
    for p in h.past[:5]:
        if p.passing and p.field_size and p.field_size > 1:
            rels.append((p.passing[0] - 1) / (p.field_size - 1))
    if rels:
        r = sum(rels) / len(rels)
    else:
        r = {"逃": 0.05, "先": 0.25, "差": 0.6, "追": 0.85}.get(h.style, 0.5)
    style = "逃げ" if r < 0.12 else "先行" if r < 0.35 else "差し" if r < 0.7 else "追込"
    return style, r


def _race_perf(p, cur_level: float) -> Optional[float]:
    if p.finish is None:
        return -0.3 if p.finish_raw in ("中", "失") else None
    fs = p.field_size or 12
    pos = 1 - (p.finish - 1) / max(fs - 1, 1)
    if p.margin is None:
        ms = pos
    else:
        ms = max(-0.6, min(1.25, 1 - p.margin / 1.6))
    raw = PERF_POS_W * pos + (1 - PERF_POS_W) * ms
    raw += 0.13 * (past_class_level(p.grade, cur_level) - cur_level)
    if p.surface == "障":
        raw -= 0.1
    return raw


def evaluate(info: RaceInfo, market_weight: float = 0.5, bias: Optional[dict] = None,
             race_date=None) -> list[HorseEval]:
    cur = race_class_level(info)
    n = len(info.horses)
    evals = []

    # --- 展開（ペース）予想
    styles = {h.horse_id: _runstyle(h) for h in info.horses}
    n_front = sum(1 for s, r in styles.values() if r < 0.15)
    n_lead = sum(1 for s, r in styles.values() if r < 0.35)

    # --- 上がり3Fの比較（同じ馬場・距離±400mでのベスト）
    best3f = {}
    for h in info.horses:
        vals = [p.last3f for p in h.past if p.last3f and p.surface == info.surface
                and p.distance and info.distance and abs(p.distance - info.distance) <= 400]
        if vals:
            best3f[h.horse_id] = min(vals)
    if best3f:
        mu = sum(best3f.values()) / len(best3f)
        sd = (sum((v - mu) ** 2 for v in best3f.values()) / len(best3f)) ** 0.5 or 0.5
    ratios = []
    for h in info.horses:
        bw = h.body_weight or next((p.body_weight for p in h.past if p.body_weight), None)
        if h.weight_carried and bw:
            ratios.append(h.weight_carried / bw)
    ratio_mean = sum(ratios) / len(ratios) if len(ratios) >= max(3, len(info.horses) // 2) else None
    w_mean = [h.weight_carried for h in info.horses if h.weight_carried]
    w_mean = sum(w_mean) / len(w_mean) if w_mean else 55

    for h in info.horses:
        e = HorseEval(horse=h)
        e.runstyle, rel_front = styles[h.horse_id]
        e.data_count = len(h.past)

        # 1) 能力値
        num = den = 0.0
        best = -9
        rec = [0.0] * 5   # 同条件 [1着,2着,3着,着外]
        for i, p in enumerate(h.past[:5]):
            perf = _race_perf(p, cur)
            if perf is None:
                continue
            w_recent = [1.0, 0.85, 0.72, 0.6, 0.5][i]
            w_surf = 1.0 if p.surface == info.surface else 0.45
            w_dist = math.exp(-abs((p.distance or info.distance or 1600) - (info.distance or 1600)) / 700)
            w = w_recent * w_surf * (0.5 + 0.5 * w_dist)
            num += perf * w
            den += w
            best = max(best, perf * (0.6 + 0.4 * w_surf))
        if den > 0:
            e.ability = 0.7 * (num / den) + 0.3 * best
        else:
            e.ability = None  # データなし

        # 2) 適性（同じ馬場・近い距離・同じ競馬場での成績）
        apt, cnt = 0.0, 0
        top3 = runs = 0
        for p in h.past:
            if p.finish is None or p.surface != info.surface:
                continue
            if p.distance and info.distance and abs(p.distance - info.distance) <= 200:
                runs += 1
                if p.finish <= 3:
                    top3 += 1
                    apt += 0.5 if p.finish == 1 else 0.3
                elif p.finish >= 10:
                    apt -= 0.15
                cnt += 1
            if p.venue == info.venue and p.finish <= 3:
                apt += 0.15
        if h.past and not any(p.surface == info.surface for p in h.past):
            apt -= 0.35
            e.comments.append(f"今回初の{ '芝' if info.surface=='芝' else 'ダート' }（未知数）")
        e.aptitude = apt
        if runs:
            e.same_cond_record = f"{top3}/{runs}"

        # 3) 展開
        pace_bonus = 0.0
        if n_front >= 3 or n_lead >= max(5, n * 0.4):
            pace_bonus = (rel_front - 0.45) * 0.8      # ハイペース → 差し有利
        elif n_front <= 1:
            pace_bonus = (0.45 - rel_front) * 0.8      # スロー → 前有利
        if info.venue in FRONT_FRIENDLY:
            pace_bonus += (0.45 - rel_front) * 0.3
        elif info.venue in CLOSER_FRIENDLY and info.distance and info.distance >= 1600:
            pace_bonus += (rel_front - 0.45) * 0.15
        e.pace = pace_bonus

        # 4) 騎手
        j = h.jockey or ""
        e.jockey = jockey_score(j)
        e.jk_rank = jockey_rank(j)
        if h.past and h.past[0].jockey and j and not h.past[0].jockey.startswith(j.lstrip("▲△☆◇★")[:2]):
            if e.jockey >= 0.3:
                e.comments.append(f"トップ騎手 {j} に乗り替わり")
            # 乗り替わりの強化/弱化（人気以上に走らせる力の差。中央1,188Rの集計では、
            # 人気薄の弱化は複勝回収35〜37%、上位人気の強化は3着内62%（継続53%）。表示だけ・検証中）
            sc, sp = jockey_skill(j), jockey_skill(h.past[0].jockey)
            if sc is not None and sp is not None:
                if sc - sp >= 0.15:
                    e.jk_change = 1
                elif sp - sc >= 0.15:
                    e.jk_change = -1

        # 5) 枠（確定後のみ）
        if h.waku and n >= 8 and info.distance:
            rel = (h.umaban - 1) / max(n - 1, 1)
            if info.surface == "芝" and info.distance <= 1600:
                e.gate = (0.5 - rel) * 0.35             # 芝の短距離は内枠有利
            elif info.surface == "ダ":
                e.gate = (rel - 0.5) * 0.15             # ダートは外枠がやや有利（砂をかぶらない）
            if info.venue == "中山" and info.distance == 2500 or info.venue == "東京" and info.distance == 2000:
                e.gate += (0.5 - rel) * 0.3

        # 6) 斤量（馬体重がわかれば斤量÷馬体重の比率で比べる）
        if h.weight_carried:
            bw = h.body_weight or next((p.body_weight for p in h.past if p.body_weight), None)
            if bw and ratio_mean:
                e.weight = (ratio_mean - h.weight_carried / bw) * 6.0
            else:
                e.weight = (w_mean - h.weight_carried) * 0.06

        # 7) 間隔
        f = 0.0
        if h.interval_weeks is not None:
            if h.interval_weeks == 0:
                f -= 0.1
            elif h.interval_weeks >= 12:
                f -= 0.2
                if "鉄砲" in h.rest_note:
                    try:
                        rec_ = [int(x) for x in h.rest_note.split("鉄砲")[1].split("[")[1].split("]")[0].split(".")]
                        if sum(rec_) and (rec_[0] + rec_[1] + rec_[2]) / sum(rec_) >= 0.5:
                            f += 0.2
                            e.comments.append("休み明けでも走るタイプ")
                    except Exception:
                        pass
                if f < 0:
                    e.comments.append("休み明け（叩いてから良くなる可能性）")
            elif 3 <= h.interval_weeks <= 8:
                f += 0.05
        if h.body_weight_diff is not None and abs(h.body_weight_diff) >= 12:
            f -= 0.15
            e.comments.append(f"馬体重 {h.body_weight_diff:+d}kg と大幅増減")
        e.freshness = f

        # 8) 年齢
        if h.age:
            if h.age >= 7:
                e.age = -0.15 * (h.age - 6)
            elif h.age <= 3 and cur <= 4:
                e.age = 0.1   # 若馬は上積みがある

        # 9) 上がり
        if h.horse_id in best3f:
            e.last3f = -(best3f[h.horse_id] - mu) / sd * 0.3
            if best3f[h.horse_id] == min(best3f.values()):
                e.comments.append(f"メンバー最速級の末脚（上がり{best3f[h.horse_id]}）")

        # 10) 試験導入のファクター
        x = 0.0
        last = h.past[0] if h.past else None
        if last and last.distance and info.distance and last.surface == info.surface:
            dd = info.distance - last.distance
            if dd <= -300:
                x += 0.12
                e.comments.append(f"前走から{-dd}mの距離短縮（狙い目とされる条件）")
            elif dd >= 400:
                x -= 0.06
                e.comments.append(f"前走から{dd}mの距離延長")
        d_now = DIRECTION.get(info.venue)
        if d_now:
            same = [_race_perf(p, cur) for p in h.past if DIRECTION.get(p.venue) == d_now and p.surface == info.surface]
            other = [_race_perf(p, cur) for p in h.past if DIRECTION.get(p.venue) and DIRECTION.get(p.venue) != d_now
                     and p.surface == info.surface]
            same = [v for v in same if v is not None]
            other = [v for v in other if v is not None]
            if len(same) >= 2 and len(other) >= 2:
                diff = sum(same) / len(same) - sum(other) / len(other)
                e.turn_diff = diff
                x += max(-0.15, min(0.15, diff * 0.3))
                if diff >= 0.25:
                    e.comments.append(f"{d_now}回りが得意")
                elif diff <= -0.25:
                    e.comments.append(f"{d_now}回りは苦手気味")
        if race_date is not None and h.body_weight_diff is not None:
            if race_date.month in (12, 1, 2) and h.body_weight_diff <= -8:
                x -= 0.08
                e.comments.append("冬なのに馬体重が大きく減少（体調に注意）")
            elif race_date.month in (7, 8, 9) and h.body_weight_diff >= 10:
                x -= 0.06
                e.comments.append("夏なのに馬体重が大きく増加（太め残りに注意）")
        if last and last.jockey and h.jockey:
            up = jockey_tier(h.jockey) - jockey_tier(last.jockey)
            if up > 0:
                x += 0.06 * up
                if not any("乗り替わり" in c for c in e.comments):
                    e.comments.append(f"格上の騎手（{h.jockey}）に乗り替わり")
        e.extra = x

        # 11) 今日の馬場傾向
        if bias:
            b = bias["front"] * (0.45 - rel_front) * 0.8
            if h.umaban and n >= 8:
                b += bias["inner"] * (0.5 - (h.umaban - 1) / max(n - 1, 1)) * 0.5
            e.bias = b
            if b >= 0.12:
                e.comments.append(f"今日の馬場傾向（{bias['text']}）に合う")
            elif b <= -0.12:
                e.comments.append(f"今日の馬場傾向（{bias['text']}）には合わない")

        # 12) 表示だけ（検証中）：道悪の得意不得意・回りの苦手×外枠
        g_now = (info.going or "")[:1]
        e.wet_today = g_now in ("稍", "重", "不")
        heavy = [v for v in (_race_perf(p, cur) for p in h.past if p.going in ("重", "不") and p.surface == info.surface)
                 if v is not None]
        good = [v for v in (_race_perf(p, cur) for p in h.past if p.going == "良" and p.surface == info.surface)
                if v is not None]
        e.going_runs = len(heavy)
        if heavy and good:
            e.going_fit = max(-0.2, min(0.2, (sum(heavy) / len(heavy) - sum(good) / len(good)) * 0.5))
        if e.turn_diff is not None and e.turn_diff <= -0.2 and h.umaban and n >= 10:
            rel_gate = (h.umaban - 1) / max(n - 1, 1)
            if rel_gate >= 0.6:
                e.turngate = max(-0.2, e.turn_diff * 0.3)

        evals.append(e)

    # --- データなし（新馬など）は平均-αで補完
    known = [e.ability for e in evals if e.ability is not None]
    base = (sum(known) / len(known) - 0.1) if known else 0.0
    for e in evals:
        if e.ability is None:
            e.ability = base
            e.comments.append("過去データなし（新馬/初出走）→ オッズ重視で評価")

    for e in evals:
        e.total = (W["ability"] * e.ability + W["aptitude"] * e.aptitude + W["pace"] * e.pace
                   + W["jockey"] * e.jockey + W["gate"] * e.gate + W["weight"] * e.weight
                   + W["freshness"] * e.freshness + W["age"] * e.age + W["last3f"] * e.last3f
                   + W["extra"] * e.extra + W["bias"] * e.bias
                   + W.get("going", 0.0) * (e.going_fit if e.wet_today else 0.0)
                   + W.get("turngate", 0.0) * e.turngate + W.get("jchange", 0.0) * e.jk_change)

    # --- 市場勝率（人気薄の過大評価を補正）
    inv = [(1 / e.horse.odds) ** 1.12 if e.horse.odds else None for e in evals]
    has_market = all(v is not None for v in inv)
    if has_market:
        s = sum(inv)
        for e, v in zip(evals, inv):
            e.p_market = v / s

    # --- 勝率へ変換（能力差→勝率の“自信の強さ”を市場と同程度に合わせる）
    totals = [e.total for e in evals]
    k = SOFTMAX_K
    if has_market and len(evals) > 2:
        target = _entropy([e.p_market for e in evals])
        lo, hi = 0.3, 25.0
        for _ in range(40):
            mid = (lo + hi) / 2
            if _entropy(_softmax(totals, mid)) > target:
                lo = mid
            else:
                hi = mid
        k = (lo + hi) / 2
    for e, x in zip(evals, _softmax(totals, k)):
        e.p_model = x
    if not has_market:
        for e in evals:
            e.p_market = e.p_model
        market_weight = 0.0

    # --- ブレンド（対数空間）
    mw = market_weight
    for e in evals:
        e.p_win = math.exp((1 - mw) * math.log(max(e.p_model, 1e-6)) + mw * math.log(max(e.p_market, 1e-6)))
    s = sum(e.p_win for e in evals)
    for e in evals:
        e.p_win /= s
        e.value = e.p_win / e.p_market if e.p_market else 1.0

    # --- 着順確率
    p = [e.p_win for e in evals]
    top2, top3 = place_probs(p)
    for e, a, b in zip(evals, top2, top3):
        e.p_top2, e.p_top3 = a, b
    for e in evals:
        e.idx_ability = ability_index(e.ability, cur)
        e.idx_ai = e.idx_ability + IDX_SCALE * (e.total - W["ability"] * e.ability)
        e.past_idx = [past_index(p, cur) for p in e.horse.past[:5]]
        e.late_starts, e.makuri, e.start_runs = start_profile(e.horse)
    return evals


# ---------------------------------------------------------------- オリジナル指数・スタートの特徴
IDX_BASE, IDX_SCALE = 40.0, 28.0   # 未勝利の平均的な馬 ≒ 40、G1を勝つ馬 ≒ 80


def ability_index(ability: float, cur_level: float) -> float:
    """能力値（今回のクラス基準）→ クラスをまたいで比べられる指数"""
    return IDX_BASE + IDX_SCALE * (ability + 0.13 * cur_level - 0.58)


def past_index(p, cur_level: float) -> Optional[float]:
    perf = _race_perf(p, cur_level)
    if perf is None or p.finish is None:
        return None
    return round(ability_index(perf, cur_level))


def start_profile(h: Horse) -> tuple:
    """
    過去5走の通過順位から (出遅れ回数, 捲り回数, 判定できたレース数)
    出遅れ：いつもより最初のコーナーの位置が大きく後ろ（普段は前に行く馬が後方にいた）
    捲り：最初のコーナーから最後のコーナーまでに大きく位置を上げた
    """
    rels = []
    for p in h.past[:5]:
        if p.passing and p.field_size and p.field_size >= 6:
            fs = p.field_size - 1
            rels.append(((p.passing[0] - 1) / fs, (p.passing[-1] - 1) / fs, len(p.passing)))
    late = mak = 0
    for i, (first, last, k) in enumerate(rels):
        others = sorted(r[0] for j, r in enumerate(rels) if j != i)
        if len(others) >= 2:
            usual = others[len(others) // 2]
            if usual <= 0.4 and first - usual >= 0.35 and first >= 0.5:
                late += 1
        if k >= 2 and first >= 0.4 and first - last >= 0.3:
            mak += 1
    return late, mak, len(rels)


# ---------------------------------------------------------------- 確率計算
def _softmax(xs, k):
    mx = max(xs)
    ex = [math.exp(k * (x - mx)) for x in xs]
    s = sum(ex)
    return [x / s for x in ex]


def _entropy(p):
    return -sum(x * math.log(x) for x in p if x > 0)


def _pow_norm(p, lam):
    return [x ** lam for x in p]


def trifecta_probs(p: list[float]) -> dict:
    """全ての三連単の確率 {(i,j,k): prob}（i,j,k は p のインデックス）"""
    n = len(p)
    p2, p3 = _pow_norm(p, LAMBDA2), _pow_norm(p, LAMBDA3)
    s2, s3 = sum(p2), sum(p3)
    out = {}
    for i in range(n):
        d2 = s2 - p2[i]
        for j in range(n):
            if j == i:
                continue
            pij = p[i] * p2[j] / d2
            d3 = s3 - p3[i] - p3[j]
            for k in range(n):
                if k == i or k == j:
                    continue
                out[(i, j, k)] = pij * p3[k] / d3
    return out


def place_probs(p):
    n = len(p)
    tri = trifecta_probs(p) if n >= 3 else {}
    t2 = [0.0] * n
    t3 = [0.0] * n
    for (i, j, k), v in tri.items():
        t2[i] += v; t2[j] += v
        t3[i] += v; t3[j] += v; t3[k] += v
    return t2, t3


def trio_from_tri(tri: dict) -> dict:
    out = {}
    for (i, j, k), v in tri.items():
        key = tuple(sorted((i, j, k)))
        out[key] = out.get(key, 0) + v
    return out


# ---------------------------------------------------------------- 買い目
def _key(nums) -> str:
    return "".join(f"{n:02d}" for n in nums)


def _alloc(tickets: list[Ticket], budget: int):
    """的中確率に比例して100円単位で配分（最低100円）"""
    if not tickets or budget <= 0:
        return
    tot = sum(t.prob for t in tickets)
    units = budget // 100
    base = [max(1, int(units * t.prob / tot)) for t in tickets]
    while sum(base) > units and max(base) > 1:
        base[base.index(max(base))] -= 1
    for t, u in zip(tickets, base):
        t.stake = u * 100


def predict(info: RaceInfo, trio_odds: dict, tri_odds: dict, market_weight: float = 0.5,
            budget: int = 3000, min_trio_prob: float = 0.01, bias: Optional[dict] = None,
            race_date=None) -> Prediction:
    evals = evaluate(info, market_weight, bias=bias, race_date=race_date)
    n = len(evals)
    nums = [e.horse.umaban for e in evals]

    # --- 印
    order = sorted(range(n), key=lambda i: -evals[i].p_win)
    marks = ["◎", "○", "▲", "△", "△"]
    for r, i in enumerate(order[:5]):
        evals[i].mark = marks[r]
    # ☆ 穴馬：市場評価より明らかに強いと判断した人気薄
    cand = [i for i in order[3:] if (evals[i].horse.odds or 0) >= 12 and evals[i].value >= 1.15
            and evals[i].p_top3 >= 0.12]
    if not cand:
        cand = [i for i in order[3:] if (evals[i].horse.odds or 0) >= 10]
        cand.sort(key=lambda i: -evals[i].value)
    ana = cand[0] if cand else (order[5] if n > 5 else order[-1])
    if evals[ana].mark in ("", "△"):
        evals[ana].mark = "☆"

    # --- 展開コメント
    fronts = [e for e in evals if e.runstyle == "逃げ"]
    leads = [e for e in evals if e.runstyle in ("逃げ", "先行")]
    if len(fronts) >= 3 or len(leads) >= max(5, n * 0.4):
        pace, pc = "ハイペース", "逃げ・先行馬が多く、前が競り合ってペースが速くなりそう。後ろから差す馬に展開が向く。"
    elif len(fronts) <= 1:
        pace, pc = "スローペース", "逃げ馬が少なく、ゆったりした流れになりそう。前にいる馬が残りやすい。"
    else:
        pace, pc = "平均ペース", "極端な流れにはなりにくい。実力通りに決まりやすい。"
    if fronts:
        pc += f"（逃げ候補: {'・'.join(f'{e.horse.umaban}{e.horse.name}' for e in fronts[:3])}）"

    # --- 三連単・三連複の確率
    p = [e.p_win for e in evals]
    pm = [e.p_market for e in evals]
    tri = trifecta_probs(p)
    tri_m = trifecta_probs(pm)
    trio = trio_from_tri(tri)
    trio_m = trio_from_tri(tri_m)

    def tri_ticket(c):
        combo = tuple(nums[x] for x in c)
        o = tri_odds.get(_key(combo))
        est = o is None
        if est:
            o = round(TAKEOUT["trifecta"] / max(tri_m[c], 1e-7), 1)
        return Ticket("三連単", combo, tri[c], o, est, tri[c] * o)

    def trio_ticket(c):
        combo = tuple(sorted(nums[x] for x in c))
        o = trio_odds.get(_key(combo))
        est = o is None
        if est:
            o = round(TAKEOUT["trio"] / max(trio_m[c], 1e-7), 1)
        return Ticket("三連複", combo, trio[c], o, est, trio[c] * o)

    top = sorted(tri, key=lambda c: -tri[c])
    hon, tai = order[0], order[1]

    # 本線：◎1着固定、2・3着は上位評価馬
    main = [tri_ticket(c) for c in top if c[0] == hon][:6]
    # 対抗：○1着（◎が負けるシナリオ）
    rival = [tri_ticket(c) for c in top if c[0] == tai][:4]
    # 穴：☆が絡む組み合わせのうち期待値が高いもの
    ana_c = [c for c in tri if ana in c[:2] and tri[c] >= 0.0015]
    ana_t = sorted((tri_ticket(c) for c in ana_c), key=lambda t: -t.ev)[:4]
    if not ana_t:
        ana_t = sorted((tri_ticket(c) for c in tri if ana in c), key=lambda t: -t.prob)[:4]

    # 期待値の高い三連複
    trio_t = [trio_ticket(c) for c in trio if trio[c] >= min_trio_prob]
    trio_t.sort(key=lambda t: -t.ev)
    trio_t = trio_t[:8]

    # 予算配分：本線50% 対抗20% 穴10% 三連複20%
    _alloc(main, int(budget * 0.5) // 100 * 100)
    _alloc(rival, int(budget * 0.2) // 100 * 100)
    _alloc(ana_t, int(budget * 0.1) // 100 * 100)
    _alloc([t for t in trio_t if t.ev >= 1.0][:5] or trio_t[:3], int(budget * 0.2) // 100 * 100)

    # 自信度
    gap = evals[order[0]].p_win - evals[order[1]].p_win
    top_p = evals[order[0]].p_win
    if top_p >= 0.33 and gap >= 0.10:
        conf = "S（鉄板級）"
    elif top_p >= 0.22:
        conf = "A（自信あり）"
    else:
        conf = "B（混戦）"

    # 買い目ごとの自信度（当たりやすさ6割＋期待値4割）
    for kind in ("三連単", "三連複"):
        ts = [t for t in main + rival + ana_t + trio_t if t.kind == kind]
        if not ts:
            continue
        probs = sorted(t.prob for t in ts)
        for t in ts:
            pct = sum(1 for p in probs if p <= t.prob) / len(probs)
            score = 0.6 * pct + 0.4 * min(t.ev / 1.5, 1.0)
            t.rank = "S" if score >= 0.72 else ("A" if score >= 0.45 else "B")

    h0 = evals[order[0]]
    summary = (f"◎{h0.horse.umaban}{h0.horse.name}（AI勝率{h0.p_win*100:.0f}%）を本命。"
               f"展開は{pace}想定。"
               f"穴は☆{evals[ana].horse.umaban}{evals[ana].horse.name}（{evals[ana].horse.odds or '-'}倍）。")

    # 寸評の追加
    for e in evals:
        if e.value >= 1.3 and (e.horse.odds or 0) >= 8 and e.p_top3 >= 0.15:
            e.comments.insert(0, f"オッズの割に能力上位（妙味あり）")
        elif e.value <= 0.8 and (e.horse.popularity or 99) <= 3:
            e.comments.insert(0, "人気ほどの信頼性はない（過剰人気気味）")
        if e.same_cond_record:
            a, b = map(int, e.same_cond_record.split("/"))
            if a > 0:
                e.comments.append(f"今回と同じ条件で3着内 {a}回（{b}戦中）")
            elif b >= 3:
                e.comments.append(f"今回と同じ条件で{b}戦して3着内なし")
        if e.pace > 0.12:
            e.comments.append(f"展開が向きそう（{e.runstyle}）")
        elif e.pace < -0.12:
            e.comments.append(f"展開は不向き（{e.runstyle}）")
        if e.horse.past:
            last = e.horse.past[0]
            if last.finish == 1:
                e.comments.append("前走勝ち（勢いあり）")
            elif last.finish and last.finish <= 3 and last.margin is not None and last.margin <= 0.3:
                e.comments.append("前走は僅差の好走")

    return Prediction(info, evals, pace, pc, main, rival, ana_t, trio_t, conf, summary)


# ---------------------------------------------------------------- フォーメーション
@dataclass
class Formation:
    key: str                  # main / rival / trio / ana / fuku
    title: str
    kind: str                 # 三連単 / 三連複 / 複勝
    cols: list                # 各列の馬番リスト
    combos: list              # 実際の買い目（馬番のタプル）
    prob: float               # どれか1点でも当たる確率
    ev: float                 # 1点あたりの平均期待値
    odds_lo: Optional[float]
    odds_hi: Optional[float]
    odds_estimated: bool
    per: int = 100            # 1点あたりの金額
    rank: str = "B"
    note: str = ""
    combo_odds: list = field(default_factory=list)    # 買い目ごとのオッズ
    combo_est: list = field(default_factory=list)     # そのオッズが推定かどうか
    combo_probs: list = field(default_factory=list)

    @property
    def points(self) -> int:
        return len(self.combos)

    @property
    def total(self) -> int:
        return self.per * self.points


JIKU_ODDS = 2.0   # 単勝2倍未満の1番人気は、過去1,188Rで3着内83.7%（12頭以下なら87%）


def jiku_horse(pred: "Prediction"):
    """3着以内に約8割来る「軸向き」の馬（単勝2倍未満の1番人気）。オッズが無ければ None"""
    hs = [e for e in pred.evals if e.horse.odds]
    if len(hs) < 5:
        return None
    fav = min(hs, key=lambda e: e.horse.odds)
    return fav if fav.horse.odds < JIKU_ODDS else None


def build_formations(pred: "Prediction", trio_odds: dict, tri_odds: dict, budget: int = 3000) -> list:
    """AIの印からフォーメーション馬券を組み立てる（1点ずつ同じ金額で買う形）"""
    evals = pred.evals
    by_mark = {}
    for e in evals:
        by_mark.setdefault(e.mark, []).append(e)
    order = sorted(evals, key=lambda e: -e.p_win)
    hon = (by_mark.get("◎") or order[:1])[0].horse.umaban
    tai = (by_mark.get("○") or order[1:2])[0].horse.umaban
    tan = (by_mark.get("▲") or order[2:3])[0].horse.umaban
    ren = [e.horse.umaban for e in by_mark.get("△", [])][:2]
    ana = [e.horse.umaban for e in by_mark.get("☆", [])][:1]

    idx = {e.horse.umaban: i for i, e in enumerate(evals)}
    p = [e.p_win for e in evals]
    pm = [e.p_market for e in evals]
    tri, tri_m = trifecta_probs(p), trifecta_probs(pm)
    trio, trio_m = trio_from_tri(tri), trio_from_tri(tri_m)

    def make(key, title, kind, cols, note=""):
        combos = []
        seen = set()
        for a in cols[0]:
            for b in cols[1]:
                for c in cols[2]:
                    if len({a, b, c}) < 3:
                        continue
                    t = (a, b, c) if kind == "三連単" else tuple(sorted((a, b, c)))
                    if t not in seen:
                        seen.add(t)
                        combos.append(t)
        if not combos:
            return None
        probs, odds, ests, est = [], [], [], False
        for t in combos:
            ix = tuple(idx[x] for x in t)
            e_one = False
            if kind == "三連単":
                pr = tri.get(ix, 0)
                o = tri_odds.get(_key(t))
                if o is None:
                    o, e_one = TAKEOUT["trifecta"] / max(tri_m.get(ix, 1e-7), 1e-7), True
            else:
                sk = tuple(sorted(ix))
                pr = trio.get(sk, 0)
                o = trio_odds.get(_key(t))
                if o is None:
                    o, e_one = TAKEOUT["trio"] / max(trio_m.get(sk, 1e-7), 1e-7), True
            est = est or e_one
            probs.append(pr)
            odds.append(round(o, 1))
            ests.append(e_one)
        prob = sum(probs)
        ev = sum(pr * o for pr, o in zip(probs, odds)) / len(combos)
        return Formation(key, title, kind, [list(c) for c in cols], combos, prob, ev,
                         round(min(odds), 1), round(max(odds), 1), est, note=note,
                         combo_odds=odds, combo_est=ests, combo_probs=probs)

    forms = []
    third = [tai, tan] + ren
    forms.append(make("main", "本線", "三連単", [[hon], [tai, tan], third], "◎が1着、○▲が2着の本命シナリオ"))
    forms.append(make("rival", "対抗", "三連単", [[tai], [hon, tan], [hon, tan] + ren], "○が勝つシナリオ。◎が負けたときの保険"))
    forms.append(make("trio", "本線", "三連複", [[hon], [tai, tan], [tai, tan] + ren + ana],
                      "◎が3着以内なら当たりやすい形（着順は関係なし）"))
    if ana:
        forms.append(make("ana", "穴", "三連複", [ana, [hon, tai], [hon, tai, tan] + ren],
                          "☆の人気薄が3着以内に来る高配当シナリオ"))
    # 軸向きの馬がいるとき：その馬を軸にした三連複の流し（相手はAIが選ぶ6頭＝15点）。
    # 人気順で相手を選ぶ流しは過去データで回収率83〜87%だった。AIの相手選びで上回れるかを記録して確かめる（未検証）
    jk = jiku_horse(pred)
    if jk:
        a = jk.horse.umaban
        aite = [x for x in [tai, hon, tan] + ren + ana if x != a]
        for e in sorted(evals, key=lambda e: -e.p_top3):
            if len(dict.fromkeys(aite)) >= 6:
                break
            if e.horse.umaban != a:
                aite.append(e.horse.umaban)
        aite = list(dict.fromkeys(aite))[:6]
        forms.append(make("jiku", "軸向き流し", "三連複", [[a], aite, aite],
                          f"単勝{jk.horse.odds}倍の{a}番を軸に、AIが選んだ相手{len(aite)}頭へ流す（未検証。成績で確かめ中）"))
    forms = [f for f in forms if f]

    # 予算配分（本線40%・対抗20%・三連複30%・穴10%）
    share = {"main": 0.4, "rival": 0.2, "trio": 0.3, "ana": 0.1, "jiku": 0.3}
    tot = sum(share.get(f.key, 0.1) for f in forms) or 1.0   # 軸向き流しが増えても合計が予算に収まるように
    for f in forms:
        f.per = max(100, int(budget * share.get(f.key, 0.1) / tot / f.points) // 100 * 100)
        score = 0.6 * min(f.prob / 0.3, 1.0) + 0.4 * min(f.ev / 1.3, 1.0)
        f.rank = "S" if score >= 0.7 else ("A" if score >= 0.45 else "B")

    # 初心者向け：◎の複勝
    e_hon = next(e for e in evals if e.horse.umaban == hon)
    lo, hi = e_hon.horse.place_lo, e_hon.horse.place_hi
    fuku = Formation("fuku", "◎の複勝", "複勝", [[hon]], [(hon,)], e_hon.p_top3,
                     e_hon.p_top3 * lo if lo else 0.0, lo, hi, lo is None,
                     per=100, note="選んだ1頭が3着以内なら当たり。はじめての人向け")
    fuku.rank = "S" if e_hon.p_top3 >= 0.6 else ("A" if e_hon.p_top3 >= 0.45 else "B")
    out = [fuku]
    # 穴：☆の複勝（人気薄が3着以内に来れば、少ない金額でもそこそこの配当）
    if ana:
        e_ana = next(e for e in evals if e.horse.umaban == ana[0])
        alo, ahi = e_ana.horse.place_lo, e_ana.horse.place_hi
        af = Formation("ana_fuku", "☆の複勝", "複勝", [[ana[0]]], [(ana[0],)], e_ana.p_top3,
                       e_ana.p_top3 * alo if alo else 0.0, alo, ahi, alo is None,
                       per=100, note="穴馬が3着以内なら当たり。当たる確率は低めだが配当は大きめ")
        af.rank = "A" if (alo and e_ana.p_top3 * alo >= 1.1) else "B"
        out.append(af)
    return out + forms


def formation_hit(f: Formation, result: dict):
    """(当たったか, 払戻金額)"""
    if not result:
        return False, 0
    pay = result.get("payouts", {})
    if f.kind == "複勝":
        for c, yen in pay.get("複勝", []):
            if c and c[0] == f.combos[0][0]:
                return True, yen * f.per // 100
        return False, 0
    key = "3連単" if f.kind == "三連単" else "3連複"
    for c, yen in pay.get(key, []):
        t = tuple(c) if f.kind == "三連単" else tuple(sorted(c))
        if t in f.combos:
            return True, yen * f.per // 100
    return False, 0


# ---------------------------------------------------------------- レース回顧
PACE_NAME = {"H": "ハイペース", "M": "平均ペース", "S": "スローペース"}


def _pos_word(rel: float) -> str:
    return "逃げ" if rel < 0.1 else "先行" if rel < 0.35 else "中団" if rel < 0.65 else "後方"


def review(pred: "Prediction", result: dict) -> dict:
    """
    結果とAIの事前評価から「なぜ来たか」を説明する
    return {"race": [文], "horses": [{"rank","umaban","name","pop","lines":[文]}]}
    """
    order = result.get("order", [])
    n = len(order)
    pace = result.get("pace", "")
    ev_by = {e.horse.umaban: e for e in pred.evals}
    ai_rank = {e.horse.umaban: i + 1 for i, e in enumerate(sorted(pred.evals, key=lambda e: -e.p_win))}
    l3 = sorted([o["last3f"] for o in order if o.get("last3f")])
    cur = race_class_level(pred.info)

    race_lines = []
    top3 = [o for o in order if o.get("rank") in ("1", "2", "3")]
    if pace:
        race_lines.append(f"レースのペースは{PACE_NAME.get(pace, pace)}。")
    rels = [(o["passing"][-1] - 1) / max(n - 1, 1) for o in top3 if o.get("passing")]
    if rels:
        avg = sum(rels) / len(rels)
        if avg < 0.3:
            race_lines.append("上位は前の位置にいた馬が中心で、前に行った馬が残る決着でした。")
        elif avg > 0.6:
            race_lines.append("上位は後ろから追い込んだ馬が中心で、差し・追い込みが決まるレースでした。")
        else:
            race_lines.append("前の馬と後ろの馬が混ざった、極端ではない決着でした。")
    pops = [o.get("pop") or 99 for o in top3]
    if any(p >= 6 for p in pops):
        race_lines.append("人気薄が馬券に絡んだ波乱のレースです。")
    elif all(p <= 3 for p in pops):
        race_lines.append("上位人気どうしで決まった堅いレースです。")

    horses = []
    for o in top3:
        u = o["umaban"]
        e = ev_by.get(u)
        lines = []
        if e:
            if e.mark:
                lines.append(f"AIの印は{e.mark}（AI評価{ai_rank.get(u)}番手・3着以内の予想確率{e.p_top3 * 100:.0f}%）。")
            else:
                lines.append(f"AIは無印（AI評価{ai_rank.get(u)}番手・3着以内の予想確率{e.p_top3 * 100:.0f}%）で、見抜けなかった馬です。")
        if o.get("passing"):
            first = (o["passing"][0] - 1) / max(n - 1, 1)
            last_c = (o["passing"][-1] - 1) / max(n - 1, 1)
            pw = _pos_word(first)
            if pace == "S" and first < 0.35:
                lines.append(f"{pw}の位置で、スローペースの恩恵を受けました（展開が向いた）。")
            elif pace == "H" and last_c > 0.5:
                lines.append(f"ハイペースで前の馬がバテるなか、{pw}から差し込みました（展開が向いた）。")
            elif first < 0.35:
                lines.append(f"{pw}の位置から粘り込みました。")
            elif last_c - first < -0.3:
                lines.append(f"{pw}から道中で一気に位置を上げる積極的な競馬でした。")
            else:
                lines.append(f"{pw}の位置から伸びました。")
        if o.get("last3f") and l3:
            r3 = l3.index(o["last3f"]) + 1
            if r3 == 1:
                lines.append(f"上がり3ハロンはメンバー最速（{o['last3f']}秒）の末脚でした。")
            elif r3 <= 3:
                lines.append(f"上がり3ハロンは{r3}番目に速い（{o['last3f']}秒）脚でした。")
        if e and e.horse.past:
            h, last = e.horse, e.horse.past[0]
            info = pred.info
            if last.surface and info.surface and last.surface != info.surface:
                lines.append(f"前走は{'芝' if last.surface == '芝' else 'ダート'}で、今回は馬場替わりが合った可能性があります。")
            elif last.distance and info.distance and abs(info.distance - last.distance) >= 200:
                word = "短縮" if info.distance < last.distance else "延長"
                lines.append(f"前走から{abs(info.distance - last.distance)}mの距離{word}がプラスに働いた可能性があります。")
            if past_class_level(last.grade, cur) > cur + 0.4:
                lines.append("前走は今回より格上のレースで、相手が楽になっていました。")
            if last.jockey and h.jockey and not last.jockey.startswith(h.jockey[:2]):
                lines.append(f"騎手が{last.jockey}から{h.jockey}に乗り替わっていました。")
            if h.interval_weeks is not None and h.interval_weeks >= 12:
                lines.append("休み明けでしたが、しっかり仕上がっていました。")
            if last.finish and last.finish >= 6 and (o.get("pop") or 0) >= 5:
                lines.append(f"前走{last.finish}着で人気を落としていましたが、巻き返しました。")
        if (o.get("pop") or 0) >= 6 and len(lines) <= 2:
            lines.append("データ上は目立つ材料が少なく、出遅れや不利の有無などはレース映像での確認が必要です。")
        horses.append({"rank": o["rank"], "umaban": u, "name": o.get("name", ""), "pop": o.get("pop"), "lines": lines})
    return {"race": race_lines, "horses": horses}


# ---------------------------------------------------------------- 単複セット
def tanpuku(pred: "Prediction", min_top3: float = 0.40, min_win: float = 0.12) -> list:
    """
    1頭を単勝と複勝に同じ金額ずつ買う「単複セット」の候補
    条件：印のある馬で、3着以内の確率が min_top3 以上、勝つ確率が min_win 以上（3着内が固く、頭も狙える）
    期待値＝当たる確率×オッズ（複勝は低いほうのオッズで計算＝控えめ）。1.0（100%）超えが買いの目安
    """
    out = []
    for e in pred.evals:
        if e.mark not in ("◎", "○", "▲", "△", "☆"):
            continue
        if e.p_top3 < min_top3 or e.p_win < min_win:
            continue
        h = e.horse
        win_ev = e.p_win * h.odds if h.odds else None
        place_ev = e.p_top3 * h.place_lo if h.place_lo else None
        set_ev = (win_ev + place_ev) / 2 if win_ev is not None and place_ev is not None else None
        if win_ev is None:
            verdict, cls = "単勝オッズ発売後に判定", "wait"
        elif place_ev is None:
            verdict, cls = "複勝オッズ発売後に判定", "wait"
        elif set_ev >= 1.0 and win_ev >= 1.0 and place_ev >= 1.0:
            verdict, cls = "単複セット買い", "buy"
        elif set_ev >= 1.0:
            verdict, cls = ("単勝寄りで買い" if win_ev >= place_ev else "複勝寄りで買い"), "buy"
        elif place_ev >= 1.0:
            verdict, cls = "複勝だけなら買い", "half"
        elif win_ev >= 1.0:
            verdict, cls = "単勝だけなら買い", "half"
        else:
            verdict, cls = "見送り（期待値100%未満）", "skip"
        out.append({"e": e, "win_ev": win_ev, "place_ev": place_ev, "set_ev": set_ev,
                    "verdict": verdict, "cls": cls})
    out.sort(key=lambda x: -(x["set_ev"] if x["set_ev"] is not None else (x["win_ev"] or 0) * 0.5))
    return out



def build_jockey_stats(races: list) -> dict:
    """
    過去レース [(RaceInfo の辞書, 結果)] から騎手の成績表を作る
    exp_top3 = その馬の人気から見た3着内の期待値（人気どおりなら top3 ≒ exp_top3）
    """
    pop_cnt, pop_top3 = {}, {}
    rows = []
    for race, res in races:
        if not res:
            continue
        jockey_of = {h.get("horse_id"): h.get("jockey") for h in race.get("horses", [])}
        for o in res.get("order", []):
            j = jockey_of.get(o.get("horse_id"))
            if not j or not str(o.get("rank", "")).isdigit():
                continue
            top3 = int(o["rank"]) <= 3
            pop = min(o.get("pop") or 18, 18)
            pop_cnt[pop] = pop_cnt.get(pop, 0) + 1
            pop_top3[pop] = pop_top3.get(pop, 0) + top3
            rows.append((j, int(o["rank"]) == 1, top3, pop))
    if not rows:
        return {}
    pop_rate = {p: pop_top3[p] / pop_cnt[p] for p in pop_cnt}
    js = {}
    for j, win, top3, pop in rows:
        d = js.setdefault(j, {"rides": 0, "win": 0, "top3": 0, "exp_top3": 0.0})
        d["rides"] += 1
        d["win"] += win
        d["top3"] += top3
        d["exp_top3"] += pop_rate[pop]
    for d in js.values():
        d["exp_top3"] = round(d["exp_top3"], 2)
    base = sum(r[2] for r in rows) / len(rows)
    return {"base": round(base, 4), "rides": len(rows), "jockeys": js}



# ---------------------------------------------------------------- 自分で選んだ馬のチェック（単勝・複勝・ワイド）
TAKEOUT_WIDE = 0.775


def pair_top3_probs(p: list) -> dict:
    """2頭がそろって3着以内に入る確率 {(i, j): 確率}（i<j はインデックス）"""
    out = {}
    for (a, b, c), v in trifecta_probs(p).items():
        for x, y in ((a, b), (a, c), (b, c)):
            k = (x, y) if x < y else (y, x)
            out[k] = out.get(k, 0.0) + v
    return out


def my_bets(pred: "Prediction", picks: list, wide_odds: dict) -> dict:
    """
    picks: 選んだ馬番のリスト。wide_odds: {(小, 大): (下限, 上限)}
    return {"horses": [...], "wides": [...]}  期待値は オッズの下限 × 確率（控えめ）
    """
    evals = pred.evals
    idx = {e.horse.umaban: i for i, e in enumerate(evals)}
    pair_ai = pair_top3_probs([e.p_win for e in evals])
    pair_mk = pair_top3_probs([e.p_market for e in evals])
    horses = []
    for u in picks:
        if u not in idx:
            continue
        e = evals[idx[u]]
        h = e.horse
        horses.append({
            "e": e, "win_ev": e.p_win * h.odds if h.odds else None,
            "place_ev": e.p_top3 * h.place_lo if h.place_lo else None,
        })
    wides = []
    us = [u for u in picks if u in idx]
    for i in range(len(us)):
        for j in range(i + 1, len(us)):
            a, b = sorted((us[i], us[j]))
            ia, ib = sorted((idx[a], idx[b]))
            pr = pair_ai.get((ia, ib), 0.0)
            o = wide_odds.get((a, b))
            est = o is None
            lo, hi = o if o else (round(TAKEOUT_WIDE / max(pair_mk.get((ia, ib), 1e-6), 1e-6), 1),) * 2
            wides.append({"pair": (a, b), "prob": pr, "lo": lo, "hi": hi, "est": est, "ev": pr * lo})
    wides.sort(key=lambda w: -w["ev"])
    return {"horses": horses, "wides": wides}
