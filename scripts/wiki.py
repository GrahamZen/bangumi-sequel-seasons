"""第 1、2 集同时播出的作品: 由番組維基 (bgm.wiki) 的排期算出, 整份覆盖 wiki 分支的 premiere.tsv.

客户端用它纠正首周连播两集的番: Bangumi 常把第 2 集记在一周后, 之后每集都晚记一周; 表里有这部、而 Bangumi 仍记第 2 集比第 1 集晚一周时,
客户端把第 2 集起提前一周。只发布算出的这一件事 (哪部、第 1 集哪天), 不转存原始排期。

每天取前一周到之后四周 (一周一个请求, 共 5 个): 第 1 集落在「前一周 ~ 之后三周」的部按这次取到的重新判断 (第 2 集也在取的范围里),
其余照上一份留着, 第 1 集早于 PRUNE_DAYS 天前的删掉 (两季连播的番也播完了)。

用法: BGMWIKI_TOKEN=<令牌> python3 scripts/wiki.py <上一份 premiere.tsv (没有就给个不存在的路径)> <输出>
令牌只放进请求头, 不打印。
"""
import datetime
import json
import os
import sys
import time
import urllib.request

API = "https://bgm.wiki/api/schedule/window"
UA = "premiere-facts/1.0"
DAY_MS = 86_400_000
WEEK_MS = 7 * DAY_MS
BACK_WEEKS = 1  # 往前取几周: 刚播的那一周排期还可能改
AHEAD_WEEKS = 4  # 往后取几周
DECIDE_AHEAD_WEEKS = 3  # 第 1 集在之后几周以内才判断 (第 2 集照常隔一周也还在取的范围里)
SAME_MS = 2 * DAY_MS  # 第 1、2 集相隔不到这么久算同时播出
PRE_RELEASE = {"AnimeFesta", "U-NEXT", "unext"}  # 先行几周 / 几小时的平台: 只是先行, 不算这一集的播出
PRUNE_DAYS = 200
JST = datetime.timezone(datetime.timedelta(hours=9))
HEADER = "# premiere v1: 第 1、2 集同时播出的作品, 由番組維基 (bgm.wiki) 的排期算出, 见 main 分支 README"


def fetch_window(token, start_ms, end_ms):
    req = urllib.request.Request(f"{API}?from={start_ms}&to={end_ms}",
                                 headers={"Authorization": f"Bearer {token}", "User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.loads(r.read().decode("utf-8"))
    events = body.get("events")
    if not isinstance(events, list):
        raise ValueError("排期接口没有 events")
    return events


def episode_times(events):
    """bgm id -> {集 sort -> 这一集的播出时刻 (毫秒)}: 先行平台以外最早的一条"""
    times = {}
    for e in events:
        bgm, sort, ts = e.get("bgmId"), e.get("episodeSort"), e.get("eventTsMs")
        if not isinstance(bgm, int) or sort is None or not isinstance(ts, int):
            continue
        platform = e.get("platform") or {}
        if (platform.get("key") or platform.get("text")) in PRE_RELEASE:
            continue
        eps = times.setdefault(bgm, {})
        sort = float(sort)
        eps[sort] = min(eps.get(sort, ts), ts)
    return times


def read_previous(path):
    entries = {}
    if not os.path.exists(path):
        return entries
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line or line.startswith("#") or line.startswith("bgm_id\t"):
                continue
            bgm, first = line.split("\t")[:2]
            entries[int(bgm)] = first
    return entries


def main():
    previous_path, out_path = sys.argv[1], sys.argv[2]
    token = os.environ.get("BGMWIKI_TOKEN", "").strip()
    if not token:
        sys.exit("没有 BGMWIKI_TOKEN")
    now = int(time.time() * 1000)
    start = now // DAY_MS * DAY_MS - BACK_WEEKS * WEEK_MS
    end = start + (BACK_WEEKS + AHEAD_WEEKS) * WEEK_MS
    events = []
    for week_start in range(start, end, WEEK_MS):
        events += fetch_window(token, week_start, week_start + WEEK_MS)
        time.sleep(2)
    times = episode_times(events)

    entries = read_previous(previous_path)
    decide_end = now + DECIDE_AHEAD_WEEKS * WEEK_MS
    decided = set()
    same = 0
    for bgm, eps in times.items():
        first = eps.get(1.0)
        if first is None or not (start <= first < decide_end):
            continue
        decided.add(bgm)
        second = eps.get(2.0)
        if second is not None and abs(second - first) < SAME_MS:
            same += 1
            entries[bgm] = datetime.datetime.fromtimestamp(first / 1000, JST).date().isoformat()
        else:
            entries.pop(bgm, None)
    # 上一份记着、第 1 集在判断范围里、这次排期里却没有的 (改期、删了): 先拿掉, 重新进范围时再判断
    def jst_date(ms):
        return datetime.datetime.fromtimestamp(ms / 1000, JST).date().isoformat()
    entries = {bgm: first for bgm, first in entries.items()
               if bgm in decided or not (jst_date(start) <= first < jst_date(decide_end))}
    cutoff = (datetime.datetime.now(JST) - datetime.timedelta(days=PRUNE_DAYS)).date().isoformat()
    entries = {bgm: first for bgm, first in entries.items() if first >= cutoff}

    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(HEADER + "\n")
        f.write("bgm_id\tfirst_air\n")
        for bgm, first in sorted(entries.items(), key=lambda kv: (kv[1], kv[0])):
            f.write(f"{bgm}\t{first}\n")
    print(f"排期 {len(events)} 条; 第 1 集在判断范围里的 {len(decided)} 部, 其中同时播出 {same} 部; 表里共 {len(entries)} 部")


if __name__ == "__main__":
    main()
