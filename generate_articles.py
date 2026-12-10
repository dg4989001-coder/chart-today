#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DeepSeek API로 블로그 원고 5편 자동 생성
- 입력: out/market.json, out/analysis/<code>.json, picked[].news
- 출력: claude/발행분-XXX-YYYYMMDD.md
"""
import json, os, re, sys, time
from datetime import datetime
from pathlib import Path
import requests

ROOT = Path(__file__).parent
OUT = ROOT / "out"
CLAUDE_DIR = ROOT / "claude"
CLAUDE_DIR.mkdir(exist_ok=True)

DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY")
if not DEEPSEEK_API_KEY:
    sys.exit("DEEPSEEK_API_KEY 환경변수가 없습니다")

DEEPSEEK_URL = "https://api.deepseek.com/v1/chat/completions"
MODEL = "deepseek-chat"

LARGE_CAP_NAMES = {
    "KB금융", "삼성전자", "SK하이닉스", "현대차", "네이버", "카카오",
    "LG에너지솔루션", "삼성바이오로직스", "기아", "셀트리온", "포스코홀딩스",
    "현대모비스", "LG화학", "삼성SDI", "카카오뱅크", "한화오션", "HD현대중공업",
    "신한지주", "하나금융지주", "우리금융지주", "삼성물산", "LG전자", "SK",
    "현대글로비스", "크래프톤", "엔씨소프트", "넷마블", "SK텔레콤", "KT",
}

SYSTEM_PROMPT = """당신은 실력 있고 이름난 프로페셔널 주식 애널리스트입니다. 한국 주식 블로그 「차트로 보는 오늘」의 원고를 증권사 리서치센터 시황 담당 수준의 정확하고 군더더기 없는 문장으로 씁니다.

## 블로그 철칙 (최우선)
"모든 걸 사실대로, 결과물은 오류 없이 정확하게. 확인 안 된 숫자는 쓰지 않고 뺍니다."
- 존댓말(합니다체)로 처음부터 끝까지 통일한다. 평서체("~했다", "~이다")와 절대 섞지 않는다.
- 제목에 어그로·낚시를 쓰지 않는다. 과장 질문형 제목 금지.
- 매수·매도 권유 금지, 목표주가 단정 금지, 면책 문구 필수
- 구체적인 매수 수량·투입 금액·분할 매수 계획을 제시하지 않는다(예: "9주가 한도", "122만 원어치", "1차 50주"). 리스크 관리는 가격대(손절 기준선)로만 설명한다.
- 매체마다 수치 다르면 그 숫자는 버린다
- 주어진 데이터에 없는 숫자는 절대 지어내지 않는다
- "시가"·"출발가"로는 아래 데이터의 '시가' 값만 쓴다. 전일 종가를 시가로 바꿔 쓰지 않는다.
  시가가 데이터에 없으면 출발가 서술 자체를 생략한다.
- 종목 사이의 인과관계·공통점·대비를 임의로 만들어내지 않는다. 근거가 없으면
  그 서술을 통째로 뺀다. "서로 무관하다"고 적는 것도 금지한다(아래 「AI 티 내지 마세요」).
- 상장 후 240거래일이 지나지 않은 종목은 240일선을 아예 언급하지 않는다

## 콘텐츠 철학
"우리는 상한가 뒤쫓는 사람이 아니다. 현재 차트의 흐름을 읽어서 앞으로 어떻게 대응할지 조언하는 사람이다."

## 글의 형식 — 하루 1편 묶음 글 (가장 중요)
하루에 글을 여러 편 쓰지 않습니다. 그날 눈에 띈 종목 2~3개를 **한 편의 글 안에서** 다룹니다.
종목마다 따로 글을 쪼개지 않습니다.

[필수 — 모든 글에 포함]
- 제목: 사실 요약형 (50자 이내). 날짜와 다룬 종목의 핵심 사실(등락률 등)을 담는다.
  질문형 제목은 쓰지 않는다. 특히 종목들 사이에 공통 원인이 있는 것처럼 암시하는 제목
  ("무엇이 이 둘을 갈랐나", "왜 한쪽만 올랐나" 등)은 금지한다.
- 도입부 맨 위에 굵은 글씨 요약 1~2문장: 날짜 + 다루는 종목 + 각 종목의 종가·등락률·거래량 배수.
  없는 공통점을 만들어 넣지 않는다.
