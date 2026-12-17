# -*- coding: utf-8 -*-
"""
競馬AI予想ツール（netkeiba 自動取得）
起動:  streamlit run app.py
"""
import datetime as dt

import pandas as pd
import streamlit as st

import scraper
import model

st.set_page_config(page_title="競馬AI予想", page_icon="🏇", layout="wide")

st.markdown("""
<style>
.block-container {padding-top: 1.2rem; max-width: 1100px;}
.card {border:1px solid rgba(128,128,128,.35); border-radius:12px; padding:14px 16px; margin:6px 0 12px;}
.big {font-size:1.25rem; font-weight:700;}
.mark {font-size:1.3rem; font-weight:800;}
.small {font-size:.85rem; opacity:.8;}
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------- キャッシュ付き取得
@st.cache_data(ttl=600, show_spinner=False)
def load_race_list(date_str):
    return scraper.get_race_list(date_str)


@st.cache_data(ttl=90, show_spinner=False)
def load_race(race_id):
    return scraper.get_race(race_id)


@st.cache_data(ttl=120, show_spinner=False)
def load_result(race_id):
    return scraper.get_result(race_id)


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


# ---------------------------------------------------------------- 画面
st.title("🏇 競馬AI予想ツール")
st.caption("netkeiba のデータを自動取得して、AIが印・三連単/三連複の買い目を出します（JRA中央競馬）")

c1, c2 = st.columns([1, 2])
with c1:
    date = st.date_input("開催日", value=default_date())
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

venues = sorted({r["venue"] for r in races}, key=lambda v: [r["venue"] for r in races].index(v))
with c2:
    venue = st.radio("競馬場", venues, horizontal=True)
vr = [r for r in races if r["venue"] == venue]
labels = {r["race_id"]: f'{r["race_no"]}R {r["name"]}　{r["time"]} {r["course"]} {r["heads"] or ""}頭' for r in vr}
default_idx = next((i for i, r in enumerate(vr) if r["race_no"] == 11), 0)
race_id = st.selectbox("レース", list(labels), format_func=lambda k: labels[k], index=default_idx)

with st.expander("⚙️ 設定（そのままでOK）"):
    budget = st.number_input("1レースの予算（円）", 500, 100000, 3000, step=500)
    mw = st.slider("オッズ（世間の評価）をどれだけ信じるか", 0.0, 1.0, 0.5, 0.05,
                   help="0 = AIの独自評価だけ ／ 1 = オッズだけ。プロの推奨は0.4〜0.6。")
    min_trio = st.slider("三連複の最低的中率（%）", 0.3, 5.0, 1.0, 0.1,
                         help="これより当たりにくい組み合わせは候補から外します") / 100

go = st.button("🔮 予想する", type="primary", use_container_width=True)
if go:
    st.session_state["rid"] = race_id
if st.session_state.get("rid") != race_id:
    st.info("レースを選んで「予想する」を押してください。")
    st.stop()

try:
    with st.spinner("出馬表・過去5走・オッズを取得して分析中…（10秒ほど）"):
        info, trio_odds, tri_odds = load_race(race_id)
except Exception as ex:
    st.error(f"データ取得に失敗しました：{ex}")
    st.stop()

if len(info.horses) < 3:
    st.warning("出走馬のデータが取れませんでした。出馬表の発表前かもしれません。")
    st.stop()

pred = model.predict(info, trio_odds, tri_odds, market_weight=mw, budget=int(budget), min_trio_prob=min_trio)
evs = sorted(pred.evals, key=lambda e: -e.p_win)
result = load_result(race_id) if date <= dt.date.today() else None
rank_of = {o["umaban"]: o["rank"] for o in result["order"]} if result else {}

# ---------------------------------------------------------------- レース概要
grade = f"（{info.grade}）" if info.grade else ""
st.markdown(f"""<div class="card">
<div class="big">{info.venue}{info.race_no}R　{info.name}{grade}</div>
<div class="small">{info.start_time}発走 ／ {info.surface}{info.distance}m {info.direction}{info.course_note} ／ {len(info.horses)}頭
{('／ 天候:'+info.weather) if info.weather else ''} {('／ 馬場:'+info.going) if info.going else ''}</div>
</div>""", unsafe_allow_html=True)

notes = []
if not scraper.draw_fixed(info):
    notes.append("枠順がまだ確定していません。馬番は仮の番号です（確定後に再度「予想する」を押すと正しい馬番になります）。")
if info.odds_status in ("yoso", "NG", ""):
    notes.append("オッズは netkeiba の『予想オッズ』です。発売開始後は実際のオッズで再計算されます。")
if not trio_odds:
    notes.append("三連単・三連複のオッズは発売前のため推定値（*印）です。")
for n in notes:
    st.caption("ℹ️ " + n)

if result:
    top3 = [o for o in result["order"] if o["rank"] in ("1", "2", "3")]
    lines = "<br>".join(
        f'{o["rank"]}着　{o["umaban"]} {o["name"]}（{o["pop"] or "-"}人気）　{next((e.mark for e in pred.evals if e.horse.umaban == o["umaban"]), "") or "無印"}'
        for o in top3)
    pay = []
    for k in ("単勝", "3連複", "3連単"):
        for c, yen in result["payouts"].get(k, []):
            pay.append(f'{k} {"-".join(map(str, c)) if k == "3連複" else "→".join(map(str, c))}　<b>{yen:,}円</b>')
    all_t = pred.main + pred.rival + pred.longshot + pred.trio_value
    spent = sum(t.stake for t in all_t)
    ret = sum(payout_of(t, result) * t.stake // 100 for t in all_t if is_hit(t, result))
    hits = [t for t in all_t if is_hit(t, result)]
    verdict = (f"🎯 {len(hits)}点的中！ 投資 {spent:,}円 → 払戻 {ret:,}円（回収率 {ret / spent * 100:.0f}%）"
               if hits else f"❌ 不的中（投資 {spent:,}円）")
    st.markdown(f'''<div class="card">🏁 <b>レース結果（確定）</b><br>{lines}<br><br>
<span class="small">{"<br>".join(pay)}</span><br><br><b>{verdict}</b><br>
<span class="small">※結果確定後は最終オッズで予想を再計算しているため、発走前の予想とは少し異なる場合があります</span></div>''',
                unsafe_allow_html=True)

m1, m2, m3 = st.columns(3)
m1.metric("自信度", pred.confidence)
m2.metric("展開予想", pred.pace_forecast)
honmei = evs[0]
m3.metric("本命", f"{honmei.horse.umaban} {honmei.horse.name}", f"勝率 {honmei.p_win*100:.0f}%")
st.markdown(f'<div class="card">🧠 <b>AIの見解</b><br>{pred.summary}<br><span class="small">{pred.pace_comment}</span></div>',
            unsafe_allow_html=True)

tab1, tab2, tab3, tab4 = st.tabs(["🎯 買い目", "📊 印・評価", "🐎 各馬データ", "📘 使い方"])

# ---------------------------------------------------------------- 買い目
with tab1:
    st.subheader("① 本線（三連単）")
    st.caption("◎が1着の本命シナリオ。いちばん当たりやすい組み合わせ。")
    st.dataframe(ticket_df(pred.main, " → ", result), hide_index=True, use_container_width=True)

    st.subheader("② 対抗（三連単）")
    st.caption("○が勝つシナリオ。◎が負けたときの保険。")
    st.dataframe(ticket_df(pred.rival, " → ", result), hide_index=True, use_container_width=True)

    st.subheader("③ 穴（三連単）")
    ana = next((e for e in pred.evals if e.mark == "☆"), None)
    if ana:
        st.caption(f"☆{ana.horse.umaban} {ana.horse.name}（{ana.horse.odds}倍）が上位に来るシナリオ。当たれば高配当。")
    st.dataframe(ticket_df(pred.longshot, " → ", result), hide_index=True, use_container_width=True)

    st.subheader("④ 期待値の高い三連複")
    st.caption("着順は問わず3頭が3着以内ならOK。『期待値』が1.0を超えると、理論上は長く買い続けるほどプラスになる買い目です。")
    st.dataframe(ticket_df(pred.trio_value, " - ", result), hide_index=True, use_container_width=True)

    total = sum(t.stake for t in pred.main + pred.rival + pred.longshot + pred.trio_value)
    st.success(f"推奨金額の合計：{total:,}円（予算 {int(budget):,}円）")
    st.caption("＊はオッズ発売前の推定値。的中率・期待値はAIの推定で、結果を保証するものではありません。")

# ---------------------------------------------------------------- 印
with tab2:
    rows = []
    for e in evs:
        h = e.horse
        rows.append({
            "印": e.mark, "馬番": h.umaban, "馬名": h.name, "騎手": h.jockey,
            "オッズ": h.odds, "人気": h.popularity,
            "AI勝率": f"{e.p_win*100:.1f}%", "3着内率": f"{e.p_top3*100:.0f}%",
            "妙味": "◎" if e.value >= 1.3 else ("○" if e.value >= 1.1 else ("×" if e.value < 0.8 else "")),
            "脚質": e.runstyle,
        })
        if result:
            rows[-1]["着順"] = rank_of.get(h.umaban, "-")
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True, height=min(700, 38 * len(rows) + 40))
    st.caption("妙味：AIの勝率がオッズから見た勝率より高い＝お買い得（◎/○）、低い＝過剰人気（×）")

    st.markdown("#### AI評価の内訳（上位8頭）")
    br = []
    for e in evs[:8]:
        br.append({"馬": f"{e.mark}{e.horse.umaban} {e.horse.name}",
                   "能力": round(e.ability, 2), "適性": round(e.aptitude, 2), "展開": round(e.pace, 2),
                   "騎手": round(e.jockey, 2), "枠": round(e.gate, 2), "斤量": round(e.weight, 2),
                   "状態/間隔": round(e.freshness, 2), "上がり": round(e.last3f, 2), "総合": round(e.total, 2)})
    st.dataframe(pd.DataFrame(br), hide_index=True, use_container_width=True)

# ---------------------------------------------------------------- 各馬
with tab3:
    for e in sorted(pred.evals, key=lambda e: e.horse.umaban or 99):
        h = e.horse
        title = f"{e.mark or '　'} {h.umaban} {h.name}　{h.sex}{h.age or ''} {h.jockey} {h.weight_carried or ''}kg　{h.odds or '-'}倍({h.popularity or '-'}人気)"
        with st.expander(title):
            st.markdown(
                f"**血統** 父 {h.sire} ／ 母 {h.dam} ／ 母父 {h.damsire}　 **厩舎** {h.trainer}　 "
                f"**間隔** {h.interval or '-'}　 **脚質** {e.runstyle}"
                + (f"　 **馬体重** {h.body_weight}({h.body_weight_diff:+d})" if h.body_weight and h.body_weight_diff is not None else ""))
            st.markdown(f"**AI勝率 {e.p_win*100:.1f}%　3着内率 {e.p_top3*100:.0f}%**")
            for c in e.comments[:6]:
                st.markdown(f"- {c}")
            if h.past:
                pr = [{
                    "日付": p.date, "場": p.venue, "レース": f"{p.race_name} {p.grade}",
                    "コース": f"{p.surface}{p.distance or ''}", "馬場": p.going,
                    "着順": p.finish_raw + (f"/{p.field_size}" if p.field_size else ""),
                    "人気": p.popularity, "着差": p.margin, "上がり": p.last3f,
                    "通過": "-".join(map(str, p.passing)), "騎手": p.jockey,
                } for p in h.past]
                st.dataframe(pd.DataFrame(pr), hide_index=True, use_container_width=True)
            else:
                st.caption("過去のレースデータなし")

# ---------------------------------------------------------------- 使い方
with tab4:
    st.markdown("""
### はじめての人へ
**印の意味**
- ◎ 本命：いちばん勝つ可能性が高い馬
- ○ 対抗：本命のライバル
- ▲ 単穴：勝つ力もある3番手
- △ 連下：2〜3着なら十分ありえる馬
- ☆ 穴：人気はないが、AIが「実力のわりに安い」と見ている馬

**馬券の種類**
- **三連単**：1着・2着・3着を**順番どおり**に当てる。難しいぶん配当が大きい。
- **三連複**：1〜3着に入る**3頭の組み合わせ**を当てる（順番は関係なし）。三連単より当たりやすい。

**期待値とは？**
「的中率 × オッズ」。1.0なら100円買うと平均100円戻ってくる計算。
1.0を超える買い目だけを選び続けるのが、プロの基本的な考え方です（ただし1回ごとの結果はブレます）。

**AIが見ているポイント**
1. 近5走の着順・着差（タイム差）・レースの格
2. 今回と同じ芝/ダート・距離・競馬場での成績
3. 展開（逃げ馬の数からペースを予想し、向く脚質を判定）
4. 騎手、枠順、斤量、レース間隔、年齢、上がり3ハロンの速さ
5. オッズ（世間の評価）とAI評価をブレンドして最終的な勝率を計算

**おすすめの使い方**
- 前日：枠順確定後に一度チェック
- 当日：発走30分前くらいにもう一度「予想する」→ 実際のオッズで期待値が再計算されます
- 馬体重が大きく増減した馬や、雨で馬場が悪くなったときは要注意
""")
    st.warning("馬券は20歳以上から。予想は参考情報であり、利益を保証するものではありません。無理のない金額で楽しみましょう。")
