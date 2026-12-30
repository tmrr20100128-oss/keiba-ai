# -*- coding: utf-8 -*-
"""
データ自動収集（GitHub Actions から実行）

  python collector.py entries  [YYYYMMDD]   出馬表・馬柱・初期オッズ（前日夕方／当日朝）
  python collector.py odds     [YYYYMMDD]   オッズのスナップショット＋その時点のAI予想を記録（10分ごと）
  python collector.py results  [YYYYMMDD]   着順・払戻
  python collector.py backfill [日数]       過去レースを少しずつ取得（学習用）
  python collector.py ana                   新AI・穴馬AIの学習と検証（ネットへのアクセスなし）
  python collector.py db                    SQLite への蓄積（ネットへのアクセスなし）
  python collector.py status                状態ファイルの更新だけ

保存先は環境変数 DATA_DIR（既定 ./data）。1レース1ファイルの日付別保存で、過去ファイルは書き換えない。
netkeiba が 403/429 を返したら、その回の処理をすぐ止める。
"""
from __future__ import annotations

import gzip
import json
import os
import sys
import time
import traceback
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

import requests

import scraper
import model
import backtest
import validate
import store
try:
    import anaba               # numpy が無い環境では、新AIだけ休む（今までの処理は止めない）
except ImportError:
    anaba = None
from scraper import RaceInfo, Horse, PastRace

JST = timezone(timedelta(hours=9))
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
DATA_VERSION = "1"
SOURCE = "netkeiba"
TIME_BUDGET_SEC = int(os.environ.get("TIME_BUDGET_SEC", "2400"))   # 1回の実行の上限（秒）
_started = time.time()


DENIED_EXIT = 4             # 拒否された・休止中のときの終了コード（ループはこれを見て終わる）


class AccessDenied(Exception):
    pass


# ---------------------------------------------------------------- 共通
def now_jst() -> datetime:
    return datetime.now(JST)


def meta() -> dict:
    return {"fetched_at": now_jst().isoformat(timespec="seconds"), "source": SOURCE, "data_version": DATA_VERSION}


def path(*parts) -> str:
    p = os.path.join(DATA_DIR, *parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


def write_json(p: str, obj, gz: bool = False) -> None:
    data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if gz:
        with gzip.open(p, "wb") as f:
            f.write(data)
    else:
        with open(p, "wb") as f:
            f.write(data)


def read_json(p: str):
    opener = gzip.open if p.endswith(".gz") else open
    with opener(p, "rb") as f:
        return json.loads(f.read().decode("utf-8"))


def log_issue(date: str, kind: str, race_id: str, detail: str) -> None:
    p = path("logs", f"quality_{date}.jsonl")
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": now_jst().isoformat(timespec="seconds"), "kind": kind,
                            "race_id": race_id, "detail": detail}, ensure_ascii=False) + "\n")


def guard(fn, *a, **k):
    """netkeiba へのアクセス。拒否されたら AccessDenied"""
    try:
        return fn(*a, **k)
    except requests.HTTPError as ex:
        code = ex.response.status_code if ex.response is not None else 0
        if code in (403, 429, 503):
            raise AccessDenied(f"HTTP {code}")
        raise


def out_of_time() -> bool:
    return time.time() - _started > TIME_BUDGET_SEC


# ---------------------------------------------------------------- RaceInfo の保存・復元
def race_to_dict(info: RaceInfo) -> dict:
    return asdict(info)


def dict_to_race(d: dict) -> RaceInfo:
    horses = []
    for h in d.get("horses", []):
        past = [PastRace(**p) for p in h.get("past", [])]
        hh = Horse(**{k: v for k, v in h.items() if k != "past"})
        hh.past = past
        horses.append(hh)
    info = RaceInfo(**{k: v for k, v in d.items() if k != "horses"})
    info.horses = horses
    return info


def check_entries(date: str, info: RaceInfo) -> None:
    rid = info.race_id
    if len(info.horses) < 2:
        log_issue(date, "出走馬不足", rid, f"{len(info.horses)}頭")
    ids = [h.horse_id for h in info.horses]
    if len(ids) != len(set(ids)):
        log_issue(date, "馬ID重複", rid, "")
    nums = [h.umaban for h in info.horses if h.umaban]
    if len(nums) != len(set(nums)):
        log_issue(date, "馬番重複", rid, "")
    if info.field_size and len(info.horses) > info.field_size:
        log_issue(date, "頭数不一致", rid, f"取得{len(info.horses)} / 表記{info.field_size}")
    if not rid.startswith(date[:4]):
        log_issue(date, "レースID不整合", rid, "")