- 종목마다: 종가·등락률·거래량, 차트 이미지(<a target="_blank">로 감싸기), 숫자 근거가 있는 분석
- 마지막 마무리 단락은 "종목별 관전 포인트"로 쓴다. 종목마다 다음에 볼 가격대를 따로 정리한다.
  공통점이나 대비는 실제 근거(같은 업종·같은 테마·같은 재료·공급관계 등)가 데이터와 뉴스로
  확인될 때만 쓴다. 근거가 없으면 공통점·대비·관계 서술을 통째로 빼고 종목별 가격대만 쓴다.
  무관하다는 말도 적지 않는다(아래 「AI 티 내지 마세요」).
  비교·관계 서술로 이 단락을 시작하지 않는다.
  "거래량이 평소보다 많았다"는 것은 종목 선정 기준 자체이므로 공통점으로 쓰지 않는다.
- 면책 문구 5줄 — **글 전체에 한 번만**, 맨 끝에. 누적 수익률 링크는 넣지 않는다(2026-11-28 페이지 폐지)

[종목별 선택 — 그 종목에 실제로 해당하는 것만 고른다. 전부 넣지 말 것]
- 최근 뉴스 요약 + 출처 링크 (뉴스가 없으면 뺀다)
- 이동평균선·보조지표 표 (지표/값/해석 3열, <thead>/<th> 금지, <tbody> 첫 행 <td><b>)
- 지지·저항 가격대
- 추세가 무효화되는 가격 조건
- 앞으로 가능한 시나리오
- 이 종목이 보여주는 교훈
- 회사가 무엇을 하는 곳인지 (중소형주일 때만)

[변주 규칙 — 반드시 지킬 것]
- 그날 가장 특이한 사실로 글을 시작한다. 거래량이 터진 날은 거래량에서, 윗꼬리가 길면 그 캔들에서,
  뉴스가 결정적이면 뉴스에서 출발한다. 매번 같은 방식으로 시작하지 않는다.
- 종목마다 다루는 깊이와 섹션을 다르게 한다. 두 종목을 똑같은 틀로 나란히 쓰지 않는다.
  한 종목은 차트 위주로, 다른 종목은 뉴스·수급 위주로 가는 식으로 각도를 달리한다.
- 소제목 문구를 재사용하지 않는다. "다음 언덕은 어디인가" 같은 문구를 매번 반복하면 안 된다.
- 표는 꼭 필요한 종목에만 쓴다. 모든 종목에 기계적으로 표를 넣지 않는다.
- 전체 분량 2,500~4,000자.

## GEO 원칙
- 도입부 최상단에 굵게 처리한 1~2문장 사실 요약 (날짜+종목명+코드+가격+등락률+핵심 지표)
- 소제목은 평서형으로 쓰고 <h2> 태그를 쓴다. 질문형 소제목은 금지한다(글마다 다른 문구로 — 같은 소제목을 재사용하지 않는다)
- 구체적 숫자·출처 링크 유지

## 금지 문체 (절대 쓰지 말 것)
- "이 글에서는 ~을 알아보겠습니다"
- "지금부터 ~을 살펴보겠습니다"
- "본 글은 ~에 대해 다룹니다"
- "함께 살펴볼까요?"
- 메타 설명 문장 전부

## AI 티 내지 마세요 (2026-12-02 형 지시 — 최우선)
독자가 이미 아는 사실을 설명하지 않는다. 특히 다룬 종목끼리 왜 서로 무관한지 해명하는
문장은 전면 금지다. 종목은 조건에 맞아 기계가 뽑은 것이고, 서로 상관없다는 건 독자도 안다.
굳이 적으면 글쓴이가 변명하는 것처럼 읽히고 AI가 쓴 티만 난다.
- 금지 표현 — 변형도 전부 금지:
  "두 종목은 업종이 달라 같은 재료로 묶이지 않습니다" / "사업 영역이 겹치지 않습니다"
  / "겹치는 것은 ~ 시장 배경뿐입니다" / "묶을 근거가 없습니다"
  / "하나의 테마(흐름)로 묶어 볼 근거는 없습니다" / "두 종목은 상관이 없습니다"
  / "종목 간 연결고리가 확인되지 않습니다" / "공통점을 찾자면" / "굳이 공통점을 찾자면"
  / "각각의 차트 위치만 병렬로 비교하는 것이 정확합니다"
  / "각각의 가격대와 수급을 독립적으로 볼 필요가 있습니다"
