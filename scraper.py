# -*- coding: utf-8 -*-
"""
netkeiba からレース情報を取得するモジュール

取得するもの
  - 開催日のレース一覧（場・R・レース名・発走時刻・コース）
  - 馬柱（5走表示）：血統・厩舎・脚質・間隔・予想オッズ・騎手・斤量・近5走
  - 出馬表：枠番・馬番（枠順確定後）・当日馬体重
  - オッズAPI：単勝 / 三連複 / 三連単（発売開始後）

※ サーバーに負担をかけないよう、1リクエストごとに間隔を空け、結果をキャッシュします。
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field, asdict
from typing import Optional

import requests
from bs4 import BeautifulSoup

BASE = "https://race.netkeiba.com"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "ja,en;q=0.8",
}
REQUEST_INTERVAL = 1.0  # 秒。短くしすぎないこと

VENUES = {
    "01": "札幌", "02": "函館", "03": "福島", "04": "新潟", "05": "東京",
    "06": "中山", "07": "中京", "08": "京都", "09": "阪神", "10": "小倉",
}

_session = requests.Session()
_session.headers.update(HEADERS)
_last_request = 0.0
_cache: dict[str, tuple[float, bytes]] = {}


# ---------------------------------------------------------------- HTTP
def _get(url: str, ttl: float = 300) -> bytes:
    """GET（キャッシュ・間隔制御つき）"""
    global _last_request
    now = time.time()
    if url in _cache and now - _cache[url][0] < ttl:
        return _cache[url][1]
    wait = REQUEST_INTERVAL - (now - _last_request)
    if wait > 0:
        time.sleep(wait)
    r = _session.get(url, timeout=20)
    _last_request = time.time()
    r.raise_for_status()
    _cache[url] = (time.time(), r.content)
    return r.content


def _decode(raw: bytes) -> str:
    head = raw[:3000].decode("ascii", "ignore").lower()
    m = re.search(r'charset=["\']?([a-z0-9_\-]+)', head)
    if not m:
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("euc-jp", errors="replace")
    enc = m.group(1)
    try:
        return raw.decode(enc, errors="replace")
    except LookupError:
        return raw.decode("euc-jp", errors="replace")


def _soup(url: str, ttl: float = 300) -> BeautifulSoup:
    return BeautifulSoup(_decode(_get(url, ttl)), "lxml")


def _txt(el) -> str:
    return " ".join(el.stripped_strings) if el is not None else ""


def _num(s: str) -> Optional[float]:
    try:
        return float(str(s).replace(",", ""))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- データ構造
@dataclass
class PastRace:
    date: str = ""
    venue: str = ""
    finish: Optional[int] = None      # 着順（中止などは None）
    finish_raw: str = ""
    race_name: str = ""
    grade: str = ""
    surface: str = ""                  # 芝 / ダ / 障
    distance: Optional[int] = None
    time: str = ""
    going: str = ""                    # 良 / 稍 / 重 / 不
    field_size: Optional[int] = None
    gate: Optional[int] = None
    popularity: Optional[int] = None
    jockey: str = ""
    weight_carried: Optional[float] = None
    passing: list = field(default_factory=list)  # 通過順位
    last3f: Optional[float] = None     # 上がり3F
    body_weight: Optional[int] = None
    body_weight_diff: Optional[int] = None
    margin: Optional[float] = None     # 勝ち馬との差（秒）。勝った場合はマイナス（2着との差）


@dataclass
class Horse:
    horse_id: str = ""
    name: str = ""
    waku: Optional[int] = None
    umaban: Optional[int] = None
    sire: str = ""
    dam: str = ""
    damsire: str = ""
    trainer: str = ""
    style: str = ""                    # 逃 / 先 / 差 / 追 （netkeiba 表記）
    interval: str = ""                 # 中N週 / 連闘 / 初出走 など
    interval_weeks: Optional[int] = None
    sex: str = ""
    age: Optional[int] = None
    jockey: str = ""
    weight_carried: Optional[float] = None
    odds: Optional[float] = None
    popularity: Optional[int] = None
    place_lo: Optional[float] = None   # 複勝オッズ（下限）
    place_hi: Optional[float] = None   # 複勝オッズ（上限）
    body_weight: Optional[int] = None
    body_weight_diff: Optional[int] = None
    rest_note: str = ""                # 休養明け・鉄砲成績など
    past: list = field(default_factory=list)
    scratched: bool = False


@dataclass
class RaceInfo:
    race_id: str = ""
    name: str = ""
    grade: str = ""
    venue: str = ""
    race_no: int = 0
    start_time: str = ""
    surface: str = ""
    distance: Optional[int] = None
    direction: str = ""
    course_note: str = ""
    weather: str = ""
    going: str = ""
    class_text: str = ""
    field_size: Optional[int] = None
    horses: list = field(default_factory=list)
    odds_status: str = ""              # yoso(予想) / middle(発売中) / result(確定) など

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


# ---------------------------------------------------------------- レース一覧
def get_race_list(kaisai_date: str) -> list[dict]:
    """kaisai_date='YYYYMMDD' のレース一覧"""
    soup = _soup(f"{BASE}/top/race_list_sub.html?kaisai_date={kaisai_date}", ttl=600)
    races = []
    seen = set()
    for a in soup.find_all("a", href=True):
        m = re.search(r"race_id=(\d{12})", a["href"])
        if not m or "shutuba" not in a["href"] and "result" not in a["href"]:
            continue
        rid = m.group(1)
        if rid in seen:
            continue
        seen.add(rid)
        text = _txt(a)
        r_no = int(rid[10:12])
        venue = VENUES.get(rid[4:6], rid[4:6])
        tm = re.search(r"(\d{1,2}:\d{2})", text)
        cs = re.search(r"([芝ダ障])\s*(\d{3,4})m", text)
        heads = re.search(r"(\d+)頭", text)
        name = re.sub(r"^\d+R\s*", "", text)
        name = re.split(r"\s\d{1,2}:\d{2}", name)[0].strip()
        races.append({
            "race_id": rid, "venue": venue, "race_no": r_no, "name": name,
            "time": tm.group(1) if tm else "",
            "course": f"{cs.group(1)}{cs.group(2)}m" if cs else "",
            "heads": int(heads.group(1)) if heads else None,
        })
    races.sort(key=lambda r: (r["venue"], r["race_no"]))
    return races


# ---------------------------------------------------------------- 近走の解析
_PAST_RE = {
    "date_venue": re.compile(r"(\d{4}\.\d{2}\.\d{2})\s+(\S+?)\s+(\d+|中|取|除|失|降)\b"),
    "course": re.compile(r"([芝ダ障])(\d{3,4})"),
    "time": re.compile(r"(\d{1,2}:\d{2}\.\d)"),
    "going": re.compile(r"(?<![\u4e00-\u9fff])(良|稍|重|不)(?![\u4e00-\u9fff])"),
    "heads": re.compile(r"(\d+)頭\s+(\d+)番\s+(\d+)人\s+(\S+)\s+(\d{2}\.\d)"),
    "pass": re.compile(r"((?:\d{1,2}-)*\d{1,2})\s+\((\d{2}\.\d)\)"),
    "bw": re.compile(r"(\d{3})\(([+\-]?\d+|前計不|計不)\)"),
    "margin": re.compile(r"\((-?\d+\.\d)\)"),
}
GRADE_TOKENS = ["GIII", "GII", "GI", "JpnIII", "JpnII", "JpnI", "G3", "G2", "G1",
                "L", "OP", "重賞", "3勝", "2勝", "1勝", "未勝利", "新馬", "未出走"]


def parse_past_cell(td) -> Optional[PastRace]:
    text = _txt(td)
    m = _PAST_RE["date_venue"].search(text)
    if not m:
        return None
    p = PastRace(date=m.group(1), venue=m.group(2), finish_raw=m.group(3))
    p.finish = int(m.group(3)) if m.group(3).isdigit() else None

    race_a = td.find("a", href=re.compile(r"/race/\d{12}"))
    if race_a is not None:
        parts = list(race_a.stripped_strings)
        p.race_name = parts[0] if parts else ""
        for t in parts[1:]:
            if t in GRADE_TOKENS:
                p.grade = t
    if not p.grade:
        for g in GRADE_TOKENS:
            if re.search(rf"\s{re.escape(g)}\s", f" {text} "):
                p.grade = g
                break
    if not p.grade:
        for g in ["未勝利", "新馬", "1勝", "2勝", "3勝"]:
            if g in p.race_name:
                p.grade = g

    rest = text[m.end():]
    if (c := _PAST_RE["course"].search(rest)):
        p.surface, p.distance = c.group(1), int(c.group(2))
    if (t := _PAST_RE["time"].search(rest)):
        p.time = t.group(1)
        after_time = rest[t.end():]
        if (g := _PAST_RE["going"].search(after_time[:6])):
            p.going = g.group(1)
    if (h := _PAST_RE["heads"].search(rest)):
        p.field_size, p.gate, p.popularity = int(h.group(1)), int(h.group(2)), int(h.group(3))
        p.jockey, p.weight_carried = h.group(4), float(h.group(5))
    if (pa := _PAST_RE["pass"].search(rest)):
        p.passing = [int(x) for x in pa.group(1).split("-")]
        p.last3f = float(pa.group(2))
    if (bw := _PAST_RE["bw"].search(rest)):
        p.body_weight = int(bw.group(1))
        p.body_weight_diff = int(bw.group(2)) if re.fullmatch(r"[+\-]?\d+", bw.group(2)) else None
    margins = _PAST_RE["margin"].findall(rest)
    if margins:
        mg = float(margins[-1])
        if p.last3f is not None and len(margins) == 1 and mg == p.last3f:
            mg = None
        if mg is not None:
            # 勝った馬は2着馬との差が表示される → マイナス扱い
            p.margin = -abs(mg) if p.finish == 1 else abs(mg)
    return p


# ---------------------------------------------------------------- 馬柱（5走）
def _parse_horse_row(tr) -> Optional[Horse]:
    tds = tr.find_all("td", recursive=False)
    if not tds:
        return None
    h = Horse()
    info_td = None
    for td in tds:
        if td.find("a", href=re.compile(r"/horse/\w+")) and not td.find("a", href=re.compile(r"/race/\d{12}")):
            info_td = td
            break
    if info_td is None:
        return None

    # 枠・馬番（先頭のセルに数字があれば）
    nums = []
    for td in tds[:3]:
        t = _txt(td)
        nums.append(int(t) if t.isdigit() else None)
    if len(nums) >= 2:
        h.waku, h.umaban = nums[0], nums[1]

    a = info_td.find("a", href=re.compile(r"/horse/\w+"))
    h.name = a.get_text(strip=True)
    h.horse_id = re.search(r"/horse/(\w+)", a["href"]).group(1)
    strings = list(info_td.stripped_strings)
    try:
        i = strings.index(h.name)
        h.sire = strings[i - 1] if i > 0 else ""
        h.dam = strings[i + 1] if i + 1 < len(strings) else ""
    except ValueError:
        pass
    ds = re.search(r"\(([^()]+)\)", " ".join(strings))
    if ds and "人気" not in ds.group(1):
        h.damsire = ds.group(1)
    tr_a = info_td.find("a", href=re.compile(r"/trainer/"))
    if tr_a:
        h.trainer = tr_a.get_text(strip=True)
    info_text = " ".join(strings)
    if (st := re.search(r"(?:^|\s)(逃|先|差|追|大|好|自)(?=\s)", info_text)):
        h.style = st.group(1)
    if (iv := re.search(r"(中\d+週|連闘|初出走|\d+ヵ月半?休養)", info_text)):
        h.interval = iv.group(1)
        w = re.search(r"中(\d+)週", h.interval)
        h.interval_weeks = int(w.group(1)) if w else (0 if h.interval == "連闘" else None)
    if (od := re.search(r"(\d+(?:\.\d+)?)\s*\((\d+)人気\)", info_text)):
        h.odds, h.popularity = float(od.group(1)), int(od.group(2))
    if "取消" in info_text or "除外" in info_text:
        h.scratched = True

    # 騎手セル
    j_td = None
    for td in tds:
        if td.find("a", href=re.compile(r"/jockey/")) and not td.find("a", href=re.compile(r"/race/\d{12}")):
            j_td = td
            break
    if j_td is not None:
        jt = _txt(j_td)
        if (sa := re.search(r"([牡牝セ])(\d+)", jt)):
            h.sex, h.age = sa.group(1), int(sa.group(2))
        h.jockey = j_td.find("a", href=re.compile(r"/jockey/")).get_text(strip=True)
        if (w := re.search(r"(\d{2}\.\d)", jt)):
            h.weight_carried = float(w.group(1))

    # 近走・休養メモ
    for td in tds:
        if td is info_td or td is j_td:
            continue
        if td.find("a", href=re.compile(r"/race/\d{12}")):
            pr = parse_past_cell(td)
            if pr:
                h.past.append(pr)
        else:
            t = _txt(td)
            if "休養" in t or "鉄砲" in t:
                h.rest_note = t
    return h


def _parse_race_header(soup: BeautifulSoup, race_id: str) -> RaceInfo:
    info = RaceInfo(race_id=race_id, venue=VENUES.get(race_id[4:6], ""), race_no=int(race_id[10:12]))
    name_el = soup.select_one(".RaceName")
    if name_el is not None:
        parts = list(name_el.stripped_strings)
        info.name = parts[0] if parts else ""
        info.grade = next((p for p in parts[1:] if p in GRADE_TOKENS), "")
        # アイコン（class名）でグレード表記されている場合
        if not info.grade:
            icon = name_el.select_one("[class*=Icon_GradeType]")
            if icon is not None:
                cls = " ".join(icon.get("class", []))
                gm = {"Icon_GradeType1": "GI", "Icon_GradeType2": "GII", "Icon_GradeType3": "GIII",
                      "Icon_GradeType5": "OP", "Icon_GradeType15": "L"}
                for k, v in gm.items():
                    if re.search(rf"{k}\b", cls):
                        info.grade = v
    else:
        title = soup.title.get_text() if soup.title else ""
        info.name = title.split("|")[0].strip()
    d1 = _txt(soup.select_one(".RaceData01"))
    d2 = _txt(soup.select_one(".RaceData02"))
    if not d1:  # 予備：ページ全体から探す
        whole = soup.get_text(" ")
        m = re.search(r"\d{1,2}:\d{2}発走\s*/\s*[芝ダ障][^\n]{0,40}", whole)
        d1 = m.group(0) if m else ""
        m2 = re.search(r"\d+回\s*\S+\s*\d+日目[^\n]{0,80}", whole)
        d2 = m2.group(0) if m2 else ""
    if (m := re.search(r"(\d{1,2}:\d{2})発走", d1)):
        info.start_time = m.group(1)
    if (m := re.search(r"([芝ダ障])\s*(\d{3,4})m", d1)):
        info.surface, info.distance = m.group(1), int(m.group(2))
    if (m := re.search(r"\d{3,4}m\s*\(?\s*([右左直])", d1)):
        info.direction = m.group(1)
    info.course_note = "外" if re.search(r"\d{3,4}m.{0,4}外", d1) else ("内" if re.search(r"\d{3,4}m.{0,4}内", d1) else "")
    if (m := re.search(r"天候\s*[:：]\s*(\S+)", d1)):
        info.weather = m.group(1)
    if (m := re.search(r"馬場\s*[:：]\s*(\S+)", d1)):
        info.going = m.group(1)[0]
    elif (g := going_from_text(d1)):
        info.going = g
    info.class_text = d2
    if (m := re.search(r"(\d+)頭", d2)):
        info.field_size = int(m.group(1))
    if not info.grade:
        for g, key in [("GI", r"\(G1\)|ＧⅠ"), ("GII", r"\(G2\)"), ("GIII", r"\(G3\)"), ("L", r"\(L\)")]:
            if soup.title and re.search(key, soup.title.get_text()):
                info.grade = g
    return info


def get_shutuba_past(race_id: str) -> RaceInfo:
    soup = _soup(f"{BASE}/race/shutuba_past.html?race_id={race_id}", ttl=300)
    info = _parse_race_header(soup, race_id)
    rows = soup.select("tr.HorseList")
    if not rows:
        rows = [tr for tr in soup.find_all("tr") if tr.find("a", href=re.compile(r"/horse/\w+"))]
    for tr in rows:
        h = _parse_horse_row(tr)
        if h:
            info.horses.append(h)
    dedupe_horses(info)
    return info


def dedupe_horses(info: RaceInfo) -> None:
    """同じ馬がページ内に重複して載っている場合に1頭にまとめる（情報の多い行を残す）"""
    best: dict = {}
    order = []
    for h in info.horses:
        key = h.horse_id or h.name
        score = (1 if h.umaban else 0, len(h.past), 1 if h.odds else 0)
        if key not in best:
            order.append(key)
            best[key] = (score, h)
        elif score > best[key][0]:
            best[key] = (score, h)
    info.horses = [best[k][1] for k in order]


def _merge_shutuba(info: RaceInfo) -> None:
    """出馬表ページから 枠・馬番・当日馬体重・取消 を補完"""
    try:
        soup = _soup(f"{BASE}/race/shutuba.html?race_id={info.race_id}", ttl=120)
    except Exception:
        return
    by_id = {h.horse_id: h for h in info.horses}
    rows = soup.select("tr.HorseList") or [tr for tr in soup.find_all("tr") if tr.find("a", href=re.compile(r"/horse/\w+"))]
    for tr in rows:
        a = tr.find("a", href=re.compile(r"/horse/\w+"))
        if not a:
            continue
        hid = re.search(r"/horse/(\w+)", a["href"]).group(1)
        h = by_id.get(hid)
        if not h:
            continue
        tds = tr.find_all("td", recursive=False)
        nums = [(_txt(td)) for td in tds[:2]]
        if len(nums) == 2 and nums[0].isdigit() and nums[1].isdigit():
            h.waku, h.umaban = int(nums[0]), int(nums[1])
        t = _txt(tr)
        if (bw := re.search(r"(\d{3})\s*\(([+\-]?\d+)\)", t)):
            h.body_weight, h.body_weight_diff = int(bw.group(1)), int(bw.group(2))
        if "取消" in t or "除外" in t or "Cancel" in " ".join(tr.get("class", [])):
            h.scratched = True


# ---------------------------------------------------------------- オッズ
def get_odds(race_id: str, bet_type: int) -> tuple[str, dict]:
    """
    bet_type: 1=単勝, 7=三連複, 8=三連単
    return (status, {key: odds})   key は馬番（単勝）か '010203' 形式
    """
    url = f"{BASE}/api/api_get_jra_odds.html?race_id={race_id}&type={bet_type}&action=update"
    try:
        data = json.loads(_get(url, ttl=60).decode("utf-8", "replace"))
    except Exception:
        return "NG", {}
    status = data.get("status", "NG")
    d = data.get("data")
    if not isinstance(d, dict):
        return status, {}
    odds = d.get("odds", {}).get(str(bet_type), {}) or {}
    out = {}
    for k, v in odds.items():
        val = _num(v[0]) if isinstance(v, list) and v else None
        if val and val > 0:
            # 単勝・複勝の馬番は "01" と "1" の両方の形式があるので "1" にそろえる
            out[str(int(k)) if bet_type in (1, 2) and str(k).isdigit() else k] = val
    return status, out


def odds_limited(status: str) -> bool:
    """netkeiba にオッズの取得を制限されている（status=limit）"""
    return status == "limit"


def get_place_odds(race_id: str) -> dict:
    """複勝オッズ {馬番: (下限, 上限)}。発売前は空"""
    url = f"{BASE}/api/api_get_jra_odds.html?race_id={race_id}&type=2&action=update"
    try:
        data = json.loads(_get(url, ttl=60).decode("utf-8", "replace"))
    except Exception:
        return {}
    d = data.get("data")
    if not isinstance(d, dict) or data.get("status") in ("yoso", "NG", "limit"):
        return {}
    out = {}
    for k, v in (d.get("odds", {}).get("2", {}) or {}).items():
        if isinstance(v, list) and len(v) >= 2:
            lo, hi = _num(v[0]), _num(v[1])
            if lo and lo > 0:
                out[int(k)] = (lo, hi or lo)
    return out


def get_wide_odds(race_id: str) -> tuple[str, dict]:
    """ワイドのオッズ (status, {(小さい馬番, 大きい馬番): (下限, 上限)})。発売前・制限中は空"""
    url = f"{BASE}/api/api_get_jra_odds.html?race_id={race_id}&type=5&action=update"
    try:
        data = json.loads(_get(url, ttl=60).decode("utf-8", "replace"))
    except Exception:
        return "NG", {}
    status = data.get("status", "NG")
    d = data.get("data")
    if not isinstance(d, dict) or status in ("yoso", "NG", "limit"):
        return status, {}
    out = {}
    for k, v in (d.get("odds", {}).get("5", {}) or {}).items():
        if len(k) == 4 and k.isdigit() and isinstance(v, list) and len(v) >= 2:
            lo, hi = _num(v[0]), _num(v[1])
            if lo and lo > 0:
                out[tuple(sorted((int(k[:2]), int(k[2:]))))] = (lo, hi or lo)
    return status, out


def get_race(race_id: str, with_combo_odds: bool = True, light: bool = False) -> tuple[RaceInfo, dict, dict]:
    """
    レースの全データ取得
    return (RaceInfo, 三連複オッズ, 三連単オッズ)
    """
    info = get_shutuba_past(race_id)
    if not light:
        _merge_shutuba(info)
    status, win = get_odds(race_id, 1)
    info.odds_status = status

    # 出走しなかった登録馬（馬番なし）を除く
    numbered = [h for h in info.horses if h.umaban]
    if numbered and len(numbered) < len(info.horses):
        info.horses = numbered
    # レース後は結果ページの馬番・枠番を正とする
    if status == "result" or not numbered:
        res = get_result(race_id)
        if res:
            by_id = {o["horse_id"]: o for o in res["order"]}
            runners = []
            for h in info.horses:
                o = by_id.get(h.horse_id)
                if o:
                    h.umaban, h.waku = o["umaban"], o["waku"] or h.waku
                    if o.get("odds"):
                        h.odds = o["odds"]
                    runners.append(h)
            if runners:
                info.horses = runners
    has_umaban = all(h.umaban for h in info.horses if not h.scratched)
    if has_umaban and win:
        for h in info.horses:
            key = str(h.umaban)
            if key in win or f"{h.umaban:02d}" in win:
                key = key if key in win else f"{h.umaban:02d}"
                h.odds = win[key]
        ranked = sorted([h for h in info.horses if h.odds], key=lambda x: x.odds)
        for i, h in enumerate(ranked, 1):
            h.popularity = i
    if not has_umaban:
        # 枠順確定前は仮番号（並び順）を振る
        for i, h in enumerate(info.horses, 1):
            h.umaban = h.umaban or i
    if has_umaban and status not in ("yoso", "NG", "limit"):
        place = get_place_odds(race_id)
        for h in info.horses:
            if h.umaban in place:
                h.place_lo, h.place_hi = place[h.umaban]
    trio, tri = {}, {}
    if with_combo_odds and has_umaban and status not in ("yoso", "NG", "limit"):
        _, trio = get_odds(race_id, 7)
        _, tri = get_odds(race_id, 8)
    info.horses = [h for h in info.horses if not h.scratched]
    return info, trio, tri


def draw_fixed(info: RaceInfo) -> bool:
    return all(h.waku for h in info.horses)


# ---------------------------------------------------------------- レース結果
def going_from_text(t: str) -> str:
    """「10:00発走 / ダ1200m 右 / 曇 / 重 / …」のように「馬場:」の見出しが無い書き方から馬場状態（良/稍/重/不）を取る"""
    m = re.search(r"(?:^|[/／])\s*(良|稍重|稍|重|不良|不)\s*(?=[/／]|$)", t)
    return m.group(1)[0] if m else ""


def parse_corner(text: str) -> dict:
    """「1 (14,16)(3,5)13-(9,15)」のような通過順を {馬番: 順位} にする。
    かっこ内は横並び（同じ順位）、「-」「=」は差が開いたという印なので順位には関係ない"""
    pos, out, i = 1, {}, 0
    t = re.sub(r"[^\d(),\-=*]", ",", text)
    while i < len(t):
        c = t[i]
        if c == "(":
            j = t.find(")", i)
            j = len(t) if j < 0 else j
            nums = [int(x) for x in re.findall(r"\d+", t[i + 1:j])]
            for n in nums:
                out.setdefault(n, pos)
            pos += len(nums)
            i = j + 1
        elif c.isdigit():
            m = re.match(r"\d+", t[i:])
            out.setdefault(int(m.group()), pos)
            pos += 1
            i += len(m.group())
        else:
            i += 1
    return out


def corner_positions(soup) -> list:
    """「コーナー通過順位」の表から、コーナーごとの {馬番: 順位} のリスト（通ったコーナーの順）"""
    res = []
    for tb in soup.find_all("table"):
        ths = tb.find_all("th")
        if not ths or not any("コーナー" in th.get_text() for th in ths):
            continue
        for tr in tb.find_all("tr"):
            th, td = tr.find("th"), tr.find("td")
            if th is None or td is None or "コーナー" not in th.get_text():
                continue
            d = parse_corner(td.get_text(" ", strip=True))
            if len(d) >= 2:
                res.append(d)
        if res:
            break
    return res


def result_complete(res: Optional[dict]) -> bool:
    """払戻が3連系までそろった、確定後の結果かどうか"""
    return bool(res and res["payouts"].get("3連複"))


def get_result(race_id: str) -> Optional[dict]:
    """
    確定したレース結果と払戻を取得。まだ結果が無ければ None
    return {
      "order": [{"rank": "1", "umaban": 10, "name": "..", "pop": 2, "odds": 4.8}, ...],
      "payouts": {"単勝": [((10,), 480)], "3連複": [((9,10,16), 11370)], "3連単": [((10,9,16), 39270)], ...}
    }
    """
    try:
        soup = _soup(f"{BASE}/race/result.html?race_id={race_id}", ttl=120)
        if not soup.select("tr.HorseList"):
            return None
    except Exception:
        return None
    order = []
    rows = soup.select("table#All_Result_Table tr.HorseList") or soup.select("tr.HorseList")
    for tr in rows:
        a = tr.find("a", href=re.compile(r"/horse/\w+"))
        tds = tr.find_all("td", recursive=False)
        if not a or len(tds) < 3:
            continue
        rank = _txt(tds[0])
        um = _txt(tds[2])
        if not um.isdigit():
            continue
        t = [_txt(td) for td in tds]
        pop = odds = last3f = None
        passing = []
        oi = None
        for i, v in enumerate(t):
            if re.fullmatch(r"\d+\.\d", v) and i > 7 and odds is None:
                odds, oi = float(v), i
                if i > 0 and t[i - 1].isdigit():
                    pop = int(t[i - 1])
        if oi is not None:
            for v in t[oi + 1:oi + 4]:
                if last3f is None and re.fullmatch(r"\d{2}\.\d", v):
                    last3f = float(v)
                elif not passing and re.fullmatch(r"\d{1,2}(-\d{1,2})*", v):
                    passing = [int(x) for x in v.split("-")]
        hid = re.search(r"/horse/(\w+)", a["href"]).group(1)
        order.append({"rank": rank, "umaban": int(um), "waku": int(_txt(tds[1])) if _txt(tds[1]).isdigit() else None,
                      "horse_id": hid, "name": a.get_text(strip=True), "pop": pop, "odds": odds,
                      "last3f": last3f, "passing": passing})
    if not order or not any(o["rank"] == "1" for o in order):
        return None
    d1 = soup.select_one(".RaceData01")
    going = ""
    if d1:
        t1 = d1.get_text(" ", strip=True)
        m = re.search(r"馬場\s*[:：]\s*(\S)", t1)
        going = m.group(1) if m else going_from_text(t1)
    # 馬ごとの「コーナー通過順」欄が空のときは、下の「コーナー通過順位」の表から作る
    if not any(o["passing"] for o in order):
        corners = corner_positions(soup)
        if corners:
            for o in order:
                o["passing"] = [c[o["umaban"]] for c in corners if o["umaban"] in c]

    payouts: dict = {}
    for tr in soup.find_all("tr"):
        th = tr.find("th")
        if th is None:
            continue
        kind = th.get_text(strip=True)
        if kind not in ("単勝", "複勝", "枠連", "馬連", "ワイド", "馬単", "3連複", "3連単"):
            continue
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        nums = [int(x) for x in re.findall(r"\d+", _txt(tds[0]))]
        yens = [int(x.replace(",", "")) for x in re.findall(r"([\d,]+)円", _txt(tds[1]))]
        size = {"単勝": 1, "複勝": 1, "枠連": 2, "馬連": 2, "ワイド": 2, "馬単": 2, "3連複": 3, "3連単": 3}[kind]
        combos = [tuple(nums[i:i + size]) for i in range(0, len(nums), size)]
        payouts[kind] = list(zip(combos, yens))
    if not result_complete({"payouts": payouts}):
        return None      # 1着だけが先に出ている途中の画面。払戻がそろうまで「まだ結果なし」とみなす
    order.sort(key=lambda o: (0, int(o["rank"])) if o["rank"].isdigit() else (1, 99))
    whole = soup.get_text(" ")
    pm = re.search(r"ペース\s*[:：]\s*([HMS])", whole)
    return {"order": order, "payouts": payouts, "pace": pm.group(1) if pm else "", "going": going}
