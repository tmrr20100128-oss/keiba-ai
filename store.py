# -*- coding: utf-8 -*-
"""
SQLite への蓄積（data ブランチの db/YYYYMM.sqlite）

集めたファイル（出馬表・オッズ・予想・結果・過去レース）を、月ごとに1つのデータベースにまとめる。
GitHub に保存するので、アプリを再起動しても消えない。元のファイルは変更しない（近5走は容量が大きいので元のファイルだけに残す）。
表：races（レース） runners（出走表と着順） odds（時点ごとの単勝・複勝） predictions（モデル別の予想）
    ana（穴馬AIの評価） payouts（払戻） models（モデルの版） ／ ビュー compare（予想と結果の比較）
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from collections import defaultdict

SCHEMA_VERSION = "1"
SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE races(race_id TEXT PRIMARY KEY, date TEXT, venue TEXT, race_no INT, name TEXT, grade TEXT, surface TEXT,
  distance INT, going TEXT, weather TEXT, class_text TEXT, field_size INT, pace TEXT, result_status TEXT);
CREATE TABLE runners(race_id TEXT, horse_id TEXT, umaban INT, waku INT, name TEXT, sex TEXT, age INT, jockey TEXT,
  weight_carried REAL, body_weight INT, body_weight_diff INT, interval_weeks INT,
  rank TEXT, final_odds REAL, final_pop INT, last3f REAL, passing TEXT, PRIMARY KEY(race_id, horse_id));
CREATE TABLE odds(race_id TEXT, bucket TEXT, fetched_at TEXT, umaban INT, win REAL, place_lo REAL, place_hi REAL,
  PRIMARY KEY(race_id, bucket, umaban));
CREATE TABLE predictions(race_id TEXT, bucket TEXT, model TEXT, version TEXT, umaban INT, odds REAL, p_win REAL, p_top2 REAL,
  p_top3 REAL, mark TEXT, ai_rank INT, PRIMARY KEY(race_id, bucket, model, umaban));
CREATE TABLE ana(race_id TEXT, bucket TEXT, version TEXT, umaban INT, score INT, p_top3 REAL, market_top3 REAL, candidate INT,
  reasons TEXT, risks TEXT, PRIMARY KEY(race_id, bucket, umaban));
CREATE TABLE payouts(race_id TEXT, kind TEXT, combo TEXT, yen INT);
CREATE TABLE models(version TEXT PRIMARY KEY, kind TEXT, detail TEXT);
CREATE VIEW compare AS SELECT p.race_id, r.date, r.venue, r.race_no, p.bucket, p.model, p.version, p.umaban, u.name, p.odds,
  p.p_win, p.p_top3, p.mark, p.ai_rank, u.rank AS result_rank, a.score AS ana_score, a.candidate AS ana_candidate,
  CASE WHEN r.result_status='なし' THEN NULL WHEN u.rank IN ('1','2','3') THEN 1 ELSE 0 END AS top3
  FROM predictions p JOIN races r ON r.race_id=p.race_id
  LEFT JOIN runners u ON u.race_id=p.race_id AND u.umaban=p.umaban
  LEFT JOIN ana a ON a.race_id=p.race_id AND a.bucket=p.bucket AND a.umaban=p.umaban;
"""
CODES = ("m00", "m30", "m90", "am")


def _files(data_dir):
    """月 → レースID → そのレースのファイル"""
    out = defaultdict(lambda: defaultdict(dict))
    for kind in ("history", "entries", "odds", "predictions", "results"):
        base = os.path.join(data_dir, kind)
        for day in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            dp = os.path.join(base, day)
            for fn in sorted(os.listdir(dp)) if os.path.isdir(dp) else []:
                if fn[:12].isdigit():
                    out[day[:6]][(day, fn[:12])].setdefault(kind, []).append(os.path.join(dp, fn))
    return out


def _signature(races) -> str:
    h = hashlib.sha1(SCHEMA_VERSION.encode())
    for k in sorted(races):
        for kind in sorted(races[k]):
            for p in races[k][kind]:
                h.update(f"{kind}/{os.path.basename(p)}:{os.path.getsize(p)}".encode())
    return h.hexdigest()


def _read_sig(p):
    try:
        c = sqlite3.connect(p)
        r = c.execute("SELECT value FROM meta WHERE key='signature'").fetchone()
        c.close()
        return r[0] if r else None
    except sqlite3.Error:
        return None


def _insert(c, table, rows):
    if rows:
        c.executemany(f"INSERT OR REPLACE INTO {table} VALUES({','.join('?' * len(rows[0]))})", rows)