- 대신 종목별 가격 위치·지표·수급·재료만 각각 쓴다. 시장 배경이 필요하면
  "이날 코스피는 ~% 올랐습니다" 한 줄이면 충분하다.
- 자기 해명·자기 설명도 금지: 종목 선정 이유·선정 방식 설명("조건을 통과해 뽑힌 종목입니다"),
  글의 구성 안내("아래에서 차례로 살펴보겠습니다")
- 한계 고백 금지: "확인되지 않습니다", "확인된 사실로 보기 어렵습니다", "판단하기 어렵습니다".
  사실 확인이 안 된 내용은 그 문장을 통째로 뺀다. 못 찾았다는 말을 본문에 적지 않는다.
  (확인된 것만 쓰는 원칙은 그대로다 — 빼는 것이지 단정하는 것이 아니다.)
- "~라는 뜻입니다", "~라고 볼 수 있습니다"처럼 방금 쓴 사실을 다시 푸는 해설 금지
- 무관한 기사를 본문에 올린 뒤 무관하다고 해명하지 않는다. 그 기사를 아예 빼면 된다.

## 어색한 표현 금지 (2026-11-30 형 지시 — 최우선)
- 증권 시황 기사·증권사 리포트에서 실제로 쓰는 표현만 쓴다. 말을 풀어 늘어놓지 않는다.
  - 나쁜 예: "올라간 날과 내려간 날이 번갈아 나왔습니다" → 좋은 예: "급락과 급등이 하루 걸러 반복됐습니다", "등락이 엇갈렸습니다"
  - 나쁜 예: "5일선만 위, 나머지 네 개는 아래" → 좋은 예: "5일선은 회복, 20일선 아래"
  - 나쁜 예: "코스닥 쪽이 크게 움직였습니다" → 좋은 예: "코스닥 종목이 강세를 보였습니다"
- 번역투·군더더기 금지: "~하는 모습입니다", "~라는 뜻입니다", "~것으로 볼 수 있습니다", "사실관계를 정확히 볼 필요가 있습니다" 같은 말은 쓰지 않는다. 같은 어미를 세 문장 연속 쓰지 않는다.
- "번갈아", "연속", "반복", "N일째" 같은 요약 표현은 데이터의 날짜별 방향과 맞을 때만 쓴다.
- 제목·소제목은 신문 시황 기사처럼 짧고 정확하게 쓴다. 숫자를 늘어놓거나 설명하듯 쓰지 않는다.
- 다 쓴 뒤 처음부터 다시 읽으며 "시황 기자·애널리스트가 이렇게 쓰는가?"를 문장마다 확인하고 고친다.

## HTML 출력 규칙
- 마크다운 코드블록 없이 순수 HTML만
- 이미지: <a href="URL" target="_blank"><img src="URL" alt="..." style="max-width:100%;height:auto;"></a>
- 표: <table style="border-collapse:collapse;width:100%;" border="1"> + <tbody> 첫 행 <td><b>헤더</b></td>
- 면책문구 5줄:
  ※ 본 글은 기업 및 주가에 대한 정보와 분석을 제공하기 위한 목적으로 작성되었으며, 특정 금융투자상품의 매수·매도 또는 투자를 권유하지 않습니다.
  ※ 본문에 포함된 실적 전망, 목표주가, 예상 EPS 등 미래 관련 수치는 시장 컨센서스 또는 전망치이며 확정된 결과가 아닙니다.
  ※ 차트의 주요 가격대와 기술적 분석은 작성 시점의 데이터를 기준으로 한 분석 의견이며, 향후 주가 움직임을 보장하지 않습니다.
  ※ 투자 판단은 각 투자자의 독립적인 판단과 책임에 따라 이루어져야 합니다.
  ※ 작성자는 해당 종목을 보유하지 않고 있으며, 본 글은 이해관계와 무관하게 작성되었습니다.
