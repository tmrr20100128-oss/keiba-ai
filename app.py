# -*- coding: utf-8 -*-
"""
競馬AI予想ツール（netkeiba 自動取得）
起動:  streamlit run app.py
"""
import datetime as dt
import html
import json
import os

import pandas as pd
import streamlit as st

import scraper
import model
import viz
import backtest
import trackbias
try:
    import anaba
except ImportError:      # numpy が無い環境でも、今までの画面は動くように
    anaba = None

# 自動収集データの置き場所（GitHub の data ブランチ）
DATA_REPO = "tmrr20100128-oss/keiba-ai"
DATA_RAW = f"https://raw.githubusercontent.com/{DATA_REPO}/data"

st.set_page_config(page_title="馬LABO 中央競馬予想", page_icon="🐴", layout="wide")

st.markdown("""
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:ital,wght@1,900&family=Noto+Sans+JP:wght@900&display=swap" rel="stylesheet">
<style>
.block-container {padding-top: 3.4rem; padding-bottom: 3rem; max-width: 820px;}
/* 馬LABO ヘッダー（地方版と同じデザイン） */
.ulh {display:flex; align-items:center; justify-content:space-between; gap:8px; color:#E8EDF3; padding:14px 0 10px;}
.ulh h1 {display:flex !important; align-items:center; gap:9px; margin:0 !important; padding:0 !important; color:#E8EDF3 !important;
  font:italic 900 32px/1 'Barlow Condensed','Arial Narrow',sans-serif !important;}
.ulh h1 b {width:38px; height:38px; border-radius:7px; background:#13985A; transform:skewX(-12deg); display:grid; place-items:center;}
.ulh h1 b span {transform:skewX(12deg); font:900 24px/1 'Noto Sans JP',sans-serif; font-style:normal; color:#fff;}
.ulh h1 em {font:900 13px/1 'Noto Sans JP',sans-serif; font-style:normal; color:#3FD68A; border:1px solid #13985A;
  border-radius:6px; padding:5px 7px; white-space:nowrap;}
.ulh h1 > span[data-heading-text] {display:flex; align-items:center; gap:9px;} .ulh [data-testid="stHeaderActionElements"] {display:none;}
.ulh .up {color:#A9B4C2; font-size:13px; white-space:nowrap;}
.ulh a {display:none !important;}
/* ラジオは地方版風に：ふつうはチップ、メニューはタブ、並び順はセグメント */
div[role="radiogroup"] {gap:8px !important; flex-wrap:nowrap; overflow-x:auto; scrollbar-width:none;}
div[role="radiogroup"] label {flex:none; background:#12161D; border:1px solid #222935; border-radius:10px;
  padding:0 15px !important; min-height:44px; margin:0 !important; display:flex; align-items:center;}
div[role="radiogroup"] label > div:first-child, div[role="radiogroup"] label > span + div > div:first-child {display:none !important;}
div[role="radiogroup"] > div {display:contents;}
div[role="radiogroup"], div[data-testid="stRadio"], div[data-testid="stElementContainer"]:has(> div[data-testid="stRadio"]) {width:100% !important; max-width:100%;}
div[role="radiogroup"] label p {font-weight:700 !important; font-size:16px !important; color:#E8EDF3;}
div[role="radiogroup"] label:has(input:checked) {background:#fff; border-color:#fff;}
div[role="radiogroup"] label:has(input:checked) p {color:#0A0C10 !important;}
.st-key-page div[role="radiogroup"] {gap:0 !important; border-bottom:1px solid #222935;}
.st-key-page div[role="radiogroup"] label {flex:1; justify-content:center; background:none; border:0; border-radius:0;
  border-bottom:3px solid transparent; min-height:48px;}
.st-key-page div[role="radiogroup"] label {padding:0 2px !important;}
.st-key-page div[role="radiogroup"] label p {color:#A9B4C2 !important; font-size:16px !important; white-space:nowrap;}
.st-key-page div[role="radiogroup"] label:has(input:checked) {background:none; border-bottom-color:#13985A;}
.st-key-page div[role="radiogroup"] label:has(input:checked) p {color:#fff !important;}
.st-key-view div[role="radiogroup"] {gap:0 !important; background:#12161D; border:1px solid #222935; border-radius:12px; padding:4px;}
.st-key-view div[role="radiogroup"] label {flex:1; justify-content:center; background:none; border:0; border-radius:9px;}
.st-key-view div[role="radiogroup"] label p {color:#A9B4C2 !important;}
.st-key-view div[role="radiogroup"] label:has(input:checked) {background:#13985A;}
.st-key-view div[role="radiogroup"] label:has(input:checked) p {color:#fff !important;}
/* レース一覧のカード（地方版と同じ形） */
.rcd {display:grid; grid-template-columns:68px minmax(0,1fr) auto; gap:10px; align-items:center; background:#12161D;
  border:1px solid #222935; border-radius:14px; padding:13px 14px; color:#E8EDF3;}
.rcd.done {opacity:.72;} .rcd.next {border-color:#13985A; box-shadow:0 0 0 1px #13985A inset;}
.rcd .tm {font:800 25px/1 'Barlow Condensed','Arial Narrow',sans-serif; font-variant-numeric:tabular-nums;}
.rcd .vn {display:inline-block; border-radius:6px; padding:1px 9px; font-weight:900; font-size:15px; color:#fff; margin-right:7px;}
.rcd .rn {font:800 19px/1 'Barlow Condensed','Arial Narrow',sans-serif;}
.rcd .nm {font-size:13px; color:#A9B4C2; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; margin-top:3px;}
.rcd .pk {font-weight:700; font-size:15px; overflow-wrap:anywhere;} .rcd .pk em {font-style:normal; color:#3FD68A;}
.rcd .pk .n {font:800 16px 'Barlow Condensed','Arial Narrow',sans-serif;}
.rcd .sd {font-size:12px; font-weight:800; border:1px solid; border-radius:5px; padding:0 6px; margin-left:7px; vertical-align:2px;}
.rcd .tg.jk {background:#0F5132; color:#B7F5D0;}
.rcd .tg {font-size:12px; font-weight:700; border-radius:5px; padding:1px 6px; background:#4B2E83; color:#E6DBFF; margin-right:3px;}
.rcd .cf {width:44px; height:44px; border-radius:10px; display:grid; place-items:center; background:#2A3240; color:#C9D2DD;
  font:800 27px/1 'Barlow Condensed','Arial Narrow',sans-serif;}
.rcd .cf.S {background:#F2C230; color:#17130a;} .rcd .cf.A {background:#2F7FE8; color:#fff;}
.rcd .cf.w {width:52px; height:auto; padding:7px 0; font:700 12px/1.3 'Noto Sans JP',sans-serif; text-align:center;}
.rch {font-size:19px; font-weight:900; margin:22px 0 4px;}
div[class*="st-key-rw_"] {position:relative; gap:0 !important;}
div[class*="st-key-rc_"] {position:absolute !important; inset:0; z-index:3; margin:0 !important;}
div[class*="st-key-rc_"] div, div[class*="st-key-rc_"] button {width:100% !important; height:100% !important;}
div[class*="st-key-rc_"] button {opacity:0; cursor:pointer;}
.vz text:not([fill]) {fill:currentColor;}
.tf-g .ok, .bd-row .ok {color:#3FD68A !important;}
.ul-foot {text-align:center; font-size:.7rem; opacity:.55; margin-top:28px; letter-spacing:.12em;}
h1 {font-size: 1.45rem !important; margin-bottom: 0 !important;}
/* カード */
.kc {border:1px solid rgba(127,127,127,.22); border-radius:14px; padding:12px 14px; margin:8px 0;
     background: rgba(127,127,127,.06);}
.kc-hd {display:flex; align-items:center; gap:8px; flex-wrap:wrap;}
.kc-venue {font-size:1.35rem; font-weight:800; letter-spacing:.02em;}
.kc-name {font-size:1.15rem; font-weight:700;}
.chips {display:flex; flex-wrap:wrap; gap:6px; margin-top:8px;}
.chip {font-size:.78rem; padding:3px 9px; border-radius:999px; background:rgba(127,127,127,.14); white-space:nowrap;}
.small {font-size:.82rem; opacity:.75;}
/* グレード */
.gr {font-size:.72rem; font-weight:800; padding:2px 7px; border-radius:5px; color:#fff;}
.gr-GI,.gr-G1,.gr-JpnI {background:#1d4fd7;} .gr-GII,.gr-G2,.gr-JpnII {background:#d6262c;}
.gr-GIII,.gr-G3,.gr-JpnIII {background:#12945a;} .gr-L,.gr-OP {background:#7a5af5;}
.gr-other {background:#888;}
/* 馬番（枠色） */
.ub {display:inline-flex; align-items:center; justify-content:center; min-width:30px; height:30px; padding:0 4px;
     border-radius:7px; font-weight:800; font-size:1rem; box-sizing:border-box; flex-shrink:0;}
.ub.sm {min-width:24px; height:24px; font-size:.85rem; border-radius:6px;}
.ub.tmp {opacity:.55; border-style:dashed !important;}
/* 印 */
.mk {display:inline-flex; align-items:center; justify-content:center; width:24px; height:24px; border-radius:50%;
     font-weight:800; font-size:.95rem; color:#fff; flex-shrink:0;}
.mk-hon {background:#e0262f;} .mk-tai {background:#1f6fd1;} .mk-tan {background:#12945a;}
.mk-ren {background:#8a8f98;} .mk-ana {background:#9b51e0;} .mk-none {background:transparent;}
/* 出走馬 */
.hz {display:flex; gap:10px; align-items:flex-start; padding:10px 4px; border-bottom:1px solid rgba(127,127,127,.18);}
.hz-m {flex:1; min-width:0;}
.hz-nm {display:flex; align-items:center; gap:6px; font-weight:700; font-size:1.02rem;}
.hz-nm span.n {overflow:hidden; text-overflow:ellipsis; white-space:nowrap;}
.hz-sub {font-size:.78rem; opacity:.75; margin-top:2px;}
.hz-r {text-align:right; min-width:58px;}
.hz-odds {font-size:1.1rem; font-weight:800;}
.hz-pop {font-size:.72rem; opacity:.7;}
.bar {height:6px; border-radius:3px; background:rgba(127,127,127,.18); overflow:hidden; margin-top:3px;}
.bar > i {display:block; height:100%; border-radius:3px;}
.bars {display:grid; grid-template-columns: 1fr 1fr; gap:4px 12px; margin-top:6px; font-size:.72rem;}
.tag {white-space:nowrap; font-size:.68rem; font-weight:700; padding:1px 6px; border-radius:4px;}
.tag-good {background:#ffe6a8; color:#7a4b00;} .tag-bad {background:#e5e7eb; color:#555;}
.tag-jk {background:#0F5132; color:#B7F5D0;} .tag-jr {background:#fde68a; color:#78350f;} .tag-st {background:#fde2e2; color:#8a1c1c;} .tag-mk {background:#dcfce7; color:#14532d;}
.idx {display:inline-block; min-width:40px; text-align:center; border-radius:8px; padding:1px 6px; margin-top:3px;
      font-size:.95rem; font-weight:800; background:#eef2ff; color:#3730a3;}
.idx small {display:block; font-size:.58rem; font-weight:600; color:#6366f1; margin-top:-2px;}
.idx.i1 {background:#4f46e5; color:#fff;} .idx.i1 small {color:#e0e7ff;}
.pc i {font-style:normal; font-size:.65rem; color:#4338ca; font-weight:700;}
.res {font-size:.72rem; font-weight:800; padding:1px 6px; border-radius:4px; background:#222; color:#fff;}
details.dt {margin-top:6px; font-size:.8rem;}
details.dt summary {cursor:pointer; opacity:.7;}
.past {display:flex; gap:5px; flex-wrap:wrap; margin-top:6px;}
.pc {border-radius:6px; padding:3px 6px; font-size:.7rem; line-height:1.25; text-align:center; min-width:54px;
     background:rgba(127,127,127,.12);}
.pc b {font-size:.9rem; display:block;}
.pc.p1 {background:#fde68a; color:#5c3d00;} .pc.p2 {background:#dbeafe; color:#1e3a8a;} .pc.p3 {background:#fde2e2; color:#7f1d1d;}
/* 買い目 */
.tk {display:flex; align-items:center; gap:10px; padding:9px 10px; border-radius:12px; margin:6px 0;
     border:1px solid rgba(127,127,127,.2);}
.tk.hit {border:2px solid #16a34a; background:rgba(22,163,74,.08);}
.tk-combo {display:flex; align-items:center; gap:3px; flex-wrap:nowrap;}
.tk-combo .ar {opacity:.5; font-size:.75rem;}
.tk-m {flex:1; font-size:.74rem; opacity:.85; line-height:1.35;}
.tk-r {text-align:right; font-weight:800; font-size:.95rem; white-space:nowrap;}
.rk {display:inline-flex; align-items:center; justify-content:center; width:22px; height:22px; border-radius:5px;
     font-size:.78rem; font-weight:900; color:#fff; flex-shrink:0;}
.rk-S {background:linear-gradient(135deg,#f5b700,#d48800);} .rk-A {background:#3b82f6;} .rk-B {background:#9ca3af;}
.sec {font-weight:800; font-size:1rem; margin:14px 0 2px;}
.conf {font-weight:900; font-size:1.05rem; padding:2px 10px; border-radius:8px; color:#fff;}
.conf-S {background:linear-gradient(135deg,#f5b700,#d48800);} .conf-A {background:#3b82f6;} .conf-B {background:#9ca3af;}
/* フォーメーション */
.fm {border:1px solid rgba(127,127,127,.22); border-radius:14px; padding:10px 12px; margin:10px 0;}
.fm.hit {border:2px solid #16a34a; background:rgba(22,163,74,.08);}
.fm-hd {display:flex; align-items:center; gap:8px;}
.fm-tt {font-weight:800; font-size:.98rem; flex:1;}
.fm-tt small {font-weight:600; opacity:.65; font-size:.72rem; display:block;}
.fm-amt {text-align:right; font-weight:800; white-space:nowrap; font-size:.95rem;}
.fm-amt small {display:block; font-weight:600; opacity:.65; font-size:.7rem;}
.fm-row {display:flex; gap:8px; align-items:center; padding:6px 0; border-top:1px dashed rgba(127,127,127,.3);}
.fm-lb {width:46px; flex-shrink:0; font-size:.74rem; font-weight:700; opacity:.7;}
.fm-cell {display:flex; flex-wrap:wrap; gap:6px;}
.fm-h {display:inline-flex; align-items:center; gap:2px;}
.fm-h .mk {width:18px; height:18px; font-size:.7rem;}
.fm-meta {font-size:.76rem; opacity:.85; margin-top:6px;}
.reco {display:flex; gap:10px; align-items:center;}
.reco-no {font-size:1.3rem; font-weight:900; width:26px; text-align:center; opacity:.6;}
.stars {color:#f5a700; letter-spacing:1px;}
/* 注目馬・内訳 */
.pick {padding:8px 0; border-top:1px dashed rgba(127,127,127,.3);}
.pick:first-of-type {border-top:none;}
.pick-odds {display:grid; grid-template-columns:repeat(4,1fr); gap:4px; margin-top:6px; text-align:center;}
.pick-odds div {background:rgba(127,127,127,.1); border-radius:8px; padding:4px 2px;}
.pick-odds span {display:block; font-size:.66rem; opacity:.7;}
.pick-odds b {font-size:.86rem;}
.tf {padding:8px 0; border-top:1px dashed rgba(127,127,127,.3);}
.tf-v {font-size:.7rem; font-weight:800; padding:2px 7px; border-radius:10px; margin-left:auto; white-space:nowrap;}
.tf-v.buy {background:#16a34a; color:#fff;} .tf-v.half {background:#fde68a; color:#713f12;}
.tf-v.skip {background:#e5e7eb; color:#555;} .tf-v.wait {background:#dbeafe; color:#1e3a8a;}
.tf-g {display:grid; grid-template-columns:repeat(3,1fr); gap:4px; margin-top:6px; text-align:center;}
.tf-g div {background:rgba(127,127,127,.1); border-radius:8px; padding:4px 2px; font-size:.7rem;}
.tf-g b {display:block; font-size:.86rem;} .tf-g .ok {color:#15803d;}
.bd-row .ok {color:#15803d;} .bd-row.hit {background:rgba(250,204,21,.25); border-radius:6px;}
.bd-row {display:flex; align-items:center; gap:8px; padding:4px 0; border-bottom:1px solid rgba(127,127,127,.12);}
.bd-row .tk-combo {flex:1;}
.bd-p {font-size:.72rem; opacity:.7; width:44px; text-align:right;}
.bd-o {font-weight:800; font-size:.85rem; width:78px; text-align:right;}
/* レース一覧のボタンを左寄せ */
div.stButton > button {justify-content:flex-start; text-align:left; border-radius:12px;}
div.stButton > button p {text-align:left;}
.vlegend {display:flex; flex-wrap:wrap; gap:5px; align-items:center; margin:2px 0 8px;}
.vlegend span {color:#fff; font-size:.75rem; font-weight:700; padding:2px 10px; border-radius:999px;}
.vlegend span.cf {padding:2px 8px; border-radius:6px;} .vlegend small {opacity:.7; font-size:.72rem;}
</style>
""", unsafe_allow_html=True)


