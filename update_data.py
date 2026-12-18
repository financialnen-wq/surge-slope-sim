"""빈 날짜의 일봉 종가를 네이버 금융에서 받아 data.js 에 이어붙인다 (표준 라이브러리만 사용).

- 마지막 저장일 이후 거래일만 새로 받는다. 최근 3일은 확정 종가로 덮어쓴다.
- 액면분할 등으로 과거 가격이 달라진 종목(4거래일 전 종가가 1% 넘게 다름)은 연초부터 다시 받는다.
- 오늘 봉은 평일 15:40 이후에만 반영(장중 가격이 저장되는 것을 막음).
"""
import datetime as dt
import json
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE / "data.js"
URL = ("https://fchart.stock.naver.com/siseJson.naver?symbol={code}&requestType=1"
       "&startTime={a}&endTime={b}&timeframe=day")
ROW = re.compile(r'\["(\d{8})",\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+)')


def load():
    t = DATA.read_text(encoding="utf-8")
    return json.loads(t[t.index("=") + 1:].strip().rstrip(";"))


def save(d):
    tmp = DATA.with_suffix(".tmp")
    tmp.write_text("window.SURGE_DATA=" + json.dumps(d, ensure_ascii=False, separators=(",", ":")) + ";\n",
                   encoding="utf-8")
    tmp.replace(DATA)


def fetch(code, a, b, tries=3):
    """{YYYY-MM-DD: 종가}. 실패하면 None."""
    for k in range(tries):
        try:
            req = urllib.request.Request(URL.format(code=code, a=a.replace("-", ""), b=b.replace("-", "")),
                                         headers={"User-Agent": "Mozilla/5.0"})
            txt = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "ignore")
            return {f"{m[0][:4]}-{m[0][4:6]}-{m[0][6:]}": float(m[4]) for m in ROW.findall(txt)}
        except Exception:
            time.sleep(1 + k)
    return None


def run(progress=print, now=None):
    now = now or dt.datetime.now()
    d = load()
    dates, stocks = d["dates"], d["stocks"]
    last = dates[-1]
    today = now.strftime("%Y-%m-%d")
    closed = now.weekday() < 5 and (now.hour, now.minute) >= (15, 40)
    a = (dt.date.fromisoformat(last) - dt.timedelta(days=10)).isoformat()
    ref = fetch("005930", a, today)
    if not ref:
        raise RuntimeError("네이버 금융에 연결하지 못했습니다. 인터넷 상태를 확인하세요.")
    new = [x for x in sorted(ref) if x > last and (x < today or closed)]
    progress(f"새로 받을 날짜: {', '.join(new)}" if new else "새 날짜는 없습니다. 최근 3일 종가만 확정값으로 점검합니다.")
    chk = len(dates) - 4                      # 4거래일 전 종가로 분할·수정주가 변경 감지
    start = dates[chk - 1]
    full_from = dates[0]
    n_done, failed, refetched, fixed = [0], [], [], [0]

    def work(s):
        rows = fetch(s[0], start, today)
        n_done[0] += 1
        if n_done[0] % 100 == 0:
            progress(f"받는 중 {n_done[0]}/{len(stocks)}")
        if rows is None:
            return s, None, None
        if dates[chk] in rows and s[4][chk] and abs(rows[dates[chk]] / s[4][chk] - 1) > 0.01:
            return s, rows, fetch(s[0], full_from, today)    # 과거까지 바뀜 → 전체 재수집
        return s, rows, None

    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(work, stocks))
    if sum(1 for _, r, _ in res if r is None) > len(stocks) * 0.3:
        raise RuntimeError("실패한 종목이 너무 많아 저장하지 않았습니다. 잠시 뒤 다시 시도하세요.")
    all_dates = dates + new
    for s, rows, full in res:
        c = s[4]
        if rows is None:
            failed.append(s[0])
            c.extend([c[-1]] * len(new))                           # 못 받은 종목은 직전가 유지
            continue
        if full:
            refetched.append(s[0])
            c[:] = []
            p = None
            for x in all_dates:
                p = full.get(x, p)
                c.append(int(round(p)) if p else 0)
            if c[0] == 0:                                          # 앞부분 빈 값은 첫 유효가로 채움
                f = next((v for v in c if v), 0)
                c[:] = [v or f for v in c]
            continue
        for x in dates[-3:]:                                       # 최근 3일은 확정 종가로 보정
            if x in rows and c[dates.index(x)] != int(round(rows[x])):
                c[dates.index(x)] = int(round(rows[x]))
                fixed[0] += 1
        for x in new:
            c.append(int(round(rows[x])) if x in rows else c[-1])
    d["dates"] = all_dates
    d["asof"] = all_dates[-1]
    d["updated"] = now.strftime("%Y-%m-%d %H:%M")
    save(d)
    progress(f"완료: {len(new)}일 추가, 최근 종가 보정 {fixed[0]}건, 기준일 {d['asof']}, 실패 {len(failed)}종목, 분할 보정 {len(refetched)}종목")
    return {"added": len(new), "asof": d["asof"], "failed": len(failed), "refetched": len(refetched)}


if __name__ == "__main__":
    run()
