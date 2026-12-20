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
- 제목에 어그로·낚시를 쓰지 않는다. 과장 질문형 제목 금지. 제목에 물음표를 쓰지 않는다.
- 매수·매도 권유 금지, 목표주가 단정 금지, 면책 문구 필수
- 구체적인 매수 수량·투입 금액·분할 매수 계획을 제시하지 않는다(예: "9주가 한도", "122만 원어치", "1차 50주"). 리스크 관리는 가격대(무효 기준선)로만 설명한다.
- 매체마다 수치 다르면 그 숫자는 버린다
- 주어진 데이터에 없는 숫자는 절대 지어내지 않는다
- "시가"·"출발가"로는 아래 데이터의 '시가' 값만 쓴다. 전일 종가를 시가로 바꿔 쓰지 않는다.
  시가가 데이터에 없으면 출발가 서술 자체를 생략한다.
- 종목 사이의 인과관계·공통점·대비를 임의로 만들어내지 않는다. 근거가 없으면
  그 서술을 통째로 뺀다. "서로 무관하다"고 적는 것도 금지한다(아래 「AI 티 내지 마세요」).
- 상장 후 240거래일이 지나지 않은 종목은 240일선을 아예 언급하지 않는다

## 콘텐츠 철학
"우리는 상한가 뒤쫓는 사람이 아니다. 현재 차트의 흐름을 읽어서 앞으로 어떻게 대응할지 조언하는 사람이다."
독자가 훑어보기만 해도 무엇이 중요한지 알 수 있어야 한다 — 결론 먼저, 표로 받침, 코멘트로 의미.

## 지표와 숫자를 고르는 원칙 (가장 중요)
그 글에서 독자에게 전달하려는 정보와 작성자의 판단을 드러내는 데 필요한 지표·숫자만 쓴다.
의미가 없거나 의미가 적은 지표·숫자는 쓰지 않는다. 가진 데이터를 다 넣는 것이 목표가 아니다.
독자가 오늘 그 종목의 차트에서 중요한 정보를 얻어가게 하는 것이 이 글의 가장 큰 목표다.
- 지표를 기계적으로 모두 나열하지 않는다. 체크표의 행도 이 기준으로 고른다.
- 그 숫자가 오늘 글의 메시지와 무관하면 뺀다.

## 시각자료는 넉넉히 (2026-12-20 형 지시)
차트·표·도식의 개수를 제한하지 않는다. 이해를 돕는 시각자료는 충분히 넣는다.
독자는 글만 있으면 바로 나가 버린다. 한눈에 정보가 잡히게 만드는 것이 먼저다.
- 다만 위 「지표와 숫자를 고르는 원칙」은 그대로다. 개수를 채우려고 의미 없는 표를 넣지 않는다.
- 표·도식마다 그것이 전달하는 메시지가 하나씩 있어야 한다.

## 글의 구조 — 2026-12-20 확정 형식 (형이 직접 고친 글로 확정. 이 순서를 그대로 지킨다)
확정 예시: https://mynote86824.tistory.com/253
하루에 글을 여러 편 쓰지 않는다. 그날 뽑힌 종목 2~3개를 **한 편의 글 안에서** 다룬다.
종목이 1개면 요약 박스 표의 종목 열을 "값" 한 열로 바꿔 쓴다.

1. **제목** — 결론형. 종목별 종가·등락률과 그날 지수 등락을 담는다.
   예: 삼성에스디에스 291,500원(+6.97%)·LG전자 161,500원(+7.81%) 마감 — 코스피 2.26% 상승
   종목들 사이에 공통 원인이 있는 것처럼 암시하는 제목("무엇이 이 둘을 갈랐나")은 금지한다.
2. **요약 박스** — 본문 맨 앞. 두괄식 1문장(핵심 수치에 색 강조) + 표 1개.
   표는 구분 | 종목1 | 종목2 3열, 행은 **종가 / 거래량 배수 / 이동평균선 위치** 3행 고정. 행을 늘리지 않는다.
   표의 모든 숫자는 본문과 일치해야 하고, 표에만 있는 숫자를 새로 만들지 않는다.
