"""JRA公式サイトからオッズを取る（netkeiba に断られたときの予備）。

- アクセスは1秒以上あける。403/429/503 が返ったらすぐ止める（Denied）。
- JRAのオッズページは POST（cname というページ番号）で移動する作り。
  各ページの onclick に次のページの cname が書いてあるので、それをたどる。
"""
import json
import os
import re
import sys
import time

import requests

BASE = "https://www.jra.go.jp"
URL_O = BASE + "/JRADB/accessO.html"
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36 keiba-ai-personal"
INTERVAL = 1.2
_last = [0.0]
S = requests.Session()
S.headers["User-Agent"] = UA


class Denied(Exception):
    pass


def fetch(cname=None) -> str:
    wait = INTERVAL - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.time()
    r = (S.post(URL_O, data={"cname": cname}, timeout=20) if cname else S.get(URL_O, timeout=20))
    if r.status_code in (403, 429, 503):
        raise Denied(f"HTTP {r.status_code}")
    r.raise_for_status()
    if r.encoding in (None, "ISO-8859-1"):
        r.encoding = r.apparent_encoding
    return r.text


CNAME_RE = re.compile(r"doAction\(\s*['\"]/JRADB/accessO\.html['\"]\s*,\s*['\"]([^'\"]+)['\"]")


def cnames(html: str):
    return list(dict.fromkeys(CNAME_RE.findall(html)))


def probe(outdir: str):
    """ページの作りを調べるために、数ページだけ保存する（開発用）"""
    os.makedirs(outdir, exist_ok=True)
    log = {}
    try:
        top = fetch()
        open(os.path.join(outdir, "00_top.html"), "w").write(top)
        log["top"] = cnames(top)
        meet = [c for c in log["top"] if c.startswith("pw15orl")]
        if meet:
            h = fetch(meet[-1])
            open(os.path.join(outdir, "01_meeting.html"), "w").write(h)
            log["meeting"] = cnames(h)
            races = [c for c in log["meeting"] if c.startswith("pw151")]
            if races:
                h2 = fetch(races[-1])
                open(os.path.join(outdir, "02_tanpuku.html"), "w").write(h2)
                log["tanpuku"] = cnames(h2)
                other = [c for c in log["tanpuku"] if re.match(r"pw15[2-7]", c)]
                for c in other[:4]:
                    open(os.path.join(outdir, f"03_{c[:6]}.html"), "w").write(fetch(c))
    except Exception as ex:
        log["error"] = [f"{type(ex).__name__}: {ex}"]
    json.dump(log, open(os.path.join(outdir, "cnames.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: v[:40] for k, v in log.items()}, ensure_ascii=False))


if __name__ == "__main__":
    if sys.argv[1:2] == ["probe"]:
        probe(sys.argv[2] if len(sys.argv) > 2 else "probe")