# ---------------------------------------------------------------- 新AI・穴馬AI（model.py とは独立）
def load_ana_model():
    """毎晩学習したモデルがあれば使う（無ければプログラムに同梱のもの）"""
    p = os.path.join(DATA_DIR, "stats", "ana_model.json")
    if anaba and os.path.exists(p):
        anaba.set_model(read_json(p))


def ana_analyze(info, bias, rdate):
    """新AIの分析。騎手の成績表はここだけで使い、今までの予想の計算には影響させない"""
    if not anaba:
        return None
    keep = model.JOCKEY_STATS
    try:
        p = os.path.join(DATA_DIR, "stats", "jockeys.json")
        model.JOCKEY_STATS = read_json(p) if os.path.exists(p) else keep
        return anaba.analyze(info, bias, rdate)
    finally:
        model.JOCKEY_STATS = keep


def ana_block(a) -> dict:
    return {"version": a["version"], "horses": [
        {"umaban": x["umaban"], "score": x["score"], "p": round(x["ana"], 5), "market": round(x["market3"], 5), "cand": x["cand"],
         "reasons": x["reasons"], "risks": x["risks"]} for x in a["horses"] if x["ana"] is not None]}


def ana_record(info, bias, rdate, result):
    """成績用：新AIの◎と穴馬候補が実際にどうだったか。学習に使った日のレースは記録しない"""
    a = ana_analyze(info, bias, rdate)
    if not a or int(rdate.strftime("%Y%m%d")) <= a["trained_to"]:
        return None
    rank = {o["umaban"]: str(o["rank"]) for o in result["order"]}
    fuku = {c[0]: yen for c, yen in result["payouts"].get("複勝", [])}
    row = lambda x, p: [x["umaban"], rank.get(x["umaban"], "着外"), x["pop"], x["odds"], round(p, 4), fuku.get(x["umaban"], 0)]
    best = max(a["horses"], key=lambda x: x["p1"])
    return {"version": a["version"], "win": row(best, best["p1"]), "top3": row(a["horses"][0], a["horses"][0]["p3"]),
            "cand": [row(x, x["ana"]) for x in a["horses"] if x["cand"]],
            "low_top3": sum(1 for x in a["horses"] if x["ana"] is not None and fuku.get(x["umaban"]))}


def cmd_ana() -> str:
    if not anaba:
        return "numpyが無いため休み"
    mdl, bt = anaba.build(DATA_DIR, read_json, dict_to_race)
    bt["updated_at"] = now_jst().isoformat(timespec="seconds")
    p = path("stats", "ana_model.json")
    bt["adopted"] = bool(bt["ok"])
    if bt["ok"]:                   # 一番新しい期間で今のAIや人気より悪くなったら、前のモデルのまま使う
        write_json(p, mdl)
    old = read_json(p) if os.path.exists(p) else None
    bt["using"] = f'{old["method"]}/{old["trained_to"]}' if old else "同梱モデル"
    write_json(path("stats", "ana_validation.json"), bt)
    return f'{bt["races"]}R{"" if bt["ok"] else "（成績が基準に届かず、前のモデルを継続）"}'


def cmd_db() -> str:
    out = store.build(DATA_DIR, read_json)
    out["updated_at"] = now_jst().isoformat(timespec="seconds")
    write_json(path("stats", "db.json"), out)
    return f'{len(out["months"])}か月分（更新{out["updated"]}）'


# ---------------------------------------------------------------- 出馬表
def cmd_entries(date: str) -> int:
    races = guard(scraper.get_race_list, date)
    stage = "morning" if now_jst().strftime("%Y%m%d") == date else "eve"
    saved = 0
    for r in races:
        if out_of_time():
            break
        rid = r["race_id"]
        p = path("entries", date, f"{rid}_{stage}.json.gz")
        if os.path.exists(p):
            continue
        try:
            info, _, _ = guard(scraper.get_race, rid, with_combo_odds=False)
        except AccessDenied:
            raise
        except Exception as ex:
            log_issue(date, "出馬表取得失敗", rid, str(ex)[:200])
            continue
        check_entries(date, info)
        write_json(p, {"meta": {**meta(), "stage": stage, "draw_fixed": scraper.draw_fixed(info)},
                       "race": race_to_dict(info)}, gz=True)
        saved += 1
        try:   # 前日オッズでの自信度。オッズがまだ無い（土曜の朝など）ときはAIの能力評価だけで出す。
               # レース一覧の表示用（成績の記録には使わない）
            rdate = datetime.strptime(date, "%Y%m%d").date()
            mw = 0.5 if len([h for h in info.horses if h.odds]) >= 3 else 0.0
            pred = model.predict(info, {}, {}, market_weight=mw, race_date=rdate)
            update_summary(date, rid, "前日" if stage == "eve" else "朝", pred)
        except Exception as ex:
            log_issue(date, "自信度まとめ失敗", rid, str(ex)[:200])
    return saved


