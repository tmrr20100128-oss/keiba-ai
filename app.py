# -*- coding: utf-8 -*-
"""
競馬AI予想ツール（netkeiba 自動取得）
起動:  streamlit run app.py
"""
import datetime as dt
import html

import pandas as pd
import streamlit as st

import scraper
import model
import viz
import backtest

# 自動収集データの置き場所（GitHub の data ブランチ）
DATA_REPO = "tmrr20100128-oss/keiba-ai"
DATA_RAW = f"https://raw.githubusercontent.com/{DATA_REPO}/data"

st.set_page_config(page_title="馬LABO｜AI競馬予想", page_icon="🐎", layout="wide")

st.markdown("""
<style>
.block-container {padding-top: .8rem; padding-bottom: 3rem; max-width: 820px;}
/* 馬LABO ヘッダー */
.ul-hero {position:relative; overflow:hidden; border-radius:18px; padding:16px 18px 14px; margin:2px 0 10px; min-height:128px;
  background: radial-gradient(120% 140% at 100% 0%, #3b2f8f 0%, #1a1650 45%, #0b1026 100%);
  box-shadow: 0 6px 18px rgba(11,16,38,.35); color:#fff;}
.ul-hero::before {content:""; position:absolute; inset:auto -10% -38px -10%; height:70px;
  background: repeating-linear-gradient(90deg, rgba(232,194,106,.0) 0 18px, rgba(232,194,106,.10) 18px 20px);
  transform: perspective(120px) rotateX(55deg); transform-origin:bottom;}
.ul-horse {position:absolute; right:-6px; bottom:-2px; width:52%; max-width:260px; opacity:.97; z-index:0;
  filter: drop-shadow(0 4px 10px rgba(232,194,106,.25));}
.ul-title {position:relative; z-index:1; font-size:2.1rem; font-weight:900; letter-spacing:.04em; line-height:1.05;
  font-family:"Hiragino Sans","Noto Sans JP",sans-serif;}
.ul-title .lb {background:linear-gradient(90deg,#f6d98b,#e8b04a); -webkit-background-clip:text; background-clip:text; color:transparent;}
.ul-title .br {color:#e8c26a; font-weight:700; font-size:1.6rem; vertical-align:.12em; margin:0 2px;}
.ul-sub {position:relative; z-index:1; font-size:.7rem; letter-spacing:.12em; color:#c7c3ff; margin-top:6px; max-width:58%; line-height:1.5;}
.ul-tags {position:relative; z-index:1; display:flex; gap:5px; margin-top:10px; flex-wrap:wrap; max-width:62%;}
.ul-tags span {font-size:.66rem; padding:2px 8px; border-radius:999px; border:1px solid rgba(232,194,106,.5); color:#f3dfa8;
  background:rgba(232,194,106,.08); white-space:nowrap;}
/* メニュー（ラジオ）をボタン風に */
div[role="radiogroup"] {gap:6px !important; flex-wrap:wrap;}
div[role="radiogroup"] > label {border:1px solid rgba(127,127,127,.3); border-radius:999px; padding:4px 12px 4px 8px !important;
  background:rgba(127,127,127,.06); margin:0 !important;}
div[role="radiogroup"] > label:has(input:checked) {background:#1a1650; border-color:#1a1650; color:#fff;}
div[role="radiogroup"] > label:has(input:checked) p {color:#fff !important; font-weight:700;}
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
.tag-st {background:#fde2e2; color:#8a1c1c;} .tag-mk {background:#dcfce7; color:#14532d;}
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
/* レース一覧のカード（場ごとの色・自信度） */
div[class*="st-key-rc_"] button {position:relative; min-height:78px; padding:10px 62px 10px 14px !important;
  border-radius:14px !important; box-shadow:0 1px 4px rgba(0,0,0,.06);}
div[class*="st-key-rc_"] button p {white-space:pre-line; font-size:1.02rem !important; line-height:1.45;}
div[class*="st-key-rc_"] button p strong {font-size:1.12rem;}
div[class*="st-key-rc_"] button::after {position:absolute; right:12px; top:50%; transform:translateY(-50%);
  width:38px; height:38px; border-radius:10px; color:#fff; font-weight:900; font-size:1.25rem;
  display:flex; align-items:center; justify-content:center; box-shadow:0 2px 6px rgba(0,0,0,.18);}
.vlegend {display:flex; flex-wrap:wrap; gap:5px; align-items:center; margin:2px 0 8px;}
.vlegend span {color:#fff; font-size:.75rem; font-weight:700; padding:2px 10px; border-radius:999px;}
.vlegend span.cf {padding:2px 8px; border-radius:6px;} .vlegend small {opacity:.7; font-size:.72rem;}
</style>
""", unsafe_allow_html=True)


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
                r = df[col].dropna().astype(str)
                r = r[r != "-"]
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
    s = model.jockey_stat(name)
    if not s or not s.get("rides"):
        return f"騎手 {name}：過去データにまだ騎乗記録がありません（騎手ランクで評価）"
    r = s["rides"]
    t3 = s["top3"] / r * 100
    diff = (s["top3"] - s["exp_top3"]) / r * 100
    return (f"騎手 {name}：{r}騎乗・勝率{s['win'] / r * 100:.0f}%・3着内{t3:.0f}%"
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
    show_validation()
    if s.get("errors"):
        with st.expander(f"⚠️ エラー履歴（{len(s['errors'])}件）"):
            st.dataframe(pd.DataFrame(s["errors"]), hide_index=True, use_container_width=True)
    st.caption(f"最終更新：{s.get('updated_at', '')[:16].replace('T', ' ')}")


@st.cache_data(ttl=1800, show_spinner=False)
def load_validation():
    import requests
    try:
        r = requests.get(f"{DATA_RAW}/stats/validation.json", timeout=15)
        return r.json() if r.status_code == 200 else {}
    except Exception:
        return {}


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
    st.session_state["page"] = "🔮 予想"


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
# オリジナルの馬の顔エンブレム（金のたてがみ、紺の線）
HORSE_SVG = """<svg class="ul-horse" viewBox="30 0 210 158" xmlns="http://www.w3.org/2000/svg">
<defs><linearGradient id="ulg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f6d98b"/><stop offset="1" stop-color="#d9a441"/></linearGradient></defs>
<g fill="url(#ulg)"><path d="M124.0,28.0 C122.0,23.7 126.8,16.7 126.0,16.0 C125.2,15.3 121.3,24.2 119.0,24.0 C116.7,23.8 114.2,14.3 112.0,15.0 C109.8,15.7 108.3,24.5 106.0,28.0 C103.7,31.5 101.7,32.3 98.0,36.0 C94.3,39.7 89.0,45.3 84.0,50.0 C79.0,54.7 73.0,59.7 68.0,64.0 C63.0,68.3 58.2,72.3 54.0,76.0 C49.8,79.7 45.5,83.0 43.0,86.0 C40.5,89.0 39.2,91.5 39.0,94.0 C38.8,96.5 40.2,99.2 42.0,101.0 C43.8,102.8 47.0,104.5 50.0,105.0 C53.0,105.5 56.7,104.7 60.0,104.0 C63.3,103.3 66.7,101.0 70.0,101.0 C73.3,101.0 76.3,103.7 80.0,104.0 C83.7,104.3 88.3,104.3 92.0,103.0 C95.7,101.7 99.3,97.8 102.0,96.0 C104.7,94.2 105.7,90.7 108.0,92.0 C110.3,93.3 113.7,98.7 116.0,104.0 C118.3,109.3 120.3,115.3 122.0,124.0 C123.7,132.7 116.0,150.7 126.0,156.0 C136.0,161.3 173.7,161.3 182.0,156.0 C190.3,150.7 179.0,135.0 176.0,124.0 C173.0,113.0 168.3,100.3 164.0,90.0 C159.7,79.7 154.3,70.0 150.0,62.0 C145.7,54.0 142.3,47.7 138.0,42.0 C133.7,36.3 126.0,32.3 124.0,28.0 Z"/><path d="M125.8,34.8 C129.9,35.8 139.3,28.6 146.5,27.4 C153.7,26.3 160.9,26.3 169.1,27.8 C177.3,29.2 188.2,35.8 195.7,36.3 C203.2,36.8 211.1,31.9 214.2,30.7 C217.2,29.6 216.8,29.1 213.8,29.3 C210.9,29.4 203.5,33.2 196.3,31.7 C189.2,30.2 179.4,22.8 170.9,20.2 C162.4,17.7 153.7,16.4 145.5,16.6 C137.4,16.8 125.4,18.2 122.2,21.2 C118.9,24.3 121.8,33.7 125.8,34.8 Z"/><path d="M133.2,46.9 C137.3,48.3 147.9,41.6 155.8,41.4 C163.7,41.2 172.4,43.2 180.7,45.6 C189.0,48.1 197.9,55.1 205.5,56.3 C213.1,57.4 222.7,53.6 226.1,52.7 C229.5,51.9 229.2,51.4 225.9,51.3 C222.7,51.1 213.6,53.9 206.5,51.7 C199.4,49.6 191.7,41.9 183.3,38.4 C174.9,34.8 165.0,31.4 156.2,30.6 C147.5,29.7 134.7,30.4 130.8,33.1 C127.0,35.8 129.0,45.5 133.2,46.9 Z"/><path d="M142.0,59.0 C145.8,61.1 157.2,56.3 164.9,57.3 C172.6,58.4 180.8,61.9 188.1,65.4 C195.5,68.9 201.9,75.9 209.2,78.2 C216.5,80.4 228.1,78.9 231.9,78.7 C235.7,78.6 235.6,78.1 232.1,77.3 C228.5,76.4 217.5,76.9 210.8,73.8 C204.1,70.7 199.1,63.1 191.9,58.6 C184.6,54.1 175.4,48.9 167.1,46.7 C158.8,44.4 146.2,42.9 142.0,45.0 C137.8,47.1 138.2,56.9 142.0,59.0 Z"/><path d="M150.7,72.9 C153.8,75.5 165.1,72.6 171.9,75.0 C178.7,77.3 185.4,82.5 191.5,87.0 C197.7,91.5 202.6,98.3 208.7,101.9 C214.7,105.5 224.4,107.8 227.7,108.7 C231.0,109.6 231.0,109.1 228.3,107.3 C225.6,105.6 216.6,102.5 211.3,98.1 C206.0,93.7 202.3,86.5 196.5,81.0 C190.6,75.5 183.3,68.7 176.1,65.0 C168.9,61.4 157.5,57.8 153.3,59.1 C149.0,60.4 147.6,70.2 150.7,72.9 Z"/><path d="M157.4,90.5 C159.8,93.7 171.1,93.2 177.0,96.5 C182.9,99.8 188.4,105.2 192.9,110.4 C197.5,115.5 199.5,123.2 204.3,127.6 C209.1,132.0 218.6,135.3 221.6,136.6 C224.6,137.9 224.7,137.4 222.4,135.4 C220.1,133.3 211.6,129.4 207.7,124.4 C203.8,119.5 203.2,111.8 199.1,105.6 C195.0,99.5 189.1,92.2 183.0,87.5 C176.9,82.8 166.9,77.0 162.6,77.5 C158.3,78.0 155.0,87.3 157.4,90.5 Z"/><path d="M121.9,29.8 C125.8,29.6 131.8,19.7 137.8,16.6 C143.8,13.4 151.0,11.5 158.0,10.8 C165.0,10.2 176.2,12.7 179.9,12.7 C183.6,12.8 183.8,12.5 180.1,11.3 C176.5,10.0 165.7,5.8 158.0,5.2 C150.3,4.5 141.5,5.3 134.2,7.4 C126.9,9.6 116.2,14.4 114.1,18.2 C112.1,21.9 117.9,30.1 121.9,29.8 Z"/><path d="M107.2,27.2 C104.7,28.1 100.6,34.2 97.8,38.2 C95.0,42.2 91.8,47.0 90.4,51.3 C89.0,55.6 89.4,61.8 89.4,63.9 C89.4,66.0 89.9,66.0 90.6,64.1 C91.3,62.2 91.7,56.4 93.6,52.7 C95.5,49.0 99.0,45.1 102.2,41.8 C105.4,38.5 112.0,35.3 112.8,32.8 C113.7,30.4 109.7,26.3 107.2,27.2 Z"/><path d="M113.3,28.7 C111.6,30.3 109.3,36.9 108.3,41.5 C107.4,46.0 107.5,53.5 107.5,55.9 C107.5,58.4 107.8,58.3 108.5,56.1 C109.2,53.8 110.0,46.6 111.7,42.5 C113.4,38.4 118.4,33.7 118.7,31.3 C119.0,29.0 115.0,27.0 113.3,28.7 Z"/></g>
<g fill="#1d1856"><path d="M70.5,85.1 C72.5,84.6 78.0,80.0 82.0,79.9 C86.0,79.8 91.5,82.1 94.6,84.5 C97.8,86.8 99.6,92.6 100.7,94.2 C101.8,95.7 102.2,95.6 101.3,93.8 C100.4,92.1 98.6,86.2 95.4,83.5 C92.2,80.9 86.3,78.2 82.0,78.1 C77.7,78.0 71.5,81.7 69.5,82.9 C67.6,84.1 68.4,85.6 70.5,85.1 Z"/><path d="M74.6,61.2 C76.0,60.8 79.6,57.3 82.1,56.9 C84.7,56.4 88.5,58.4 89.9,58.5 C91.2,58.6 91.5,58.1 90.1,57.5 C88.8,57.0 84.7,54.9 81.9,55.1 C79.1,55.3 74.6,57.8 73.4,58.8 C72.2,59.8 73.1,61.5 74.6,61.2 Z"/><path d="M78,62 C81,65 86,65 88,61 C85,63 81,63 78,62 Z"/><path d="M44.7,90.9 C45.5,90.7 46.9,88.0 48.1,87.8 C49.3,87.6 51.1,89.3 51.8,89.4 C52.5,89.6 52.9,89.1 52.2,88.6 C51.6,88.0 49.4,86.1 47.9,86.2 C46.4,86.3 43.9,88.3 43.3,89.1 C42.8,89.9 43.9,91.1 44.7,90.9 Z"/><path d="M112.9,66.6 C114.6,70.4 121.8,80.8 125.2,88.4 C128.6,96.0 131.0,103.9 133.4,112.2 C135.8,120.4 138.6,133.8 139.7,138.1 C140.9,142.4 141.1,142.3 140.3,137.9 C139.4,133.6 136.8,120.2 134.6,111.8 C132.3,103.5 130.1,95.4 126.8,87.6 C123.6,79.9 117.4,68.9 115.1,65.4 C112.7,61.9 111.3,62.8 112.9,66.6 Z"/><path d="M131.1,58.5 C133.2,62.6 141.3,74.1 145.3,82.3 C149.4,90.6 152.8,99.2 155.5,108.1 C158.3,117.1 160.6,131.4 161.8,136.1 C162.9,140.7 163.1,140.6 162.2,135.9 C161.4,131.2 159.1,116.9 156.5,107.9 C153.9,98.8 150.6,90.1 146.7,81.7 C142.7,73.3 135.5,61.4 132.9,57.5 C130.3,53.6 129.1,54.4 131.1,58.5 Z"/><path d="M95.4,48.6 C96.8,50.5 103.1,54.4 105.5,58.3 C107.9,62.2 109.0,69.8 109.8,72.1 C110.5,74.3 110.8,74.3 110.2,71.9 C109.7,69.5 108.8,61.8 106.5,57.7 C104.2,53.6 98.5,48.9 96.6,47.4 C94.8,45.9 93.9,46.8 95.4,48.6 Z"/></g></svg>"""
st.markdown(f"""<div class="ul-hero">{HORSE_SVG}
<div class="ul-title"><span class="br">【</span>馬<span class="lb">LABO</span><span class="br">】</span></div>
<div class="ul-sub">UMA LABO<br>AIで読む、競馬のデータ研究所</div>
<div class="ul-tags"><span>AI予想</span><span>期待値</span><span>データ検証</span></div></div>""",
            unsafe_allow_html=True)

with st.expander("⚙️ 設定（そのままでOK）"):
    budget = st.number_input("1レースの予算（円）", 500, 100000, 3000, step=500)
    mw = st.slider("オッズ（世間の評価）をどれだけ信じるか", 0.0, 1.0, 0.5, 0.05,
                   help="0 = AIの独自評価だけ ／ 1 = オッズだけ。プロの推奨は0.4〜0.6。")
    min_trio = st.slider("三連複の最低的中率（%）", 0.3, 5.0, 1.0, 0.1,
                         help="これより当たりにくい組み合わせは候補から外します") / 100

page = st.radio("メニュー", ["🔮 予想", "⭐ おすすめ", "📈 成績", "🛠 状態"], horizontal=True,
                label_visibility="collapsed", key="page")
if page == "⭐ おすすめ":
    show_recommend_page(int(budget), mw)
    st.stop()
if page == "📈 成績":
    show_record_page(int(budget), mw)
    st.stop()
if page == "🛠 状態":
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
    view = st.radio("並び順", ["⏰ 締切順", "🏟 競馬場別"], horizontal=True, label_visibility="collapsed")
    venues_today = sorted({r["venue"] for r in races}, key=lambda v: [r["venue"] for r in races].index(v))
    html_block('<div class="vlegend">' + "".join(
        f'<span style="background:{VENUE_COLOR.get(v, "#64748b")}">{esc(v)}</span>' for v in venues_today)
        + '<span class="cf" style="background:#d48800">S</span><span class="cf" style="background:#3b82f6">A</span>'
        '<span class="cf" style="background:#9ca3af">B</span><small>＝自信度</small></div>')

    conf_sum = load_conf_summary(date_str)
    seen = st.session_state.get("conf_seen", {})
    css = []

    def race_button(r, highlight=False):
        state = race_state(r, date)
        rid = r["race_id"]
        icon = "🏁" if state == "done" else ("🔜" if highlight else "🏇")
        col = VENUE_COLOR.get(r["venue"], "#64748b")
        c = seen.get(rid) or (conf_sum.get(rid) or {}).get("conf")
        badge = (f'content:"{c}"; background:{CONF_BG[c]};' if c in CONF_BG
                 else 'content:"予想前"; background:#cbd5e1; color:#334155 !important; font-size:.72rem !important; width:auto !important; padding:0 8px; white-space:nowrap; height:26px !important;')
        bg = "" if highlight else f"background:{col}14 !important; color:inherit;"
        css.append(f".st-key-rc_{rid} button {{border-left:8px solid {col} !important; {bg}"
                   f"{'opacity:.62;' if state == 'done' else ''}}}"
                   f".st-key-rc_{rid} button::after {{{badge}}}")
        label = (f'{icon} **{r["time"] or "--:--"}**　**{r["venue"]} {r["race_no"]}R**\n'
                 f'{r["name"]}\n{r["course"]}・{r["heads"] or "-"}頭')
        if st.button(label, key=f"rc_{rid}", use_container_width=True,
                     type="primary" if highlight else "secondary"):
            st.session_state["rid"] = rid
            st.rerun()

    if view == "⏰ 締切順":
        ordered = sorted(races, key=lambda r: (r["time"] or "99:99", r["venue"]))
        upcoming = [r for r in ordered if race_state(r, date) == "future"]
        done = [r for r in ordered if race_state(r, date) == "done"]
        if upcoming:
            st.caption("これから発走（締切の早い順）")
            for i, r in enumerate(upcoming):
                race_button(r, highlight=(i == 0 and date == dt.datetime.now(JST).date()))
        if done:
            st.caption("発走済み（結果・成績の確認）")
            for r in reversed(done) if upcoming else done:
                race_button(r)
    else:
        venues = sorted({r["venue"] for r in races}, key=lambda v: [r["venue"] for r in races].index(v))
        venue = st.radio("競馬場", venues, horizontal=True)
        for r in [r for r in races if r["venue"] == venue]:
            race_button(r)
    st.markdown("<style>" + "".join(css) + "</style>", unsafe_allow_html=True)
    st.caption("右の印はAIの自信度（S＝鉄板級 ／ A＝自信あり ／ B＝混戦）。自動収集の前日・当日オッズで出しています。"
               "「予想前」はまだオッズがないレース。レースを開くと最新のオッズで出し直します。")
    st.stop()

# ================================================================ レース詳細
r0 = race_by_id[race_id]
if st.button("← レース一覧に戻る"):
    st.session_state.pop("rid", None)
    st.rerun()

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
if bias:
    chips.append(f"今日の馬場：{bias['text']}（{bias['n']}R分）")
html_block(f"""<div class="kc">
<div class="kc-hd"><span class="kc-venue">{esc(info.venue)} {info.race_no}R</span>
<span class="kc-name">{esc(info.name)}</span>{grade_badge(info.grade)}</div>
<div class="chips">{''.join(f'<span class="chip">{esc(c)}</span>' for c in chips)}</div>
<div class="kc-hd" style="margin-top:10px"><span class="small">AI自信度</span>
<span class="conf conf-{conf}">{conf}</span><span class="small">{esc(pred.confidence[1:])}</span></div>
</div>""")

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

tab1, tab2, tab_g, tab_my, tab3, tab4 = st.tabs(["🐎 出走馬", "🎯 買い目", "📈 グラフ", "🙋 マイ馬券", "📊 分析", "📘 使い方"])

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
