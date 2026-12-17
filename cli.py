# -*- coding: utf-8 -*-
"""
画面なしで動作確認するためのコマンド
  python cli.py 20261220            → その日のレース一覧
  python cli.py 202606050611        → そのレースの予想
"""
import sys

import scraper
import model

arg = sys.argv[1] if len(sys.argv) > 1 else ""
if len(arg) == 8:
    for r in scraper.get_race_list(arg):
        print(r["race_id"], r["venue"], f'{r["race_no"]}R', r["name"], r["time"], r["course"])
elif len(arg) == 12:
    info, trio, tri = scraper.get_race(arg)
    print(f"{info.venue}{info.race_no}R {info.name} {info.grade} {info.surface}{info.distance}m {len(info.horses)}頭")
    pred = model.predict(info, trio, tri)
    for e in sorted(pred.evals, key=lambda e: -e.p_win):
        h = e.horse
        print(f"{e.mark or '  '} {h.umaban:>2} {h.name:<12} {h.jockey:<6} {h.odds or '-':>6}倍  "
              f"勝率{e.p_win*100:5.1f}%  3着内{e.p_top3*100:4.0f}%  {e.runstyle}")
    print("\n展開:", pred.pace_forecast, "/", pred.summary)
    for lab, ts, sep in [("本線", pred.main, "→"), ("対抗", pred.rival, "→"), ("穴", pred.longshot, "→"),
                         ("三連複(期待値順)", pred.trio_value, "-")]:
        print(f"\n[{lab}]")
        for t in ts:
            star = "*" if t.odds_estimated else ""
            print(f"  {sep.join(map(str, t.combo)):<10} 的中率{t.prob*100:5.2f}%  {t.odds:>8.1f}倍{star}  期待値{t.ev:4.2f}  {t.stake}円")
else:
    print(__doc__)