def load_entries(date: str, rid: str):
    for stage in ("morning", "eve"):
        p = os.path.join(DATA_DIR, "entries", date, f"{rid}_{stage}.json.gz")
        if os.path.exists(p):
            return read_json(p)
    return None


# ---------------------------------------------------------------- レース一覧用の自信度まとめ
SUMMARY_ORDER = ["前日", "朝", "90分前", "30分前", "直前"]


def update_summary(date: str, rid: str, at: str, pred) -> None:
    """その日のレースごとの自信度を1つのファイルにまとめる（アプリのレース一覧で使う）。
    新しい時点（前日→朝→90分前→30分前→直前）の予想で上書きする"""
    p = path("predictions", date, "summary.json")
    s = read_json(p) if os.path.exists(p) else {"races": {}}
    old = s["races"].get(rid)
    if old and SUMMARY_ORDER.index(old.get("at", "前日")) > SUMMARY_ORDER.index(at):
        return
    hon = max(pred.evals, key=lambda e: e.p_win)
    ana = next((e for e in pred.evals if e.mark == "☆"), None)
    jk = model.jiku_horse(pred)
    s["races"][rid] = {"conf": pred.confidence[:1], "at": at, "hon": hon.horse.umaban,
                       "hon_name": hon.horse.name, "hon_top3": round(hon.p_top3, 3),
                       "hon_win": round(hon.p_win, 3),
                       "ana": ana.horse.umaban if ana else None, "ana_name": ana.horse.name if ana else "",
                       "jiku": jk.horse.umaban if jk else None, "jiku_name": jk.horse.name if jk else "",
                       "jiku_odds": jk.horse.odds if jk else None}
    s["updated_at"] = now_jst().isoformat(timespec="seconds")
    write_json(p, s)


# ---------------------------------------------------------------- オッズのスナップショット
BUCKET_CODE = {"朝": "am", "90分前": "m90", "30分前": "m30", "直前": "m00"}


def bucket_of(mtp: float, now: datetime):
    """発走までの分数 → 記録区分"""
    if 60 <= mtp <= 120:
        return "90分前"
    if 15 <= mtp < 45:
        return "30分前"
    if 0 <= mtp < 15:
        return "直前"
    if mtp > 150 and now.hour >= 8:
        return "朝"
    return None


def cmd_odds(date: str) -> int:
    now = now_jst()
    races = guard(scraper.get_race_list, date)
    saved = 0
    for r in races:
        if out_of_time() or not r.get("time"):
            continue
        rid = r["race_id"]
        hh, mm = map(int, r["time"].split(":"))
        post = datetime(int(date[:4]), int(date[4:6]), int(date[6:]), hh, mm, tzinfo=JST)
        mtp = (post - now).total_seconds() / 60
        b = bucket_of(mtp, now)
        if b is None:
            continue
        p = path("odds", date, f"{rid}_{BUCKET_CODE[b]}.json.gz")
        if os.path.exists(p):
            continue      # 同じ区分は1回だけ（重複保存しない）
        status, win = guard(scraper.get_odds, rid, 1)
        if scraper.odds_limited(status):
            # netkeiba にオッズの取得を制限された → この回はここで止めて、次の回（数分後）にまた試す
            log_issue(date, "オッズ取得を制限されたので中断", rid, f"{b} status=limit")
            break
        if not win:
            log_issue(date, "オッズ取得失敗", rid, f"{b} status={status}")
            continue
        _, trio = guard(scraper.get_odds, rid, 7)
        place = {str(k): list(v) for k, v in guard(scraper.get_place_odds, rid).items()}
        wide = {}
        if b != "朝":
            _, w = guard(scraper.get_wide_odds, rid)
            wide = {f"{x:02d}{y:02d}": list(v) for (x, y), v in w.items()}
        tri = {}
        if b in ("30分前", "直前"):
            _, tri = guard(scraper.get_odds, rid, 8)
        fetched = now_jst()
        snap = {"meta": {**meta(), "bucket": b, "post_time": post.isoformat(timespec="minutes"),
                         "minutes_to_post": round((post - fetched).total_seconds() / 60, 1), "status": status},
                "win": win, "place": place, "wide": wide, "trio": trio, "trifecta": tri}
        if (post - fetched).total_seconds() < 0:
            log_issue(date, "取得時刻が発走後", rid, b)
            snap["meta"]["after_post"] = True
        write_json(p, snap, gz=True)
        saved += 1
        try:
            record_prediction(date, rid, b, snap, races)
        except Exception as ex:
            log_issue(date, "予想記録失敗", rid, f"{b}: {str(ex)[:200]}")
    return saved