def steadiness(heads, surface: str, class_text: str = ""):
    """過去1,188レースの1番人気の3着内率から（全体67%）。
    8〜10頭立ては78〜83%で堅め。芝14頭以上は57〜58%、ハンデ戦55%、障害で荒れやすい"""
    try:
        n = int(heads or 0)
    except (TypeError, ValueError):
        n = 0
    if surface == "障" or "ハンデ" in (class_text or ""):
        return ("荒れ注意", "#B45309")
    if 0 < n <= 10:
        return ("堅め", "#13985A")
    if surface == "芝" and n >= 14:
        return ("荒れ注意", "#B45309")
    return None


VENUE_COLOR = {"札幌": "#0891b2", "函館": "#0d9488", "福島": "#65a30d", "新潟": "#16a34a", "東京": "#2563eb",
               "中山": "#dc2626", "中京": "#d97706", "京都": "#c026d3", "阪神": "#7c3aed", "小倉": "#ea580c"}
CONF_BG = {"S": "linear-gradient(135deg,#f5b700,#d48800)", "A": "#3b82f6", "B": "#9ca3af"}


# ---------------------------------------------------------------- キャッシュ付き取得
@st.cache_data(ttl=600, show_spinner=False)
def load_race_list(date_str):
    return scraper.get_race_list(date_str)


@st.cache_data(ttl=120, show_spinner=False)
def load_conf_summary(date_str):
    """自動収集が記録した、その日のレースごとの自信度（前日・朝・90分前・30分前・直前の一番新しいもの）"""
    import requests
    try:
        r = requests.get(f"{DATA_RAW}/predictions/{date_str}/summary.json", timeout=10)
        return r.json().get("races", {}) if r.status_code == 200 else {}
    except Exception:
        return {}


@st.cache_data(ttl=90, show_spinner=False)
def load_race(race_id):
    return scraper.get_race(race_id)


@st.cache_data(ttl=120, show_spinner=False)
def load_result(race_id):
    return scraper.get_result(race_id)


def fetch_result_cached(race_id):
    """確定済みの結果は長く覚えておく（馬場傾向の計算で何度も使うため）"""
    store = st.session_state.setdefault("_res_cache", {})
    if race_id in store:
        return store[race_id]
    r = scraper.get_result(race_id)
    if r:
        store[race_id] = r
    return r


def is_hit(t, result):
    if not result:
        return False
    if t.kind == "三連単":
        return any(c == tuple(t.combo) for c, _ in result["payouts"].get("3連単", []))
    return any(tuple(sorted(c)) == tuple(sorted(t.combo)) for c, _ in result["payouts"].get("3連複", []))


def payout_of(t, result):
    key = "3連単" if t.kind == "三連単" else "3連複"
    for c, yen in result["payouts"].get(key, []):
        if (c == tuple(t.combo)) if t.kind == "三連単" else (tuple(sorted(c)) == tuple(sorted(t.combo))):
            return yen
    return 0


def default_date():
    today = dt.date.today()
    if today.weekday() in (5, 6):
        return today
    return today + dt.timedelta(days=(5 - today.weekday()) % 7)


def fmt_combo(t, sep):
    return sep.join(str(x) for x in t.combo)


def ticket_df(tickets, sep, result=None):
    rows = []
    for t in tickets:
        row = {}
        if result:
            row["結果"] = "🎯的中" if is_hit(t, result) else "×"
        rows.append(row)
        row.update({
            "自信度": t.rank,
            "買い目": fmt_combo(t, sep),
            "的中率": f"{t.prob*100:.2f}%",
            "オッズ": (f"{t.odds:,.1f}" + ("*" if t.odds_estimated else "")) if t.odds else "-",
            "期待値": f"{t.ev:.2f}",
            "判定": "◎プラス" if t.ev >= 1.2 else ("○" if t.ev >= 1.0 else "–"),
            "推奨金額": f"{t.stake:,}円" if t.stake else "-",
        })
        if result:
            row["払戻"] = f"{payout_of(t, result) * t.stake // 100:,}円" if is_hit(t, result) and t.stake else "-"
    return pd.DataFrame(rows)


def _summary(df, key, label):
    g = df.groupby(key).agg(レース数=("race_id", "count"), 的中レース=("hit", "sum"),
                            投資=("spent", "sum"), 払戻=("ret", "sum")).reset_index()
    g["的中率"] = (g["的中レース"] / g["レース数"] * 100).round(1).astype(str) + "%"
    g["回収率"] = (g["払戻"] / g["投資"].where(g["投資"] > 0) * 100).round(0).fillna(0).astype(int).astype(str) + "%"
    g["投資"] = g["投資"].map(lambda v: f"{v:,}円")
    g["払戻"] = g["払戻"].map(lambda v: f"{v:,}円")
    return g.rename(columns={key: label})[[label, "レース数", "的中レース", "的中率", "投資", "払戻", "回収率"]]


@st.cache_data(ttl=600, show_spinner=False)
def load_auto_records():
    """自動収集が毎日計算して保存している成績（レース前のオッズで予想→結果と照合）"""
    import requests
    out = {}
    stt = load_status() or {}
    for d in stt.get("records_days", []):
        try:
            r = requests.get(f"{DATA_RAW}/records/{d}.json", timeout=15)
            if r.status_code == 200:
                out.update(r.json())
        except Exception:
            continue
    return out


KEKKA_CSS = """<style>
.st-key-kk_view div[role="radiogroup"], .st-key-kk_n div[role="radiogroup"] {gap:0 !important; background:#12161D; border:1px solid #222935; border-radius:12px; padding:4px;}
.st-key-kk_view div[role="radiogroup"] label, .st-key-kk_n div[role="radiogroup"] label {flex:1; justify-content:center; background:none; border:0; border-radius:9px;}
.st-key-kk_view div[role="radiogroup"] label p, .st-key-kk_n div[role="radiogroup"] label p {color:#A9B4C2 !important;}
.st-key-kk_view div[role="radiogroup"] label:has(input:checked), .st-key-kk_n div[role="radiogroup"] label:has(input:checked) {background:#13985A;}
.st-key-kk_view div[role="radiogroup"] label:has(input:checked) p, .st-key-kk_n div[role="radiogroup"] label:has(input:checked) p {color:#fff !important;}
.kk {color:#E8EDF3;} .kk h2 {font-size:19px !important; font-weight:900 !important; margin:14px 0 8px !important; padding:0 !important;}
.kk-big {display:grid; grid-template-columns:1fr 1fr; gap:8px;} .kk-g {display:grid; grid-template-columns:repeat(3,1fr); gap:8px;} .kk-r {display:grid; grid-template-columns:repeat(4,1fr); gap:8px; margin-top:12px;}
.kk-big div, .kk-g div {background:#12161D; border:1px solid #222935; border-radius:12px; padding:10px 4px; text-align:center; font-weight:700;}
.kk small {display:block; color:#A9B4C2; font-weight:500; font-size:12px; line-height:1.5;} .kk-big b {display:block; font:800 40px/1.15 'Barlow Condensed','Arial Narrow',sans-serif;} .kk-g b {display:block; font:800 21px/1.3 'Barlow Condensed','Arial Narrow',sans-serif;}
.kk .up {color:#3FD68A;} .kk .dn {color:#FF8A7D;}
.kk-r div {border-radius:12px; padding:8px 2px; text-align:center; background:#1B2230; border:1px solid #222935; color:#A9B4C2; font-size:13px; font-weight:900;} .kk-r b {display:block; font:800 20px/1.2 'Barlow Condensed','Arial Narrow',sans-serif;}
.kk-r .hit {background:#F2C230; color:#17130a; border-color:#F2C230;} .kk-r .hit small {color:#17130a;}
.kk-l {display:grid; grid-template-columns:auto minmax(0,1fr) auto 62px; gap:10px; align-items:center; border-top:1px solid #222935; padding:9px 0; font-weight:700;} .kk-l.hit {background:#3A3110; margin:0 -8px; padding:9px 8px;}
.kk-l b {font:800 19px/1.1 'Barlow Condensed','Arial Narrow',sans-serif; text-align:right;} .kk-l b small {font-family:'Noto Sans JP',sans-serif; font-size:11px;}
</style>"""


def show_kekka_page():
    """結果：三連単を確率の高い順にN点、100円ずつ買ったときの的中と払戻（全場／場別）"""
    st.markdown(KEKKA_CSS, unsafe_allow_html=True)
    try:
        recs = [r for r in load_auto_records().values() if r.get("t3")]
    except Exception:
        recs = []
    today = (dt.datetime.utcnow() + dt.timedelta(hours=9)).strftime("%Y%m%d")
    days = sorted({str(r["date"]) for r in recs} - {today}, reverse=True)[:8]
    lab = lambda d: f"{int(d[4:6])}/{int(d[6:])}" if d.isdigit() else d
    d = st.radio("日付", ["今日", *days, "全期間"], horizontal=True, format_func=lab, label_visibility="collapsed", key="kk_day")
    view = st.radio("表示", ["全場", "場別"], horizontal=True, label_visibility="collapsed", key="kk_view")
    n = st.radio("点数", [3, 6, 10], index=1, horizontal=True, format_func=lambda x: f"{x}点買い", label_visibility="collapsed", key="kk_n")
    ix = 3 + [3, 6, 10].index(n)
    rows = recs if d == "全期間" else [r for r in recs if str(r["date"]) == (today if d == "今日" else d)]
    note = (f"三連単を確率の高い順に{n}点、100円ずつ、全レース買ったとして計算しています。「成績」タブの買い目とは別です。"
            "三連単の払戻率は72.5%なので、回収率は70%台が普通です。レース前に記録したオッズで予想しているため、オッズを記録できなかったレースは入りません。"
            "12/20までの分は、いまの予想方法であとから計算したものです。")
    if not rows:
        try:
            deny = next((e["at"] for e in (load_status() or {}).get("errors", []) if "拒否されたため停止" in e.get("message", "")), "")
        except Exception:
            deny = ""
        if d == "今日" and deny[:10].replace("-", "") == today:
            st.warning(f"今日はデータ元（netkeiba）にアクセスを断られたため、{deny[11:16]}で自動収集を止めています。時間をおいてから、もう一度だけ試します。それまで今日の結果は増えません。")
        else:
            st.info("今日の結果はまだありません。開催日は、発走の10〜30分後から順に反映されます。" if d == "今日" else "まだ記録がありません。")
        st.caption(note)
        return
    hit = lambda r: r["t3"][2] <= n
    esc_ = lambda x: str(x).replace("&", "&amp;").replace("<", "&lt;")
    pc = lambda a, b: f"{a / b * 100:.0f}%" if b else "—"

    def tot(L):
        return len(L), sum(map(hit, L)), sum(r["t3"][ix] for r in L)

    def big(L, title):
        c, h, y = tot(L)
        return (f'<h2>{title}</h2><div class="kk-big"><div><small>的中率</small><b>{pc(h, c)}</b><small>{h}／{c}レース</small></div>'
                f'<div><small>回収率</small><b class="{"up" if y >= c * n * 100 else "dn"}">{pc(y, c * n * 100)}</b><small>{c * n * 100:,}円 → {y:,}円</small></div></div>')

    def line(r, venue=True):
        t = r["t3"]
        head = (f'{lab(str(r["date"]))} ' if d == "全期間" else "") + (esc_(r["venue"]) if venue else "") + f'{r["race_no"]}R'
        return (f'<div class="kk-l{" hit" if hit(r) else ""}"><span>{head}</span><b style="text-align:left">{esc_(t[0]).replace("-", " → ")}</b>'
                f'<b>{t[1]:,}<small>払戻（円）</small></b><b>{t[2]}番目<small>予想の順位</small></b></div>')

    title = "今日" if d == "今日" else lab(d)
    if view == "全場":
        H = sorted(filter(hit, rows), key=lambda r: -r["t3"][1])
        h = big(rows, f"全場（{title}）") + f"<h2>的中したレース（{len(H)}）</h2>" + ("".join(map(line, H)) or "<small>まだありません。</small>")
        if d == "全期間":
            h += "<h2>日ごと</h2>" + '<div class="kk-g">' + "".join(cell(x, [r for r in rows if str(r["date"]) == x], lab(x), tot, pc, n) for x in sorted({str(r["date"]) for r in rows}, reverse=True)[:30]) + "</div>"
        html_block(f'<div class="kk" style="margin-bottom:16px">{h}</div>')
    else:
        vs = sorted({r["venue"] for r in rows}, key=lambda v: (list(VENUE_COLOR).index(v) if v in VENUE_COLOR else 99))
        html_block('<div class="kk"><h2>場別</h2><div class="kk-g">' + "".join(cell(v, [r for r in rows if r["venue"] == v], v, tot, pc, n) for v in vs) + '</div><div style="height:12px"></div></div>')
        v = st.radio("競馬場", vs, horizontal=True, label_visibility="collapsed", key="kk_venue")
        L = sorted((r for r in rows if r["venue"] == v), key=lambda r: (-int(r["date"]), int(r["race_no"])))
        h = big(L, esc_(v))
        if d != "全期間":
            h += '<div class="kk-r">' + "".join(f'<div class="{"hit" if hit(r) else ""}"><b>{r["race_no"]}R</b>{"的中" if hit(r) else "ハズレ"}<small>{format(r["t3"][1], ",") + "円" if hit(r) else "&nbsp;"}</small></div>' for r in L) + "</div>"
        html_block(f'<div class="kk">{h}<div style="margin-top:14px">{"".join(line(r, False) for r in L[:60])}</div></div>')
    st.caption(note)


