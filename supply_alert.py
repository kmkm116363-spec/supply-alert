"""
=======================================================
  한국 주식 수급 알림봇 (텔레그램 연동)
  대상 종목: SK하이닉스, 우리기술, 한울반도체
  데이터: pykrx (무료, API키 없이 사용 가능)
=======================================================

【 사용 전 준비 】
1. 라이브러리 설치:
   pip install pykrx requests schedule

2. 텔레그램 봇 설정 (config.py 또는 아래 CONFIG 수정):
   - BotFather에서 봇 생성 → TOKEN 발급
   - @userinfobot 에서 본인 CHAT_ID 확인
   
3. 실행:
   python supply_alert.py

【 수급 신호 기준 】
- 외국인 순매수 > 임계값 → 외국인 수급 유입
- 기관 순매수   > 임계값 → 기관 수급 유입
- 외국인+기관   > 임계값 → 동반 수급 (강한 신호)
"""

import time
import schedule
import requests
from datetime import datetime, date
from pykrx import stock

# ─────────────────────────────────────────
#  ★ 여기를 본인 정보로 수정하세요 ★
# ─────────────────────────────────────────
CONFIG = {
    "TELEGRAM_TOKEN": "8748354641:AAHDzHNew2Rzew5Y5AUoLgYGV6wwKxz_mUk",
    "TELEGRAM_CHAT_ID": "7994103021",

    # 수급 임계값 (원 단위, 기본: 5억원)
    "THRESHOLD_FOREIGN": 500_000_000,   # 외국인 순매수 기준금액
    "THRESHOLD_INST":    500_000_000,   # 기관 순매수 기준금액
    "THRESHOLD_COMBO":   1_000_000_000, # 외국인+기관 합산 기준금액

    # 모니터링 간격 (분)
    "INTERVAL_MINUTES": 5,

    # 장 시작/종료 시간
    "MARKET_OPEN":  "09:00",
    "MARKET_CLOSE": "15:30",
}

# ─────────────────────────────────────────
#  모니터링 종목 설정
# ─────────────────────────────────────────
WATCH_STOCKS = {
    "000660": "SK하이닉스",
    "032820": "우리기술",      # 우리기술투자 - 코드 확인 필요
    "240810": "한울반도체",    # 실제 코드 확인 후 수정
}

# 직전 알림 상태 (중복 알림 방지)
LAST_ALERT = {ticker: {"foreign": 0, "inst": 0} for ticker in WATCH_STOCKS}


# ─────────────────────────────────────────
#  텔레그램 알림 전송
# ─────────────────────────────────────────
def send_telegram(message: str):
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/sendMessage"
    payload = {
        "chat_id": CONFIG["TELEGRAM_CHAT_ID"],
        "text": message,
        "parse_mode": "HTML",
    }
    try:
        res = requests.post(url, json=payload, timeout=10)
        if res.status_code == 200:
            print(f"[텔레그램 전송 성공] {datetime.now().strftime('%H:%M:%S')}")
        else:
            print(f"[텔레그램 오류] {res.status_code} - {res.text}")
    except Exception as e:
        print(f"[텔레그램 예외] {e}")


# ─────────────────────────────────────────
#  수급 데이터 조회 (pykrx)
# ─────────────────────────────────────────
def get_supply_data(ticker: str) -> dict | None:
    """
    당일 외국인/기관 순매수 금액 조회
    반환: {"foreign": int, "inst": int}
    """
    try:
        today = date.today().strftime("%Y%m%d")
        # 투자자별 거래실적 (당일)
        df = stock.get_market_trading_value_by_investor(today, today, ticker)

        if df.empty:
            return None

        # 컬럼: 기관합계, 기타법인, 개인, 외국인합계, 전체
        foreign_val = int(df.loc["외국인합계", "순매수"] if "외국인합계" in df.index else df.iloc[-2]["순매수"])
        inst_val    = int(df.loc["기관합계",   "순매수"] if "기관합계"   in df.index else df.iloc[0]["순매수"])

        return {"foreign": foreign_val, "inst": inst_val}

    except Exception as e:
        print(f"[데이터 오류] {ticker} - {e}")
        return None