def local_result(date: str, rid: str):
    p = os.path.join(DATA_DIR, "results", date, f"{rid}.json")
    res = read_json(p)["result"] if os.path.exists(p) else None
    return res if scraper.result_complete(res) else None      # 払戻が抜けた途中の結果は使わない


def record_prediction(date: str, rid: str, bucket: str, snap: dict, races: list = None) -> None:
    """そのスナップショット時点のオッズだけを使ってAI予想を記録（未来情報を使わない）"""
    ent = load_entries(date, rid)
    if ent is None:
        info, _, _ = guard(scraper.get_race, rid, with_combo_odds=False)
    else:
        info = dict_to_race(ent["race"])
        scraper.dedupe_horses(info)
        nums = [h for h in info.horses if h.umaban]
        if nums and len(nums) < len(info.horses):
            info.horses = nums
    if not all(h.umaban for h in info.horses):
        return
    win = snap["win"]
    for h in info.horses:
        h.odds = win.get(str(h.umaban)) or win.get(f"{h.umaban:02d}")
    info.horses = [h for h in info.horses if h.odds]
    if len(info.horses) < 3:
        return
    # その時点で確定していた同じ日のレース結果だけで馬場傾向を出す（未来の情報は使わない）
    bias = None
    target = next((r for r in (races or []) if r["race_id"] == rid), None)
    if target:
        bias = model.bias_for(target, races, lambda x: local_result(date, x))
    rdate = datetime.strptime(date, "%Y%m%d").date()
    out = {"meta": {**meta(), "bucket": bucket, "odds_fetched_at": snap["meta"]["fetched_at"],
                    "bias": bias}, "models": {}}
    for name, mw in (("A_能力のみ", 0.0), ("B_市場のみ", 1.0), ("C_統合", 0.5)):
        pred = model.predict(info, snap["trio"], snap["trifecta"], market_weight=mw, bias=bias, race_date=rdate)
        if name == "C_統合":
            try:
                update_summary(date, rid, bucket, pred)
            except Exception as ex:
                log_issue(date, "自信度まとめ失敗", rid, str(ex)[:200])
        out["models"][name] = {
            "confidence": pred.confidence[:1],
            "horses": [{"umaban": e.horse.umaban, "horse_id": e.horse.horse_id, "odds": e.horse.odds,
                        "p_win": round(e.p_win, 5), "p_top3": round(e.p_top3, 5), "mark": e.mark}
                       for e in pred.evals],
            "tickets": [{"group": g, "kind": t.kind, "combo": list(t.combo), "prob": round(t.prob, 6),
                         "odds": t.odds, "odds_estimated": t.odds_estimated, "ev": round(t.ev, 3),
                         "stake": t.stake, "rank": t.rank}
                        for g, ts in (("main", pred.main), ("rival", pred.rival),
                                      ("longshot", pred.longshot), ("trio", pred.trio_value)) for t in ts],
        }
    out["meta"]["model_version"] = model.MODEL_VERSION
    try:       # 新AI・穴馬AI（今までの予想とは別に記録。失敗しても今までの記録は残す）
        a = ana_analyze(info, bias, rdate)
        if a:
            out["models"]["D_新AI"] = {"version": a["version"], "confidence": "", "tickets": [], "horses": [
                {"umaban": x["umaban"], "odds": x["odds"], "p_win": round(x["p1"], 5), "p_top2": round(x["p2"], 5),
                 "p_top3": round(x["p3"], 5), "mark": ""} for x in a["horses"]]}
            out["ana"] = ana_block(a)
    except Exception as ex:
        log_issue(date, "新AIの記録失敗", rid, str(ex)[:200])
    write_json(path("predictions", date, f"{rid}_{BUCKET_CODE[bucket]}.json.gz"), out, gz=True)