def cell(key, L, name, tot, pc, n):
    c, h, y = tot(L)
    return f'<div>{name}<small>的中 {h}／{c}（{pc(h, c)}）</small><b class="{"up" if y >= c * n * 100 else "dn"}">{pc(y, c * n * 100)}</b></div>'


def show_record_page(budget, mw):
    st.subheader("📈 AIの成績")
    try:
        auto = load_auto_records()
    except Exception:
        auto = {}
    src = st.radio("表示する成績", ["🤖 自動記録（実戦）", "🧪 自分で集計した分", "すべて"], horizontal=True,
                   label_visibility="collapsed", key="rec_src")
    st.caption("🤖 自動記録＝自動収集がレース前に記録したオッズでAIに予想させ、結果と照らし合わせたもの（毎日自動で追加・消えません）。"
               "🧪 自分で集計した分＝下の「過去の日を集計」や予想画面で記録したもの（サーバーの再起動で消えます）。")

    with st.expander("🧪 過去の日を集計する（手動）"), st.form("bt"):
        d = st.date_input("集計する開催日", value=dt.date.today() - dt.timedelta(days=(dt.date.today().weekday() + 1) % 7 or 7))
        vs = st.multiselect("競馬場（空欄＝全場）", ["札幌", "函館", "福島", "新潟", "東京", "中山", "中京", "京都", "阪神", "小倉"])
        run = st.form_submit_button("この日の成績を集計する（1場あたり約1分）", use_container_width=True)
    if run:
        bar = st.progress(0.0, text="準備中…")
        try:
            recs = backtest.run_day(d.strftime("%Y%m%d"), vs or None, budget, mw,
                                    progress=lambda p, t: bar.progress(min(p, 1.0), text=f"集計中：{t}"))
            st.success(f"{len(recs)}レースを集計しました")
        except Exception as ex:
            st.error(f"集計できませんでした：{ex}")

    local = backtest.load_records()
    if src.startswith("🤖"):
        recs = auto
    elif src.startswith("🧪"):
        recs = local
    else:
        recs = {**local, **auto}
    if not recs:
        st.info("まだ記録がありません。" + ("自動記録は、結果が出たレースから毎日自動で増えていきます（夕方の結果取得のあと）。"
                                         if src.startswith("🤖") else "上の「過去の日を集計する」から集計してください。"))
        return
    df = pd.DataFrame(list(recs.values()))
    df["date"] = df["date"].astype(str)
    _d = pd.to_datetime(df["date"], format="%Y%m%d")
    df["日付"] = _d.dt.strftime("%m/%d") + "(" + _d.dt.weekday.map(lambda w: "月火水木金土日"[w]) + ")"
    df["hit"] = df["hit"].astype(bool)
    if "model_version" in df:
        df["model_version"] = df["model_version"].fillna("").replace("", "（版の記録なし）")
        vers = sorted(df["model_version"].unique(), reverse=True)
        if len(vers) > 1:
            pick = st.selectbox("予想の版で絞る", ["すべての版"] + vers, key="rec_ver",
                                help="予想ロジックを変えた日が版になります。版ごとに成績を比べられます。")
            if pick != "すべての版":
                df = df[df["model_version"] == pick]

    spent, ret = int(df["spent"].sum()), int(df["ret"].sum())
    c1, c2, c3 = st.columns(3)
    c1.metric("集計レース数", f"{len(df)}R")
    c2.metric("的中率", f"{df['hit'].mean() * 100:.1f}%")
    c3.metric("回収率", f"{ret / spent * 100:.0f}%" if spent else "-", f"{ret - spent:+,}円")
    st.caption("的中率＝1点でも当たったレースの割合 ／ 回収率＝払戻 ÷ 投資（100%超えでプラス）")

    t1, t2, t5, t3, t4 = st.tabs(["📅 日別", "🏟 場別", "📅×🏟", "⭐ 自信度別", "🎫 買い目別"])
    with t1:
        st.dataframe(_summary(df.sort_values("date", ascending=False), "日付", "日付"),
                     hide_index=True, use_container_width=True)
    with t5:
        dfx = df.copy()
        dfx["日付・場"] = dfx["日付"] + " " + dfx["venue"]
        st.dataframe(_summary(dfx.sort_values(["date", "venue"], ascending=[False, True]), "日付・場", "日付・場"),
                     hide_index=True, use_container_width=True)
        piv = dfx.groupby(["日付", "venue"]).agg(s=("spent", "sum"), r=("ret", "sum")).reset_index()
        piv["回収率"] = (piv["r"] / piv["s"].where(piv["s"] > 0) * 100).round(0)
        tab = piv.pivot(index="日付", columns="venue", values="回収率")
        tab = tab.loc[sorted(tab.index, key=lambda x: dfx.loc[dfx["日付"] == x, "date"].iloc[0], reverse=True)]
        st.caption("回収率（%）の早見表：行＝日付、列＝競馬場")
        st.dataframe(tab.apply(lambda col: col.map(lambda v: "-" if pd.isna(v) else f"{v:.0f}%")), use_container_width=True)
    with t2:
        st.dataframe(_summary(df, "venue", "競馬場"), hide_index=True, use_container_width=True)
    with t3:
        df["自信度"] = df["conf"]
        st.dataframe(_summary(df, "自信度", "自信度"), hide_index=True, use_container_width=True)
        st.caption("S＝鉄板級 ／ A＝自信あり ／ B＝混戦")
    with t4:
        rows = []
        for key, label in backtest.GROUPS:
            if f"{key}_spent" not in df:
                continue
            sp, rt = int(df[f"{key}_spent"].sum()), int(df[f"{key}_ret"].sum())
            rows.append({"買い目": label, "的中率": f"{df[f'{key}_hit'].astype(bool).mean() * 100:.1f}%",
                         "投資": f"{sp:,}円", "払戻": f"{rt:,}円",
                         "回収率": f"{rt / sp * 100:.0f}%" if sp else "-"})
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        if "honmei_rank" in df:
            def rates(col):
                r = df[col].dropna().astype(str)      # "-"＝結果の速報（上位の馬だけ）に載っていない＝着外として数える
                n = len(r)
                if not n:
                    return None
                return {"勝率": f"{(r == '1').sum() / n * 100:.0f}%",
                        "連対率": f"{r.isin(['1', '2']).sum() / n * 100:.0f}%",
                        "複勝率（3着内）": f"{r.isin(['1', '2', '3']).sum() / n * 100:.0f}%", "レース数": n}
            comp = []
            h = rates("honmei_rank")
            if h:
                comp.append({"": "AIの◎本命", **h})
            if "fav_rank" in df:
                f_ = rates("fav_rank")
                if f_:
                    comp.append({"": "1番人気", **f_})
            if comp:
                st.markdown("**◎本命 vs 1番人気**")
                st.dataframe(pd.DataFrame(comp), hide_index=True, use_container_width=True)
                st.caption("1番人気＝世間の本命。◎の数字がこれを上回れば、AIが世間より見る目があるということ。")

    st.markdown("**🔎 新AI・穴馬候補の成績（実戦）**")
    show_ana_records(list(auto.values()))

    with st.expander("レースごとの明細"):
        det = df.sort_values(["date", "venue", "race_no"], ascending=[False, True, True])
        st.dataframe(pd.DataFrame({
            "日付": det["日付"], "場": det["venue"], "R": det["race_no"], "レース": det["name"],
            "自信度": det["conf"], "結果": det["hit"].map({True: "🎯的中", False: "×"}),
            "投資": det["spent"], "払戻": det["ret"], "◎着順": det.get("honmei_rank", "-")}),
            hide_index=True, use_container_width=True)

    st.markdown("##### 記録の保存")
    st.caption("無料サーバーは再起動すると記録が消えます。ときどきCSVで保存しておき、消えたら読み込んでください。")
    st.download_button("⬇️ 成績をCSVで保存", df.drop(columns=["日付"], errors="ignore").to_csv(index=False).encode("utf-8-sig"),
                       file_name="keiba_ai_records.csv", mime="text/csv", use_container_width=True)
    up = st.file_uploader("⬆️ 保存したCSVを読み込む", type="csv")
    if up is not None and st.button("読み込む"):
        n = backtest.import_records(pd.read_csv(up, dtype={"race_id": str, "date": str}).to_dict("records"))
        st.success(f"{n}件を読み込みました")
        st.rerun()
    if st.button("🗑 記録をすべて消す"):
        backtest.clear_records()
        st.rerun()


@st.cache_data(ttl=120, show_spinner=False)
@st.cache_data(ttl=3600, show_spinner=False)
def load_jockey_stats():
    """自動収集が過去データから作った騎手の成績表"""
    import requests
    try:
        r = requests.get(f"{DATA_RAW}/stats/jockeys.json", timeout=15)
        return r.json() if r.status_code == 200 else {}
    except Exception:
        return {}


model.JOCKEY_STATS = load_jockey_stats()


def jockey_line(name):
    _, s = model.find_jockey(name)
    if not s or not s.get("rides"):
        return f"騎手 {name}：過去データにまだ騎乗記録がありません（騎手ランクで評価）"
    r = s["rides"]
    t3 = s["top3"] / r * 100
    diff = (s["top3"] - s["exp_top3"]) / r * 100
    rk = model.jockey_rank(name)
    return (f"騎手 {name}{f'（ランク{rk}）' if rk else ''}：{r}騎乗・勝率{s['win'] / r * 100:.0f}%・3着内{t3:.0f}%"
            f"（人気から見た期待より{diff:+.0f}%）{'・騎乗数が少ないので参考程度' if r < 30 else ''}")


BUCKET_LABEL = [("m00", "発走直前"), ("m30", "発走30分前"), ("m90", "発走90分前"), ("am", "当日朝")]


@st.cache_data(ttl=120, show_spinner=False)
def load_saved_odds(date_str, race_id):
    """自動収集（GitHub）が記録した、そのレースの一番新しいオッズ"""
    import gzip, json, requests
    for code, label in BUCKET_LABEL:
        try:
            r = requests.get(f"{DATA_RAW}/odds/{date_str}/{race_id}_{code}.json.gz", timeout=10)
        except Exception:
            continue
        if r.status_code == 200:
            try:
                snap = json.loads(gzip.decompress(r.content).decode("utf-8"))
            except Exception:
                continue
            return snap, label
    return None, ""


def apply_saved_odds(info, snap):
    win = snap.get("win", {})
    place = snap.get("place", {})
    for h in info.horses:
        if not h.umaban:
            continue
        o = win.get(str(h.umaban)) or win.get(f"{h.umaban:02d}")
        if o:
            h.odds = o
        p = place.get(str(h.umaban))
        if p:
            h.place_lo, h.place_hi = p[0], p[1]
    ranked = sorted([h for h in info.horses if h.odds], key=lambda x: x.odds)
    for i, h in enumerate(ranked, 1):
        h.popularity = i
    return snap.get("trio", {}) or {}, snap.get("trifecta", {}) or {}


def load_status():
    import requests
    r = requests.get(f"{DATA_RAW}/status.json", timeout=15)
    if r.status_code != 200:
        return None
    return r.json()


def show_status_page():
    st.subheader("🛠 システム状態")
    st.caption("GitHub Actions が自動で集めているデータの状況です（2分ごとに更新）。")
    try:
        s = load_status()
    except Exception as ex:
        s = None
        st.error(f"状態ファイルを読めませんでした：{ex}")
    if not s:
        st.info("まだ自動収集が一度も動いていません。GitHub の Actions で「collect」を手動実行してください。")
        return
    if s.get("warning"):
        st.warning(s["warning"])
    names = {"entries": "出馬表", "odds": "オッズ", "results": "結果", "backfill": "過去データ", "status": "状態更新"}
    rows = [{"処理": names.get(k, k), "最終実行": v["at"].replace("T", " ")[:16],
             "結果": "✅" if v["ok"] else "❌", "内容": v["message"]} for k, v in s.get("jobs", {}).items()]
    st.markdown("**最近の処理**")
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

    def mb(b):
        return f"{b / 1e6:.1f}MB"
    st.markdown("**蓄積データ**")
    data_rows = []
    for k, label in [("history", "過去レース（学習用）"), ("entries", "出馬表"), ("odds", "オッズ記録"),
                     ("predictions", "予想記録"), ("results", "結果")]:
        v = s.get(k, {})
        data_rows.append({"種類": label, "件数": v.get("files", 0), "容量": mb(v.get("bytes", 0)),
                          "最新日": v.get("last_day", "")})
    st.dataframe(pd.DataFrame(data_rows), hide_index=True, use_container_width=True)
    c1, c2 = st.columns(2)
    c1.metric("合計容量", mb(s.get("total_bytes", 0)))
    cur = s.get("backfill_cursor")
    c2.metric("過去データ取得位置", f"{cur[:4]}/{cur[4:6]}/{cur[6:]}" if cur else "-")
    hist = s.get("history", {}).get("files", 0)
    need = 3000
    st.progress(min(hist / need, 1.0), text=f"機械学習の試験開始まで：{hist:,} / {need:,} レース")
    st.markdown("**モデル**：現行モデル（ルールベース＋市場ブレンド）で運用中。機械学習はデータが貯まってから試験を始めます。")
    show_ana_validation()
    show_db()
    show_validation()
    show_weakness()
    show_jockey_ranking()
    if s.get("errors"):
        with st.expander(f"⚠️ エラー履歴（{len(s['errors'])}件）"):
            st.dataframe(pd.DataFrame(s["errors"]), hide_index=True, use_container_width=True)
    st.caption(f"最終更新：{s.get('updated_at', '')[:16].replace('T', ' ')}")


@st.cache_data(ttl=1800, show_spinner=False)
def load_stats(name):
    """自動収集が作る統計ファイル（新AIのモデル・検証結果・データベースのまとめ）"""
    import requests
    try:
        r = requests.get(f"{DATA_RAW}/stats/{name}.json", timeout=15)
        return r.json() if r.status_code == 200 else {}
    except Exception:
        return {}


@st.cache_data(ttl=3600, show_spinner=False)
def trackbias_params():
    return load_stats("trackbias")