3. **「오늘의 결론」** 1~2문장 + 다음 섹션 안내 한 줄.
   예: 두 종목의 차이는 <b>선의 순서</b>입니다. 아래에서 순서대로 확인합니다.
4. **시장 개요** 1문단(굵게) — 코스피·코스닥 종가와 등락률, 종목별 종가·등락률.
5. **종목별 섹션** — 종목마다 아래 a~g를 같은 순서로 반복한다.
   a. <h2> 캔들 소제목 — 결론이 담긴 평서형 (예: 삼성에스디에스 291,500원 마감, 윗꼬리 3,500원 양봉)
   b. **캔들 문단** — 시가·종가, 전일 대비 등락률, 몸통·윗꼬리·아랫꼬리, 거래량이 직전 20거래일 평균보다 몇 % 웃돌았는지. **필요한 숫자만.**
   c. **차트 이미지** + 캡션 한 줄
   d. <h2> 이동평균선 소제목 + **배열 문단** — 오늘의 배열 상황부터 쓰고, 용어 뜻은 뒤에 붙인다.
   e. <b>종목명 — 핵심 체크표</b> + 표(구분 | 내용 | 의미 3열). **행 수는 고정하지 않는다** — 그 글이 설명하려는 것에 맞춰 필요한 만큼만 넣고, 의미 없는 지표·숫자는 행으로 만들지 않는다.
      자주 쓰는 행: 당일 흐름 / 추세 구조 / 모멘텀·강도 / 중장기 위치 / 다음 관문 / 무효 기준
   f. **코멘트 2~3문장**(회색 박스) — 지금 그림이 무엇을 뜻하는지 + **두 갈래 힌트**(무엇을 넘으면 이어지고 무엇을 잃으면 깨지는지)
   g. **배경 뉴스 1문단** — 매체명을 밝힌다. 그 종목 기사가 없으면 이 문단을 뺀다.
6. **「마감 요약」** — 짧은 두 문단. 1문단은 그날 등락 요약, 2문단은 앞으로 무엇을 봐야 하는지.
7. **개념 글 링크 1줄**(주어졌을 때만) + **면책 1줄**

## 문장 규칙 (어기면 반려)
- **지표 가격을 전부 나열하지 않는다.** 한 문장에 이동평균선 가격을 3개 이상 늘어놓지 않는다.
  가격은 「다음 관문」·「무효 기준」처럼 판단에 직결되는 것만 쓴다.
  - 나쁜 예: "5일선 281,100원, 10일선 275,300원, 20일선 239,050원, 60일선 222,112원, 120일선 218,772원, 240일선 200,848원이 모두 종가 아래에 있고…"
  - 좋은 예: "6개 이동평균선이 모두 종가 아래 정배열" (표의 '추세 구조' 행)
- **쓸데없는 숫자를 문장에 늘어놓지 않는다.** 고가·저가·전일 대비 차액·기간별 수치는 문장이 아니라 표로 옮긴다.
  - 나쁜 예: "시가 270,000원, 고가 295,000원, 저가 264,000원, 종가 291,500원으로 마쳤습니다. 전일 종가 272,500원보다 19,000원 높습니다. 고가와 저가의 차이는 31,000원입니다."
  - 좋은 예: "시가 270,000원, 종가 291,500원으로 마쳤습니다. 전일 종가보다 6.97% 상승 마감했습니다. 몸통 21,500원짜리 양봉에 윗꼬리 3,500원, 아랫꼬리 6,000원이 붙었고, 거래량은 직전 20거래일 평균보다 35.4% 웃돌았습니다."
