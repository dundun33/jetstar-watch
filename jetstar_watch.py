#!/usr/bin/env python3
"""
jetstar_watch.py
----------------
成田(NRT) → ケアンズ(CNS) の Jetstar 直行便（2026-08-08）に
予約可能な空席が出た瞬間に、iPhone へ ntfy でプッシュ通知する監視スクリプト。

使い方:
  1) pip install fast-flights requests
  2) iPhone に「ntfy」アプリを入れ、下の NTFY_TOPIC と同じトピックを購読
  3) 単発チェック（cron / GitHub Actions 向け）:   python jetstar_watch.py
     常駐監視（90秒ごと）:                          python jetstar_watch.py --loop 90

環境変数（任意・推奨）:
  NTFY_TOPIC   …  推測されにくい長いランダム文字列にする（これが実質パスワード）
  NTFY_SERVER  …  既定 https://ntfy.sh（セルフホスト時は自分のURL）
  MAX_PRICE    …  この金額(USD)以下のときだけ通知。未設定なら空席があれば常に通知
"""

import os
import re
import sys
import json
import time
import datetime
import requests

# ====== 設定（ここを書き換えるだけでOK） ======
ORIGIN      = "NRT"
DESTINATION = "CNS"
DATE        = "2026-08-08"           # 監視したい出発日
AIRLINE     = "jetstar"              # 機内名にこの語を含む便だけ対象（小文字で照合）
NONSTOP_ONLY = True                  # 直行のみ
NTFY_SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh")
NTFY_TOPIC  = os.environ.get("NTFY_TOPIC", "CHANGE-ME-to-a-long-random-string-7h3k9q")
MAX_PRICE   = os.environ.get("MAX_PRICE")          # 例: "650"（USD）。Noneなら価格上限なし
REPUSH_MIN  = 15                     # 空席が続く間、何分おきに再通知して「催促」するか
STATE_FILE  = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".jetstar_state.json")
# タップで開く予約画面（自分の検索URLに差し替えると尚良し）
BOOKING_URL = "https://www.jetstar.com/jp/ja/home"
# ============================================


def fetch_flights():
    """Google Flights から該当区間・日付の便を取得して返す。失敗時は None。"""
    from fast_flights import FlightData, Passengers, get_flights
    result = get_flights(
        flight_data=[FlightData(date=DATE, from_airport=ORIGIN, to_airport=DESTINATION)],
        trip="one-way",
        seat="economy",
        passengers=Passengers(adults=1, children=0, infants_in_seat=0, infants_on_lap=0),
        fetch_mode="fallback",       # bot対策でブロックされた時の保険
    )
    return result.flights


def parse_price(price_str):
    """'$612' / '¥98,000' などから数値だけ抜く。取れなければ None。"""
    if not price_str:
        return None
    digits = re.sub(r"[^\d]", "", str(price_str))
    return int(digits) if digits else None


def find_match(flights):
    """条件に合う「予約可能な」Jetstar便を探す。見つかれば便オブジェクト、なければ None。"""
    if not flights:
        return None
    for f in flights:
        name = (getattr(f, "name", "") or "").lower()
        stops = getattr(f, "stops", None)
        price = parse_price(getattr(f, "price", None))
        if AIRLINE not in name:
            continue
        if NONSTOP_ONLY and stops not in (0, None):
            continue
        if price is None:           # 価格なし=実質まだ買えない → 対象外
            continue
        if MAX_PRICE and price > int(MAX_PRICE):
            continue
        return f
    return None


def load_state():
    try:
        with open(STATE_FILE) as fp:
            return json.load(fp)
    except Exception:
        return {"available": False, "last_push_ts": 0}


def save_state(state):
    try:
        with open(STATE_FILE, "w") as fp:
            json.dump(state, fp)
    except Exception:
        pass


def push(flight):
    """iPhone へ ntfy で通知。"""
    price = getattr(flight, "price", "?")
    dep   = getattr(flight, "departure", "?")
    msg = (f"{ORIGIN}→{DESTINATION} {DATE} に Jetstar 直行の空席！ "
           f"{price} / 出発 {dep}. 今すぐ予約を。")
    try:
        requests.post(
            f"{NTFY_SERVER}/{NTFY_TOPIC}",
            data=msg.encode("utf-8"),
            headers={
                "Title": "✈️ Jetstar 空席アラート",
                "Priority": "urgent",          # 集中モードを貫通しやすい
                "Tags": "airplane,rotating_light",
                "Click": BOOKING_URL,          # 通知タップで予約画面へ
            },
            timeout=20,
        )
        print(f"[{datetime.datetime.now():%H:%M:%S}] PUSHED: {msg}")
    except Exception as e:
        print("push failed:", e)


def check_once():
    state = load_state()
    try:
        flights = fetch_flights()
    except Exception as e:
        print("fetch failed:", e)
        return
    match = find_match(flights)
    now = time.time()

    if match:
        became_available = not state.get("available", False)
        stale = (now - state.get("last_push_ts", 0)) > REPUSH_MIN * 60
        if became_available or stale:      # 出た瞬間 or 一定時間ごとに催促
            push(match)
            state["last_push_ts"] = now
        state["available"] = True
        print(f"[{datetime.datetime.now():%H:%M:%S}] available ✅")
    else:
        state["available"] = False
        print(f"[{datetime.datetime.now():%H:%M:%S}] sold out / no fare ❌")
    save_state(state)


def main():
    loop_secs = None
    if "--loop" in sys.argv:
        i = sys.argv.index("--loop")
        loop_secs = int(sys.argv[i + 1]) if i + 1 < len(sys.argv) else 90
    if loop_secs:
        print(f"watching every {loop_secs}s … (Ctrl+C to stop)")
        while True:
            check_once()
            time.sleep(loop_secs)
    else:
        check_once()


if __name__ == "__main__":
    main()