def show_trackbias(r0, races, info, evs):
    """本日のトラックバイアス（表示だけ。検証で効果が出るまで予想には入れない）"""
    prm = trackbias_params()
    with st.expander("📊 本日のトラックバイアス（参考・予想には未使用）"):
        if not prm:
            st.caption("基準の値を夜の検証で作っています。明日から表示されます。")
            return
        b = trackbias.today_bias(r0, races, fetch_result_cached, prm)
        if not b:
            st.caption(f"このレースより前に、同じ{info.venue}の{info.surface}のレースがまだ2つ以上終わっていないため、判定していません。")
            return
        sc = trackbias.scores(b)
        cells = "".join(f'<div style="flex:1;min-width:46%;background:#12161D;border:1px solid #222935;border-radius:8px;padding:6px 8px">'
                        f'<div class="small">{k}</div><div style="font:800 1.3rem/1.2 sans-serif">{sc[k]}</div></div>'
                        for k in ("前有利度", "差し有利度", "内枠有利度", "外枠有利度"))
        html_block(f'<div style="display:flex;flex-wrap:wrap;gap:6px">{cells}</div>'
                   f'<div class="small" style="margin-top:6px">50がふつう、65以上・35以下を偏りありとしています。信頼度：{sc["信頼度"]}／分析したレース：{sc["分析レース数"]}R'
                   f'（今日のこのレースより前の{esc(info.venue)}・{esc(info.surface)}だけ）</div>')
        st.write(trackbias.comment(b))
        n = len(evs)
        ai_rank = {e.horse.umaban: i + 1 for i, e in enumerate(sorted(evs, key=lambda e: -e.total))}
        picks = []
        for e in evs:
            h = e.horse
            pop = h.popularity or ai_rank.get(h.umaban, 99)
            f = trackbias.fit(h, n, b)
            if pop >= 6 and f >= 0.05:
                picks.append((f, h, pop, trackbias.reasons(h, n, b)))
        if picks:
            st.markdown("**馬場に合いそうな人気薄**")
            for f, h, pop, rs in sorted(picks, key=lambda x: -x[0])[:5]:
                st.write(f"{h.umaban}番 {h.name}（{'人気' if h.popularity else 'AI'}{pop}番手）：{'、'.join(rs) or '前・内の両方で少しずつ合う'}")
        st.caption("過去1,620レースで確かめたところ、今日の偏りに合う人気薄は人気どおりの成績で、"
                   "予想に足すとかえって悪くなりました。そのため予想には入れていません。")


WR_CSS = """<style>
.wr{border:1px solid #222935;background:#12161D;border-radius:12px;padding:12px;margin:0 0 10px;color:#E8EDF3}
.wr-bar{display:flex;height:22px;border-radius:6px;overflow:hidden;margin:4px 0 8px}
.wr-bar span{display:block;height:100%;border-right:1px solid #0A0C10;font:700 10px/22px sans-serif;color:#0A0C10;text-align:center;overflow:hidden;white-space:nowrap}
.wr-r{display:grid;grid-template-columns:2.2em minmax(0,1fr) 3.6em;gap:2px 8px;align-items:center;padding:7px 0;border-bottom:1px solid #1E2430}
.wr-r .um{font:800 15px/1 'Barlow Condensed','Arial Narrow',sans-serif;text-align:center;border-radius:5px;padding:3px 0}
.wr-r .nm{font-size:.9rem;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.wr-r .nm small{color:#A9B4C2;font-weight:500;margin-left:4px}
.wr-r .pc{font:800 18px/1 'Barlow Condensed','Arial Narrow',sans-serif;text-align:right}
.wr-r .tr{grid-column:2/4;position:relative;height:9px;background:#222935;border-radius:4px}
.wr-r .tr i{position:absolute;left:0;top:0;bottom:0;border-radius:4px;background:#13985A}
.wr-r .tr b{position:absolute;top:-3px;bottom:-3px;width:2px;background:#fff}
.wr-r .mk{grid-column:2/4;font-size:.72rem;color:#A9B4C2}
.wr-sum{text-align:right;font-weight:800;margin-top:8px}
</style>"""
WR_COLORS = ["#F2C230", "#3FD68A", "#2F7FE8", "#E8618C", "#A78BFA", "#F59E0B", "#22D3EE", "#94A3B8"]


def show_winrate_tab(pred, info, date, rank_of):
    import winrate
    m = load_stats("winrate_model")
    if not m:
        try:
            with open(os.path.join(os.path.dirname(__file__), "winrate_model.json"), encoding="utf-8") as f:
                m = json.load(f)
        except Exception:
            m = None
    winrate.set_model(m)
    mtp = None
    try:
        if date == dt.datetime.now(JST).date() and info.start_time and not rank_of:
            hh, mm = map(int, info.start_time.split(":"))
            post = dt.datetime.now(JST).replace(hour=hh, minute=mm, second=0, microsecond=0)
            mtp = (post - dt.datetime.now(JST)).total_seconds() / 60
    except Exception:
        mtp = None
    w = winrate.race_winrates(pred, mtp if (mtp is not None and mtp > 0) else None)
    if not w.get("ai"):
        st.info("オッズも能力の評価もそろわないため、勝率を計算できませんでした。")
        return
    st.markdown(WR_CSS, unsafe_allow_html=True)
    idx = sorted(range(len(w["ai"])), key=lambda i: -w["ai"][i])
    bar = "".join(f'<span style="width:{w["ai"][i]}%;background:{WR_COLORS[k] if k < len(WR_COLORS) else "#475569"}">'
                  f'{w["umaban"][i] if w["ai"][i] >= 4 else ""}</span>' for k, i in enumerate(idx))
    top = max(w["ai"]) or 1
    rows = ""
    for k, i in enumerate(idx):
        u = w["umaban"][i]
        mk = w["market"][i] if w.get("market") else None
        res = rank_of.get(u)
        res_html = f'<small>{"🥇" if str(res) == "1" else ""}{res}着</small>' if res else ""
        scale = 100 / max(top, max(w["market"]) if w.get("market") else top)
        line = f'<b style="left:{mk * scale:.1f}%"></b>' if mk is not None else ""
        rows += (f'<div class="wr-r"><span class="um" style="background:{WR_COLORS[k] if k < len(WR_COLORS) else "#475569"};color:#0A0C10">{u}</span>'
                 f'<span class="nm">{esc(w["name"][i])}{res_html}</span><span class="pc">{w["ai"][i]:.1f}%</span>'
                 f'<span class="tr"><i style="width:{w["ai"][i] * scale:.1f}%"></i>{line}</span>'
                 f'<span class="mk">{"人気 " + format(mk, ".1f") + "%" if mk is not None else "オッズ発売前"}</span></div>')
    label = {"AI": "AIの勝率", "人気だけ": "人気だけの勝率", "能力だけ": "能力だけの勝率（オッズなし）"}.get(w["mode"], "勝率")
    html_block(f'<div class="wr"><div class="small" style="font-weight:700">🏁 {label}（1着になる確率・全馬で100%）</div>'
               f'<div class="wr-bar">{bar}</div>{rows}<div class="wr-sum">合計 {sum(w["ai"]):.1f}%</div></div>')
    st.caption("緑の棒＝AIの勝率、白い線＝人気だけの勝率（1÷単勝オッズを合計100%にそろえたもの）。"
               "棒が白い線より長い馬は、AIが人気より高く見ている馬です。" + (w.get("note") or ""))
    v = load_stats("winrate_validation")
    if v.get("logloss"):
        st.caption(f"検証（{v['期間']['検証']}）：勝率1位の1着{v['勝率1位']['1着の割合']}・3着内{v['勝率1位']['3着内の割合']}、"
                   f"1番人気の1着{v['1番人気']['1着の割合']}・3着内{v['1番人気']['3着内の割合']}。"
                   f"予測の誤差（log loss）はAI {v['logloss']['AIの勝率']}／人気だけ {v['logloss']['人気だけの勝率']}（小さいほど正確）。"
                   "勝率が正確でも、それだけで利益が出るわけではありません。")


ANA_CSS = """<style>
.an{border:1px solid #222935;background:#12161D;border-radius:12px;padding:12px;margin:0 0 10px;color:#E8EDF3}
.an.on{border-color:#7C4DFF}
.an-h{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.an-h b{font-size:1.02rem}
.an-s{margin-left:auto;text-align:right;font:800 26px/1 'Barlow Condensed','Arial Narrow',sans-serif}.an-s small{font:500 11px/1 'Noto Sans JP',sans-serif;color:#A9B4C2;display:block;margin-top:3px}
.an-m{display:flex;gap:14px;flex-wrap:wrap;font-size:.84rem;color:#C9D2DD;margin:8px 0 2px}.an-m b{color:#fff}
.an h5{font-size:.8rem;margin:10px 0 2px;padding:0;color:#A9B4C2;font-weight:700}.an ul{margin:0 0 0 1.1em;padding:0;font-size:.86rem;line-height:1.6}
.an-g{display:grid;grid-template-columns:6.4em 1fr 2.6em;gap:3px 8px;align-items:center;font-size:.78rem;margin-top:4px}
.an-g i{display:block;height:8px;border-radius:3px;background:#222935;position:relative;overflow:hidden}.an-g i span{position:absolute;top:0;bottom:0}
.an-g em{font-style:normal;text-align:right}.an .res,.an-t .res{white-space:nowrap;display:inline-block}
.an-t{width:100%;border-collapse:collapse;font-size:.84rem;color:#E8EDF3}.an-t th{color:#A9B4C2;font-weight:500;font-size:.72rem;text-align:right;padding:4px 3px}
.an-t th:first-child,.an-t td:first-child{text-align:left}.an-t td{border-top:1px solid #222935;padding:7px 3px;text-align:right;white-space:nowrap}
.an-t td:first-child{white-space:normal}.an-t tr.on td{background:#1D1836}
.an-b{display:inline-block;border-radius:6px;padding:1px 7px;font-size:.72rem;font-weight:800;background:#4B2A7A;color:#EADFFF}.an-b.w{background:#13985A;color:#fff}.an-b.g{background:#2A3240;color:#C9D2DD}
</style>"""


def show_ana_tab(pred, info, bias, date, num, rank_of):
    if anaba is None:
        st.info("この環境では穴馬AIを計算できません（numpy がありません）。")
        return
    anaba.set_model(load_stats("ana_model"))
    try:
        a = anaba.analyze(info, bias, date)
    except Exception as ex:
        st.warning(f"穴馬AIの計算に失敗しました：{ex}")
        return
    if not a:
        st.info("単勝オッズと馬番がそろうと表示します。穴馬AIは人気と実力の差を見るので、オッズが無いと計算できません。")
        return
    html_block(ANA_CSS)
    if info.odds_status in ("yoso", "NG", ""):
        st.caption("ℹ️ 今は予想オッズで計算しています。発売後のオッズで変わります。")
    order = sorted(pred.evals, key=lambda e: -e.p_win)
    ai_rank = {e.horse.umaban: i for i, e in enumerate(order, 1)}
    ev_of = {e.horse.umaban: e for e in pred.evals}
    res = lambda u: f'<span class="res">{esc(rank_of[u])}着</span>' if u in rank_of else ""
    v = load_stats("ana_validation")
    show = bool(v.get("ana_ok"))          # 人気だけで選ぶより良いと確かめられるまで、穴馬候補は出さない
    low = sorted([x for x in a["horses"] if x["ana"] is not None], key=lambda x: -x["ana"])
    cand = [x for x in low if x["cand"] and show]
    li = lambda L: "<ul>" + "".join(f"<li>{esc(t)}</li>" for t in L) + "</ul>"

    def card(x, i):
        g = x["groups"]
        bars = ""
        for k, v in g.items():
            w = min(abs(v) / .6, 1) * 50
            side, c = ("left:50%", "#3FD68A") if v >= 0 else ("right:50%", "#FF8A7D")
            bars += (f'<div>{esc(k)}</div><i><span style="{side};width:{w:.0f}%;background:{c}"></span></i>'
                     f'<em style="color:{c}">{v:+.2f}</em>')
        both = ai_rank.get(x["umaban"], 99) <= 5
        both_tag = '<span class="an-b w">両方が高評価</span>'
        return (f'<div class="an{" on" if x["cand"] else ""}"><div class="an-h"><span class="small">{i}位</span>{num(x["umaban"])}<b>{esc(x["name"])}</b>'
                f'{"<span class=an-b>穴馬候補</span>" if x["cand"] else ""}{both_tag if both and x["cand"] else ""}{res(x["umaban"])}'
                f'<span class="an-s">{x["score"]}<small>穴スコア</small></span></div>'
                f'<div class="an-m"><span>3着以内 <b>{x["ana"] * 100:.0f}%</b></span><span>人気からの期待 {x["market3"] * 100:.0f}%</span>'
                f'<span>単勝 {esc(x["odds"])}倍（{esc(x["pop"])}番人気）</span></div>'
                + (f'<h5>評価した理由</h5>{li(x["reasons"])}' if x["reasons"] else "")
                + (f'<h5>好走するための条件（近走からの目安）</h5>{li(x["conds"])}' if x["conds"] else "")
                + f'<h5>リスク</h5>{li(x["risks"])}<h5>項目ごとの上げ下げ</h5><div class="an-g">{bars}</div></div>')
    if show:
        st.markdown(f"##### 穴馬候補ランキング（{len(cand)}頭）")
        st.caption("6番人気以下のうち、3着以内の見込みが20%以上で、人気から期待される確率を上回る馬だけを候補にします。")
        if not cand:
            st.info("このレースに条件を満たす穴馬はいません。無理に穴を狙わないほうがよいレースです。")
        if cand:
            html_block("".join(card(x, i) for i, x in enumerate(cand, 1)))
        rest = [x for x in low if not x["cand"]][:3]
        if rest:
            with st.expander("候補に届かなかった上位の馬"):
                html_block("".join(card(x, i) for i, x in enumerate(rest, len(cand) + 1)))

    st.markdown("##### 総合評価（今のAIと新しいAIの比較）")
    rows = ""
    n_rank = {x["umaban"]: i for i, x in enumerate(a["horses"], 1)}
    on = {x["umaban"] for x in cand}
    for x in a["horses"]:
        u = x["umaban"]
        e, tag = ev_of[u], ""
        if n_rank[u] <= 3 and ai_rank[u] <= 3 or u in on and ai_rank[u] <= 5:
            tag = '<span class="an-b w">両方が高評価</span>'
        elif u in on:
            tag = '<span class="an-b">穴馬候補</span>'
        sc = f'<td>{x["score"] if x["score"] is not None else "-"}</td>' if show else ""
        rows += (f'<tr{" class=on" if u in on else ""}><td>{num(u)} {mk(e.mark) if e.mark else ""} {esc(x["name"])} {tag} {res(u)}</td>'
                 f'<td>{esc(x["pop"])}人気<br><span class="small">{esc(x["odds"])}倍</span></td>'
                 f'<td>{ai_rank[u]}位<br><span class="small">{e.p_top3 * 100:.0f}%</span></td>'
                 f'<td>{n_rank[u]}位<br><span class="small">{x["p3"] * 100:.0f}%</span></td>{sc}</tr>')
    html_block(f'<table class="an-t"><tr><th>馬</th><th>人気</th><th>今のAI<br>3着内</th><th>新AI<br>3着内</th>{"<th>穴<br>スコア</th>" if show else ""}</tr>{rows}</table>')
    st.caption(f"新AI＝人気を出発点に、過去のレースで効いた分だけ材料で上げ下げしたもの（{a['version']}・試験中）。印や買い目は、今までどおり「今のAI」で計算しています。")
    if v.get("honmei"):
        h = v["honmei"]
        st.caption(f"過去{v['races']}レースの検証で、◎が3着以内に来た割合：今のAI {h['今のAI']['3着内的中率']}%・新AI {h['新AI']['3着内的中率']}%・1番人気 {h['人気だけ']['3着内的中率']}%。")
        if not show:
            c_, m_ = v["ana"]["新しい穴馬候補"], v["ana"].get("人気だけで同じ頭数", {})
            st.caption(f"穴馬AIは検証中で、まだ出していません。3着内率が {c_['3着内率']}% で、人気順に同じ頭数を選んだ場合の {m_.get('3着内率', '-')}% を上回れていないためです。上回ったら自動で表示します。")