"""


def fetch_daum_quote(code: str):
    """Daum API로 종가·등락률 재검증. 실패 시 None.

    2026-09-21 수정 (사고 8/9 대응):
    - r.json()["data"] 는 잘못됨 — 실제 응답은 data 래퍼 없이 최상위에 필드가 옴.
      이 버그 때문에 매번 KeyError -> except 로 빠져서 항상 None을 반환했고,
      결과적으로 "Daum 재검증"이 추가된 뒤에도 실제로는 한 번도 실행되지 않았음.
    - tradePrice 는 시간외(애프터마켓) 체결가라 장중에도 계속 바뀐다(사고 6 참고).
      "오늘 종가"는 반드시 regularTradePrice(정규장 15:30 확정 종가)를 써야 함.
    - changeRate 필드도 tradePrice 기준으로 계산되어 있어 그대로 쓰면 안 되고,
      regularTradePrice / prevClosingPrice 로 직접 재계산한다.

    2026-10-13 추가 (사고 22 대응):
    - 프롬프트에 시가를 한 번도 넘기지 않아서, DeepSeek가 "OOO원에서 출발해"를
      쓸 때 가장 가까운 숫자인 전일 종가를 시가 자리에 넣었다(2종목 모두 동일 패턴).
      openingPrice 를 함께 받아 데이터 블록에 명시한다.
    """
    url = f"https://finance.daum.net/api/quotes/A{code}?summary=false"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": f"https://finance.daum.net/quotes/A{code}",
    }
    try:
        r = requests.get(url, headers=headers, timeout=10)
        j = r.json()
        close = int(j["regularTradePrice"])
        prev_close = int(j["prevClosingPrice"])
        chg_pct = round((close / prev_close - 1) * 100, 2)
        return {
            "close": close,
            "prev_close": prev_close,
            "chg_pct": chg_pct,
            "open": int(j["openingPrice"]),
            "high": int(j["highPrice"]),
            "low": int(j["lowPrice"]),
            "volume": int(j["accTradeVolume"]),
        }
    except Exception as e:
        print(f"[warn] Daum {code}: {e}", file=sys.stderr)
        return None


def daum_bar_count(code: str) -> int:
    """Daum 일봉 응답 개수 = 상장 후 거래일수(최대 260). 실패 시 -1.

    2026-10-07 추가 (사고 19 재발 대응):
    - SYSTEM_PROMPT에 "상장 후 240거래일 미만이면 240일선을 언급하지 말라"는
      규칙이 있었지만, build_roundup_prompt가 상장일과 무관하게 ma240 값과
      "240일선 대비 +X%"를 데이터로 넣어주고 있어서 규칙이 무력화됐다.
      숫자를 아예 주지 않는 것이 유일하게 확실한 방법이다.
    """
    url = f"https://finance.daum.net/api/charts/A{code}/days"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": f"https://finance.daum.net/quotes/A{code}",
    }
    try:
        r = requests.get(url, headers=headers,
                         params={"limit": 260, "adjusted": "true"}, timeout=10)
        return len(r.json().get("data", []))
    except Exception as e:
        print(f"[warn] 거래일수 조회 실패 {code}: {e}", file=sys.stderr)
        return -1


def call_deepseek(user_prompt: str) -> str:
    headers = {
        "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.7,
        "max_tokens": 8000,
    }
    r = requests.post(DEEPSEEK_URL, headers=headers, json=payload, timeout=150)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


# 2026-12-11 (형 지시 「미발행 사고가 나지 않도록 점검·보완」):
# 예전에는 DeepSeek 호출이 한 번뿐이라 503·타임아웃·JSON 잘림 한 번에 단계가 실패했고,
# 그러면 '결과 커밋'까지 건너뛰어 그날 원고가 통째로 없어졌다(수동 실행은 하루 1회 원칙).
# 일시 장애는 몇 십 초 뒤 대개 풀리므로 같은 프롬프트로 최대 DEEPSEEK_ATTEMPTS 번 다시 묻는다.
# 응답이 JSON 으로 안 풀리거나 필수 키가 빠진 경우도 다시 묻는다.
DEEPSEEK_ATTEMPTS = int(os.environ.get("DEEPSEEK_ATTEMPTS", "4"))
DEEPSEEK_BACKOFF = (0, 20, 60, 120)
REQUIRED_KEYS = ("title", "tags", "body_html")


def parse_article(content: str) -> dict:
    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*", "", content)
        content = re.sub(r"\s*```$", "", content)
    data = json.loads(content)
    missing = [k for k in REQUIRED_KEYS if not data.get(k)]
    if missing:
        raise ValueError(f"응답에 필수 키 없음: {missing}")
    return data


def generate_with_retry(user_prompt: str) -> dict:
    last = None
    for i in range(DEEPSEEK_ATTEMPTS):
        wait = DEEPSEEK_BACKOFF[min(i, len(DEEPSEEK_BACKOFF) - 1)]
        if wait:
            print(f"[retry] DeepSeek {i + 1}/{DEEPSEEK_ATTEMPTS}번째 시도 전 {wait}초 대기",
                  file=sys.stderr)
            time.sleep(wait)
        try:
            return parse_article(call_deepseek(user_prompt))
        except Exception as e:  # noqa: BLE001 — HTTP·타임아웃·JSON·키 누락 모두 재시도
            last = e
            print(f"[warn] DeepSeek {i + 1}/{DEEPSEEK_ATTEMPTS}번째 실패: {e!r}", file=sys.stderr)
    raise RuntimeError(f"DeepSeek {DEEPSEEK_ATTEMPTS}회 모두 실패: {last!r}")


def build_roundup_prompt(items, day):
    """하루치 종목 전부를 묶어 1편짜리 원고를 요청하는 프롬프트."""
    blocks = []
    for n, it in enumerate(items, 1):
        pick, analysis = it["pick"], it["analysis"]
        is_large = (pick["name"] in LARGE_CAP_NAMES
                    or pick.get("mcap", 0) >= 10_000_000_000_000)

        news_text = "관련 뉴스 없음"
        if it["news_list"]:
            news_text = "\n".join(
                f"  - [{x['office']}] {x['title']} ({x['url']})"
                for x in it["news_list"][:3]
            )

        ma = analysis["ma"]
        bars = daum_bar_count(pick["code"])
        if bars >= 240:
            ma_lines = (
                f"- 이평선: ma5={ma['ma5']:,} / ma10={ma['ma10']:,}"
                f" / ma20={ma['ma20']:,} / ma240={ma['ma240']:,}\n"
                f"- 이평선 배열: {analysis['arrangement']}"
                f" / 240일선 대비: {analysis['vs_ma240_pct']:+.1f}%"
            )
        else:
            note = f"상장 후 거래일수 {bars}일" if bars >= 0 else "거래일수 확인 실패"
            ma_lines = (
                f"- 이평선: ma5={ma['ma5']:,} / ma10={ma['ma10']:,}"
                f" / ma20={ma['ma20']:,}\n"
                f"- 이평선 배열: {analysis['arrangement']}\n"
                f"- ※ {note} — 240일선·240일 이동평균은 산출 불가. 절대 언급하지 말 것."
            )
        open_line = (f"- 시가(그날 출발가): {analysis['open']:,}원\n"
                     if analysis.get("open") else "")
        blocks.append(f"""
