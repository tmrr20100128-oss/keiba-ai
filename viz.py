# -*- coding: utf-8 -*-
"""
予想のグラフ化（総合ランキング・レーダーチャート・勝率の円グラフ・走破指数の箱ひげ図）
すべて HTML（SVG）の文字列を返す。Streamlit からは st.markdown(..., unsafe_allow_html=True) で表示
"""
from __future__ import annotations

import html
import math
import statistics as stt

ITEMS = [
    ("能力", lambda e: e.ability),
    ("適性", lambda e: e.aptitude),
    ("展開", lambda e: e.pace + e.bias),
    ("騎手", lambda e: e.jockey),
    ("末脚", lambda e: e.last3f),
    ("状態", lambda e: e.freshness + e.weight + e.age),
    ("条件", lambda e: e.extra + e.gate),
]
GRADE_COLOR = {"S": "#e11d48", "A": "#f59e0b", "B": "#10b981", "C": "#3b82f6", "D": "#9ca3af"}
PIE_COLORS = ["#4f46e5", "#f59e0b", "#10b981", "#ef4444", "#06b6d4", "#d1d5db"]

CSS = """
<style>
.vz h4{margin:0 0 6px;font-size:.98rem}
.vz-gb{display:inline-block;color:#fff;font-weight:800;border-radius:6px;padding:1px 6px;font-size:.74rem;margin-left:4px}
.vz table{width:100%;border-collapse:collapse;font-size:.8rem}
.vz td{padding:5px 2px;border-bottom:1px solid rgba(127,127,127,.15);vertical-align:middle}
.vz .rk{opacity:.6;width:18px}.vz .tt{white-space:nowrap;text-align:right}.vz .pp{white-space:nowrap;font-size:.72rem;opacity:.75;text-align:right}
.vz .mb{display:inline-block;width:7px;height:14px;border-radius:2px;margin-left:2px;vertical-align:middle}
.vz .aim{font-size:.66rem;font-weight:800;color:#b45309;background:#fef3c7;border-radius:4px;padding:0 4px;margin-left:3px;white-space:nowrap}
.vz .it{display:flex;align-items:center;gap:6px;font-size:.82rem;margin:5px 0}.vz .il{width:34px}
.vz .bar{flex:1;height:10px;background:rgba(127,127,127,.18);border-radius:5px;overflow:hidden}.vz .bar i{display:block;height:100%}
.vz .lg{font-size:.75rem;display:flex;align-items:center;gap:5px;margin:3px 0}
.vz .lg i{width:10px;height:10px;border-radius:2px;display:inline-block;flex:none}.vz .lg b{margin-left:auto}
.vz svg text{fill:currentColor}
</style>
"""


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""))


def grade(v: float) -> str:
    return "S" if v >= 80 else "A" if v >= 65 else "B" if v >= 50 else "C" if v >= 35 else "D"


def gbadge(v: float, big: bool = False) -> str:
    g = grade(v)
    st_ = "font-size:1.05rem;padding:3px 9px" if big else ""
    return f'<span class="vz-gb" style="background:{GRADE_COLOR[g]};{st_}">{g}</span>'


def _z100(vals: list) -> list:
    """レース内で平均50点・ばらつきに応じて0〜100点"""
    if not vals:
        return []
    m = stt.mean(vals)
    s = stt.pstdev(vals) or 1.0
    return [max(0, min(100, round(50 + 18 * (v - m) / s))) for v in vals]


def score_table(pred) -> list:
    """[{e, scores{項目: 点}, total}] 総合点の高い順"""
    evs = pred.evals
    cols = {name: _z100([f(e) for e in evs]) for name, f in ITEMS}
    tot = _z100([e.total for e in evs])
    rows = [{"e": e, "scores": {name: cols[name][i] for name, _ in ITEMS}, "total": tot[i]}
            for i, e in enumerate(evs)]
    rows.sort(key=lambda r: -r["total"])
    return rows