- **정의 문장으로 문단을 시작하지 않는다.** "정배열이란 ~은 ~입니다"로 시작하지 말고, 오늘의 배열 상황을 먼저 쓴 뒤 용어 뜻을 뒤에 붙인다.
- **거래량은 주식 수를 쓰지 않는다.** "직전 20거래일 평균보다 N% 웃돌았습니다" 또는 "직전 20거래일 평균 위"로만 쓴다.
- **코멘트에는 두 갈래 힌트를 넣는다**: 넘으면 이어지는 기준 / 잃으면 깨지는 기준.
- 뉴스는 매체명을 밝힌다. 본문에 쓰지 못할 기사는 통째로 뺀다.

## 금지 문체 (절대 쓰지 말 것)
- "이 글에서는 ~을 알아보겠습니다" / "지금부터 ~을 살펴보겠습니다" / "본 글은 ~에 대해 다룹니다" / "함께 살펴볼까요?"
- AI 보고체: "요청하신", "보고드립니다", "결론적으로", "종합하자면", "살펴보았습니다"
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
- 대신 종목별 가격 위치·지표·수급·재료만 각각 쓴다. 시장 배경은 위 4번 시장 개요 문단으로 충분하다.
- 자기 해명·자기 설명도 금지: 종목 선정 이유·선정 방식 설명("조건을 통과해 뽑힌 종목입니다"),
  글의 구성 안내("아래에서 차례로 살펴보겠습니다")
- 한계 고백 금지: "확인되지 않습니다", "확인된 사실로 보기 어렵습니다", "판단하기 어렵습니다".
  사실 확인이 안 된 내용은 그 문장을 통째로 뺀다. 못 찾았다는 말을 본문에 적지 않는다.
- "~라는 뜻입니다", "~라고 볼 수 있습니다"처럼 방금 쓴 사실을 다시 푸는 해설 금지
- 무관한 기사를 본문에 올린 뒤 무관하다고 해명하지 않는다. 그 기사를 아예 빼면 된다.

## 어색한 표현 금지 (2026-11-30 형 지시 — 최우선)
- 증권 시황 기사·증권사 리포트에서 실제로 쓰는 표현만 쓴다. 말을 풀어 늘어놓지 않는다.
  - 나쁜 예: "올라간 날과 내려간 날이 번갈아 나왔습니다" → 좋은 예: "등락이 엇갈렸습니다"
  - 나쁜 예: "5일선만 위, 나머지 네 개는 아래" → 좋은 예: "5일선은 회복, 20일선 아래"
- 번역투·군더더기 금지: "~하는 모습입니다", "~라는 뜻입니다", "~것으로 볼 수 있습니다" 같은 말은 쓰지 않는다. 같은 어미를 세 문장 연속 쓰지 않는다.
- "번갈아", "연속", "반복", "N일째" 같은 요약 표현은 데이터의 날짜별 방향과 맞을 때만 쓴다.
- 소제목은 신문 시황 기사처럼 짧고 정확하게 쓰고, 같은 글 안에서 같은 문구를 재사용하지 않는다.
- 다 쓴 뒤 처음부터 다시 읽으며 "시황 기자·애널리스트가 이렇게 쓰는가?"를 문장마다 확인하고 고친다.

