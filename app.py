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
import backtest

# 自動収集データの置き場所（GitHub の data ブランチ）
DATA_REPO = "tmrr20100128-oss/keiba-ai"
DATA_RAW = f"https://raw.githubusercontent.com/{DATA_REPO}/data"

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


def show_record_page(budget, mw):
    st.subheader("📈 AIの成績")
    st.caption("終わったレースをAIに予想させ、実際の結果と照らし合わせて集計します。"
               "予想画面で結果の出たレースを見たときも自動で記録されます。")

    with st.form("bt"):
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

    recs = backtest.load_records()
    if not recs:
        st.info("まだ記録がありません。上で日付を選んで「集計する」を押してください。")
        return
    df = pd.DataFrame(list(recs.values()))
    df["date"] = df["date"].astype(str)
    _d = pd.to_datetime(df["date"], format="%Y%m%d")
    df["日付"] = _d.dt.strftime("%m/%d") + "(" + _d.dt.weekday.map(lambda w: "月火水木金土日"[w]) + ")"
    df["hit"] = df["hit"].astype(bool)

    spent, ret = int(df["spent"].sum()), int(df["ret"].sum())
    c1, c2, c3 = st.columns(3)
    c1.metric("集計レース数", f"{len(df)}R")
    c2.metric("的中率", f"{df['hit'].mean() * 100:.1f}%")
    c3.metric("回収率", f"{ret / spent * 100:.0f}%" if spent else "-", f"{ret - spent:+,}円")
    st.caption("的中率＝1点でも当たったレースの割合 ／ 回収率＝払戻 ÷ 投資（100%超えでプラス）")

    t1, t2, t3, t4 = st.tabs(["📅 日別", "🏟 場別", "⭐ 自信度別", "🎫 買い目別"])
    with t1:
        st.dataframe(_summary(df.sort_values("date", ascending=False), "日付", "日付"),
                     hide_index=True, use_container_width=True)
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
            r = df["honmei_rank"].astype(str)
            n = len(r)
            st.markdown(f"**◎本命の成績**　勝率 {(r == '1').sum() / n * 100:.0f}% ／ "
                        f"連対率 {r.isin(['1', '2']).sum() / n * 100:.0f}% ／ "
                        f"複勝率 {r.isin(['1', '2', '3']).sum() / n * 100:.0f}%")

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
    if s.get("errors"):
        with st.expander(f"⚠️ エラー履歴（{len(s['errors'])}件）"):
            st.dataframe(pd.DataFrame(s["errors"]), hide_index=True, use_container_width=True)
    st.caption(f"最終更新：{s.get('updated_at', '')[:16].replace('T', ' ')}")


# ---------------------------------------------------------------- 画面
st.title("🏇 競馬AI予想ツール")
st.caption("netkeiba のデータを自動取得して、AIが印・三連単/三連複の買い目を出します（JRA中央競馬）")

with st.expander("⚙️ 設定（そのままでOK）"):
    budget = st.number_input("1レースの予算（円）", 500, 100000, 3000, step=500)
    mw = st.slider("オッズ（世間の評価）をどれだけ信じるか", 0.0, 1.0, 0.5, 0.05,
                   help="0 = AIの独自評価だけ ／ 1 = オッズだけ。プロの推奨は0.4〜0.6。")
    min_trio = st.slider("三連複の最低的中率（%）", 0.3, 5.0, 1.0, 0.1,
                         help="これより当たりにくい組み合わせは候補から外します") / 100


page = st.radio("メニュー", ["🔮 予想", "📈 成績", "🛠 状態"], horizontal=True, label_visibility="collapsed")
if page == "📈 成績":
    show_record_page(int(budget), mw)
    st.stop()
if page == "🛠 状態":
    show_status_page()
    st.stop()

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
if result:
    backtest.save_record(backtest.evaluate(pred, result, date_str))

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
    st.caption("自信度：S＝特におすすめ ／ A＝おすすめ ／ B＝押さえ（当たりやすさと期待値から判定）")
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