def ranking_html(rows: list, num) -> str:
    out = ""
    for i, r in enumerate(rows, 1):
        e, h = r["e"], r["e"].horse
        bars = "".join(f'<span class="mb" style="background:{GRADE_COLOR[grade(v)]}"></span>' for v in r["scores"].values())
        pop = f'{h.popularity}人気' if h.popularity else ""
        aim = '<span class="aim">狙い目</span>' if i <= 4 and (h.popularity or 0) >= 6 else ""
        out += (f'<tr><td class="rk">{i}</td><td>{num(h.umaban)} <b>{esc(h.name)}</b>{aim}</td>'
                f'<td class="pp">{pop}</td><td class="tt"><b>{r["total"]}</b>{gbadge(r["total"])}</td><td>{bars}</td></tr>')
    names = "・".join(n for n, _ in ITEMS)
    return (f'{CSS}<div class="vz"><h4>🏆 総合評価ランキング</h4>'
            f'<div class="small">各項目をこのレースの中で比べて100点満点に（平均50点）。S80〜／A65〜／B50〜／C35〜／D。'
            f'小さい棒は左から {names}。「狙い目」＝AIは上位なのに人気がない馬。</div>'
            f'<table>{out}</table></div>')


def radar_svg(scores: dict, size: int = 240) -> str:
    names = list(scores)
    n = len(names)
    cx = cy = size / 2
    r = size / 2 - 36

    def pts(vals):
        return " ".join(f"{cx + r * v / 100 * math.sin(2 * math.pi * i / n):.1f},"
                        f"{cy - r * v / 100 * math.cos(2 * math.pi * i / n):.1f}" for i, v in enumerate(vals))
    grid = "".join(f'<polygon points="{pts([lv] * n)}" fill="none" stroke="rgba(127,127,127,.3)"/>' for lv in (25, 50, 75, 100))
    axes = "".join(f'<line x1="{cx}" y1="{cy}" x2="{cx + r * math.sin(2 * math.pi * i / n):.1f}" '
                   f'y2="{cy - r * math.cos(2 * math.pi * i / n):.1f}" stroke="rgba(127,127,127,.25)"/>' for i in range(n))
    labels = "".join(f'<text x="{cx + (r + 19) * math.sin(2 * math.pi * i / n):.1f}" '
                     f'y="{cy - (r + 19) * math.cos(2 * math.pi * i / n) + 4:.1f}" font-size="11" text-anchor="middle">{nm}</text>'
                     for i, nm in enumerate(names))
    avg = f'<polygon points="{pts([50] * n)}" fill="none" stroke="#9ca3af" stroke-dasharray="4 3"/>'
    poly = (f'<polygon points="{pts([scores[k] for k in names])}" fill="rgba(79,70,229,.25)" '
            f'stroke="#4f46e5" stroke-width="2"/>')
    return f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}">{grid}{axes}{avg}{poly}{labels}</svg>'


def horse_html(row: dict, num, pop_rank: int) -> str:
    e, h = row["e"], row["e"].horse
    items = "".join(f'<div class="it"><span class="il">{k}</span><span class="bar"><i style="width:{v}%;'
                    f'background:{GRADE_COLOR[grade(v)]}"></i></span><b>{v}</b>{gbadge(v)}</div>'
                    for k, v in row["scores"].items())
    pop = f'・{h.popularity}人気' if h.popularity else ""
    return (f'{CSS}<div class="vz"><h4>{num(h.umaban)} {esc(h.name)}　総合 {row["total"]}点 {gbadge(row["total"], True)}</h4>'
            f'<div class="small">総合 {pop_rank}位{pop}・AI勝率 {e.p_win * 100:.0f}%・3着内 {e.p_top3 * 100:.0f}%</div>'
            f'<div style="display:flex;justify-content:center">{radar_svg(row["scores"])}</div>'
            f'<div class="small" style="text-align:center">点線＝このレースの平均（50点）</div>{items}</div>')