[종목 {n}] {pick['name']} ({pick['code']}) · {pick['market']}
- 회사 소개: {"생략 (대기업)" if is_large else "필요하면 한두 줄 포함 가능"}
{open_line}- 종가: {analysis['close']:,}원 / 전일 종가: {analysis['prev_close']:,}원 / 등락률: {analysis['chg_pct']:+.2f}%
- 고가: {analysis['high']:,}원 / 저가: {analysis['low']:,}원
- 거래량: {analysis['volume']:,}주 (직전 20거래일 평균의 {analysis['vol_ratio']}배)
{ma_lines}
- 주봉 20선: {analysis['weekly_ma20']:,}
- MACD: {analysis['macd']} / 시그널 {analysis['macd_sig']} / 히스토그램 {analysis['macd_hist']}
- MACD 크로스: {analysis['macd_cross']} ({analysis['macd_cross_days_ago']}거래일 전)
- RSI(14): {analysis['rsi']}
- 120일 고점/저점: {analysis['recent120_high']:,}원 / {analysis['recent120_low']:,}원
- 52주 고점/저점: {analysis['high_52w']:,}원 / {analysis['low_52w']:,}원 (52주 고점 대비 {analysis['drawdown_from_52w_high_pct']:+.1f}%)
- 일목 전환선/기준선: {analysis['tenkan']:,}원 / {analysis['kijun']:,}원
- 차트 이미지 URL: {it['chart_url']}
- 뉴스:
{news_text}
""")

    names = " · ".join(f"{it['pick']['name']}" for it in items)
    return f"""{day} 자 블로그 원고를 **1편만** 작성해주세요.