def show_ana_validation():
    v = load_stats("ana_validation")
    st.markdown("##### 🔎 新AI・穴馬AIの検証（改善前と改善後）")
    if not v.get("honmei"):
        st.caption("まだ検証結果がありません。毎晩の過去データ集めのあとに自動で作られます。")
        return
    d_ = lambda x: f"{str(x)[:4]}/{str(x)[4:6]}/{str(x)[6:]}"
    st.caption(f"{d_(v['train_from'])}からのデータで学習し、その後の{d_(v['from'])}〜{d_(v['to'])}の{v['races']}レースで採点（時系列・4回に分けて学習し直し）。"
               f"使用中のモデル：{v.get('using', '')}")
    if not v.get("adopted", True):
        st.warning("最新の学習は成績が基準に届かなかったので、前のモデルを使い続けています。")
    df = pd.DataFrame([{"": k, **{a: b for a, b in x.items() if "_" not in a}} for k, x in v["honmei"].items()])
    st.dataframe(df, hide_index=True, use_container_width=True)
    st.caption(f"◎の3着内率：新AIは今のAIより {v['diff']['差']:+}ポイント（誤差±{v['diff']['誤差']}）、1番人気と比べると {v['diff_market']['差']:+}ポイント（誤差±{v['diff_market']['誤差']}）。"
               "外れ度は小さいほど、確率が実際に近い。")
    st.markdown("**穴馬（6番人気以下）**")
    st.dataframe(pd.DataFrame([{"": k, **x} for k, x in v["ana"].items()]), hide_index=True, use_container_width=True)
    st.caption(f"人気だけで同じ頭数を選んだ場合との3着内率の差：{v['ana_diff']['差']:+}ポイント（誤差±{v['ana_diff']['誤差']}）。"
               + ("はっきり上回ったので、予想画面に出しています。" if v.get("ana_ok") else "はっきり上回るまで、予想画面には出しません。")
               + "発見率＝3着以内に来た6番人気以下の馬のうち、何%を候補にできていたか。")
    with st.expander("くわしい内訳（スコア別・人気別・オッズ別・確率の一致）"):
        for t, k in (("穴スコアと実際の3着内率", "score"), ("穴馬候補の人気別", "ana_pop"), ("穴馬候補のオッズ別", "ana_odds")):
            st.markdown(f"**{t}**")
            st.dataframe(pd.DataFrame(v[k]), hide_index=True, use_container_width=True)
        for t, k in (("◎の人気別", "pop"), ("◎のオッズ別", "odds")):
            st.markdown(f"**{t}（今のAI／新AI）**")
            st.dataframe(pd.DataFrame([{"AI": m, **x} for m in ("今のAI", "新AI") for x in v[k][m]]), hide_index=True, use_container_width=True)
        st.markdown("**予想した確率 → 実際の3着内率**")
        st.dataframe(pd.DataFrame(v["calib"]), hide_index=True, use_container_width=True)
    st.caption("※ " + v.get("note", ""))


def show_db():
    v = load_stats("db")
    st.markdown("##### 🗄 データベース（SQLite）")
    if not v.get("months"):
        st.caption("毎晩の処理で、月ごとのデータベースが作られます。")
        return
    st.dataframe(pd.DataFrame([{"月": f"{m['月'][:4]}/{m['月'][4:]}", "レース": m["races"], "出走馬": m["runners"], "オッズ": m["odds"],
                                "予想": m["predictions"], "穴馬AI": m["ana"], "容量": f"{m['容量'] / 1e6:.1f}MB"} for m in v["months"][::-1]]),
                 hide_index=True, use_container_width=True)
    st.caption("GitHub の data ブランチ（db フォルダ）に保存しているので、アプリを再起動しても消えません。")


def show_ana_records(recs):
    """実戦（レース前のオッズ）での新AI・穴馬候補の成績"""
    L = [r for r in recs if isinstance(r.get("ana"), dict)]
    if not L:
        st.caption("まだ記録がありません。開催日の結果が出ると自動で追加されます。")
        return
    ok = lambda r: str(r) in ("1", "2", "3")
    pc = lambda a, b: f"{a / b * 100:.0f}%" if b else "-"
    n = len(L)
    rows = [{"": "今のAIの◎", "レース数": n, "1着": pc(sum(str(r.get("honmei_rank")) == "1" for r in L), n),
             "3着以内": pc(sum(ok(r.get("honmei_rank")) for r in L), n)},
            {"": "新AIの◎", "レース数": n, "1着": pc(sum(str(r["ana"]["win"][1]) == "1" for r in L), n),
             "3着以内": pc(sum(ok(r["ana"]["top3"][1]) for r in L), n)}]
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    C = [x for r in L for x in r["ana"]["cand"]]
    S = [r for r in L if r.get("ana_fuku_spent")]
    rows = [{"": "穴馬候補（検証中）", "頭数": len(C), "3着以内": pc(sum(ok(x[1]) for x in C), len(C)),
             "複勝回収率": pc(sum(x[5] for x in C) / 100, len(C))},
            {"": "今の☆", "頭数": len(S), "3着以内": pc(sum(bool(r["ana_fuku_hit"]) for r in S), len(S)),
             "複勝回収率": pc(sum(r["ana_fuku_ret"] for r in S), sum(r["ana_fuku_spent"] for r in S))}]
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.caption("レース前に記録したオッズで計算し、学習に使っていない日のレースだけを数えています。☆の複勝は記録を始めたのが後なので、対象のレースが違います。数百頭たまるまでは、偶然で大きく動きます。")


@st.cache_data(ttl=1800, show_spinner=False)
def load_validation():
    import requests
    try:
        r = requests.get(f"{DATA_RAW}/stats/validation.json", timeout=15)
        return r.json() if r.status_code == 200 else {}
    except Exception:
        return {}


def show_weakness():
    """弱点分析と穴馬の選び方の検証（毎晩の自動検証の結果）"""
    import requests
    try:
        r = requests.get(f"{DATA_RAW}/stats/weakness.json", timeout=15)
        w = r.json() if r.status_code == 200 else {}
    except Exception:
        w = {}
    if not w.get("races"):
        return
    with st.expander(f"🔍 予想の弱点分析・穴馬の検証（{w['races']}レース）"):
        st.caption(f"{w.get('from', '')}〜{w.get('to', '')}のレースで、オッズを使わないAIの評価を確かめた結果。{w.get('note', '')}")
        st.markdown("**外れ方の分類**")
        st.dataframe(pd.DataFrame(w["misses"]), hide_index=True, use_container_width=True)
        st.markdown("**条件別の◎の3着内率**")
        st.dataframe(pd.DataFrame(w["by_cond"]), hide_index=True, use_container_width=True)
        st.markdown("**◎の人気別**")
        st.dataframe(pd.DataFrame(w["by_pop"]), hide_index=True, use_container_width=True)
        st.markdown("**AIの勝率と実際の勝率（近いほど確率が正確）**")
        st.dataframe(pd.DataFrame(w["calibration"]), hide_index=True, use_container_width=True)
        st.markdown("**穴馬の選び方（6番人気以下から1レース1頭）**")
        st.dataframe(pd.DataFrame(w["ana_picks"]), hide_index=True, use_container_width=True)
        b = w.get("ana_better_than_market") or []
        st.markdown("→ " + ("市場より良かった選び方：" + "、".join(b) if b
                           else "今のところ、オッズ（市場）より良い穴馬の選び方は見つかっていません。穴馬AIは検証で上回るまで画面に出しません。"))


def show_jockey_ranking():
    """騎手ランキング（自動収集の過去データから）"""
    js = (model.JOCKEY_STATS or {}).get("jockeys", {})
    rows = []
    for name, v in js.items():
        if not v.get("rides"):
            continue
        rk = model.jockey_rank(name)
        sk = model.jockey_skill(name)
        rows.append({"ランク": rk or "-", "騎手": name, "騎乗": v["rides"],
                     "勝率": f"{v['win'] / v['rides'] * 100:.1f}%", "3着内率": f"{v['top3'] / v['rides'] * 100:.1f}%",
                     "人気以上の力": f"{(sk - 1) * 100:+.0f}%" if sk else "-",
                     "_k": ("SABCD-".index(rk or "-"), -v["top3"] / v["rides"])})
    if not rows:
        return
    rows.sort(key=lambda r: r["_k"])
    for r in rows:
        r.pop("_k")
    with st.expander(f"🏇 騎手ランキング（{len(rows)}人）"):
        st.caption("ランクは3着内率（乗った回数が少ない騎手は平均に寄せて計算）の順位。30回以上乗った騎手の上位10%がS、次の20%がA、"
                   "真ん中40%がB、次の20%がC、下位10%がD。「人気以上の力」は、乗った馬の人気から期待される3着内の回数より"
                   "どれだけ多く3着以内に来たか（＋なら人気薄でも持ってくる騎手）。馬カードの「騎手強化／騎手弱化」はこの差で判定。")
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)


def show_validation():
    v = load_validation()
    st.markdown("##### 🔬 予想の要素の検証（過去データ）")
    if not v.get("rows"):
        st.caption("まだ検証結果がありません。毎晩の過去データ集めのあとに自動で更新されます。")
        return
    st.caption(f"{v['from']}〜{v['to']}の{v['races']}レース（{v['days']}日分）で、予想の要素を1つずつ外して比べた結果。"
               f"オッズを使わないAI単独の評価です。対数損失は低いほど良い。"
               f"「差」がマイナス＝外すと良くなる。（更新 {v.get('updated_at', '')[:16].replace('T', ' ')}）")
    df = pd.DataFrame(v["rows"])
    cols = [c for c in ["版", "◎勝率", "◎3着内率", "対数損失", "差（外した版−今）", "判定"] if c in df]
    st.dataframe(df[cols], hide_index=True, use_container_width=True)
    fav = v.get("favorite", {})
    if fav.get("レース数"):
        st.caption(f"参考：1番人気（確定オッズ）の勝率 {fav['勝率']}%・3着内率 {fav['3着内率']}%"
                   f"（AI単独はオッズを見ないので、1番人気より低くて普通です）")
    if v.get("races", 0) < 1000:
        st.caption("※ まだレース数が少ないので、「はっきりしない」が多くて当然です。数千レースで確かな判断ができます。")


@st.cache_data(ttl=600, show_spinner=False)
def analyze_day(date_str, mw, budget, only_future, _progress=None):
    """その日のレースをまとめて予想し、当たりやすさの指標を集める"""
    d = dt.datetime.strptime(date_str, "%Y%m%d").date()
    races = scraper.get_race_list(date_str)
    targets = [r for r in races if not only_future or race_state(r, d) == "future"]
    out = []
    for i, r in enumerate(targets):
        if _progress:
            _progress(i / max(len(targets), 1), f'{r["venue"]}{r["race_no"]}R {r["name"]}')
        try:
            info, trio, tri = scraper.get_race(r["race_id"], with_combo_odds=False)   # 速さ優先（三連系オッズは推定）
            if len(info.horses) < 3:
                continue
            bias = model.bias_for(r, races, scraper.get_result)
            pred = model.predict(info, trio, tri, market_weight=mw, budget=budget, bias=bias, race_date=d)
            forms = model.build_formations(pred, trio, tri, budget)
            hon = max(pred.evals, key=lambda e: e.p_win)
            best = max((f for f in forms if f.kind != "複勝"), key=lambda f: f.prob * min(f.ev, 1.3))
            out.append({
                "race_id": r["race_id"], "time": r["time"], "venue": r["venue"], "race_no": r["race_no"],
                "name": r["name"], "course": r["course"], "heads": len(info.horses), "grade": info.grade,
                "conf": pred.confidence[:1], "drawn": scraper.draw_fixed(info),
                "hon_no": hon.horse.umaban, "hon_waku": hon.horse.waku or waku_from_umaban(hon.horse.umaban, len(info.horses)),
                "hon_name": hon.horse.name, "hon_top3": hon.p_top3, "hon_win": hon.p_win, "hon_odds": hon.horse.odds,
                "best": f"{best.kind}フォーメーション {best.title}", "best_prob": best.prob, "best_ev": best.ev,
                "best_points": best.points, "best_rank": best.rank, "bias": bias["text"] if bias else "",
            })
        except Exception:
            continue
    if _progress:
        _progress(1.0, "完了")
    return out


def _open_race(rid, d):
    st.session_state["rid"] = rid
    st.session_state["pred_date"] = d
    st.session_state["page"] = "予想"      # メニューの名前と同じにする
    st.session_state["_jump"] = True