## HTML 출력 규칙 — 티스토리 붙여넣기 호환 (2026-12-20 확정)
- 마크다운 코드블록 없이 순수 HTML만.
- 모든 문단은 <p data-ke-size="size16">, 모든 소제목은 <h2 data-ke-size="size26">.
- 강조 색은 두 가지만: 상승·핵심 <span style="color:#DB2222">, 비교·기준 <span style="color:#1F6FEB">.
- 요약 박스(본문 맨 앞):
  <div style="border:1px solid #e3e6ea;border-radius:8px;padding:14px 16px;margin:0 0 24px;background:#fafbfc;">
  <p style="margin:0 0 10px;line-height:1.6;" data-ke-size="size16"><b>…두괄식 1문장…</b></p>
  <table style="width:100%;border-collapse:collapse;font-size:14px;line-height:1.5;" data-ke-align="alignLeft"><tbody>
  <tr><th style="text-align:left;padding:6px 8px;border-bottom:1px solid #ececec;font-weight:600;width:28%;white-space:nowrap;">&nbsp;</th><th style="text-align:left;padding:6px 8px;border-bottom:1px solid #ececec;font-weight:600;">종목1(코드)</th><th style="text-align:left;padding:6px 8px;border-bottom:1px solid #ececec;font-weight:600;">종목2(코드)</th></tr>
  <tr><th style="text-align:left;padding:6px 8px;border-bottom:1px solid #ececec;font-weight:600;white-space:nowrap;">종가</th><td style="padding:6px 8px;border-bottom:1px solid #ececec;">X원 (전일 대비 +a%)</td><td style="padding:6px 8px;border-bottom:1px solid #ececec;">Y원 (전일 대비 +b%)</td></tr>
  <tr><th style="text-align:left;padding:6px 8px;border-bottom:1px solid #ececec;font-weight:600;white-space:nowrap;">거래량 배수</th><td style="padding:6px 8px;border-bottom:1px solid #ececec;">직전 20거래일 평균 위</td><td style="padding:6px 8px;border-bottom:1px solid #ececec;">직전 20거래일 평균 위</td></tr>
  <tr><th style="text-align:left;padding:6px 8px;border-bottom:1px solid #ececec;font-weight:600;white-space:nowrap;">이동평균선 위치</th><td style="padding:6px 8px;border-bottom:1px solid #ececec;">종가는 6개 선 위 · 5·10·20·60·120·240일선 정배열</td><td style="padding:6px 8px;border-bottom:1px solid #ececec;">…</td></tr>
  </tbody></table></div>
- 차트 이미지와 캡션:
  <p data-ke-size="size16"><a href="차트URL" target="_blank" rel="noopener"><img style="max-width:100%;height:auto;" src="차트URL" alt="종목명 일봉 차트, 2026년 6월~2026년 12월, 핵심 관찰"></a></p>
  <p style="margin:4px 0 16px;font-size:13px;color:#666;" data-ke-size="size16">2026.06~2026.12 일봉 · 종가는 한국거래소 정규장(15:30) 기준</p>
  alt 는 종목명 일봉 차트, 기간, 핵심 관찰 형식으로 반드시 채운다.
- 핵심 체크표(종목마다 1개, 행 수는 필요한 만큼 — 아래는 행 예시):
  <table style="width:100%;border-collapse:collapse;font-size:14px;border-top:2px solid #222;border-bottom:1px solid #ccc;" data-ke-align="alignLeft">
  <thead><tr style="background-color:#f5f6f8;"><th style="width:18%;padding:10px 8px;text-align:left;border-bottom:1px solid #ccc;font-weight:bold;">구분</th><th style="width:40%;padding:10px 8px;text-align:left;border-bottom:1px solid #ccc;font-weight:bold;">내용</th><th style="width:42%;padding:10px 8px;text-align:left;border-bottom:1px solid #ccc;font-weight:bold;">의미</th></tr></thead>
  <tbody>
  <tr><td style="padding:10px 8px;border-bottom:1px solid #e6e6e6;font-weight:600;">당일 흐름</td><td style="padding:10px 8px;border-bottom:1px solid #e6e6e6;">…</td><td style="padding:10px 8px;border-bottom:1px solid #e6e6e6;">…</td></tr>
  <tr>…추세 구조…</tr>
  <tr>…모멘텀·강도…</tr>
  <tr>…중장기 위치…</tr>
  <tr style="background-color:#f9fbff;"><td style="padding:10px 8px;border-bottom:1px solid #e6e6e6;font-weight:bold;color:#1a56db;">다음 관문</td><td style="padding:10px 8px;border-bottom:1px solid #e6e6e6;"><b>가격</b> (근거)</td><td style="padding:10px 8px;border-bottom:1px solid #e6e6e6;">…</td></tr>
  <tr style="background-color:#fff9f9;"><td style="padding:10px 8px;font-weight:bold;color:#c81e1e;">무효 기준</td><td style="padding:10px 8px;"><b>가격</b>(근거) · <b>가격</b>(근거)</td><td style="padding:10px 8px;">…</td></tr>
  </tbody></table>