def pie_html(pred) -> str:
    evs = sorted(pred.evals, key=lambda e: -e.p_win)
    top = evs[:5]
    other = max(0.0, 1 - sum(e.p_win for e in top))
    segs = [(f"{e.horse.umaban} {e.horse.name}", e.p_win) for e in top] + [("その他", other)]
    size = 170
    cx = cy = size / 2
    R = size / 2 - 4
    r = R * 0.58
    a = -math.pi / 2
    s = ""
    for (lab, v), c in zip(segs, PIE_COLORS):
        if v <= 0:
            continue
        b = a + 2 * math.pi * min(v, 0.9999)
        large = 1 if b - a > math.pi else 0
        x1, y1, x2, y2 = cx + R * math.cos(a), cy + R * math.sin(a), cx + R * math.cos(b), cy + R * math.sin(b)
        x3, y3, x4, y4 = cx + r * math.cos(b), cy + r * math.sin(b), cx + r * math.cos(a), cy + r * math.sin(a)
        s += (f'<path d="M{x1:.1f},{y1:.1f} A{R},{R} 0 {large} 1 {x2:.1f},{y2:.1f} L{x3:.1f},{y3:.1f} '
              f'A{r},{r} 0 {large} 0 {x4:.1f},{y4:.1f}Z" fill="{c}"/>')
        a = b
    s += (f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="12">AIの</text>'
          f'<text x="{cx}" y="{cy + 14}" text-anchor="middle" font-size="12">勝率</text>')
    leg = "".join(f'<div class="lg"><i style="background:{c}"></i>{esc(lab)}<b>{v * 100:.0f}%</b></div>'
                  for (lab, v), c in zip(segs, PIE_COLORS))
    return (f'{CSS}<div class="vz"><h4>🥧 AIの勝率</h4>'
            f'<div class="small">AIの評価にオッズ（世間の評価）を混ぜた、勝つ確率の分け合い</div>'
            f'<div style="display:flex;gap:10px;align-items:center"><svg width="{size}" height="{size}">{s}</svg>'
            f'<div style="flex:1">{leg}</div></div></div>')


def box_html(pred) -> str:
    evs = sorted(pred.evals, key=lambda e: e.horse.umaban or 99)
    allv = [v for e in evs for v in e.past_idx if v is not None]
    if not allv:
        return ""
    lo = int(min(allv) // 10 * 10)
    hi = int(-(-max(allv) // 10) * 10)
    if hi - lo < 20:
        hi = lo + 20
    W, x0 = 360, 118
    x1 = W - 10
    n = len(evs)

    def X(v):
        return x0 + (v - lo) / (hi - lo) * (x1 - x0)
    ax = "".join(f'<line x1="{X(v):.1f}" y1="8" x2="{X(v):.1f}" y2="{18 + n * 24}" stroke="rgba(127,127,127,.2)"/>'
                 f'<text x="{X(v):.1f}" y="{30 + n * 24}" font-size="10" text-anchor="middle" opacity=".7">{v}</text>'
                 for v in range(lo, hi + 1, 10))
    rows = ""
    y = 18
    for e in evs:
        v = sorted(x for x in e.past_idx if x is not None)
        rows += f'<text x="4" y="{y + 4}" font-size="11">{e.horse.umaban or "-":>2} {esc(e.horse.name[:7])}</text>'
        if v:
            q1, q3, md = v[len(v) // 4], v[(3 * len(v)) // 4] if len(v) > 1 else v[0], v[len(v) // 2]
            rows += f'<line x1="{X(v[0]):.1f}" y1="{y}" x2="{X(v[-1]):.1f}" y2="{y}" stroke="#888"/>'
            rows += (f'<rect x="{X(q1):.1f}" y="{y - 7}" width="{max(3, X(q3) - X(q1)):.1f}" height="14" '
                     f'fill="rgba(99,102,241,.3)" stroke="#4f46e5"/>')
            rows += f'<line x1="{X(md):.1f}" y1="{y - 7}" x2="{X(md):.1f}" y2="{y + 7}" stroke="#312e81" stroke-width="2"/>'
            rows += "".join(f'<circle cx="{X(p):.1f}" cy="{y}" r="2.5" fill="#4f46e5"/>' for p in v)
        else:
            rows += f'<text x="{x0}" y="{y + 4}" font-size="10" opacity=".6">近走データなし</text>'
        y += 24
    return (f'{CSS}<div class="vz"><h4>📦 近走の走破指数（箱ひげ図）</h4>'
            f'<div class="small">近5走の走破指数。箱＝真ん中あたりの成績、線＝最高と最低、点＝1走ずつ。'
            f'右にあるほど強い走り、箱が短いほど安定</div>'
            f'<svg width="{W}" height="{36 + n * 24}" viewBox="0 0 {W} {36 + n * 24}">{ax}{rows}</svg></div>')