def show_recommend_page(budget, mw):
    st.subheader("⭐ 今日のおすすめ")
    st.caption("その日の全レースをAIがまとめて分析し、◎（本命）が3着以内に来る確率が高い＝当たりやすいレース順に並べます。")
    d = st.date_input("日付", value=default_date(), key="reco_date")
    ds = d.strftime("%Y%m%d")
    only_future = d == dt.datetime.now(JST).date()
    key = f"reco_{ds}_{mw}_{budget}"
    if st.button("🔍 全レースを分析する（2〜3分）", type="primary", use_container_width=True) or key in st.session_state:
        if key not in st.session_state:
            bar_ = st.progress(0.0, text="準備中…")
            try:
                st.session_state[key] = analyze_day(ds, mw, budget, only_future,
                                                    _progress=lambda p, t: bar_.progress(min(p, 1.0), text=f"分析中：{t}"))
            except Exception as ex:
                st.error(f"分析できませんでした：{ex}")
                return
            bar_.empty()
        rows = st.session_state[key]
    else:
        st.info("ボタンを押すと分析を始めます。今日の場合は、まだ発走していないレースだけを分析します。")
        return
    if not rows:
        st.warning("分析できるレースがありませんでした（全レース発走済み、または出馬表の発表前）。")
        return

    rows = sorted(rows, key=lambda x: -x["hon_top3"])
    st.caption(f"{len(rows)}レースを分析しました。おすすめ度 ★★★＝◎の3着内率60%以上 ／ ★★＝50%以上 ／ ★＝それ未満")
    for i, x in enumerate(rows[:12], 1):
        stars = "★★★" if x["hon_top3"] >= 0.6 else ("★★" if x["hon_top3"] >= 0.5 else "★")
        if x["hon_top3"] >= 0.5 and (x["hon_odds"] or 0) >= 1.5:
            reco = f'<b>初心者向け：◎ {x["hon_no"]}番の複勝</b>（3着以内に来る確率 {x["hon_top3"] * 100:.0f}%）'
        else:
            reco = (f'<b>{esc(x["best"])}</b>（{x["best_points"]}点・的中率 {x["best_prob"] * 100:.0f}%）')
        html_block(f"""<div class="kc"><div class="reco"><span class="reco-no">{i}</span>
<div style="flex:1;min-width:0"><div class="kc-hd"><b>{esc(x["time"])}</b><b>{esc(x["venue"])}{x["race_no"]}R</b>
<span>{esc(x["name"])}</span>{grade_badge(x["grade"])}<span class="conf conf-{x["conf"]}" style="font-size:.75rem;padding:1px 7px">{x["conf"]}</span></div>
<div class="small">{esc(x["course"])}・{x["heads"]}頭</div>
<div class="kc-hd" style="margin-top:6px">{mk("◎")}{ub(x["hon_no"], x["hon_waku"], small=True, tmp=not x["drawn"])}
<b>{esc(x["hon_name"])}</b><span class="small">{esc(x["hon_odds"] or "-")}倍</span></div>
<div class="bars" style="grid-template-columns:1fr"><div>3着以内 <b>{x["hon_top3"] * 100:.0f}%</b> <span class="stars">{stars}</span>
{bar(x["hon_top3"], "#1f6fd1")}</div></div>
<div style="font-size:.8rem;margin-top:6px">おすすめ：{reco}</div>
{f'<div class="small" style="margin-top:3px">今日の馬場：{esc(x["bias"])}</div>' if x.get("bias") else ""}</div></div></div>""")
        st.button("このレースを見る →", key=f"go{x['race_id']}", on_click=_open_race, args=(x["race_id"], d),
                  use_container_width=True)
    st.caption("※AIの精度はまだ実データで検証中です。結果を保証するものではありません。少額で楽しんでください。")
    if st.button("🔄 分析し直す（オッズが変わったとき）"):
        st.session_state.pop(key, None)
        analyze_day.clear()
        st.rerun()


# ---------------------------------------------------------------- 見た目の部品
JST = dt.timezone(dt.timedelta(hours=9))
# JRA の枠色（背景, 文字, 枠線）
WAKU_COLOR = {
    1: ("#ffffff", "#222222", "#9ca3af"), 2: ("#1f1f1f", "#ffffff", "#1f1f1f"),
    3: ("#e8382f", "#ffffff", "#e8382f"), 4: ("#1f6fd1", "#ffffff", "#1f6fd1"),
    5: ("#f7d117", "#222222", "#e5be00"), 6: ("#1e9b4b", "#ffffff", "#1e9b4b"),
    7: ("#f08a1c", "#ffffff", "#f08a1c"), 8: ("#f49ac1", "#222222", "#ee86b3"),
}
MARK_CLS = {"◎": "hon", "○": "tai", "▲": "tan", "△": "ren", "☆": "ana"}


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""))


def waku_from_umaban(umaban: int, n: int) -> int:
    """JRAの枠の割り当て（頭数が8を超えると外枠から2頭ずつになる）"""
    if not umaban or n <= 0:
        return 0
    if n <= 8:
        return umaban
    base, extra = divmod(n, 8)
    sizes = [base] * (8 - extra) + [base + 1] * extra
    acc = 0
    for w, s in enumerate(sizes, 1):
        acc += s
        if umaban <= acc:
            return w
    return 8


def ub(umaban, waku, small=False, tmp=False) -> str:
    bg, fg, bd = WAKU_COLOR.get(waku or 0, ("#d1d5db", "#222", "#9ca3af"))
    cls = "ub" + (" sm" if small else "") + (" tmp" if tmp else "")
    return f'<span class="{cls}" style="background:{bg};color:{fg};border:1.5px solid {bd}">{esc(umaban)}</span>'


def mk(mark) -> str:
    if not mark:
        return '<span class="mk mk-none"></span>'
    return f'<span class="mk mk-{MARK_CLS.get(mark, "ren")}">{esc(mark)}</span>'


def grade_badge(g) -> str:
    if not g:
        return ""
    known = {"GI", "GII", "GIII", "G1", "G2", "G3", "JpnI", "JpnII", "JpnIII", "L", "OP"}
    return f'<span class="gr gr-{g if g in known else "other"}">{esc(g)}</span>'


def bar(p, color) -> str:
    return f'<div class="bar"><i style="width:{min(p * 100, 100):.0f}%;background:{color}"></i></div>'


def html_block(s: str):
    st.markdown(s, unsafe_allow_html=True)


def race_state(r, date) -> str:
    """発走済みかどうか（日本時間で判定）"""
    now = dt.datetime.now(JST)
    if date < now.date():
        return "done"
    if date > now.date() or not r.get("time"):
        return "future"
    hh, mm = map(int, r["time"].split(":"))
    post = dt.datetime(date.year, date.month, date.day, hh, mm, tzinfo=JST)
    return "done" if post <= now else "future"


# ---------------------------------------------------------------- 画面
_jst = dt.datetime.utcnow() + dt.timedelta(hours=9)
st.markdown(f"""<div class="ulh"><h1><b><span>馬</span></b>LABO<em>中央版</em></h1>
<span class="up">{_jst.month}/{_jst.day}（{"月火水木金土日"[_jst.weekday()]}）</span></div>""", unsafe_allow_html=True)

page = st.radio("メニュー", ["予想", "おすすめ", "結果", "成績", "状態"], horizontal=True,
                label_visibility="collapsed", key="page")
with st.container(key="setbox"), st.expander("⚙️ 設定（そのままでOK）"):
    budget = st.number_input("1レースの予算（円）", 500, 100000, 3000, step=500)
    mw = st.slider("オッズ（世間の評価）をどれだけ信じるか", 0.0, 1.0, 0.5, 0.05,
                   help="0 = AIの独自評価だけ ／ 1 = オッズだけ。プロの推奨は0.4〜0.6。")
    min_trio = st.slider("三連複の最低的中率（%）", 0.3, 5.0, 1.0, 0.1,
                         help="これより当たりにくい組み合わせは候補から外します") / 100
if page == "おすすめ":
    show_recommend_page(int(budget), mw)
    st.stop()
if page == "結果":
    show_kekka_page()
    st.stop()
if page == "成績":
    show_record_page(int(budget), mw)
    st.stop()
if page == "状態":
    show_status_page()
    st.stop()

if "pred_date" not in st.session_state:
    st.session_state["pred_date"] = default_date()
date = st.date_input("開催日", key="pred_date")
date_str = date.strftime("%Y%m%d")
try:
    with st.spinner("レース一覧を取得中…"):
        races = load_race_list(date_str)
except Exception as ex:
    st.error(f"レース一覧を取得できませんでした：{ex}")
    st.stop()
if not races:
    st.warning("この日は中央競馬の開催がありません（または出馬表がまだ出ていません）。土日の日付を選んでください。")
    st.stop()

race_by_id = {r["race_id"]: r for r in races}
race_id = st.session_state.get("rid")

# ================================================================ レース一覧
if race_id not in race_by_id:
    view = st.radio("並び順", ["締切順", "競馬場別"], horizontal=True, label_visibility="collapsed", key="view")
    conf_sum = load_conf_summary(date_str)
    seen = st.session_state.get("conf_seen", {})

    def race_card(r, highlight=False):
        state = race_state(r, date)
        rid = r["race_id"]
        sm = conf_sum.get(rid) or {}
        c = seen.get(rid) or sm.get("conf")
        if c in ("S", "A", "B"):
            cf = f'<span class="cf {c}">{c}</span>'
        elif state == "done":
            cf = '<span class="cf w">自信度<br>なし</span>'
        else:
            cf = '<span class="cf w">オッズ<br>待ち</span>'
        pk = ""
        if sm.get("hon"):
            pv = (f'{sm["hon_win"] * 100:.1f}%' if sm.get("hon_win") is not None
                  else f'3着内{sm.get("hon_top3", 0) * 100:.0f}%')
            pk = f'<div class="pk"><em>◎</em> {sm["hon"]} {esc(sm.get("hon_name", ""))} <span class="n">{pv}</span></div>'
        if sm.get("jiku"):
            pk += (f'<div class="pk"><span class="tg jk">軸向き</span> {sm["jiku"]} {esc(sm.get("jiku_name", ""))} '
                   f'<span class="n">{sm.get("jiku_odds")}倍</span></div>')
        if sm.get("ana"):
            pk += f'<div class="pk"><span class="tg">狙い目</span> {sm["ana"]} {esc(sm.get("ana_name", ""))}</div>'
        col = VENUE_COLOR.get(r["venue"], "#566173")
        sd = steadiness(r.get("heads"), (r.get("course") or " ")[0], r.get("name", ""))
        sd_html = f'<span class="sd" style="border-color:{sd[1]};color:{sd[1]}">{sd[0]}</span>' if sd else ""
        cls = "rcd" + (" done" if state == "done" else "") + (" next" if highlight else "")
        with st.container(key=f"rw_{rid}"):
            html_block(f'<div class="{cls}"><span class="tm">{esc(r["time"] or "--:--")}</span><span>'
                       f'<span class="vn" style="background:{col}">{esc(r["venue"])}</span><span class="rn">{r["race_no"]}R</span>{sd_html}'
                       f'<div class="nm">{esc(r["name"])}・{esc(r["course"])}・{r["heads"] or "-"}頭</div>{pk}</span>{cf}</div>')
            if st.button(f'{r["venue"]}{r["race_no"]}R を開く', key=f"rc_{rid}"):
                st.session_state["rid"] = rid
                st.session_state["_jump"] = True
                st.rerun()

    if view == "締切順":
        ordered = sorted(races, key=lambda r: (r["time"] or "99:99", r["venue"]))
        upcoming = [r for r in ordered if race_state(r, date) == "future"]
        done = [r for r in ordered if race_state(r, date) == "done"]
        if upcoming:
            html_block(f'<div class="rch">これから発走（{len(upcoming)}）</div>')
            for i, r in enumerate(upcoming):
                race_card(r, highlight=(i == 0 and date == dt.datetime.now(JST).date()))
        if done:
            html_block(f'<div class="rch">終了・発走済み（{len(done)}）</div>')
            for r in reversed(done) if upcoming else done:
                race_card(r)
    else:
        venues = sorted({r["venue"] for r in races}, key=lambda v: [r["venue"] for r in races].index(v))
        venue = st.radio("競馬場", venues, horizontal=True, label_visibility="collapsed", key="venue_chip")
        for r in [r for r in races if r["venue"] == venue]:
            race_card(r)
    st.caption("「軸向き」＝単勝2倍未満の1番人気（過去データで3着以内が約84%。当たりやすいがオッズは安い）。「堅め」＝8〜10頭立て（過去データで1番人気の3着内率が約8割）。「荒れ注意」＝芝14頭以上・ハンデ戦・障害（約5〜6割）。"
               "右の四角はAIの自信度（S＝鉄板級 ／ A＝自信あり ／ B＝混戦）。◎の％は勝率、「狙い目」はAIの☆（人気薄で実力のわりに安い馬）。"
               "自動収集の前日・当日オッズで出しています。レースを開くと最新のオッズで出し直します。")
    st.stop()

# ================================================================ レース詳細
r0 = race_by_id[race_id]
# そのレースだけの画面にする（メニュー・設定・開催日は隠すだけ。消すと、戻ったときに選んだ日付を忘れてしまう）
html_block("""<style>
.ulh, .st-key-page, .st-key-setbox, .st-key-pred_date {display:none !important;}
.st-key-bktop {position:sticky; top:3.75rem; z-index:20; background:#0A0C10; border-bottom:1px solid #222935;}
.st-key-bktop button {width:100%; justify-content:flex-start; background:none; border:0; min-height:52px; color:#E8EDF3;}
.st-key-bktop button p {font-size:17px !important; font-weight:700;}
</style>""")
with st.container(key="bktop"):
    if st.button("← レース一覧に戻る"):
        st.session_state.pop("rid", None)
        st.rerun()
if st.session_state.pop("_jump", False):        # 一覧の途中で押しても、レースの先頭から表示する
    _js = """<script>try{const m=parent.document.querySelector('[data-testid="stMain"]');m&&m.scrollTo(0,0)}catch(e){}</script>"""
    if hasattr(st, "iframe"):
        st.iframe(_js, height=1)
    else:
        import streamlit.components.v1 as components
        components.html(_js, height=0)

try:
    with st.spinner("出馬表・過去5走・オッズを取得して分析中…（10秒ほど）"):
        info, trio_odds, tri_odds = load_race(race_id)
except Exception as ex:
    st.error(f"データ取得に失敗しました：{ex}")
    st.stop()
if len(info.horses) < 3:
    st.warning("出走馬のデータが取れませんでした。出馬表の発表前かもしれません。")
    st.stop()

saved_label = ""
saved_wide = None
if info.odds_status in ("limit", "NG") and all(h.umaban for h in info.horses):
    snap, saved_label = load_saved_odds(date.strftime("%Y%m%d"), race_id)
    if snap:
        s_trio, s_tri = apply_saved_odds(info, snap)
        trio_odds, tri_odds = trio_odds or s_trio, tri_odds or s_tri
        info.odds_status = "saved"
        saved_wide = {tuple(sorted((int(k[:2]), int(k[2:])))): tuple(v[:2]) for k, v in (snap.get("wide") or {}).items()}
        saved_time = (snap.get("meta", {}).get("fetched_at") or "")[11:16]

bias = model.bias_for(r0, races, fetch_result_cached)
pred = model.predict(info, trio_odds, tri_odds, market_weight=mw, budget=int(budget), min_trio_prob=min_trio,
                     bias=bias, race_date=date)
evs = sorted(pred.evals, key=lambda e: -e.p_win)
result = load_result(race_id) if date <= dt.datetime.now(JST).date() else None
rank_of = {o["umaban"]: o["rank"] for o in result["order"]} if result else {}
if result:
    backtest.save_record(backtest.evaluate(pred, result, date_str, int(budget)))

n_horses = len(info.horses)
forms = model.build_formations(pred, trio_odds, tri_odds, int(budget))
drawn = scraper.draw_fixed(info)
waku_of = {e.horse.umaban: (e.horse.waku or waku_from_umaban(e.horse.umaban, n_horses)) for e in pred.evals}
mark_of = {e.horse.umaban: e.mark for e in pred.evals}
_jk = model.jiku_horse(pred)


def num(u, small=True):
    return ub(u, waku_of.get(u), small=small, tmp=not drawn)