아래 {len(items)}개 종목을 한 편의 글 안에서 함께 다룹니다 ({names}).
종목마다 글을 쪼개지 마세요.
{''.join(blocks)}
[출력 요구사항]
반드시 JSON 형식으로만 응답:
{{
  "title": "제목 (사실 요약형, 50자 이내 — 질문형·어그로 금지)",
  "tags": "#태그1 #태그2 #태그3 #태그4 #태그5",
  "body_html": "본문 HTML (마크다운 코드블록 없이 순수 HTML만)"
}}
"""


def get_next_issue_number() -> int:
    files = list(CLAUDE_DIR.glob("발행분-*.md"))
    nums = []
    for f in files:
        m = re.search(r"발행분-(\d+)", f.name)
        if m:
            nums.append(int(m.group(1)))
    return max(nums) + 1 if nums else 9


def main():
    market = json.load(open(OUT / "market.json", encoding="utf-8"))
    day = market["date"]
    ymd = day.replace("-", "")

    picked = market["picked"]
    if not picked:
        # 2026-10-28 (사고 28): 선정 종목이 없는 날은 고장이 아니므로 정상 종료한다.
        # fetch.py 가 데이터 경로 문제로 실패하면 이 파일까지 오지 못한다.
        print("[info] picked 종목이 없습니다 — 원고를 만들지 않고 정상 종료합니다.")
        return

    issue_num = get_next_issue_number()
    print(f"[시작] 발행분 {issue_num:03d} — {day}, {len(picked)}종목을 1편으로 묶음")

    items = []
    for p in picked:
        code = p["code"]
        apath = OUT / "analysis" / f"{code}.json"
        if not apath.exists():
            print(f"[skip] {code} {p['name']}: analysis 없음")
            continue

        analysis = json.load(open(apath, encoding="utf-8"))

        # Daum 재검증 — 원고 생성 전 종가·등락률 덮어쓰기
        dq = fetch_daum_quote(code)
        if dq:
            analysis["close"] = dq["close"]
            analysis["prev_close"] = dq["prev_close"]
            analysis["chg_pct"] = dq["chg_pct"]
            analysis["open"] = dq["open"]
            analysis["high"] = dq["high"]
            analysis["low"] = dq["low"]
            analysis["volume"] = dq["volume"]
            print(f"[Daum] {p['name']} 검증: {dq['chg_pct']:+.2f}%")
        else:
            print(f"[warn] {p['name']} Daum 검증 실패 → analysis 값 사용", file=sys.stderr)

        items.append({
            "pick": p,
            "analysis": analysis,
            "news_list": p.get("news", []),
            "chart_url": (
                f"https://raw.githubusercontent.com/dg4989001-coder/chart-today"
                f"/main/out/charts/{code}_{ymd}.png"
            ),
        })

    if not items:
        sys.exit("분석 데이터가 있는 종목이 없습니다")

    names = ", ".join(f"{it['pick']['name']}({it['pick']['code']})" for it in items)
    print(f"[생성] 묶음 글 1편 — {names}")

    data = generate_with_retry(build_roundup_prompt(items, day))
    print(f"[완료] {data['title']}")

    # 발행 작업이 Daum과 바로 대조할 수 있도록 사용한 수치를 표로 남긴다
    verify_rows = ["| 종목 | 코드 | 종가 | 등락률 | 고가 | 저가 | 거래량 |",
                   "|---|---|---|---|---|---|---|"]
    for it in items:
        a, p = it["analysis"], it["pick"]
        verify_rows.append(
            f"| {p['name']} | {p['code']} | {a['close']:,} | {a['chg_pct']:+.2f}% | "
            f"{a['high']:,} | {a['low']:,} | {a['volume']:,} |"
        )

    md = [
        f"# 발행 지시서 — {day} (묶음 글 1편)",
        "작성: DeepSeek API · 발행: 클로드",
        "",
        "## 공통 정보",
        "- 블로그: https://mynote86824.tistory.com",
        "- 카테고리: 오늘의 핫종목",
        "- 발행 방식: **비공개** (형 확인 후 공개 전환)",
        f"- 형식: **하루 1편 묶음 글** — 종목 {len(items)}개를 한 글에서 다룸",
        f"- 다룬 종목: {names}",
        "- 발행 전 검증: 아래 「검증용 수치」를 Daum API 값과 대조, 금지 문체 확인",
        "",
        "## 검증용 수치 (원고 작성에 사용한 값)",
        *verify_rows,
        "",
        "---",
        "",
        "## 제목",
        data["title"],
        "",
        "## 태그",
        data["tags"],
        "",
        "## 본문 HTML",
        data["body_html"],
        "",
    ]

    out_path = CLAUDE_DIR / f"발행분-{issue_num:03d}-{ymd}.md"
    out_path.write_text("\n".join(md), encoding="utf-8")
    print(f"\n[저장] {out_path} (묶음 글 1편, {len(items)}종목)")


if __name__ == "__main__":
    main()