# ---------------------------------------------------------------- 結果
def partial_result(date: str, rid: str, res: dict) -> bool:
    """結果に上位の馬しか入っていないか（出馬表の頭数と比べる）"""
    ent = load_entries(date, rid)
    return bool(ent) and len(res.get("order", [])) < 0.75 * len(ent["race"].get("horses", []))


def waited(p: str, minutes: int) -> bool:
    try:
        return now_jst() - datetime.fromisoformat(read_json(p)["meta"]["fetched_at"]) >= timedelta(minutes=minutes)
    except Exception:
        return True


def cmd_results(date: str) -> int:
    races = guard(scraper.get_race_list, date)
    saved = 0
    now = now_jst()
    for r in races:
        if out_of_time():
            break
        rid = r["race_id"]
        p = path("results", date, f"{rid}.json")
        old = local_result(date, rid)
        if old and partial_result(date, rid, old) and waited(p, 30) and (
                now.date() - datetime.strptime(date, "%Y%m%d").date()).days <= 3:
            pass          # 確定直後で上位の馬しか載っていなかった結果は、30分以上あけて取り直す
        elif old and (old.get("passing_checked") or any(o.get("passing") for o in old["order"])
                    or (now.date() - datetime.strptime(date, "%Y%m%d").date()).days > 3):
            continue      # 取得済み（通過順が抜けた直近の結果だけ、1回だけ取り直す）
        if date == now.strftime("%Y%m%d") and r.get("time"):
            hh, mm = map(int, r["time"].split(":"))
            post = datetime(int(date[:4]), int(date[4:6]), int(date[6:]), hh, mm, tzinfo=JST)
            if (now - post).total_seconds() < 8 * 60:
                continue      # まだ確定していないので取りに行かない
        res = guard(scraper.get_result, rid)
        if not res:
            continue      # まだ確定していない
        if not res["payouts"].get("3連単"):
            log_issue(date, "払戻欠損", rid, "3連単なし")
        res["passing_checked"] = True
        write_json(p, {"meta": meta(), "result": res})
        saved += 1
    return saved


# ---------------------------------------------------------------- 過去データの取得（学習用）
RECORD_BUDGET = 3000


def latest_snapshot(date: str, rid: str):
    for code in ("m00", "m30", "m90", "am"):
        p = os.path.join(DATA_DIR, "odds", date, f"{rid}_{code}.json.gz")
        if os.path.exists(p):
            return read_json(p)
    return None


