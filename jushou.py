"""重賞の過去10年分（出馬表＋各馬の近5走＋結果）を集める（一時的な取得用）。
netkeiba への接続は scraper の決まり（1秒以上の間隔、拒否されたら止める）に従う。"""
import gzip
import json
import os
import sys
from dataclasses import asdict

import scraper


def race_dict(info):
    d = asdict(info)
    return d


def fetch(name_key: str, ids: list, outdir: str):
    os.makedirs(outdir, exist_ok=True)
    log = []
    for year, cands in ids:
        got = False
        for rid in cands:
            try:
                info = scraper.get_shutuba_past(rid)
            except Exception as ex:
                log.append({"year": year, "rid": rid, "error": f"{type(ex).__name__}: {ex}"[:200]})
                if "403" in str(ex) or "Denied" in type(ex).__name__:
                    return log
                continue
            if not info or name_key not in (info.name or ""):
                log.append({"year": year, "rid": rid, "skip": info.name if info else None})
                continue
            res = None
            try:
                res = scraper.get_result(rid)
            except Exception as ex:
                log.append({"year": year, "rid": rid, "result_error": str(ex)[:200]})
            with gzip.open(os.path.join(outdir, f"{year}.json.gz"), "wt", encoding="utf-8") as f:
                json.dump({"race": race_dict(info), "result": res}, f, ensure_ascii=False)
            log.append({"year": year, "rid": rid, "name": info.name, "horses": len(info.horses), "result": bool(res)})
            got = True
            break
        if not got:
            log.append({"year": year, "missing": True})
    return log


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "jushou/kinpai"
    ids = [(y, [f"{y}06010111", f"{y}06010211"]) for y in range(2017, 2028)]
    log = fetch("金杯", ids, out)
    with open(os.path.join(out, "log.json"), "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=1)
    print(json.dumps(log, ensure_ascii=False))