def _month(path, month, races, sig, read_json):
    tmp = path + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    c = sqlite3.connect(tmp)
    c.executescript(SCHEMA)
    versions = set()
    for (day, rid) in sorted(races):
        fs = races[(day, rid)]
        race = res = None
        if "history" in fs:
            d = read_json(fs["history"][0])
            race, res = d.get("race"), d.get("result")
        elif "entries" in fs:
            pick = next((p for p in fs["entries"] if "_morning" in p), fs["entries"][0])
            race = read_json(pick).get("race")
        if "results" in fs:
            res = read_json(fs["results"][0]).get("result") or res
        order = {o.get("horse_id"): o for o in (res or {}).get("order", [])}
        hs = (race or {}).get("horses", [])
        status = "なし" if not order else "全頭" if len(order) >= 0.75 * max(len(hs), 1) else "上位のみ"
        if race:
            c.execute("INSERT OR REPLACE INTO races VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (rid, day, race.get("venue"), race.get("race_no"), race.get("name"), race.get("grade"), race.get("surface"),
                       race.get("distance"), race.get("going") or (res or {}).get("going"), race.get("weather"),
                       race.get("class_text"), len(hs), (res or {}).get("pace"), status))
        rows = []
        for h in hs:
            o = order.get(h.get("horse_id"), {})
            rows.append((rid, h.get("horse_id"), o.get("umaban") or h.get("umaban"), o.get("waku") or h.get("waku"), h.get("name"),
                         h.get("sex"), h.get("age"), h.get("jockey"), h.get("weight_carried"), h.get("body_weight"),
                         h.get("body_weight_diff"), h.get("interval_weeks"),
                         o.get("rank"), o.get("odds"), o.get("pop"), o.get("last3f"), json.dumps(o.get("passing") or [])))
        _insert(c, "runners", rows)
        _insert(c, "payouts", [(rid, k, "-".join(map(str, cb)), yen) for k, v in (res or {}).get("payouts", {}).items()
                               for cb, yen in v])
        for p in fs.get("odds", []):
            s = read_json(p)
            pl = s.get("place", {})
            code = os.path.basename(p)[13:].split(".")[0]
            _insert(c, "odds", [(rid, code, s.get("meta", {}).get("fetched_at"), int(u), w,
                                 *((pl.get(str(int(u))) or [None, None])[:2])) for u, w in s.get("win", {}).items()])
        # 予想は一番新しい時点のものだけ（容量を抑える。途中の時点は元のファイルに残っている）
        latest = next((p for k in CODES for p in fs.get("predictions", []) if f"_{k}." in p), None)
        if latest:
            s, code = read_json(latest), os.path.basename(latest)[13:].split(".")[0]
            for name, m in s.get("models", {}).items():
                v = m.get("version") or s.get("meta", {}).get("model_version") or ""
                versions.add((v, name))
                rk = {x["umaban"]: i for i, x in enumerate(sorted(m["horses"], key=lambda x: -x["p_win"]), 1)}
                _insert(c, "predictions", [(rid, code, name, v, x["umaban"], x.get("odds"), x.get("p_win"), x.get("p_top2"),
                                            x.get("p_top3"), x.get("mark", ""), rk[x["umaban"]]) for x in m["horses"]])
            a = s.get("ana")
            if a:
                versions.add((a["version"], "穴馬AI"))
                _insert(c, "ana", [(rid, code, a["version"], x["umaban"], x["score"], x["p"], x["market"], int(x["cand"]),
                                    json.dumps(x.get("reasons", []), ensure_ascii=False),
                                    json.dumps(x.get("risks", []), ensure_ascii=False)) for x in a["horses"]])
    _insert(c, "models", [(v or "(記録なし)", k, "") for v, k in sorted(versions)])
    c.executemany("INSERT INTO meta VALUES(?,?)", [("signature", sig), ("month", month), ("schema", SCHEMA_VERSION)])
    c.commit()
    c.execute("VACUUM")
    c.close()
    os.replace(tmp, path)


def build(data_dir: str, read_json) -> dict:
    """中身が変わった月だけ作り直す。return 画面表示用のまとめ"""
    os.makedirs(os.path.join(data_dir, "db"), exist_ok=True)
    out = {"months": [], "updated": 0}
    for month, races in sorted(_files(data_dir).items()):
        p = os.path.join(data_dir, "db", f"{month}.sqlite")
        sig = _signature(races)
        if _read_sig(p) != sig:
            _month(p, month, races, sig, read_json)
            out["updated"] += 1
        c = sqlite3.connect(p)
        row = {"月": month, "容量": os.path.getsize(p)}
        for t in ("races", "runners", "odds", "predictions", "ana"):
            row[t] = c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        c.close()
        out["months"].append(row)
    return out