def cmd_records(date: str) -> int:
    """
    結果が出たレースを、レース前に記録したオッズ（一番新しいもの）で予想し直して成績を保存（ネットへのアクセスなし）
    ツールに表示しているのと同じ予想（オッズ重視0.5・予算3000円のフォーメーション）
    """
    rdir = os.path.join(DATA_DIR, "results", date)
    if not os.path.isdir(rdir):
        return 0
    rp = path("records", f"{date}.json")
    recs = read_json(rp) if os.path.exists(rp) else {}
    done = sorted(f[:12] for f in os.listdir(rdir))
    need_ana = lambda r: anaba is not None and "ana" not in r
    pending = [r for r in done if r not in recs or "t3" not in recs[r] or need_ana(recs[r])]
    if not pending:
        return 0
    try:
        races = scraper.get_race_list(date)
    except Exception:
        races = []
    added = 0
    for rid in pending:
        result = local_result(date, rid)
        if not result:                 # 確定前の途中の結果を保存していたレースは取り直し、成績も計算し直す
            result = guard(scraper.get_result, rid)
            if not result:
                continue
            write_json(path("results", date, f"{rid}.json"), {"meta": meta(), "result": result})
            recs.pop(rid, None)
        snap = latest_snapshot(date, rid)
        ent = load_entries(date, rid)
        if not result or not snap or ent is None:
            if rid in recs:
                recs[rid].setdefault("t3", None)
                recs[rid].setdefault("ana", None)
                added += 1
            continue
        info = dict_to_race(ent["race"])
        scraper.dedupe_horses(info)
        nums = [h for h in info.horses if h.umaban]
        if nums and len(nums) < len(info.horses):
            info.horses = nums
        if not all(h.umaban for h in info.horses):
            continue
        win, place = snap.get("win", {}), snap.get("place", {})
        for h in info.horses:
            h.odds = win.get(str(h.umaban)) or win.get(f"{h.umaban:02d}")
            p = place.get(str(h.umaban))
            if p:
                h.place_lo, h.place_hi = p[0], p[1]
        info.horses = [h for h in info.horses if h.odds]
        if len(info.horses) < 3:
            continue
        ranked = sorted(info.horses, key=lambda x: x.odds)
        for i, h in enumerate(ranked, 1):
            h.popularity = i
        target = next((r for r in races if r["race_id"] == rid), None)
        bias = model.bias_for(target, races, lambda x: local_result(date, x)) if target else None
        try:
            ana = ana_record(info, bias, datetime.strptime(date, "%Y%m%d").date(), result)
        except Exception as ex:
            log_issue(date, "新AIの成績失敗", rid, str(ex)[:200])
            ana = None
        if rid in recs and "t3" in recs[rid]:      # 今までの成績は変えずに、新AIの欄だけ足す
            recs[rid]["ana"] = ana
            added += 1
            continue
        pred = model.predict(info, snap.get("trio", {}), snap.get("trifecta", {}), market_weight=0.5,
                             budget=RECORD_BUDGET, bias=bias,
                             race_date=datetime.strptime(date, "%Y%m%d").date())
        if rid in recs:                # 前に記録したレースは、成績を変えずに「結果」タブ用の欄だけ足す
            recs[rid]["t3"] = backtest.trifecta_row(pred, result)
            recs[rid]["ana"] = ana
            added += 1
            continue
        rec = backtest.evaluate(pred, result, date, RECORD_BUDGET)
        rec["odds_bucket"] = snap.get("meta", {}).get("bucket", "")
        rec["source"] = "auto"
        rec["ana"] = ana
        recs[rid] = rec
        added += 1
    if added:
        write_json(rp, recs)
    return added


def cmd_validate() -> int:
    """過去レースで予想の要素ごとの効き目を確かめて stats/validation.json に保存（ネットへのアクセスなし）"""
    out = validate.run(DATA_DIR, read_json, dict_to_race)
    out["model_version"] = model.MODEL_VERSION
    out["updated_at"] = now_jst().isoformat(timespec="seconds")
    write_json(path("stats", "validation.json"), out)
    try:   # 勝率モデル（条件付きロジット）の学習と検証（stats/winrate_model.json, winrate_validation.json）
        import winrate
        mdl, rep = winrate.build(DATA_DIR, read_json, dict_to_race)
        rep["updated_at"] = now_jst().isoformat(timespec="seconds")
        write_json(path("stats", "winrate_model.json"), mdl)
        write_json(path("stats", "winrate_validation.json"), rep)
    except Exception as ex:
        log_issue(now_jst().strftime("%Y%m%d"), "勝率モデル失敗", "", str(ex)[:200])
    try:   # トラックバイアス：画面用の基準値と検証（stats/trackbias.json、予想には入れず表示だけ）
        import trackbias
        prm, tbr = trackbias.build(DATA_DIR, read_json, dict_to_race)
        write_json(path("stats", "trackbias.json"), {**prm, "validation": tbr,
                                                     "updated_at": now_jst().isoformat(timespec="seconds")})
    except Exception as ex:
        log_issue(now_jst().strftime("%Y%m%d"), "トラックバイアス検証失敗", "", str(ex)[:200])
    try:   # 弱点分析と穴馬の選び方の検証（stats/weakness.json）
        import weakness
        wk = weakness.run(DATA_DIR, read_json, dict_to_race)
        wk["model_version"] = model.MODEL_VERSION
        wk["updated_at"] = now_jst().isoformat(timespec="seconds")
        write_json(path("stats", "weakness.json"), wk)
    except Exception as ex:
        log_issue(now_jst().strftime("%Y%m%d"), "弱点分析失敗", "", str(ex)[:200])
    return out.get("races", 0)


def cmd_jockeys() -> int:
    """集めた過去レース（history）から騎手の成績表を作って stats/jockeys.json に保存（ネットへのアクセスなし）"""
    races = []
    root = os.path.join(DATA_DIR, "history")
    for day in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        for f in os.listdir(os.path.join(root, day)):
            try:
                d = read_json(os.path.join(root, day, f))
                races.append((d.get("race", {}), d.get("result")))
            except Exception:
                continue
    stats = model.build_jockey_stats(races)
    stats["races"] = len(races)
    stats["updated_at"] = now_jst().isoformat(timespec="seconds")
    write_json(path("stats", "jockeys.json"), stats)
    return len(stats.get("jockeys", {}))


