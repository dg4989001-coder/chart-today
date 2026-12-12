#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
차트로 보는 오늘 — 일일 데이터 수집기

데이터 경로:
  - 스냅샷: 네이버 새 API
  - 일봉: 네이버 일봉 API 우선 → 야후 → pykrx
  - 뉴스: 네이버페이증권 종목 뉴스 API (picked 종목만)

종목 선정: 『언덕을 넘을 때 산다』 매수 전 체크리스트 기반 필터
"""
from __future__ import annotations
import ast, io, json, os, re, sys, time, traceback
import datetime as dt
import pandas as pd, numpy as np
import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA, OUT = f"{ROOT}/data", f"{ROOT}/out"
os.makedirs(DATA, exist_ok=True); os.makedirs(OUT, exist_ok=True)

KST = dt.timezone(dt.timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
      "Accept-Language": "ko-KR,ko;q=0.9"}

N_LARGE      = 1
# 2026-10-03: 애드센스 2차 거절(사유 미공개) 대응 — 공개 글 87편 중 78편이 같은 틀의
# 자동 생성 글이라 Google 스팸 정책의 scaled content abuse로 읽힐 소지가 있다고 보고,
# 하루 발행량을 5편 -> 2편으로 줄인다(운영 규격서의 "하루 2~3편" 기준으로 복귀).
N_TOTAL      = 2
LARGE_CAP_KR = 10_000_000_000_000
MIN_VALUE    = 30_000_000_000
MIN_HISTORY  = 300

# 2026-10-28 (사고 28): 후보 풀 크기. 예전에는 대형 8 + 중소형 15 = 23종목만 검사해,
# 조건을 전부 통과하는 종목이 거래대금 컷(10-28 실측 약 940억) 미달로 검사조차 되지
# 않는 일이 생겼다(10-28 선정 0건 → 원고 미생성). 거래대금 컷은 장이 좋은 날 더
# 올라가므로 "장이 좋을수록 후보가 줄어드는" 역효과가 있었다.
POOL_LARGE   = 20
POOL_SMALL   = 80

# 2026-12-03 (형 지시): 최근 N거래일에 선정된 종목은 후보에서 제외한다.
# 후보는 거래대금 내림차순이고 N_TOTAL(2)종목이 통과하면 즉시 멈추므로, 제외가
# 없으면 상위에서 정배열을 유지하는 같은 종목이 매일 다시 뽑힌다
# (실측: 셀트리온 11-27~12-02 4거래일 연속, 레인보우로보틱스 11-30~12-02 3거래일 연속).
EXCLUDE_RECENT_DAYS = 5

# 2026-12-09 (형 지시): 「시세 수집」 단계에 벽시계 예산을 둔다.
# 사고: run #205(2026-12-09 수동 실행)가 이 단계에서 24분 5초를 쓰고
# daily.yml 의 job timeout-minutes 상한에 걸려 잡 전체가 cancelled 됐다.
# 지표 계산·원고 생성·검증·커밋 단계가 전부 skipped 돼 그날 글이 통째로 없어졌다.
# 원인(코드 구조): 종목당 daily() 는 네이버 일봉(timeout 30s) → 야후(30s) → pykrx
# 폴백에 Daum 전구간 종가 조회(15s)와 정규장 종가 조회(10s), sleep 0.6s 를 더한다.
# 그런데 호출 횟수에 상한이 없다 —
#   pick() 1차 루프 최대 POOL_LARGE+POOL_SMALL(100)종목
#   + 눌림 보충 루프 최대 50종목
#   + main() 의 watchlist 갱신 루프 = watchlist.json 항목 수(2026-12-09 기준 83개, 매일 +2)
# 통과 종목이 적은 날(지수 하락일)에는 1차 루프가 끝까지 돌기 때문에 비용이 수십 분으로
# 늘어난다. 아래 예산은 그 비용에 상한을 씌워, 느린 날에도 원고 생성·커밋까지는
# 반드시 도달하게 한다. 예산을 넘기면 남은 후보 검사를 건너뛰고(선정 종목이 줄 수 있다),
# watchlist 는 기존 값을 그대로 유지한다. 환경변수로 조정할 수 있다.
PICK_BUDGET_SEC     = int(os.environ.get("PICK_BUDGET_SEC", "600"))
FALLBACK_BUDGET_SEC = int(os.environ.get("FALLBACK_BUDGET_SEC", "180"))
WATCH_BUDGET_SEC    = int(os.environ.get("WATCH_BUDGET_SEC", "420"))

# 2026-12-11 (형 지시 「미발행 사고가 나지 않도록 점검·보완」):
# pick() 은 종목별 일봉 수집 예외를 [warn] 으로 삼키고 다음 종목으로 넘어간다.
# 그래서 네이버·야후·pykrx 가 한꺼번에 막힌 날(데이터 장애)이나 예산을 다 써 버린 날에도
# 결과가 「조건을 통과한 종목이 없는 날」(사고 28, 정상 종료)과 똑같이 보였다 —
# run 은 초록색 success 인데 원고는 없고, 검수 세션은 그 이유를 알 수 없었다.
# 아래 통계로 두 경우를 가른다. 장애로 판정되면 market.json 에 pick_stats 를 남기고
# 종료 코드 3 으로 끝내 run 을 실패로 표시한다(daily.yml 이 한 번 다시 돌리고,
# 그래도 실패하면 검수 세션이 실패한 run 을 보고 수동 실행을 다시 건다).
PICK_STATS = {"checked": 0, "errors": 0, "budget_hit": False,
              "fb_checked": 0, "fb_errors": 0, "fb_budget_hit": False,
              "close_range_rejects": 0, "official_close_missing": 0}
OUTAGE_MIN_CHECKED = 10      # 이만큼은 검사해 봐야 비율을 믿는다
OUTAGE_ERROR_RATIO = 0.5     # 검사한 종목의 절반 이상이 수집 실패면 데이터 장애


def pick_outage_reason(picked: list, rejected: list) -> str | None:
    """선정 0건이 '조건 미통과'가 아니라 장애·예산 초과 때문이면 그 이유를, 아니면 None."""
    if picked:
        return None
    st = PICK_STATS
    if st["budget_hit"]:
        return (f"1차 필터 예산 {PICK_BUDGET_SEC}초 초과로 후보를 다 보지 못했다 "
                f"(검사 {st['checked']} · 수집 실패 {st['errors']})")
    if st["checked"] >= OUTAGE_MIN_CHECKED and st["errors"] >= OUTAGE_ERROR_RATIO * st["checked"]:
        return f"후보 일봉 수집 실패 {st['errors']}/{st['checked']} — 데이터 출처 장애"
    if rejected and all(str(x.get("reason", "")).startswith("일봉 수집 실패") for x in rejected):
        return f"통과 후보 {len(rejected)}종목 전부 일봉 재수집 실패 — 데이터 출처 장애"
    return None


def today_kst() -> dt.date:
    return dt.datetime.now(KST).date()


def base_kst() -> dt.date:
    """기준 거래일 — 09:00 KST 이전이면 전날(사고 35).

    GitHub schedule 지연이 한국 자정을 넘기면 '오늘'은 이미 다음 날이지만
    가장 최근에 끝난 장은 전날이다. market_guard.base_date() 와 같은 규칙.
    """
    now = dt.datetime.now(KST)
    return now.date() if now.hour >= 9 else (now - dt.timedelta(days=1)).date()


def add_indicators(df):
    c = df["close"]
    h, l = df["high"], df["low"]
    for n in (5, 10, 20, 240):
        df[f"ma{n}"] = c.rolling(n).mean()
    tenkan = (h.rolling(9).max() + l.rolling(9).min()) / 2
    kijun = (h.rolling(26).max() + l.rolling(26).min()) / 2
    df["tenkan"] = tenkan
    df["kijun"] = kijun
    return df


# ────────────────────────────────────────────────────────────
# 스냅샷 — 네이버 API
# ────────────────────────────────────────────────────────────
NAVER_API = "https://m.stock.naver.com/api/json/sise/siseListJson.nhn"


def _naver_fetch(menu: str, sosok: int, page_size: int = 100) -> list[dict]:
    url = f"{NAVER_API}?menu={menu}&sosok={sosok}&pageSize={page_size}&page=1"
    r = requests.get(url, headers=UA, timeout=20)
    j = r.json()
    if j.get("resultCode") != "success":
        raise RuntimeError(f"naver api error: {menu} sosok={sosok}")
    return j["result"]["itemList"]


def _parse_items(items: list[dict], market: str) -> list[dict]:
    out = []
    for it in items:
        if it.get("etf") or it.get("etn"):
            continue
        try:
            code = str(it["cd"]).zfill(6)
            name = str(it["nm"]).strip()
            close = float(it["nv"])
            chg = float(it["cr"])
            volume = float(it.get("aq", 0))
            value = float(it.get("aq", 0)) * float(it.get("nv", 0))
            mcap = float(it.get("mks", 0)) * 100_000_000
            out.append({
                "code": code, "name": name, "market": market,
                "close": close, "chg": chg,
                "volume": volume, "value": value, "mcap": mcap,
            })
        except Exception:
            continue
    return out


def snapshot_naver() -> pd.DataFrame:
    combos = [
        ("market_sum", 0, "KOSPI"), ("market_sum", 1, "KOSDAQ"),
        ("quant",      0, "KOSPI"), ("quant",      1, "KOSDAQ"),
        ("rise",       0, "KOSPI"), ("rise",       1, "KOSDAQ"),
    ]
    rows = []
    for menu, sosok, mkt in combos:
        try:
            items = _naver_fetch(menu, sosok)
            rows.extend(_parse_items(items, mkt))
        except Exception as e:
            print(f"[warn] naver {menu} sosok={sosok}: {e}", file=sys.stderr)
    if not rows:
        raise RuntimeError("네이버 API를 모두 받지 못했습니다")
    df = pd.DataFrame(rows).drop_duplicates("code")
    print(f"[ok] naver 스냅샷 {len(df)}종목 (ETF/ETN 제외)")
    return df


def snapshot_pykrx(day: str) -> pd.DataFrame:
    from pykrx import stock
    ohlcv = stock.get_market_ohlcv(day, market="ALL")
    cap = stock.get_market_cap(day, market="ALL")
    df = ohlcv.join(cap[["시가총액"]], how="inner")
    df = df.rename(columns={"종가": "close", "등락률": "chg", "거래대금": "value",
                            "거래량": "volume", "시가총액": "mcap"})
    df["name"] = [stock.get_market_ticker_name(t) for t in df.index]
    df["market"] = ["KOSPI" if t in set(stock.get_market_ticker_list(day, "KOSPI"))
                    else "KOSDAQ" for t in df.index]
    df.index.name = "code"
    return df.reset_index()[["code", "name", "market", "close", "chg", "volume", "value", "mcap"]]


def market_snapshot(day: str):
    """스냅샷: 날짜별 캐시로 재현성 보장.
    - 오늘: 네이버 실시간 → 캐시 저장
    - 과거: 캐시 있으면 재사용, 없으면 pykrx
    - 과거 재실행에 네이버 실시간을 쓰지 않는다 (picked 흔들림 방지)
    """
    cache_path = f"{OUT}/snapshot_{day}.csv"
    today_str = base_kst().strftime("%Y%m%d")

    # 1) 과거 날짜 & 캐시 존재 → 재사용
    if day != today_str and os.path.exists(cache_path):
        df = pd.read_csv(cache_path, dtype={"code": str})
        df["code"] = df["code"].str.zfill(6)
        print(f"[ok] 스냅샷 캐시 재사용 {cache_path} ({len(df)}종목)")
        return df, "cache"

    # 2) 오늘 → 네이버 실시간
    if day == today_str:
        try:
            df = snapshot_naver()
            df.to_csv(cache_path, index=False)
            print(f"[ok] 스냅샷 캐시 저장 {cache_path}")
            return df, "naver"
        except Exception:
            traceback.print_exc()
            print("[warn] naver 실패 → pykrx로 대체", file=sys.stderr)

    # 3) 과거 & 캐시 없음 → pykrx로 해당 날짜 조회 (네이버 실시간 금지)
    df = snapshot_pykrx(day)
    df.to_csv(cache_path, index=False)
    print(f"[ok] pykrx 스냅샷 {len(df)}종목 (과거 {day})")
    return df, "pykrx"


# ────────────────────────────────────────────────────────────
# 일봉 수집
# ────────────────────────────────────────────────────────────
def daily_naver(code: str, day: dt.date) -> pd.DataFrame:
    start = (day - dt.timedelta(days=760)).strftime("%Y%m%d")
    end = day.strftime("%Y%m%d")
    url = (f"https://api.finance.naver.com/siseJson.naver?"
           f"symbol={code}&requestType=1&startTime={start}&endTime={end}&timeframe=day")
    r = requests.get(url, headers=UA, timeout=30)
    data = ast.literal_eval(r.text.strip())
    if len(data) < 2:
        raise RuntimeError(f"네이버 일봉 데이터 없음: {code}")
    df = pd.DataFrame(data[1:],
                      columns=["date", "open", "high", "low", "close", "volume", "foreign"])
    df = df[["date", "open", "high", "low", "close", "volume"]]
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    for c in ("open", "high", "low", "close", "volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["close"]).reset_index(drop=True)
    if len(df) < MIN_HISTORY // 2:
        raise RuntimeError(f"네이버 일봉 데이터 부족: {code} {len(df)}행")
    return df


def daily_yahoo(code: str, market: str | None) -> pd.DataFrame:
    last = None
    for suf in ([".KS", ".KQ"] if not market else
                ([".KS"] if market == "KOSPI" else [".KQ"])):
        try:
            u = (f"https://query1.finance.yahoo.com/v8/finance/chart/{code}{suf}"
                 f"?range=2y&interval=1d")
            j = requests.get(u, headers=UA, timeout=30).json()
            R = j["chart"]["result"][0]; q = R["indicators"]["quote"][0]
            df = pd.DataFrame({
                "date": pd.to_datetime(R["timestamp"], unit="s", utc=True)
                          .tz_convert("Asia/Seoul").normalize().tz_localize(None),
                "open": q["open"], "high": q["high"], "low": q["low"],
                "close": q["close"], "volume": q["volume"]})
            df = df.dropna(subset=["close"])
            if len(df) > MIN_HISTORY // 2:
                return df
        except Exception as e:
            last = e
    raise RuntimeError(f"야후 일봉 실패 {code}: {last}")


def daily_pykrx(code: str, start: str, end: str) -> pd.DataFrame:
    from pykrx import stock
    df = stock.get_market_ohlcv(start, end, code)
    df = df.rename(columns={"시가": "open", "고가": "high", "저가": "low",
                            "종가": "close", "거래량": "volume"})
    df.index.name = "date"
    return df.reset_index()[["date", "open", "high", "low", "close", "volume"]]


def daily(code: str, market: str | None, day: dt.date) -> pd.DataFrame:
    return assert_close_range(code, fix_official_closes(code, _daily_raw(code, market, day)))


def _daily_raw(code: str, market: str | None, day: dt.date) -> pd.DataFrame:
    # 2026-12-13 (형 지시 ②): 1차 출처를 네이버 → 야후로 바꿨다.
    # 네이버 siseJson 의 일봉 종가는 시간외 단일가까지 반영된 값이라
    # fix_official_closes() 의 Daum 보정이 실패하면 그대로 CSV 에 남는다.
    # 2026-12-12 실측: 12-11 종가 29종목에서 Daum regularTradePrice 와
    # 야후 일봉 종가가 29/29 일치했고, CSV(네이버 기반)는 18종목 중 11종목이 달랐다.
    # 야후를 먼저 쓰면 Daum 보정이 실패해도 종가가 정규장 값으로 남는다.
    try:
        return daily_yahoo(code, market)
    except Exception as e:
        print(f"[warn] {code} 야후 일봉 실패({e}) → 네이버", file=sys.stderr)
    try:
        return daily_naver(code, day)
    except Exception as e:
        print(f"[warn] {code} 네이버 실패({e}) → pykrx", file=sys.stderr)
    start = (day - dt.timedelta(days=760)).strftime("%Y%m%d")
    return daily_pykrx(code, start, day.strftime("%Y%m%d"))


# ────────────────────────────────────────────────────────────
# 오늘 종가 보정 — Daum 정규장 종가 (사고 14)
# 네이버 일봉의 마지막 날 종가는 21시 수집 시점에 시간외 단일가까지 반영돼 있어
# 정규장 종가와 다를 수 있다(09-23 실측: 삼성전자 286,500 vs 정규장 285,500).
# 이 값이 data/*.csv → 지표·차트, watchlist.json last_close/intro_close 로 그대로 흘러가므로
# 마지막 행 날짜가 Daum tradeDate 와 같을 때만 종가를 regularTradePrice 로 바꾼다.
# Daum 조회가 실패하면 기존 값을 그대로 둔다(파이프라인은 멈추지 않음).
# ────────────────────────────────────────────────────────────
_DAUM_CACHE: dict = {}


def daum_regular_close(code: str):
    """(YYYY-MM-DD, 정규장 종가) 또는 실패 시 None."""
    if code in _DAUM_CACHE:
        return _DAUM_CACHE[code]
    res = None
    try:
        r = requests.get(f"https://finance.daum.net/api/quotes/A{code}?summary=false",
                         headers={**UA, "Referer": f"https://finance.daum.net/quotes/A{code}"},
                         timeout=10)
        j = r.json()
        td = str(j["tradeDate"])
        px = int(j["regularTradePrice"])
        if len(td) == 8 and td.isdigit() and px > 0:
            res = (f"{td[:4]}-{td[4:6]}-{td[6:]}", px)
        time.sleep(0.3)
    except Exception as e:
        print(f"[warn] Daum 종가 조회 실패 {code}: {e}", file=sys.stderr)
    _DAUM_CACHE[code] = res
    return res


# ────────────────────────────────────────────────────────────
# 전 구간 종가 보정 — Daum changePrice/changeRate 역산 (2026-11-03)
# 네이버·야후 일봉은 마지막 날뿐 아니라 과거 모든 행의 종가가 시간외 단일가까지
# 반영된 값이다(11-03 실측: watchlist 8종목의 11-02 공식 종가와 전부 불일치.
# 한진칼 11-02 공식 134,800 vs 일봉 144,100 — 6.9%). 그래서 fix_last_close()
# 로 마지막 행만 고쳐도 MA·RSI·MACD 는 계속 어긋났다.
# Daum 일봉의 changePrice/changeRate 는 전일 정규장 종가 기준이므로
#     전일 공식 종가 = changePrice / changeRate
# 로 역산된다(8종목 전수 일치 확인). 조회 실패면 기존 동작을 그대로 쓴다.
# ────────────────────────────────────────────────────────────
_OFFICIAL_CACHE: dict = {}


def daum_official_closes(code: str) -> dict:
    """{"YYYY-MM-DD": 정규장 종가} — 실패하면 빈 dict."""
    if code in _OFFICIAL_CACHE:
        return _OFFICIAL_CACHE[code]
    # 2026-12-13 (형 지시 ②): 한 번 실패하면 그 종목의 전 구간 종가가 보정 없이
    # 남는데, 예전에는 그 사실이 [warn] 한 줄로만 흘러갔다. 재시도 3회(2·5·10초)를
    # 붙이고, 끝내 실패하면 PICK_STATS 에 세어 market.json 으로 드러낸다.
    out: dict = {}
    last_err = None
    for attempt, wait in enumerate(((0, 2), (2, 5), (5, 10))):
        pre, _post = wait
        if pre:
            time.sleep(pre)
        try:
            path = f"/api/charts/A{code}/days?limit=760&adjusted=true"
            r = requests.get("https://finance.daum.net/api/home/sec",
                             params={"path": path},
                             headers={**UA, "Referer": f"https://finance.daum.net/quotes/A{code}"},
                             timeout=15)
            rows = r.json().get("data") or []
            for i in range(1, len(rows)):
                cur, prev = rows[i], rows[i - 1]
                cp, cr = cur.get("changePrice"), cur.get("changeRate")
                if cp is None or cr is None:
                    continue
                px = cur.get("tradePrice") if cr == 0 else round(cp / cr)
                d = str(prev.get("date"))[:10]
                if px and px > 0 and len(d) == 10:
                    out[d] = int(px)
            if out:
                break
            last_err = "응답은 받았으나 종가를 하나도 만들지 못함"
        except Exception as e:
            last_err = e
            out = {}
        print(f"[warn] Daum 정규장 종가 조회 실패 {code} "
              f"({attempt + 1}/3): {last_err}", file=sys.stderr)
    if not out:
        PICK_STATS["official_close_missing"] += 1
        print(f"[err] Daum 정규장 종가 조회 3회 모두 실패 {code}: {last_err} "
              f"— 전 구간 종가 보정 없이 진행(1차 출처 종가 그대로)", file=sys.stderr)
    time.sleep(0.3)
    _OFFICIAL_CACHE[code] = out
    return out


class CloseRangeError(RuntimeError):
    """종가가 그날의 저가~고가 밖이다 — 물리적으로 불가능한 값."""


def assert_close_range(code: str, df: pd.DataFrame) -> pd.DataFrame:
    """CSV 로 쓰기 직전 `low <= close <= high` 를 전 행에 대해 확인한다.

    2026-12-11 개선안 3-B 제안① (형 지시 ② 로 2026-12-13 반영).
    에스피지 058610 의 12-02·11-20 행이 「종가 < 저가」 였다 — 이 한 줄로 걸린다.
    어긋난 행이 있으면 그 종목을 버린다. 틀린 값으로 글을 쓰는 것보다 낫다.
    """
    if df is None or not len(df):
        return df
    need = {"low", "high", "close"}
    if not need.issubset(df.columns):
        return df
    lo = pd.to_numeric(df["low"], errors="coerce")
    hi = pd.to_numeric(df["high"], errors="coerce")
    cl = pd.to_numeric(df["close"], errors="coerce")
    ok = lo.isna() | hi.isna() | cl.isna() | ((cl >= lo) & (cl <= hi))
    bad = ~ok
    n = int(bad.sum())
    if n:
        PICK_STATS["close_range_rejects"] += 1
        rows = df.loc[bad].tail(3)
        detail = " · ".join(
            f"{str(r['date'])[:10]} 저가 {r['low']:,.0f} / 종가 {r['close']:,.0f} / 고가 {r['high']:,.0f}"
            for _, r in rows.iterrows())
        raise CloseRangeError(
            f"{code} 종가가 저가~고가 밖인 행 {n}개 — 종가 열 오염 (최근: {detail})")
    return df


def fix_official_closes(code: str, df: pd.DataFrame) -> pd.DataFrame:
    """일봉 종가를 Daum 정규장 종가로 전 구간 교체한다."""
    if df is None or not len(df):
        return df
    m = daum_official_closes(code)
    if not m:
        return fix_last_close(code, df)
    df = df.copy()
    new = df["date"].astype(str).str.slice(0, 10).map(m)
    hit = new.notna()
    diff = hit & (new != df["close"])
    n = int(diff.sum())
    if n:
        df.loc[diff, "close"] = new[diff].astype(float).values
        print(f"[fix] {code} 종가 {n}행 정규장 종가로 교체 "
              f"(대조 {int(hit.sum())}행 / 전체 {len(df)}행)")
    return fix_last_close(code, df)


def fix_last_close(code: str, df: pd.DataFrame) -> pd.DataFrame:
    """df 마지막 행이 Daum 최신 거래일과 같은 날이면 종가를 정규장 종가로 교체."""
    if df is None or not len(df):
        return df
    q = daum_regular_close(code)
    if not q:
        return df
    d, px = q
    last_d = str(df["date"].iloc[-1])[:10]
    if last_d != d:
        return df
    old = df["close"].iloc[-1]
    if pd.isna(old) or int(round(float(old))) != px:
        df = df.copy()
        df.loc[df.index[-1], "close"] = px
        print(f"[fix] {code} {d} 종가 {old} → {px:,} (Daum 정규장 종가)")
    return df


# ────────────────────────────────────────────────────────────
# 뉴스 수집 — 네이버페이증권 종목 뉴스 API
# ────────────────────────────────────────────────────────────
def fetch_news(code: str, page_size: int = 5, max_age_days: int = 3) -> list[dict]:
    """종목 뉴스 (최근 max_age_days 이내, 최신순)"""
    url = f"https://m.stock.naver.com/api/news/stock/{code}?pageSize={page_size}&page=1"
    try:
        r = requests.get(url, headers=UA, timeout=10)
        j = r.json()
        cutoff = dt.datetime.now(KST) - dt.timedelta(days=max_age_days)
        seen, news = set(), []
        for section in j:
            for it in section.get("items", []):
                nid = it.get("id")
                if not nid or nid in seen:
                    continue
                seen.add(nid)
                raw_dt = it.get("datetime", "")
                try:
                    ndt = dt.datetime.strptime(raw_dt, "%Y%m%d%H%M").replace(tzinfo=KST)
                except Exception:
                    ndt = None
                if ndt and ndt < cutoff:
                    continue
                news.append({
                    "title": it.get("title", "").strip(),
                    "office": it.get("officeName", "").strip(),
                    "datetime": raw_dt,
                    "url": it.get("mobileNewsUrl", "").strip(),
                })
        news.sort(key=lambda x: x["datetime"], reverse=True)
        return news[:page_size]
    except Exception as e:
        print(f"[warn] news {code}: {e}", file=sys.stderr)
        return []


# ────────────────────────────────────────────────────────────
# 책 이론 필터 + 종목 선정
# ────────────────────────────────────────────────────────────
def check_book_filter(df_d: pd.DataFrame, asof_idx: int = -1):
    n = len(df_d)
    if asof_idx < 0:
        asof_idx = n + asof_idx
    if asof_idx < 0 or asof_idx >= n or asof_idx < 240:
        return False, None
    row = df_d.iloc[asof_idx]
    if pd.isna(row["ma240"]) or pd.isna(row["kijun"]) or pd.isna(row["ma20"]):
        return False, None
    if row["close"] <= row["ma240"]: return False, None
    if row["close"] <= row["kijun"]: return False, None
    if not (row["ma5"] > row["ma10"] > row["ma20"]): return False, None
    vs_ma240 = (row["close"] / row["ma240"] - 1) * 100
    if vs_ma240 > 50: return False, None
    if row["close"] < row["ma5"]: return False, None
    return True, row


def _pick_history_path() -> str:
    return f"{OUT}/pick_history.json"


def recent_picked_codes(day: dt.date, n: int = EXCLUDE_RECENT_DAYS) -> set[str]:
    """최근 n거래일에 선정된 종목코드. day 이전 기록만 본다(오늘 재실행 대비)."""
    try:
        hist = json.load(open(_pick_history_path()))
    except Exception:
        return set()
    past = sorted((h for h in hist if h.get("date", "") < day.isoformat()),
                  key=lambda h: h["date"])
    codes: set[str] = set()
    for h in past[-n:]:
        codes.update(str(c).zfill(6) for c in h.get("codes", []))
    return codes


def save_pick_history(day: dt.date, picked: list) -> None:
    """오늘 선정분을 이력에 남긴다. 같은 날짜는 덮어쓰고 최근 60건만 보관."""
    path = _pick_history_path()
    try:
        hist = json.load(open(path))
    except Exception:
        hist = []
    hist = [h for h in hist if h.get("date") != day.isoformat()]
    hist.append({"date": day.isoformat(),
                 "codes": [p["code"] for p in picked],
                 "names": [p["name"] for p in picked]})
    hist.sort(key=lambda h: h["date"])
    json.dump(hist[-60:], open(path, "w"), ensure_ascii=False, indent=1)


def pick(df: pd.DataFrame, day: dt.date) -> pd.DataFrame:
    d = df.dropna(subset=["value"]).copy()
    d = d[d["value"] >= MIN_VALUE]
    bad = d["name"].str.contains(r"우$|우[ABC]$|스팩|제\d+호|KODEX|TIGER|KBSTAR|ARIRANG|"
                                 r"ETN|레버리지|인버스|선물", regex=True, na=False)
    d = d[~bad]

    # 2026-12-03 (형 지시): 최근 EXCLUDE_RECENT_DAYS 거래일 선정 종목 제외.
    # d 자체를 걸러 두면 아래 '눌림 보충' 루프에도 같은 제외가 적용된다.
    recent = recent_picked_codes(day)
    if recent:
        before = len(d)
        d = d[~d["code"].astype(str).str.zfill(6).isin(recent)]
        print(f"[ok] 최근 {EXCLUDE_RECENT_DAYS}거래일 선정 종목 {len(recent)}개 제외 "
              f"(후보 {before} → {len(d)}): {sorted(recent)}")

    large = d[d["mcap"].fillna(0) >= LARGE_CAP_KR].sort_values("value", ascending=False)
    mid = d[(d["mcap"].fillna(0) < LARGE_CAP_KR) & (d["chg"] >= -10) & (d["chg"] <= 20)]
    small = mid.sort_values("value", ascending=False)

    # 2026-10-28 (사고 28): 급등장에서는 거래대금 상위가 "급락 후 반등 대형주"로
    # 채워지는데, 그 종목들은 ma5>ma10>ma20 정배열 조건상 통과가 구조적으로 불가능하다
    # (10-28 삼성전자 실측: ma5 221,700 / ma10 218,900 / ma20 240,425).
    # 반면 조건을 전부 통과하던 종목은 거래대금이 컷 아래라 아예 검사되지 않았다.
    # → 후보 풀을 대형 8+중소형 15에서 대형 20+중소형 80으로 넓힌다.
    #   1차 루프는 N_TOTAL(2)종목이 통과하면 즉시 멈추므로 보통은 끝까지 돌지 않는다.
    cand = pd.concat([
        large.head(POOL_LARGE),
        small.head(POOL_SMALL),
    ]).drop_duplicates("code").reset_index(drop=True)
    print(f"[ok] 후보 풀 {len(cand)}종목 "
          f"(대형 {min(len(large), POOL_LARGE)} · 중소형 {min(len(small), POOL_SMALL)})")

    passed, already, cached = [], set(), {}
    t_pick = time.monotonic()
    for _, r in cand.iterrows():
        if time.monotonic() - t_pick > PICK_BUDGET_SEC:
            PICK_STATS["budget_hit"] = True
            print(f"[warn] 1차 필터 예산 {PICK_BUDGET_SEC}초 초과 — 남은 후보 검사를 중단합니다 "
                  f"(검사 {len(cached)}종목 통과 {len(passed)}종목)", file=sys.stderr)
            break
        code = str(r["code"]).zfill(6)
        PICK_STATS["checked"] += 1
        try:
            df_d = add_indicators(daily(code, r.get("market"), day))
            cached[code] = df_d
            ok, _ = check_book_filter(df_d, -1)
            if ok:
                passed.append(r); already.add(code)
        except Exception as e:
            PICK_STATS["errors"] += 1
            print(f"[warn] pick {r['name']}: {e}", file=sys.stderr)
            continue
        if len(passed) >= N_TOTAL:
            break

    print(f"[ok] 1차 필터 통과: {len(passed)}종목")

    if len(passed) < N_TOTAL:
        needed = N_TOTAL - len(passed)
        print(f"[info] {needed}종목 부족 → 눌림 관찰 대상 보충 시도")
        t_fb = time.monotonic()
        for _, r in d.sort_values("value", ascending=False).head(50).iterrows():
            if len(passed) >= N_TOTAL: break
            if time.monotonic() - t_fb > FALLBACK_BUDGET_SEC:
                PICK_STATS["fb_budget_hit"] = True
                print(f"[warn] 눌림 보충 예산 {FALLBACK_BUDGET_SEC}초 초과 — 중단합니다",
                      file=sys.stderr)
                break
            code = str(r["code"]).zfill(6)
            if code in already: continue
            try:
                # 2026-10-28 (사고 28): 예전 코드는
                #   df_d = cached.get(code) or add_indicators(...)
                # 였는데, DataFrame에 or 를 쓰면 ValueError("The truth value of a
                # DataFrame is ambiguous")가 난다. 그래서 1차에서 이미 본 종목은
                # 전부 예외로 빠지고 눌림 보충이 반쯤 동작하지 않았다
                # (10-27 경고 22건 / 10-28 23건 = 1차 후보 전원).
                if code in cached:
                    df_d = cached[code]
                else:
                    PICK_STATS["fb_checked"] += 1
                    df_d = add_indicators(daily(code, r.get("market"), day))
                cached[code] = df_d
                if not (-10 <= r["chg"] <= 0): continue
                last = df_d.iloc[-1]
                if pd.isna(last["ma240"]) or last["close"] <= last["ma240"]: continue
                if not (last["ma5"] > last["ma10"] > last["ma20"]): continue
                for back in (1, 2):
                    ok, _ = check_book_filter(df_d, -1 - back)
                    if ok:
                        passed.append(r); already.add(code)
                        print(f"[info] 눌림 보충: {r['name']} ({back}일 전 통과, 오늘 {r['chg']:+.2f}%)")
                        break
            except Exception as e:
                PICK_STATS["fb_errors"] += 1
                print(f"[warn] fallback {r['name']}: {e}", file=sys.stderr)
                continue

    if not passed:
        print("[warn] 필터 통과 종목 없음", file=sys.stderr)
        return pd.DataFrame(columns=df.columns)
    return pd.DataFrame(passed).reset_index(drop=True)


# ────────────────────────────────────────────────────────────
def quality_problem(df: pd.DataFrame) -> str | None:
    if len(df) < MIN_HISTORY:
        return f"거래일 {len(df)}일뿐 — 240일선을 그릴 수 없음(신규상장 등)"
    c = df["close"].tail(120)
    flat = (c.pct_change().abs() < 0.002).rolling(15).sum().max()
    if flat is not None and flat >= 14:
        return "최근 120일 중 15거래일 이상 주가가 사실상 고정 — 기업 이벤트로 이평선 왜곡"
    if (df["volume"].tail(60) == 0).sum() >= 3:
        return "최근 60일에 거래량 0인 날이 3일 이상 — 데이터 신뢰 불가"
    return None


# ────────────────────────────────────────────────────────────
def main():
    day = base_kst()
    if len(sys.argv) > 1:
        day = dt.date.fromisoformat(sys.argv[1])
    ymd = day.strftime("%Y%m%d")

    snap, source = market_snapshot(ymd)
    snap.to_csv(f"{OUT}/snapshot.csv", index=False)

    cands = pick(snap, day)
    if len(cands):
        print("\n[선정 후보]\n", cands[["code", "name", "chg", "value", "mcap"]].to_string())
    else:
        print("\n[선정 후보] 없음")

    picked, rejected = [], []
    for _, r in cands.iterrows():
        code = r["code"]
        if not code or (isinstance(code, float) and np.isnan(code)):
            rejected.append({"name": r["name"], "reason": "종목코드 확인 불가"}); continue
        code = str(code).zfill(6)
        try:
            df = fix_last_close(code, daily(code, r.get("market"), day))
        except Exception as e:
            rejected.append({"code": code, "name": r["name"], "reason": f"일봉 수집 실패: {e}"})
            continue
        why = quality_problem(df)
        if why:
            rejected.append({"code": code, "name": r["name"], "reason": why}); continue
        df.to_csv(f"{DATA}/{code}.csv", index=False, date_format="%Y-%m-%d")
        news = fetch_news(code)
        print(f"[ok] {code} {r['name']} {len(df)}행 / 뉴스 {len(news)}건")
        picked.append({"code": code, "name": r["name"],
                       "market": r.get("market"), "chg": float(r["chg"]),
                       "value": None if pd.isna(r.get("value")) else float(r["value"]),
                       "mcap": None if pd.isna(r.get("mcap")) else float(r["mcap"]),
                       "news": news})

    save_pick_history(day, picked)

    # ── watchlist 자동 갱신 ──────────────────────────────────
    watch = []
    wf = f"{ROOT}/watchlist.json"
    existing = json.load(open(wf)) if os.path.exists(wf) else []
    existing_codes = {w["code"] for w in existing}

    # 1) 기존 watchlist 항목: 최신 종가 갱신
    #    2026-12-09: 항목 수가 매일 늘어 이 루프만으로도 수 분이 든다. 예산을 넘기면
    #    남은 항목은 기존 값을 그대로 유지한다(종가 갱신이 하루 늦어질 뿐, 글에는 쓰지 않는다).
    t_watch = time.monotonic()
    for w in existing:
        if time.monotonic() - t_watch > WATCH_BUDGET_SEC:
            watch.append(w)
            continue
        try:
            df = fix_last_close(w["code"], daily(w["code"], w.get("market"), day))
            df.to_csv(f"{DATA}/{w['code']}.csv", index=False, date_format="%Y-%m-%d")
            watch.append({**w, "last_close": int(df["close"].iloc[-1]),
                          "last_date": str(df["date"].iloc[-1])[:10]})
        except Exception as e:
            print(f"[warn] watchlist {w['code']}: {e}", file=sys.stderr)
            watch.append(w)  # 실패 시 기존 값 유지

    # 2) picked 중 watchlist에 없는 종목 → 신규 추가
    for p in picked:
        if p["code"] in existing_codes:
            continue
        try:
            df = fix_last_close(p["code"], daily(p["code"], p.get("market"), day))
            df.to_csv(f"{DATA}/{p['code']}.csv", index=False, date_format="%Y-%m-%d")
            new_entry = {
                "code": p["code"],
                "name": p["name"],
                "market": p.get("market"),
                "intro_date": day.isoformat(),
                "intro_close": int(df["close"].iloc[-1]),
                "last_close": int(df["close"].iloc[-1]),
                "last_date": str(df["date"].iloc[-1])[:10],
            }
            watch.append(new_entry)
            print(f"[신규] watchlist 추가: {p['name']} ({p['code']})")
        except Exception as e:
            print(f"[warn] watchlist 신규 {p['code']}: {e}", file=sys.stderr)

    # 3) watchlist.json 저장
    json.dump(watch, open(wf, "w"), ensure_ascii=False, indent=1)


    outage = pick_outage_reason(picked, rejected)
    out = {"date": day.isoformat(), "source": source,
           "picked": picked, "rejected": rejected, "watchlist": watch,
           "pick_stats": {**PICK_STATS, "outage": outage},
           "generated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    json.dump(out, open(f"{OUT}/market.json", "w"), ensure_ascii=False, indent=1)
    print("\n[완료]", json.dumps({"picked": len(picked), "rejected": len(rejected)},
                                ensure_ascii=False))
    if outage:
        # 2026-12-11: 선정 0건이 장애·예산 초과 때문이면 실패로 끝낸다(위 PICK_STATS 주석).
        print(f"[error] 선정 0건 — {outage}. 「조건을 통과한 종목이 없는 날」이 아니므로 "
              f"실패로 종료합니다(종료 코드 3).", file=sys.stderr)
        sys.exit(3)
    if not picked:
        # 2026-10-28 (사고 28): "조건을 통과한 종목이 없는 날"은 고장이 아니다.
        # 예전에는 exit 1 이어서 run 전체가 빨간 실패로 남아 진짜 고장과 구분되지
        # 않았고, watchlist 종가 갱신 커밋까지 함께 날아갔다. 데이터 경로가 실제로
        # 끊기면 그 앞 단계(스냅샷·일봉)에서 이미 예외가 나므로 여기서 죽일 필요가 없다.
        print("[info] 선정된 종목이 없습니다 — 조건을 통과한 종목이 없는 날입니다 "
              "(고장 아님). 원고 생성은 건너뛰고 watchlist 갱신만 반영됩니다.")


if __name__ == "__main__":
    main()