# ---- レース見出し
conf = pred.confidence[:1]
st.session_state.setdefault("conf_seen", {})[race_id] = conf
chips = [f"⏰ {info.start_time or r0['time']}発走", f"{info.surface}{info.distance}m {info.direction}{info.course_note}",
         f"{n_horses}頭"]
if info.weather:
    chips.append(f"天候 {info.weather}")
if info.going:
    chips.append(f"馬場 {info.going}")
chips.append(f"展開 {pred.pace_forecast}")
if _jk:
    chips.append(f"🎯 軸向き {_jk.horse.umaban}番（単勝{_jk.horse.odds}倍）")
_sd = steadiness(n_horses, info.surface, info.class_text)
if _sd:
    chips.append(f"{'🛡 堅め' if _sd[0] == '堅め' else '⚠ 荒れ注意'}のレース")
if bias:
    chips.append(f"今日の馬場：{bias['text']}（{bias['n']}R分）")
html_block(f"""<div class="kc">
<div class="kc-hd"><span class="kc-venue">{esc(info.venue)} {info.race_no}R</span>
<span class="kc-name">{esc(info.name)}</span>{grade_badge(info.grade)}</div>
<div class="chips">{''.join(f'<span class="chip">{esc(c)}</span>' for c in chips)}</div>
<div class="kc-hd" style="margin-top:10px"><span class="small">AI自信度</span>
<span class="conf conf-{conf}">{conf}</span><span class="small">{esc(pred.confidence[1:])}</span></div>
</div>""")

show_trackbias(r0, races, info, pred.evals)

notes = []
if not drawn:
    notes.append("枠順がまだ確定していません。馬番は仮の番号です（点線の番号）。")
if info.odds_status == "saved":
    st.info(f"netkeiba からツールへのオッズ取得が制限中のため、自動収集が記録したオッズ（{saved_label}・{saved_time}時点）で"
            f"計算しています。最新のオッズは netkeiba で確認してください。")
elif info.odds_status == "limit":
    st.warning("netkeiba からオッズの取得を一時的に制限されています。今の予想は『予想オッズ』で計算しています。"
               "数分おいてからページを開き直してください。")
elif info.odds_status in ("yoso", "NG", ""):
    notes.append("オッズは netkeiba の『予想オッズ』です。発売開始後は実際のオッズで再計算されます。")
if not trio_odds:
    notes.append("三連単・三連複のオッズは発売前のため推定値（*印）です。")
for n in notes:
    st.caption("ℹ️ " + n)

# ---- 結果
if result:
    top3 = [o for o in result["order"] if o["rank"] in ("1", "2", "3")]
    rows = "".join(
        f'<div class="kc-hd" style="margin:4px 0"><span class="res">{esc(o["rank"])}着</span>{num(o["umaban"])}'
        f'<b>{esc(o["name"])}</b><span class="small">{esc(o["pop"] or "-")}人気</span>{mk(mark_of.get(o["umaban"]))}</div>'
        for o in top3)
    pays = []
    for k in ("単勝", "3連複", "3連単"):
        for c, yen in result["payouts"].get(k, []):
            sep = '<span class="ar">-</span>' if k == "3連複" else '<span class="ar">→</span>'
            pays.append(f'<div class="kc-hd" style="margin:3px 0"><span class="chip">{k}</span>'
                        f'<span class="tk-combo">{sep.join(num(x) for x in c)}</span><b>{yen:,}円</b></div>')
    spent = sum(f.total for f in forms)
    ret = sum(model.formation_hit(f, result)[1] for f in forms)
    hits = [f for f in forms if model.formation_hit(f, result)[0]]
    verdict = (f"🎯 {len(hits)}種類的中！ 投資 {spent:,}円 → 払戻 {ret:,}円（回収率 {ret / spent * 100:.0f}%）"
               if hits else f"❌ 不的中（投資 {spent:,}円）")
    html_block(f"""<div class="kc"><div class="sec" style="margin-top:0">🏁 レース結果</div>{rows}
<div style="margin-top:8px">{''.join(pays)}</div><div style="margin-top:8px;font-weight:800">{verdict}</div>
<div class="small">※結果確定後は最終オッズで予想を再計算しているため、発走前の予想とは少し異なる場合があります</div></div>""")

    # ---- 回顧（なぜ来たか）
    rv = model.review(pred, result)
    blocks = []
    for x in rv["horses"]:
        pop_tag = '<span class="tag tag-good">人気薄</span>' if (x["pop"] or 0) >= 6 else ""
        lis = "".join(f"<li>{esc(l)}</li>" for l in x["lines"])
        blocks.append(f'<div style="margin-top:10px"><div class="kc-hd"><span class="res">{esc(x["rank"])}着</span>'
                      f'{num(x["umaban"])}<b>{esc(x["name"])}</b><span class="small">{esc(x["pop"] or "-")}人気</span>{pop_tag}</div>'
                      f'<ul style="margin:4px 0 0 1.1em;padding:0;font-size:.84rem">{lis}</ul></div>')
    html_block(f'<div class="kc"><div class="sec" style="margin-top:0">🔍 レース回顧（なぜ来たか）</div>'
               f'<div style="font-size:.86rem">{esc(" ".join(rv["race"]))}</div>{"".join(blocks)}'
               f'<div class="small" style="margin-top:8px">※データから読み取れる範囲の説明です。出遅れ・不利・当日の状態などはレース映像で確認してください。</div></div>')

# ---- AIの見解
def place_str(h):
    if h.place_lo:
        return f"{h.place_lo:.1f}〜{h.place_hi:.1f}倍"
    return "発売前"


def pick_row(e, label):
    h = e.horse
    return f"""<div class="pick"><div class="kc-hd"><span class="small" style="width:38px">{label}</span>{mk(e.mark)}{num(h.umaban, small=False)}
<b style="font-size:1.05rem">{esc(h.name)}</b></div>
<div class="pick-odds"><div><span>単勝</span><b>{esc(h.odds or "-")}倍</b></div><div><span>複勝</span><b>{place_str(h)}</b></div>
<div><span>勝率</span><b>{e.p_win * 100:.0f}%</b></div><div><span>3着内</span><b>{e.p_top3 * 100:.0f}%</b></div></div></div>"""


h0 = evs[0]
ana_e = next((e for e in pred.evals if e.mark == "☆"), None)
picks = pick_row(h0, "本命") + (pick_row(ana_e, "穴") if ana_e else "")


def ev_txt(v):
    if v is None:
        return "-"
    return f'<span class="{"ok" if v >= 1.0 else ""}">{v * 100:.0f}%</span>'


tf_rows = ""
for x in model.tanpuku(pred)[:3]:
    e, h = x["e"], x["e"].horse
    tf_rows += f"""<div class="tf"><div class="kc-hd">{mk(e.mark)}{num(h.umaban)}<b>{esc(h.name)}</b>
<span class="tf-v {x['cls']}">{esc(x['verdict'])}</span></div>
<div class="tf-g"><div>単勝 {esc(h.odds or "-")}倍<b>{ev_txt(x['win_ev'])}</b>勝率{e.p_win * 100:.0f}%</div>
<div>複勝 {place_str(h)}<b>{ev_txt(x['place_ev'])}</b>3着内{e.p_top3 * 100:.0f}%</div>
<div>セット<b>{ev_txt(x['set_ev'])}</b>単複同額</div></div></div>"""
if not tf_rows:
    tf_rows = '<div class="small" style="padding:6px 0">条件（3着以内40%以上・勝率12%以上）に合う馬はいません。</div>'
tanpuku_html = (f'<div style="margin-top:10px;border-top:2px solid rgba(127,127,127,.25);padding-top:8px">'
                f'<div class="small" style="font-weight:700">🎫 単複セット（3着内が固く、頭も狙える馬）</div>{tf_rows}'
                f'<div class="small" style="margin-top:4px">数字は期待値＝当たる確率×オッズ。100%を超えれば理論上プラスで買い'
                f'（例：3着内60%で複勝3倍なら180%）。複勝は低いほうのオッズで控えめに計算。確率はAIの推定で、まだ検証中です。</div></div>')
html_block(f"""<div class="kc"><div class="small" style="font-weight:700">🧠 AIの注目馬</div>{picks}{tanpuku_html}
<div style="margin-top:8px;font-size:.88rem">{esc(pred.summary)}</div>
<div class="small" style="margin-top:4px">{esc(pred.pace_comment)}</div></div>""")

tab1, tab2, tab_wr, tab_ana, tab_g, tab_my, tab3, tab4 = st.tabs(["🐎 出走馬", "🎯 買い目", "🏁 勝率", "🆚 新AI", "📈 グラフ", "🙋 マイ馬券", "📊 分析", "📘 使い方"])

# ---------------------------------------------------------------- 勝率（全馬の1着確率、合計100.0%）
with tab_wr:
    try:
        show_winrate_tab(pred, info, date, rank_of)
    except Exception as ex:
        st.warning(f"勝率を表示できませんでした（{type(ex).__name__}）。ほかのタブはそのまま使えます。")

# ---------------------------------------------------------------- 新AIとの比較（穴馬候補は、検証で人気順を上回ったときだけ出る）
with tab_ana:
    show_ana_tab(pred, info, bias, date, num, rank_of)

# ---------------------------------------------------------------- 出走馬
with tab1:
    order = st.radio("並び順", ["馬番順", "AI評価順", "指数順"], horizontal=True, label_visibility="collapsed", key="hsort")
    if order == "馬番順":
        lst = sorted(pred.evals, key=lambda e: e.horse.umaban or 99)
    elif order == "指数順":
        lst = sorted(pred.evals, key=lambda e: -e.idx_ai)
    else:
        lst = evs
    idx_top = max(e.idx_ai for e in pred.evals)
    rows = []
    for e in lst:
        h = e.horse
        tags = ""
        if e.value >= 1.3 and (h.odds or 0) >= 5 and e.p_top3 >= 0.15:
            tags += '<span class="tag tag-good">妙味◎</span>'
        elif e.value >= 1.1 and e.p_top3 >= 0.12:
            tags += '<span class="tag tag-good">妙味○</span>'
        elif e.value < 0.8 and (h.popularity or 99) <= 3:
            tags += '<span class="tag tag-bad">過剰人気</span>'
        if e.late_starts >= 2:
            tags += f'<span class="tag tag-st">出遅れ癖 {e.late_starts}/{e.start_runs}</span>'
        elif e.late_starts == 1 and e.start_runs <= 3:
            tags += '<span class="tag tag-st">出遅れ注意</span>'
        if e.makuri >= 2:
            tags += '<span class="tag tag-mk">捲れる</span>'
        if e.jk_rank in ("S", "A"):
            tags += f'<span class="tag tag-jr">騎手{e.jk_rank}</span>'
        if e.jk_change > 0:
            tags += '<span class="tag tag-jk">騎手強化</span>'
        elif e.jk_change < 0:
            tags += '<span class="tag tag-st">騎手弱化</span>'
        if _jk and e.horse.umaban == _jk.horse.umaban:
            tags += '<span class="tag tag-jk">🎯 軸向き</span>'
        if e.wet_today and e.going_runs and e.going_fit >= 0.06:
            tags += '<span class="tag tag-mk">道悪◎</span>'
        elif e.wet_today and e.going_runs and e.going_fit <= -0.06:
            tags += '<span class="tag tag-st">道悪△</span>'
        if e.turngate < 0:
            tags += f'<span class="tag tag-st">{model.DIRECTION.get(info.venue, "")}回り苦手×外枠</span>'
        if result and h.umaban in rank_of:
            rk = rank_of[h.umaban]
            tags = f'<span class="res">{esc(rk)}{"着" if rk.isdigit() else ""}</span>' + tags
        sub = " ・ ".join(x for x in [f"{h.sex}{h.age or ''}", f"{h.jockey} {h.weight_carried or ''}",
                                       e.runstyle, h.interval or "",
                                       (f"{h.body_weight}({h.body_weight_diff:+d})" if h.body_weight and h.body_weight_diff is not None else "")] if x)
        past = ""
        for p, pi in zip(h.past[:5], e.past_idx):
            cls = f"p{p.finish}" if p.finish in (1, 2, 3) else ""
            past += (f'<div class="pc {cls}"><b>{esc(p.finish_raw)}着</b>{esc(p.venue)} {esc(p.surface)}{esc(p.distance or "")}'
                     f'<br>{esc(p.popularity or "-")}人気 {esc(p.date[5:])}'
                     f'{f"<br><i>指数{pi}</i>" if pi is not None else ""}</div>')
        start_line = ""
        if e.start_runs:
            parts = []
            if e.late_starts:
                parts.append(f"出遅れたと思われるレース {e.late_starts}回")
            if e.makuri:
                parts.append(f"道中で位置を大きく上げたレース {e.makuri}回")
            start_line = (f'<div class="small">スタート：{"、".join(parts) if parts else "目立った出遅れなし"}'
                          f'（近{e.start_runs}走の通過順位から判定・予想には未反映）</div>')
        cond_bits = []
        if e.going_runs:
            word = "得意" if e.going_fit >= 0.06 else "苦手" if e.going_fit <= -0.06 else "普通"
            cond_bits.append(f"道悪（重・不良）{e.going_runs}戦で{word}")
        elif any(p.going for p in h.past):
            cond_bits.append("道悪の経験なし")
        if e.turn_diff is not None:
            d_ = model.DIRECTION.get(info.venue, "")
            cond_bits.append(f"{d_}回りは{'得意' if e.turn_diff >= 0.25 else '苦手' if e.turn_diff <= -0.25 else '普通'}")
        if cond_bits:
            start_line += (f'<div class="small">馬場・回り：{"、".join(cond_bits)}'
                           f'{"（今日は" + esc(info.going) + "馬場）" if info.going else ""}・道悪と外枠の組み合わせは予想には未反映</div>')
        comments = "".join(f"<li>{esc(c)}</li>" for c in e.comments[:6])
        rows.append(f"""<div class="hz">{num(h.umaban, small=False)}
<div class="hz-m"><div class="hz-nm">{mk(e.mark)}<span class="n">{esc(h.name)}</span>{tags}</div>
<div class="hz-sub">{esc(sub)}</div>
<div class="bars"><div>勝率 <b>{e.p_win * 100:.1f}%</b>{bar(e.p_win * 2.5, "#e0262f")}</div>
<div>3着内 <b>{e.p_top3 * 100:.0f}%</b>{bar(e.p_top3, "#1f6fd1")}</div></div>
<details class="dt"><summary>詳細・近5走</summary>
<div class="small">父 {esc(h.sire)} ／ 母父 {esc(h.damsire)} ／ {esc(h.trainer)}</div>
<div class="small">能力指数 <b>{e.idx_ability:.0f}</b>（近走の内容とクラス）＋ 今回の条件 {e.idx_ai - e.idx_ability:+.0f} ＝ AI指数 <b>{e.idx_ai:.0f}</b></div>
<div class="small">{esc(jockey_line(h.jockey))}</div>
{start_line}
<ul style="margin:4px 0 0 1.1em;padding:0">{comments}</ul><div class="past">{past or '<span class="small">過去のレースデータなし</span>'}</div>
</details></div>
<div class="hz-r"><div class="hz-odds">{esc(h.odds or "-")}</div><div class="hz-pop">{f"{h.popularity}人気" if h.popularity else ""}</div>
<div class="idx{" i1" if e.idx_ai == idx_top else ""}">{e.idx_ai:.0f}<small>AI指数</small></div></div></div>""")
    html_block('<div class="kc" style="padding:4px 10px">' + "".join(rows) + "</div>")
    html_block('<div class="small">印：◎本命 ○対抗 ▲単穴 △連下 ☆穴 ／ 妙味：AI勝率がオッズより高い＝お買い得<br>'
               'AI指数：このツール独自の指数。目安は 40＝未勝利の平均、50＝3勝クラスの平均、55〜60＝オープン・重賞の平均、70以上＝G1級（未検証）。'
               '色付きはこのレースの指数1位。出遅れ癖・捲れるは近走の通過順位からの判定で、予想にはまだ入れていません。</div>')