def cmd_backfill(scan_days: int) -> int:
    state_p = path("state", "backfill.json")
    state = read_json(state_p) if os.path.exists(state_p) else {}
    cursor = state.get("cursor") or (now_jst() - timedelta(days=2)).strftime("%Y%m%d")
    stop_at = os.environ.get("BACKFILL_UNTIL", "20220101")
    d = datetime.strptime(cursor, "%Y%m%d")
    saved = 0
    for _ in range(scan_days):
        ds = d.strftime("%Y%m%d")
        if ds < stop_at or out_of_time():
            break
        races = guard(scraper.get_race_list, ds)
        done_all = True
        for r in races:
            if out_of_time():
                done_all = False
                break
            rid = r["race_id"]
            p = path("history", ds, f"{rid}.json.gz")
            if os.path.exists(p):
                continue
            try:
                info = guard(scraper.get_shutuba_past, rid)
                res = guard(scraper.get_result, rid)
            except AccessDenied:
                raise
            except Exception as ex:
                log_issue(ds, "過去データ取得失敗", rid, str(ex)[:200])
                continue
            if not res:
                continue
            check_entries(ds, info)
            # 馬柱ページのオッズはレース確定後の最終オッズ → 予想時点の特徴量には使わない印を付ける
            if not info.going and res.get("going"):
                info.going = res["going"]      # 出馬表に馬場が無いときは結果ページの馬場を使う
            write_json(p, {"meta": {**meta(), "odds_type": "final_after_race"},
                           "race": race_to_dict(info), "result": res}, gz=True)
            saved += 1
        if not done_all:
            break
        d -= timedelta(days=1)
        state["cursor"] = d.strftime("%Y%m%d")
        write_json(state_p, state)
    return saved


# ---------------------------------------------------------------- 状態ファイル
def count(dirname: str, suffix: str = "") -> tuple[int, int, str]:
    base = os.path.join(DATA_DIR, dirname)
    n = size = 0
    last = ""
    if not os.path.isdir(base):
        return 0, 0, ""
    for day in sorted(os.listdir(base)):
        dp = os.path.join(base, day)
        if not os.path.isdir(dp):
            continue
        for fn in os.listdir(dp):
            if fn.endswith(suffix):
                n += 1
                size += os.path.getsize(os.path.join(dp, fn))
        last = day
    return n, size, last


def update_status(job: str, ok: bool, message: str) -> None:
    p = path("status.json")
    st = read_json(p) if os.path.exists(p) else {"jobs": {}, "errors": []}
    st["jobs"][job] = {"at": now_jst().isoformat(timespec="seconds"), "ok": ok, "message": message}
    if not ok:
        st["errors"] = ([{"at": now_jst().isoformat(timespec="seconds"), "job": job, "message": message}]
                        + st.get("errors", []))[:20]
    total = 0
    for key in ("entries", "odds", "predictions", "results", "history"):
        n, size, last = count(key, ".json.gz" if key == "predictions" else "")   # まとめファイルは数えない
        st[key] = {"files": n, "bytes": size, "last_day": last}
        total += size
    hb = os.path.join(DATA_DIR, "state", "backfill.json")
    st["backfill_cursor"] = read_json(hb).get("cursor") if os.path.exists(hb) else None
    rd = os.path.join(DATA_DIR, "records")
    st["records_days"] = sorted(f[:8] for f in os.listdir(rd) if f.endswith(".json")) if os.path.isdir(rd) else []
    st["total_bytes"] = total
    st["warning"] = "データ容量が800MBを超えました。古いオッズ履歴の整理を検討してください。" if total > 800e6 else ""
    st["updated_at"] = now_jst().isoformat(timespec="seconds")
    write_json(p, st)


# ---------------------------------------------------------------- 入口
COOLDOWN_HOURS = 3          # アクセスを拒否されたら、この時間は netkeiba に一切アクセスしない
NET_JOBS = ("entries", "odds", "results", "records", "hasraces", "backfill")