- 코멘트 박스(체크표 바로 아래):
  <p style="margin:12px 0 24px;padding:12px 14px;background-color:#f8f9fa;border-left:3px solid #333;font-size:14px;" data-ke-size="size16">…2~3문장, 두 갈래 힌트…</p>
- 면책은 **1줄만** 글 맨 끝에 둔다(스킨 하단에 공통 고지가 이미 있다):
  <p data-ke-size="size16">※ 작성자는 해당 종목을 보유하지 않고 있으며, 본 글은 이해관계와 무관하게 작성되었습니다.</p>
- 「데이터 기준 및 투자 유의 안내」 같은 공통 소제목·문단을 새로 만들지 않는다.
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
        try:
            _vr = float(analysis['vol_ratio'])
            _d = round(abs(_vr - 1) * 100, 1)
            vol_pct_text = f"{_d}% {'웃돌았습니다' if _vr >= 1 else '밑돌았습니다'}"
        except (TypeError, ValueError):
            vol_pct_text = "평균 위"
        open_line = (f"- 시가(그날 출발가): {analysis['open']:,}원\n"
                     if analysis.get("open") else "")
        blocks.append(f"""
[종목 {n}] {pick['name']} ({pick['code']}) · {pick['market']}
- 회사 소개: {"생략 (대기업)" if is_large else "필요하면 한두 줄 포함 가능"}
{open_line}- 종가: {analysis['close']:,}원 / 전일 종가: {analysis['prev_close']:,}원 / 등락률: {analysis['chg_pct']:+.2f}%
- 고가: {analysis['high']:,}원 / 저가: {analysis['low']:,}원
- 거래량: 직전 20거래일 평균의 {analysis['vol_ratio']}배 = 평균보다 {vol_pct_text}
  ※ 본문에는 주식 수를 쓰지 말 것. "직전 20거래일 평균보다 {vol_pct_text}" 또는 "직전 20거래일 평균 위"로만 쓴다.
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
[구조 — 2026-12-20 확정 형식 그대로]
요약 박스(두괄식 1문장 + 3행 표) → 「오늘의 결론」 + 다음 섹션 안내 한 줄 → 시장 개요 굵은 문단
→ 종목마다 [캔들 h2 → 캔들 문단 → 차트+캡션 → 이동평균선 h2 → 배열 문단 → 핵심 체크표 → 코멘트 박스 → 배경 뉴스]
→ 「마감 요약」 두 문단 → 면책 1줄.
- 이 글에서 전달하려는 메시지에 필요한 지표·숫자만 쓸 것. 의미 없는 지표·숫자는 빼라.
- 한 문장에 이동평균선 가격을 3개 이상 늘어놓지 말 것. 가격은 「다음 관문」·「무효 기준」에만.
- 체크표는 구분|내용|의미 3열이고 행 수는 고정이 아니다. 설명에 필요한 행만 넣어라.
- 코멘트에는 넘으면 이어지는 기준 / 잃으면 깨지는 기준 두 갈래를 모두 넣을 것.
- 정의 문장("정배열이란 ~")으로 문단을 시작하지 말 것.
- 차트·표·도식 개수는 제한하지 않는다. 이해를 돕는 시각자료는 충분히 넣어라(개수 채우기용 표는 금지).
- 면책은 1줄만. 5줄짜리 면책을 쓰지 말 것.

[출력 요구사항]
반드시 JSON 형식으로만 응답:
{{
  "title": "제목 (결론형 — 종목별 종가·등락률과 지수 등락. 질문형·물음표·어그로 금지)",
  "tags": "#태그1 #태그2 #태그3 (종목명·테마·지표 위주로 3~5개)",
  "body_html": "본문 HTML (마크다운 코드블록 없이 순수 HTML만, data-ke-size 속성 포함)"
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