# ---------------------------------------------------------------- 買い目
with tab2:
    COL_LABEL = {"三連単": ["1着", "2着", "3着"], "三連複": ["1頭目", "2頭目", "3頭目"], "複勝": ["馬番"]}

    def horse_chip(u):
        return f'<span class="fm-h">{num(u)}{mk(mark_of.get(u)) if mark_of.get(u) else ""}</span>'

    def form_html(f):
        hit, pay = model.formation_hit(f, result) if result else (False, 0)
        rows = "".join(f'<div class="fm-row"><span class="fm-lb">{lb}</span>'
                       f'<span class="fm-cell">{"".join(horse_chip(u) for u in col)}</span></div>'
                       for lb, col in zip(COL_LABEL[f.kind], f.cols))
        if f.kind == "複勝":
            title = f'{f.title}<small>{esc(f.note)}</small>'
            amt = f'{f.total:,}円'
            if f.odds_lo:
                meta = (f'3着以内に来る確率 <b>{f.prob * 100:.0f}%</b> ・ 複勝オッズ <b>{f.odds_lo:.1f}〜{f.odds_hi:.1f}倍</b>'
                        f' ・ 期待値 <b>{f.ev:.2f}</b>{" ✨" if f.ev >= 1.2 else ""}')
            else:
                meta = f'3着以内に来る確率 <b>{f.prob * 100:.0f}%</b> ・ 複勝オッズは発売開始後に表示'
            inner = ""
        else:
            title = f'{f.kind}フォーメーション　{f.title}<small>{esc(f.note)}</small>'
            amt = f'{f.total:,}円<small>{f.points}点 × {f.per:,}円</small>'
            star = "*" if f.odds_estimated else ""
            meta = (f'的中率 <b>{f.prob * 100:.1f}%</b> ・ 期待値 <b>{f.ev:.2f}</b>{" ✨" if f.ev >= 1.2 else ""}'
                    f' ・ 配当目安 {f.odds_lo:,.0f}〜{f.odds_hi:,.0f}倍{star}')
            sep = '<span class="ar">→</span>' if f.kind == "三連単" else '<span class="ar">-</span>'
            items = sorted(zip(f.combos, f.combo_odds, f.combo_est, f.combo_probs), key=lambda z: -z[3])
            inner = "".join(
                f'<div class="bd-row"><span class="tk-combo">{sep.join(num(x) for x in c)}</span>'
                f'<span class="bd-p">{p * 100:.1f}%</span><span class="bd-o">{o:,.1f}倍{"*" if e else ""}</span></div>'
                for c, o, e, p in items)
            inner = f'<details class="dt"><summary>買い目の内訳（{f.points}点）</summary>{inner}</details>'
        if hit:
            amt = f'🎯 {pay:,}円<small>的中！</small>'
        return (f'<div class="fm{" hit" if hit else ""}"><div class="fm-hd"><span class="rk rk-{f.rank}">{f.rank}</span>'
                f'<div class="fm-tt">{title}</div><div class="fm-amt">{amt}</div></div>{rows}'
                f'<div class="fm-meta">{meta}</div>{inner}</div>')

    real_evs = [f.ev for f in forms if not f.odds_estimated and f.odds_lo]
    if real_evs and max(real_evs) < 1.0:
        html_block('<div class="kc" style="border-color:#f59e0b"><b>🤔 見送りも選択肢</b><div class="small">'
                   'このレースは、期待値が100%を超える買い目がありません（オッズの割にお得な目がない）。'
                   '無理に買わずに見送るか、買うなら少額で楽しむのがおすすめです。</div></div>')
    html_block("".join(form_html(f) for f in forms))
    total = sum(f.total for f in forms)
    html_block(f'<div class="kc" style="text-align:center;font-weight:800">合計 {total:,}円'
               f'<span class="small">（予算 {int(budget):,}円）</span></div>')
    st.caption("フォーメーション：各列から1頭ずつ選んだ組み合わせを全部買う方法。馬券の購入画面で「フォーメーション」を選び、"
               "表の馬番をそのまま入れればOK。自信度 S＝特におすすめ／A＝おすすめ／B＝押さえ。＊＝発売前の推定オッズ。")

    with st.expander("個別の買い目（上級者向け）"):
        def ticket_html(t, sep):
            hit = result is not None and is_hit(t, result)
            arrow = f'<span class="ar">{sep}</span>'
            odds_s = f'{t.odds:,.1f}{"*" if t.odds_estimated else ""}' if t.odds else "-"
            right = f'{t.stake:,}円' if t.stake else '<span class="small">押さえ</span>'
            if hit and t.stake:
                right = f'🎯 {payout_of(t, result) * t.stake // 100:,}円'
            return (f'<div class="tk{" hit" if hit else ""}"><span class="rk rk-{t.rank}">{t.rank}</span>'
                    f'<span class="tk-combo">{arrow.join(num(x) for x in t.combo)}</span>'
                    f'<div class="tk-m">的中率 {t.prob * 100:.2f}% ・ オッズ {odds_s}<br>期待値 <b>{t.ev:.2f}</b>'
                    f'{" ✨" if t.ev >= 1.2 else ""}</div><div class="tk-r">{right}</div></div>')

        def section(title, note, tickets, sep):
            html_block(f'<div class="sec">{title}</div><div class="small">{note}</div>'
                       + "".join(ticket_html(t, sep) for t in tickets))

        section("① 本線（三連単）", "◎が1着の本命シナリオ", pred.main, "→")
        section("② 対抗（三連単）", "○が勝つシナリオ。◎が負けたときの保険", pred.rival, "→")
        ana = next((e for e in pred.evals if e.mark == "☆"), None)
        section("③ 穴（三連単）", f"☆{ana.horse.umaban} {esc(ana.horse.name)}（{ana.horse.odds}倍）が上位に来る高配当シナリオ" if ana else "",
                pred.longshot, "→")
        section("④ 期待値の高い三連複", "3頭が3着以内なら着順は問わない。期待値1.0超え＝理論上プラス", pred.trio_value, "-")
        total = sum(t.stake for t in pred.main + pred.rival + pred.longshot + pred.trio_value)
        html_block(f'<div class="kc" style="text-align:center;font-weight:800">推奨金額の合計 {total:,}円'
                   f'<span class="small">（予算 {int(budget):,}円）</span></div>')
        st.caption("自信度：S＝特におすすめ ／ A＝おすすめ ／ B＝押さえ ・ ✨＝期待値1.2以上 ・ ＊＝発売前の推定オッズ。結果を保証するものではありません。")


# ---------------------------------------------------------------- 分析
with tab3:
    st.markdown("**AI評価の内訳（上位8頭）**")
    br = []
    for e in evs[:8]:
        br.append({"馬": f"{e.mark}{e.horse.umaban} {e.horse.name}",
                   "能力": round(e.ability, 2), "適性": round(e.aptitude, 2), "展開": round(e.pace, 2),
                   "騎手": round(e.jockey, 2), "枠": round(e.gate, 2), "斤量": round(e.weight, 2),
                   "状態/間隔": round(e.freshness, 2), "上がり": round(e.last3f, 2),
                   "条件変化": round(e.extra, 2), "今日の馬場": round(e.bias, 2), "総合": round(e.total, 2),
                   "能力指数": round(e.idx_ability), "AI指数": round(e.idx_ai),
                   "出遅れ": f"{e.late_starts}/{e.start_runs}", "捲り": e.makuri})
    st.dataframe(pd.DataFrame(br), hide_index=True, use_container_width=True)
    st.caption("数字が大きいほどプラス評価。能力＝近走の内容、適性＝同条件の成績、展開＝ペースと脚質の相性、"
               "条件変化＝距離短縮・回り・季節と馬体重・騎手の乗り替わり（試験導入）、今日の馬場＝同じ日の前のレースの傾向。")

# ---------------------------------------------------------------- 使い方
with tab_g:
    vrows = viz.score_table(pred)
    html_block(f'<div class="kc">{viz.ranking_html(vrows, num)}</div>')
    opts = [f"{r['e'].horse.umaban} {r['e'].horse.name}" for r in vrows]
    pick = st.selectbox("レーダーチャートで見る馬", opts, index=0, key=f"vz_{race_id}")
    pi = opts.index(pick)
    html_block(f'<div class="kc">{viz.horse_html(vrows[pi], num, pi + 1)}</div>')
    html_block(f'<div class="kc">{viz.pie_html(pred)}</div>')
    bx = viz.box_html(pred)
    if bx:
        html_block(f'<div class="kc">{bx}</div>')
    st.caption("総合点はAIだけの評価（オッズは使わない）。勝率の円グラフはオッズも混ぜた値なので、順番が違うことがあります。"
               "点数はこのレースのメンバーの中での比較です（別のレースの点数とは比べられません）。")

with tab_my:
    st.markdown("**自分で選んだ馬を、単勝・複勝・ワイドでチェック**")
    st.caption("気になる馬を選ぶと、それぞれの当たる確率・オッズ・期待値（確率×オッズ）を出します。"
               "期待値100%超えが理論上お得。ワイド＝選んだ2頭がそろって3着以内なら当たり。")
    by_name = {f"{e.horse.umaban} {e.horse.name}": e.horse.umaban
               for e in sorted(pred.evals, key=lambda e: e.horse.umaban or 99)}
    picked = st.multiselect("馬を選ぶ（2〜6頭くらい）", list(by_name), key=f"my_{race_id}",
                            placeholder="タップして馬を選ぶ")
    if not picked:
        st.info("上で馬を選んでください。")
    else:
        if saved_wide is not None:
            wide_odds = saved_wide
        elif info.odds_status in ("yoso", "NG", "limit", ""):
            wide_odds = {}
        else:
            try:
                _, wide_odds = scraper.get_wide_odds(race_id)
            except Exception:
                wide_odds = {}
        mb = model.my_bets(pred, [by_name[p] for p in picked], wide_odds)

        def ev_cell(v):
            if v is None:
                return "-"
            return f'<b class="{"ok" if v >= 1.0 else ""}">{v * 100:.0f}%</b>'

        hit_pay = (result or {}).get("payouts", {}) if result else {}
        cards = ""
        for x in mb["horses"]:
            e, h = x["e"], x["e"].horse
            res_tag = ""
            if result and h.umaban in rank_of:
                res_tag = f'<span class="res">{esc(rank_of[h.umaban])}着</span>'
            cards += (f'<div class="tf"><div class="kc-hd">{mk(e.mark) if e.mark else ""}{num(h.umaban)}<b>{esc(h.name)}</b>{res_tag}</div>'
                      f'<div class="tf-g"><div>単勝 {esc(h.odds or "-")}倍{ev_cell(x["win_ev"])}勝つ確率{e.p_win * 100:.0f}%</div>'
                      f'<div>複勝 {place_str(h)}{ev_cell(x["place_ev"])}3着内{e.p_top3 * 100:.0f}%</div>'
                      f'<div>AI指数<b>{e.idx_ai:.0f}</b>AI評価{sorted(pred.evals, key=lambda z: -z.p_win).index(e) + 1}番手</div></div></div>')
        html_block(f'<div class="kc"><div class="small" style="font-weight:700">🎫 単勝・複勝</div>{cards}</div>')

        if len(mb["wides"]):
            wide_win = {tuple(sorted(c)) for c, _ in hit_pay.get("ワイド", [])}
            rows = ""
            for w in mb["wides"]:
                a_, b_ = w["pair"]
                odds_t = f'{w["lo"]:.1f}〜{w["hi"]:.1f}倍' if not w["est"] else f'{w["lo"]:.1f}倍*'
                hit = (a_, b_) in wide_win
                rows += (f'<div class="bd-row{" hit" if hit else ""}"><span class="tk-combo">{num(a_)}<span class="ar">-</span>{num(b_)}</span>'
                         f'<span class="bd-p">{w["prob"] * 100:.1f}%</span><span class="bd-o">{odds_t}</span>'
                         f'<span class="bd-o">{ev_cell(w["ev"])}{" 🎯" if hit else ""}</span></div>')
            html_block(f'<div class="kc"><div class="small" style="font-weight:700">🤝 ワイド（期待値の高い順）</div>'
                       f'<div class="small">組み合わせ ／ 2頭とも3着以内の確率 ／ オッズ ／ 期待値</div>{rows}</div>')
            if any(w["est"] for w in mb["wides"]):
                st.caption("＊＝ワイドのオッズがまだ取れないので、人気から推定した目安です。発売後（前日の夕方ごろ〜）に実際のオッズになります。")
        else:
            st.caption("ワイドは2頭以上選ぶと出ます。")
        st.caption("期待値の計算は控えめ（オッズの下限を使用）。確率はAIの推定で、まだ検証中です。買うかどうかは、楽しめる金額で自分で決めてください。")

with tab4:
    st.markdown("""
### はじめての人へ
**印の意味**
- ◎ 本命：いちばん勝つ可能性が高い馬
- ○ 対抗：本命のライバル
- ▲ 単穴：勝つ力もある3番手
- △ 連下：2〜3着なら十分ありえる馬
- ☆ 穴：人気はないが、AIが「実力のわりに安い」と見ている馬

**馬番の色**：JRAの枠の色です（1白・2黒・3赤・4青・5黄・6緑・7橙・8桃）。点線の番号は枠順確定前の仮番号。

**馬券の種類**
- **三連単**：1着・2着・3着を**順番どおり**に当てる。難しいぶん配当が大きい。
- **三連複**：1〜3着に入る**3頭の組み合わせ**を当てる（順番は関係なし）。三連単より当たりやすい。

**期待値とは？**
「的中率 × オッズ」。1.0なら100円買うと平均100円戻ってくる計算。
1.0を超える買い目だけを選び続けるのが、プロの基本的な考え方です（ただし1回ごとの結果はブレます）。

**おすすめの使い方**
- 前日：枠順確定後に一度チェック
- 当日：発走30分前くらいにもう一度開く → 実際のオッズで期待値が再計算されます
""")
    st.warning("馬券は20歳以上から。予想は参考情報であり、利益を保証するものではありません。無理のない金額で楽しみましょう。")