# ─────────────────────────────────────────
#  수급 신호 분석 및 알림
# ─────────────────────────────────────────
def analyze_and_alert():
    now = datetime.now()
    print(f"\n[{now.strftime('%H:%M:%S')}] 수급 점검 중...")

    for ticker, name in WATCH_STOCKS.items():
        data = get_supply_data(ticker)
        if data is None:
            print(f"  {name}({ticker}): 데이터 없음")
            continue

        foreign = data["foreign"]
        inst    = data["inst"]
        combo   = foreign + inst

        print(f"  {name}({ticker}) | 외국인: {foreign/1e8:.1f}억 | 기관: {inst/1e8:.1f}억")

        alerts = []

        # ── 외국인 단독 수급 ──
        if foreign >= CONFIG["THRESHOLD_FOREIGN"]:
            if foreign != LAST_ALERT[ticker]["foreign"]:
                alerts.append(
                    f"👤 <b>외국인 순매수</b> {foreign/1e8:.1f}억원 유입"
                )
                LAST_ALERT[ticker]["foreign"] = foreign

        # ── 기관 단독 수급 ──
        if inst >= CONFIG["THRESHOLD_INST"]:
            if inst != LAST_ALERT[ticker]["inst"]:
                alerts.append(
                    f"🏛 <b>기관 순매수</b> {inst/1e8:.1f}억원 유입"
                )
                LAST_ALERT[ticker]["inst"] = inst

        # ── 외국인+기관 동반 수급 (강한 신호) ──
        if foreign > 0 and inst > 0 and combo >= CONFIG["THRESHOLD_COMBO"]:
            alerts.append(
                f"🔥 <b>동반 수급!</b> 합산 {combo/1e8:.1f}억원"
            )

        # ── 알림 전송 ──
        if alerts:
            msg = (
                f"📈 <b>[수급 신호]</b> {name} ({ticker})\n"
                f"━━━━━━━━━━━━━━━━\n"
                + "\n".join(alerts) +
                f"\n━━━━━━━━━━━━━━━━\n"
                f"🕐 {now.strftime('%m/%d %H:%M')}"
            )
            send_telegram(msg)
        else:
            # 수급 이탈(매도 전환) 감지
            if (LAST_ALERT[ticker]["foreign"] > 0 and foreign < 0):
                msg = (
                    f"📉 <b>[수급 이탈]</b> {name} ({ticker})\n"
                    f"외국인 순매도 전환: {foreign/1e8:.1f}억원\n"
                    f"🕐 {now.strftime('%m/%d %H:%M')}"
                )
                send_telegram(msg)
                LAST_ALERT[ticker]["foreign"] = foreign


# ─────────────────────────────────────────
#  장 시간 체크
# ─────────────────────────────────────────
def is_market_open() -> bool:
    now = datetime.now()
    # 주말 제외
    if now.weekday() >= 5:
        return False
    t = now.strftime("%H:%M")
    return CONFIG["MARKET_OPEN"] <= t <= CONFIG["MARKET_CLOSE"]


def run_if_market_open():
    if is_market_open():
        analyze_and_alert()
    else:
        print(f"[{datetime.now().strftime('%H:%M')}] 장 시간 외 - 대기 중")


# ─────────────────────────────────────────
#  메인 실행
# ─────────────────────────────────────────
def main():
    print("=" * 50)
    print("  한국 주식 수급 알림봇 시작")
    print(f"  모니터링 종목: {', '.join(WATCH_STOCKS.values())}")
    print(f"  점검 간격: {CONFIG['INTERVAL_MINUTES']}분")
    print(f"  수급 임계값: 외국인 {CONFIG['THRESHOLD_FOREIGN']/1e8:.0f}억 / 기관 {CONFIG['THRESHOLD_INST']/1e8:.0f}억")
    print("=" * 50)

    # 텔레그램 시작 알림
    send_telegram(
        "🤖 <b>수급 알림봇 시작</b>\n"
        f"모니터링: {', '.join(WATCH_STOCKS.values())}\n"
        f"임계값: 외국인/기관 각 {CONFIG['THRESHOLD_FOREIGN']/1e8:.0f}억원 이상\n"
        f"간격: {CONFIG['INTERVAL_MINUTES']}분마다 점검"
    )

    # 즉시 1회 실행
    run_if_market_open()

    # 스케줄 등록
    schedule.every(CONFIG["INTERVAL_MINUTES"]).minutes.do(run_if_market_open)

    while True:
        schedule.run_pending()
        time.sleep(30)


if __name__ == "__main__":
    main()