def blocked_until():
    p = path("status.json")
    st = read_json(p) if os.path.exists(p) else {}
    v = st.get("blocked_until")
    try:
        t = datetime.fromisoformat(v) if v else None
        if t is None:          # 休止の記録がない古い形式：最後に拒否された時刻から数える
            t = next((datetime.fromisoformat(e["at"]) + timedelta(hours=COOLDOWN_HOURS)
                      for e in st.get("errors", []) if "拒否されたため停止" in e.get("message", "")), None)
    except ValueError:
        return None
    return t if t and t > now_jst() else None


def set_blocked():
    p = path("status.json")
    st = read_json(p) if os.path.exists(p) else {"jobs": {}, "errors": []}
    st["blocked_until"] = (now_jst() + timedelta(hours=COOLDOWN_HOURS)).isoformat(timespec="seconds")
    write_json(p, st)


def main(argv):
    job = argv[1] if len(argv) > 1 else "status"
    arg = argv[2] if len(argv) > 2 else ""
    today = now_jst().strftime("%Y%m%d")
    try:
        load_ana_model()
    except Exception:
        pass
    bu = blocked_until() if job in NET_JOBS else None
    if bu:   # 拒否された直後は、何度も叩かずに休む
        update_status(job, False, f"netkeibaにアクセスを拒否されたので {bu.strftime('%H:%M')} まで休止中")
        print("cooling down")
        sys.exit(DENIED_EXIT)
    try:
        if job == "entries":
            # 引数なし：18時以降なら翌日分、朝なら当日分
            date = arg or ((now_jst() + timedelta(days=1)).strftime("%Y%m%d") if now_jst().hour >= 12 else today)
            n = cmd_entries(date)   # 出馬表に含まれる単勝オッズが「前日オッズ」になる
            msg = f"{date} 出馬表 {n}件"
        elif job == "odds":
            n = cmd_odds(arg or today)
            msg = f"{arg or today} オッズ {n}件"
        elif job == "results":
            date = arg or today
            n = cmd_results(date)
            msg = f"{date} 結果 {n}件"
            try:
                m = cmd_records(date)
                yd = (datetime.strptime(date, "%Y%m%d") - timedelta(days=1)).strftime("%Y%m%d")
                m += cmd_records(yd)
                for f in sorted(os.listdir(path("records"))):      # 「結果」タブ用の欄がまだない過去の日
                    if f.endswith(".json") and f[:8] not in (date, yd):
                        m += cmd_records(f[:8])
                msg += f"・成績 {m}件"
            except AccessDenied:
                raise
            except Exception as ex:
                msg += f"・成績の計算失敗（{str(ex)[:80]}）"
        elif job == "records":
            msg = f"{arg or today} 成績 {cmd_records(arg or today)}件"
        elif job == "hasraces":
            # 今日が開催日なら 0、開催がなければ 3 で終了（ループ実行の判定用）
            races = guard(scraper.get_race_list, arg or today)
            print(f"races={len(races)}")
            sys.exit(0 if races else 3)
        elif job == "backfill":
            n = cmd_backfill(int(arg or os.environ.get("BACKFILL_SCAN_DAYS", "14")))
            msg = f"過去データ {n}レース"
            try:
                msg += f"・騎手成績 {cmd_jockeys()}人"
            except Exception as ex:
                msg += f"・騎手成績の更新失敗（{str(ex)[:80]}）"
            try:
                msg += f"・検証 {cmd_validate()}R"
            except Exception as ex:
                msg += f"・検証の失敗（{str(ex)[:80]}）"
            for label, fn in (("新AI", cmd_ana), ("DB", cmd_db)):
                try:
                    msg += f"・{label} {fn()}"
                except Exception as ex:
                    msg += f"・{label}の失敗（{str(ex)[:80]}）"
        elif job == "validate":
            msg = f"検証 {cmd_validate()}R"
        elif job == "ana":
            msg = f"新AI {cmd_ana()}"
        elif job == "db":
            msg = f"DB {cmd_db()}"
        elif job == "jockeys":
            msg = f"騎手成績 {cmd_jockeys()}人"
        else:
            msg = "状態更新"
        update_status(job, True, msg)
        print(msg)
    except AccessDenied as ex:
        set_blocked()
        update_status(job, False, f"netkeibaにアクセスを拒否されたため停止しました（{ex}）。{COOLDOWN_HOURS}時間は再アクセスしません")
        print("access denied; stopped")
        sys.exit(DENIED_EXIT)
    except Exception as ex:
        update_status(job, False, f"{type(ex).__name__}: {str(ex)[:200]}")
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv)
