#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
차트로 보는 오늘 — 종목 차트/지표 생성기
데이터: Yahoo Finance 일봉 (KRX)
출력  : charts/<code>.png  +  analysis/<code>.json
"""
import json, math, os, shutil, sys, time
import pandas as pd, numpy as np
import requests
import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager as fm
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
import glob

for p in glob.glob('/usr/share/fonts/truetype/nanum/*.ttf'):
    fm.fontManager.addfont(p)
plt.rcParams['font.family'] = 'NanumGothic'
plt.rcParams['axes.unicode_minus'] = False

BASE = os.path.dirname(os.path.abspath(__file__))
CHARTS, ANALYSIS = f"{BASE}/out/charts", f"{BASE}/out/analysis"
os.makedirs(CHARTS, exist_ok=True)
os.makedirs(ANALYSIS, exist_ok=True)

# ── 색 ───────────────────────────────────────────────────────────
UP, DOWN = "#D32F2F", "#1565C0"          # 한국 관행: 상승 적, 하락 청
# 이평선: 5일(진한 주황), 10일(파랑), 20일(빨강), 240일(굵고 찐한 초록)
MA_RAMP = {
    5:   {"color": "#FF8C00", "lw": 1.8, "ls": "-"},   # 진한 주황
    10:  {"color": "#2196F3", "lw": 1.6, "ls": "-"},   # 파랑
    20:  {"color": "#E53935", "lw": 1.8, "ls": "-"},   # 빨강
    240: {"color": "#1B5E20", "lw": 2.8, "ls": "-"},   # 굵고 찐한 초록
}
INK, INK2, INK3 = "#1a1a1a", "#5b5b5b", "#8a8a8a"
GRID, SURF = "#e8e8e8", "#ffffff"
ACC = "#B45309"                           # 주석 강조
TENKAN_C, KIJUN_C = "#E91E63", "#1A1A1A"  # 일목균형표 전환선/기준선
CLOUD_UP, CLOUD_DN = "#FF6B6B", "#4A90E2"  # 구름대 양운/음운
CROSS_GOLD, CROSS_DEAD = "#D32F2F", "#1565C0"  # MACD 골든/데드

# ── 지표 ──────────────────────────────────────────────────────────
def add_indicators(df):
    c = df["close"]
    h, l = df["high"], df["low"]
    for n in (5, 10, 20, 240):
        df[f"ma{n}"] = c.rolling(n).mean()
    e12, e26 = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    df["macd"] = e12 - e26
    df["macd_sig"] = df["macd"].ewm(span=9, adjust=False).mean()
    df["macd_hist"] = df["macd"] - df["macd_sig"]
    # MACD 크로스 마커 (골든=1, 데드=-1)
    diff = df["macd"] - df["macd_sig"]
    s = np.sign(diff)
    cross = pd.Series(0, index=df.index, dtype=int)
    for i in range(1, len(s)):
        if pd.notna(s.iloc[i]) and pd.notna(s.iloc[i-1]) and s.iloc[i] != s.iloc[i-1] and s.iloc[i] != 0:
            cross.iloc[i] = 1 if s.iloc[i] > 0 else -1
    df["macd_cross_mark"] = cross
    d = c.diff()
    gain = d.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-d.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    df["rsi"] = 100 - 100 / (1 + gain / loss.replace(0, np.nan))
    df["vol_ma20"] = df["volume"].rolling(20).mean()
    df["vol_ma20_prev"] = df["volume"].rolling(20).mean().shift(1)
    # 일목균형표
    tenkan = (h.rolling(9).max() + l.rolling(9).min()) / 2
    kijun = (h.rolling(26).max() + l.rolling(26).min()) / 2
    df["tenkan"] = tenkan
    df["kijun"] = kijun
    df["senkou1"] = ((tenkan + kijun) / 2).shift(26)
    df["senkou2"] = ((h.rolling(52).max() + l.rolling(52).min()) / 2).shift(26)
    return df

def weekly_ma20(df):
    w = df.set_index("date")["close"].resample("W-FRI").last().dropna()
    return float(w.rolling(20).mean().iloc[-1]) if len(w) >= 20 else float("nan")

def last_cross(fast, slow):
    diff = (fast - slow).dropna()
    s = np.sign(diff)
    for i in range(len(s) - 1, 0, -1):
        if s.iloc[i] != s.iloc[i-1] and s.iloc[i] != 0:
            return ("golden" if s.iloc[i] > 0 else "dead"), len(s) - 1 - i
    return None, None

def arrangement(r):
    v = [r["close"], r["ma5"], r["ma10"], r["ma20"], r["ma240"]]
    if any(pd.isna(x) for x in v):
        return "판정불가"
    if all(v[i] > v[i+1] for i in range(len(v)-1)):
        return "정배열"
    if all(v[i] < v[i+1] for i in range(len(v)-1)):
        return "역배열"
    short_ok = r["close"] > r["ma5"] > r["ma10"] > r["ma20"]
    return "단기 정배열(중장기 미정렬)" if short_ok else "혼조"

def won(v, _=None):
    v = float(v)
    if v >= 1000000: return f"{v/10000:,.0f}만"
    return f"{v:,.0f}"

# ── 빈 자리 찾기 ──────────────────────────────────────────────────
NC, NR = 30, 16

def occupancy(d, ylim):
    lo, hi = ylim; span = hi - lo
    occ = np.zeros((NR, NC), dtype=bool)
    n = len(d)
    def mark(col, y0, y1):
        if col < 0 or col >= NC: return
        r0 = int(np.clip((y0 - lo) / span * NR, 0, NR - 1))
        r1 = int(np.clip((y1 - lo) / span * NR, 0, NR - 1))
        occ[min(r0, r1):max(r0, r1) + 1, col] = True
    for i, r in d.iterrows():
        mark(int(i / n * NC), r["low"], r["high"])
    for k in (5, 10, 20, 240):
        if f"ma{k}" not in d.columns: continue
        s = d[f"ma{k}"]
        for i, v in s.items():
            if pd.notna(v): mark(int(i / n * NC), v, v)
    return occ

def find_slot(occ, w, h, prefer, taken, ignore_occ=False, max_dc=None):
    """max_dc를 주면 prefer 열에서 그만큼(격자 칸) 벗어난 후보는 아예 보지 않는다 —
    화살표가 요약 박스 등을 가로질러 길어지는 것을 막는다."""
    pc, pr = prefer[0] * NC, prefer[1] * NR
    best, bestd = None, 1e9
    w = min(w, NC); h = min(h, NR)
    for r in range(NR - h + 1):
        for c in range(NC - w + 1):
            if max_dc is not None and abs((c + w/2) - pc) > max_dc: continue
            if taken[r:r+h, c:c+w].any(): continue
            if not ignore_occ and occ[r:r+h, c:c+w].any(): continue
            dist = ((c + w/2 - pc) / NC) ** 2 + ((r + h/2 - pr) / NR) ** 2
            if dist < bestd: bestd, best = dist, (r, c)
    if best is None: return None
    r, c = best
    taken[max(0, r-1):r+h+1, max(0, c-1):c+w+1] = True
    return ((c + w/2) / NC, (r + h/2) / NR)

def add_ichimoku(ax, d):
    """일목균형표 — 전환선·기준선(점선), 구름대"""
    x = np.arange(len(d))
    tenkan = d["tenkan"]
    kijun = d["kijun"]
    senkou1 = d["senkou1"]
    senkou2 = d["senkou2"]
    valid = senkou1.notna() & senkou2.notna()
    up_mask = valid & (senkou1 >= senkou2)
    dn_mask = valid & (senkou1 < senkou2)
    ax.fill_between(x, senkou1, senkou2, where=up_mask,
                    color=CLOUD_UP, alpha=0.15, zorder=1, interpolate=True)
    ax.fill_between(x, senkou1, senkou2, where=dn_mask,
                    color=CLOUD_DN, alpha=0.15, zorder=1, interpolate=True)
    # 전환선·기준선: 점선
    ax.plot(x, tenkan, color=TENKAN_C, lw=1.2, ls=(0, (5, 3)), zorder=6, alpha=0.9)
    ax.plot(x, kijun, color=KIJUN_C, lw=1.2, ls=(0, (5, 3)), zorder=6, alpha=0.9)

# ────────────────────────────────────────────────────────────
# 차트 라벨의 등락률 전용 — Daum 정규장 전일 종가
#
# data/<코드>.csv 는 네이버 일봉에서 받는데, "그날의 마지막 종가"는 시간외 단일가까지
# 반영된 값이라 정규장 종가와 다를 수 있다. fetch.py 의 fix_last_close() 는 매 실행마다
# "마지막 행"만 Daum regularTradePrice 로 보정하므로, 다음 날 전체 시계열을 다시 받아오면
# 어제 행은 도로 시간외 값으로 돌아간다.
# draw()/summarize() 는 연속한 두 종가로 등락률을 계산하므로, 그 결과 차트 제목과
# 당일 주석의 등락률이 본문과 어긋난다(2026-10-08 발견, 2026-10-12 재발:
# 동양고속 11.02% vs 실제 8.68%, 두산테스나 +0.41% vs 실제 -1.20% — 부호까지 반대).
#
# 지표(MA/RSI/MACD/일목)는 CSV 그대로 두고 — 고치면 본문 수치와 어긋난다 —
# 등락률 계산에 쓰는 "전일 종가"만 Daum quotes 의 prevClosingPrice 로 바꾼다.
# Daum 의 tradeDate 가 차트 기준일과 다르거나 조회에 실패하면 기존 동작을 그대로 쓴다.
# ────────────────────────────────────────────────────────────
_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                     "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
       "Accept-Language": "ko-KR,ko;q=0.9"}
_PREV_CACHE: dict = {}


def daum_prev_close(code: str, asof: str):
    """asof("YYYY.MM.DD") 가 Daum 최신 거래일과 같을 때만 정규장 전일 종가를 돌려준다."""
    if code not in _PREV_CACHE:
        res = None
        try:
            r = requests.get(f"https://finance.daum.net/api/quotes/A{code}?summary=false",
                             headers={**_UA, "Referer": f"https://finance.daum.net/quotes/A{code}"},
                             timeout=10)
            j = r.json()
            td, pv = str(j["tradeDate"]), int(j["prevClosingPrice"])
            if len(td) == 8 and td.isdigit() and pv > 0:
                res = (f"{td[:4]}.{td[4:6]}.{td[6:]}", pv)
            time.sleep(0.3)
        except Exception as e:
            print(f"[warn] Daum 전일종가 조회 실패 {code}: {e}", file=sys.stderr)
        _PREV_CACHE[code] = res
    res = _PREV_CACHE[code]
    if not res or res[0] != asof:
        return None
    return res[1]


def draw(df, code, name, asof, window=120, notes=None, info=None, prev_close=None):
    d = df.tail(window).reset_index(drop=True)
    x = np.arange(len(d))
    fig = plt.figure(figsize=(11.5, 9.6), dpi=130, facecolor=SURF)
    gs = fig.add_gridspec(4, 1, height_ratios=[5.0, 1.15, 1.25, 1.15], hspace=0.10,
                          left=0.075, right=0.865, top=0.905, bottom=0.062)
    axp, axv, axm, axr = [fig.add_subplot(gs[i]) for i in range(4)]

    for ax in (axp, axv, axm, axr):
        ax.set_facecolor(SURF)
        for s in ("top", "right"): ax.spines[s].set_visible(False)
        for s in ("left", "bottom"): ax.spines[s].set_color(GRID)
        ax.tick_params(colors=INK3, labelsize=8.5, length=0)
        ax.grid(True, color=GRID, lw=0.6, alpha=0.9)
        ax.set_axisbelow(True)
        ax.margins(x=0.01)

    # y축 범위 먼저
    ymin = float(min(d["low"].min(), d["ma240"].min() if d["ma240"].notna().any() else d["low"].min()))
    ymax = float(max(d["high"].max(), d["ma240"].max() if d["ma240"].notna().any() else d["high"].max()))
    pad = (ymax - ymin) * 0.08
    axp.set_ylim(ymin - pad, ymax + pad)

    # 일목균형표
    add_ichimoku(axp, d)

    # 캔들
    w = 0.62
    for i, r in d.iterrows():
        col = UP if r["close"] >= r["open"] else DOWN
        axp.vlines(i, r["low"], r["high"], color=col, lw=0.9, zorder=3)
        lo, hi = min(r["open"], r["close"]), max(r["open"], r["close"])
        axp.add_patch(plt.Rectangle((i - w/2, lo), w, max(hi - lo, (r["high"]-r["low"])*0.004 or 1),
                                    facecolor=col, edgecolor=col, lw=0.4, zorder=4))
    # 이동평균선
    labels = []
    for n, style in MA_RAMP.items():
        if f"ma{n}" not in d.columns: continue
        if d[f"ma{n}"].notna().sum() == 0: continue
        axp.plot(x, d[f"ma{n}"], color=style["color"], lw=style["lw"],
                 ls=style["ls"], zorder=5, solid_capstyle="round")
        yv = d[f"ma{n}"].iloc[-1]
        if pd.notna(yv): labels.append([float(yv), f"{n}일선", style["color"]])
    # 일목균형표 라벨
    for col_name, col_c, col_txt in (("tenkan", TENKAN_C, "전환선"), ("kijun", KIJUN_C, "기준선")):
        if col_name in d.columns:
            yv = d[col_name].iloc[-1]
            if pd.notna(yv):
                labels.append([float(yv), col_txt, col_c])
    axp.yaxis.set_major_formatter(FuncFormatter(won))
    axp.set_xticklabels([])

    # 우측 라벨 겹침 방지
    lo_, hi_ = axp.get_ylim(); gap = (hi_ - lo_) * 0.030
    labels.sort(key=lambda t: t[0])
    for i in range(1, len(labels)):
        if labels[i][0] - labels[i-1][0] < gap:
            labels[i][0] = labels[i-1][0] + gap
    for yv, txt, col in labels:
        axp.annotate(txt, xy=(x[-1], yv), xytext=(8, 0), textcoords="offset points",
                     color=col, fontsize=9, va="center", fontweight="bold", annotation_clip=False)

    last = d.iloc[-1]
    _prev = prev_close if prev_close else d.iloc[-2]["close"]
    chg = (last["close"] / _prev - 1) * 100
    sign = "▲" if chg > 0 else ("▼" if chg < 0 else "―")
    fig.text(0.075, 0.962, f"{name} ({code})", fontsize=17, fontweight="bold", color=INK)
    fig.text(0.075, 0.930, f"{asof} 종가 {last['close']:,.0f}원  {sign}{abs(chg):.2f}%"
                           f"   ·   거래량 {last['volume']/10000:,.0f}만주", fontsize=10.5, color=INK2)
    fig.text(0.865, 0.962, "차트로 보는 오늘", fontsize=10, color=INK3, ha="right")

    y0, y1 = axp.get_ylim(); pad = (y1 - y0) * 0.10
    axp.set_ylim(y0 - pad, y1 + pad)

    occ = occupancy(d, axp.get_ylim())
    taken = np.zeros_like(occ)

    if info:
        slot = find_slot(occ, 9, 5, (0.16, 0.86), taken) or (0.16, 0.86)
        axp.text(slot[0], slot[1], info, transform=axp.transAxes, fontsize=9.5, color=INK,
                 va="center", ha="center", linespacing=1.6, zorder=9,
                 bbox=dict(boxstyle="round,pad=0.5", fc="#FBFAFF", ec="#7A4FD0", lw=1.0, alpha=0.98))

    for nt in (notes or []):
        bw = max(4, int(len(max(nt["text"].split("\n"), key=len)) * 0.55))
        h = 2 + nt["text"].count("\n")
        slot = None
        for dc in (6, 10, None):
            slot = find_slot(occ, bw, h, nt["prefer"], taken, max_dc=dc)
            if slot: break
        if not slot:
            for dc in (6, 10, None):
                slot = find_slot(occ, max(3, bw - 3), h, nt["prefer"], taken, max_dc=dc)
                if slot: break
        if not slot:
            slot = (find_slot(occ, bw, h, nt["prefer"], taken, ignore_occ=True)
                    or nt["prefer"])
        axp.annotate(nt["text"], xy=(nt["i"], nt["y"]), xycoords="data",
                     xytext=slot, textcoords="axes fraction",
                     fontsize=9.5, color=ACC, fontweight="bold", ha="center", va="center", zorder=9,
                     arrowprops=dict(arrowstyle="->", color=ACC, lw=1.3, shrinkB=5,
                                     connectionstyle="arc3,rad=0.14"),
                     bbox=dict(boxstyle="round,pad=0.35", fc="#FFF7ED", ec=ACC, lw=0.9, alpha=0.98))

    # 거래량
    axv.bar(x, d["volume"], width=w,
            color=[UP if r["close"] >= r["open"] else DOWN for _, r in d.iterrows()], alpha=0.55)
    axv.plot(x, d["vol_ma20"], color=INK3, lw=1.2)
    axv.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v/10000:,.0f}만"))
    axv.set_xticklabels([]); axv.set_ylabel("거래량", fontsize=9, color=INK2)

    # MACD
    axm.bar(x, d["macd_hist"], width=w,
            color=[UP if v >= 0 else DOWN for v in d["macd_hist"]], alpha=0.45)
    axm.plot(x, d["macd"], color="#35176B", lw=1.6, label="MACD")
    axm.plot(x, d["macd_sig"], color="#B45309", lw=1.4, label="시그널")
    axm.axhline(0, color=INK3, lw=0.8)
    # MACD 크로스 마커
    if "macd_cross_mark" in d.columns:
        gold_idxs = [i for i, m in d["macd_cross_mark"].items() if m == 1]
        dead_idxs = [i for i, m in d["macd_cross_mark"].items() if m == -1]
        if gold_idxs:
            axm.scatter(gold_idxs, d["macd"].iloc[gold_idxs], marker="^", s=60,
                        color=CROSS_GOLD, edgecolors="white", linewidths=0.8,
                        zorder=10, label="골든크로스")
        if dead_idxs:
            axm.scatter(dead_idxs, d["macd"].iloc[dead_idxs], marker="v", s=60,
                        color=CROSS_DEAD, edgecolors="white", linewidths=0.8,
                        zorder=10, label="데드크로스")
    axm.legend(loc="upper left", fontsize=8, frameon=False, ncol=4, labelcolor=INK2)
    axm.set_xticklabels([]); axm.set_ylabel("MACD", fontsize=9, color=INK2)
    axm.yaxis.set_major_formatter(FuncFormatter(
        lambda v, _: "0" if abs(v) < 1e-9 else (f"{v/10000:,.0f}만" if abs(v) >= 10000 else f"{v:,.0f}")))

    # RSI
    axr.plot(x, d["rsi"], color="#5B2CA8", lw=1.6)
    axr.axhline(70, color=UP, lw=0.9, ls=(0, (4, 3)))
    axr.axhline(30, color=DOWN, lw=0.9, ls=(0, (4, 3)))
    axr.axhspan(30, 70, color="#f6f4fb", zorder=0)
    axr.set_ylim(0, 100); axr.set_yticks([30, 50, 70])
    axr.set_ylabel("RSI(14)", fontsize=9, color=INK2)
    axr.annotate(f"{last['rsi']:.0f}", xy=(x[-1], last["rsi"]), xytext=(6, 0),
                 textcoords="offset points", color="#5B2CA8", fontsize=9.5,
                 fontweight="bold", va="center", annotation_clip=False)

    step = max(len(d)//8, 1)
    ticks = list(range(0, len(d), step))
    axr.set_xticks(ticks)
    axr.set_xticklabels([d["date"].iloc[i].strftime("%y.%m.%d") for i in ticks], fontsize=8.5)
    for ax in (axp, axv, axm): ax.set_xticks(ticks)

    fig.text(0.075, 0.018, "데이터: Yahoo Finance 일봉 · 지표는 종가 기준 자체 계산 · "
                           "본 차트는 정보 제공용이며 매매 권유가 아닙니다.",
             fontsize=8, color=INK3)
    out = f"{CHARTS}/{code}.png"
    fig.savefig(out, facecolor=SURF); plt.close(fig)
    return out

# ── 요약 ──────────────────────────────────────────────────────────
def summarize(df, code, name, asof, prev_close=None):
    r, p = df.iloc[-1], df.iloc[-2]
    pv = prev_close if prev_close else p["close"]
    win60, win120 = df.tail(60), df.tail(120)
    hi52, lo52 = df.tail(240)["high"].max(), df.tail(240)["low"].min()
    mk, mdays = last_cross(df["macd"], df["macd_sig"])
    wma20 = weekly_ma20(df)
    s = {
        "code": code, "name": name, "asof": asof,
        "close": int(r["close"]), "prev_close": int(pv),
        "open": int(r["open"]),
        "chg_pct": round((r["close"]/pv-1)*100, 2),
        "high": int(r["high"]), "low": int(r["low"]),
        "volume": int(r["volume"]), "vol_ma20": int(r["vol_ma20"]),
        "vol_ma20_prev": None if pd.isna(r["vol_ma20_prev"]) else int(r["vol_ma20_prev"]),
        "vol_ratio": None if pd.isna(r["vol_ma20_prev"]) or r["vol_ma20_prev"] == 0
                     else round(r["volume"]/r["vol_ma20_prev"], 1),
        "ma": {f"ma{n}": (None if pd.isna(r[f"ma{n}"]) else int(round(r[f"ma{n}"])))
               for n in (5, 10, 20, 240)},
        "arrangement": arrangement(r),
        "vs_ma240_pct": None if pd.isna(r["ma240"]) else round((r["close"]/r["ma240"]-1)*100, 1),
        "weekly_ma20": None if math.isnan(wma20) else int(round(wma20)),
        "above_weekly_ma20": None if math.isnan(wma20) else bool(r["close"] > wma20),
        "macd": round(float(r["macd"]), 1), "macd_sig": round(float(r["macd_sig"]), 1),
        "macd_hist": round(float(r["macd_hist"]), 1),
        "macd_cross": mk, "macd_cross_days_ago": mdays,
        "rsi": round(float(r["rsi"]), 1),
        "high_52w": int(hi52), "low_52w": int(lo52),
        "drawdown_from_52w_high_pct": round((r["close"]/hi52-1)*100, 1),
        "recent60_high": int(win60["high"].max()), "recent60_low": int(win60["low"].min()),
        "recent120_high": int(win120["high"].max()), "recent120_low": int(win120["low"].min()),
        "tenkan": None if pd.isna(r["tenkan"]) else int(round(r["tenkan"])),
        "kijun": None if pd.isna(r["kijun"]) else int(round(r["kijun"])),
        "senkou1": None if pd.isna(r["senkou1"]) else int(round(r["senkou1"])),
        "senkou2": None if pd.isna(r["senkou2"]) else int(round(r["senkou2"])),
    }
    return s

def build(code, name, asof_cut=None):
    df = pd.read_csv(f"{BASE}/data/{code}.csv", parse_dates=["date"]).sort_values("date")
    if asof_cut: df = df[df["date"] <= pd.Timestamp(asof_cut)]
    df = add_indicators(df).reset_index(drop=True)
    asof = df["date"].iloc[-1].strftime("%Y.%m.%d")
    prev_close = daum_prev_close(code, asof)
    if prev_close:
        csv_prev = int(round(float(df["close"].iloc[-2])))
        if csv_prev != prev_close:
            print(f"[prev] {code} {asof} 전일종가 {csv_prev:,} → {prev_close:,} (Daum 정규장) — 등락률 라벨 보정")
    s = summarize(df, code, name, asof, prev_close=prev_close)

    d = df.tail(120).reset_index(drop=True)
    ih, il = int(d["high"].idxmax()), int(d["low"].idxmin())
    last_i = len(d) - 1
    notes = [
        dict(i=len(d)-1, y=float(d["close"].iloc[-1]), prefer=(0.72, 0.20),
             text=f"{asof}  {s['close']:,}원 ({s['chg_pct']:+.2f}%)"
                  + (f"\n거래량 직전 20일평균의 {s['vol_ratio']}배" if s['vol_ratio'] else "")),
    ]
    # 120일 고점·저점이 마지막 봉(당일)과 같은 자리면 당일 주석과 중복이므로 넣지 않는다.
    if ih != last_i:
        notes.append(dict(i=ih, y=float(d["high"].iloc[ih]), prefer=(min(0.85, max(0.15, ih/len(d))), 0.93),
                          text=f"120일 고점 {int(d['high'].iloc[ih]):,}원"))
    if il != last_i:
        notes.append(dict(i=il, y=float(d["low"].iloc[il]), prefer=(min(0.85, max(0.15, il/len(d))), 0.07),
                          text=f"120일 저점 {int(d['low'].iloc[il]):,}원"))
    if s["ma"]["ma240"]:
        j = int(len(d) * 0.45)
        notes.append(dict(i=j, y=float(d["ma240"].iloc[j]), prefer=(0.40, 0.12),
                          text=f"240일선 {s['ma']['ma240']:,}원 · 종가는 {s['vs_ma240_pct']:+.1f}%"))

    wk = s["weekly_ma20"]
    info = (f"이동평균선 배열 : {s['arrangement']}\n"
            f"240일선 대비 : {s['vs_ma240_pct']:+.1f}%\n"
            f"주봉 20선 {wk:,}원 : {'위' if s['above_weekly_ma20'] else '아래'}\n"
            f"RSI(14) : {s['rsi']:.0f}\n"
            f"MACD : {'골든크로스' if s['macd_cross']=='golden' else '데드크로스'} "
            f"{s['macd_cross_days_ago']}거래일 전")
    png = draw(df, code, name, asof, notes=notes, info=info, prev_close=prev_close)
    dated = f"{CHARTS}/{code}_{asof.replace('.', '')}.png"
    shutil.copyfile(png, dated)
    with open(f"{ANALYSIS}/{code}.json", "w") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    return s, png

# ────────────────────────────────────────────────────────────
# 지수 차트 (2026-12-13 형 승인 · 어사이드 확정 계약)
#
# 출처는 Daum `market_index/days` 하나뿐이다. 🔴 네이버로 내려가지 않는다 —
# 네이버 일봉 종가는 시간외 단일가 반영값이고, 2026-12-13 커밋 d49c3359 에서
# 종목 일봉의 1차 출처를 네이버에서 야후로 뺀 것과 같은 이유다.
# Daum 이 실패하면 그날 지수 차트를 그리지 않는다(없는 게 틀린 것보다 낫다).
#
# 이 엔드포인트는 종가만 준다(시·고·저 없음). 그래서 캔들이 아니라 선 차트다.
# 그림에 박는 라벨: 종가 · 일간 등락률 · 주간 등락률(금요일분만) · 20일선 이격.
# 파일명: out/charts/KOSPI_<YYYYMMDD>.png · out/charts/KOSDAQ_<YYYYMMDD>.png
# ────────────────────────────────────────────────────────────
INDEX_SPECS = [("KOSPI", "코스피"), ("KOSDAQ", "코스닥")]
INDEX_MA = [(5, "#FF8C00", 1.6), (20, "#E53935", 1.8), (60, "#7B1FA2", 1.4),
            (120, "#0097A7", 1.4), (240, "#1B5E20", 2.6)]


def daum_index_days(market: str, pages: int = 4) -> pd.DataFrame:
    """Daum 지수 일별 시세 → date/close/change (오래된 순). 실패하면 예외.

    4페이지(400행)를 받는다. 120일 창 전체에 240일선을 그리려면 240+119=359행이
    필요하다. 3페이지(300행)면 240일선이 창 중간부터만 그려져 끊긴 것처럼 보인다.
    """
    rows = []
    for pg in range(1, pages + 1):
        r = requests.get("https://finance.daum.net/api/market_index/days",
                         params={"page": pg, "perPage": 100,
                                 "market": market, "pagination": "true"},
                         headers={**_UA,
                                  "Referer": "https://finance.daum.net/domestic/all_quotes"},
                         timeout=15)
        r.raise_for_status()
        got = r.json().get("data") or []
        if not got:
            break
        rows += got
        time.sleep(0.3)
    if not rows:
        raise RuntimeError(f"{market} 지수 일별 시세 0행")
    df = pd.DataFrame([{"date": str(x["date"])[:10],
                        "close": float(x["tradePrice"]),
                        "change": float(x.get("changePrice") or 0.0)} for x in rows])
    df = df.drop_duplicates("date").sort_values("date").reset_index(drop=True)
    if len(df) < 60:
        raise RuntimeError(f"{market} 지수 {len(df)}행뿐 — 이동평균을 그릴 수 없음")
    return df


def _week_base_close(df: pd.DataFrame):
    """그 주 직전 거래일 종가 — 주간 등락률의 분모."""
    last = pd.Timestamp(df["date"].iloc[-1])
    cur = last.isocalendar()[:2]
    prev = df[[pd.Timestamp(d).isocalendar()[:2] != cur for d in df["date"]]]
    return float(prev["close"].iloc[-1]) if len(prev) else None


def draw_index(market: str, label: str, df: pd.DataFrame, window: int = 120) -> str:
    asof = df["date"].iloc[-1]
    close = float(df["close"].iloc[-1])
    chg = float(df["change"].iloc[-1])
    prev = close - chg
    chg_pct = (close / prev - 1.0) * 100.0 if prev else 0.0
    ma = {n: float(df["close"].rolling(n).mean().iloc[-1])
          for n, _c, _w in INDEX_MA if len(df) >= n}
    gap20 = (close / ma[20] - 1.0) * 100.0 if 20 in ma else None

    # 주간 등락률은 금요일 생성분에만 (주말 글이 쓰는 차트)
    wk_pct = None
    if pd.Timestamp(asof).weekday() == 4:
        base = _week_base_close(df)
        if base:
            wk_pct = (close / base - 1.0) * 100.0

    d = df.tail(window).reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(12.0, 6.4), dpi=110)
    fig.patch.set_facecolor(SURF); ax.set_facecolor(SURF)
    x = np.arange(len(d))
    ax.plot(x, d["close"], color=INK, lw=2.0, zorder=5, label="종가")
    for n, c, w in INDEX_MA:
        if len(df) < n:
            continue
        ser = df["close"].rolling(n).mean().tail(window).reset_index(drop=True)
        ax.plot(x, ser, color=c, lw=w, zorder=4, label=f"{n}일선")
    ax.grid(True, color=GRID, lw=0.7, zorder=0)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    step = max(1, len(d) // 8)
    ax.set_xticks(x[::step]); ax.set_xticklabels([s[2:] for s in d["date"][::step]], fontsize=9)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.legend(loc="best", fontsize=9, frameon=False, ncol=3)

    sign = "▲" if chg > 0 else ("▼" if chg < 0 else "–")
    head = f"{asof} 종가 {close:,.2f}  {sign}{abs(chg_pct):.2f}%"
    if wk_pct is not None:
        head += f"   ·   주간 {wk_pct:+.2f}%"
    if gap20 is not None:
        head += f"   ·   20일선 이격 {gap20:+.2f}%"
    fig.suptitle(f"{label} ({market})", x=0.075, y=0.975, ha="left",
                 fontsize=17, color=INK, fontweight="bold")
    fig.text(0.075, 0.918, head, fontsize=10.5, color=INK2, ha="left")
    fig.text(0.925, 0.975, "차트로 보는 오늘", fontsize=10, color=INK3, ha="right")
    fig.text(0.075, 0.022, "데이터: 다음 금융 지수 일별 시세 · 지표는 종가 기준 자체 계산 "
                           "· 본 차트는 정보 제공용이며 매매 권유가 아닙니다.",
             fontsize=8.5, color=INK3, ha="left")
    fig.subplots_adjust(left=0.075, right=0.925, top=0.875, bottom=0.095)
    out = f"{CHARTS}/{market}_{asof.replace('-', '')}.png"
    fig.savefig(out, facecolor=SURF); plt.close(fig)
    print(f"[ok] {label} {asof} 종가 {close:,.2f} ({chg_pct:+.2f}%)"
          + (f" 주간 {wk_pct:+.2f}%" if wk_pct is not None else "")
          + f" 20일선 이격 {gap20:+.2f}% → {out}")
    return out


def build_index_charts() -> list:
    """지수 차트 2장. 🔴 실패해도 run 을 멈추지 않는다 — 미발행 방지가 차트보다 우선."""
    made = []
    for market, label in INDEX_SPECS:
        try:
            made.append(draw_index(market, label, daum_index_days(market)))
        except Exception as e:
            print(f"[warn] {label} 지수 차트 생략: {e}", file=sys.stderr)
    return made


if __name__ == "__main__":
    mkt_path = f"{BASE}/out/market.json"
    mkt = json.load(open(mkt_path)) if os.path.exists(mkt_path) else {}
    cut = mkt.get("date")

    todo, seen = [], set()
    for p in mkt.get("picked", []):
        if p["code"] not in seen:
            todo.append((p["code"], p["name"], True)); seen.add(p["code"])
    wf = f"{BASE}/watchlist.json"
    watch = json.load(open(wf)) if os.path.exists(wf) else []
    for w in watch:
        if w["code"] not in seen:
            todo.append((w["code"], w["name"], False)); seen.add(w["code"])
    if not todo:
        todo = [(os.path.basename(f)[:6], os.path.basename(f)[:6], True)
                for f in sorted(glob.glob(f"{BASE}/data/*.csv"))]

    results, failed = {}, []
    for code, name, is_pick in todo:
        try:
            s_, png = build(code, name, cut)
            results[code] = s_
            print(f"[ok] {name} {code} {s_['asof']} → {png}")
        except Exception as e:
            failed.append({"code": code, "name": name, "error": str(e)})
            print(f"[fail] {name} {code}: {e}", file=sys.stderr)

    perf = []
    for w in watch:
        r = results.get(w["code"])
        if not r: continue
        perf.append({**w, "last_date": r["asof"], "last_close": r["close"],
                     "return_pct": round((r["close"] / w["intro_close"] - 1) * 100, 2)})
    if perf:
        up   = sum(1 for p in perf if p["return_pct"] > 0)
        down = sum(1 for p in perf if p["return_pct"] < 0)
        summary = {"count": len(perf), "up": up, "down": down,
                   "flat": len(perf) - up - down,
                   "avg_return_pct": round(sum(p["return_pct"] for p in perf) / len(perf), 2)}
    else:
        summary = {"count": 0}
    json.dump({"as_of": cut, "rows": perf, "summary": summary, "failed": failed},
              open(f"{BASE}/out/performance.json", "w"), ensure_ascii=False, indent=1)
    print("\n[누적 수익률]", json.dumps(summary, ensure_ascii=False))
    for p in perf:
        print(f"  {p['name']:<12} {p['intro_close']:>10,} → {p['last_close']:>10,}  {p['return_pct']:+.2f}%")

    # 지수 차트 — 어떤 실패도 원고 경로를 막지 않는다
    try:
        idx = build_index_charts()
        print(f"\n[지수 차트] {len(idx)}장")
    except Exception as e:
        print(f"[warn] 지수 차트 단계 생략: {e}", file=sys.stderr)
