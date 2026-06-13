#!/usr/bin/env python3
"""
CryptoAlert Bot — Telegram bot for crypto price alerts.

Features:
  /price BTC            — current price
  /alert BTC > 70000    — notify when BTC rises above 70000
  /alert ETH < 3000     — notify when ETH drops below 3000
  /alert BTC +5%        — notify on +5% move from now
  /alert BTC -5%        — notify on -5% move from now
  /list                 — list your active alerts
  /del 2                — delete alert #2
  /help

Single file. Deps: ccxt, requests. Storage: alerts.json (per chat).
Config via env: BOT_TOKEN (required), EXCHANGE (default binance),
                QUOTE (default USDT), POLL_SEC (default 20).

Sellable template — clean, no heavy framework, easy to deploy on any VPS.
"""
from __future__ import annotations

import json
import os
import threading
import time
import traceback
from pathlib import Path

import ccxt
import requests

# ---------------- config ----------------
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
EXCHANGE_ID = os.environ.get("EXCHANGE", "binance").strip()
QUOTE = os.environ.get("QUOTE", "USDT").strip().upper()
POLL_SEC = int(os.environ.get("POLL_SEC", "20"))
STORE = Path(__file__).with_name("alerts.json")

API = f"https://api.telegram.org/bot{BOT_TOKEN}"

# ---------------- state ----------------
# alerts[chat_id] = [ {id, symbol, kind, value, base, hit} ]
#   kind: "above" | "below" | "pct"
_lock = threading.Lock()
_alerts: dict[str, list[dict]] = {}
_next_id = 1

exchange = getattr(ccxt, EXCHANGE_ID)({"enableRateLimit": True})


# ---------------- persistence ----------------
def load() -> None:
    global _alerts, _next_id
    if STORE.exists():
        data = json.loads(STORE.read_text())
        _alerts = data.get("alerts", {})
        _next_id = data.get("next_id", 1)


def save() -> None:
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"alerts": _alerts, "next_id": _next_id}, indent=2))
    tmp.replace(STORE)


# ---------------- telegram api ----------------
def send(chat_id: str | int, text: str) -> None:
    try:
        requests.post(
            f"{API}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
            timeout=15,
        )
    except Exception:
        traceback.print_exc()


# ---------------- prices ----------------
def symbol_pair(sym: str) -> str:
    sym = sym.upper()
    return sym if "/" in sym else f"{sym}/{QUOTE}"


def get_price(sym: str) -> float | None:
    try:
        t = exchange.fetch_ticker(symbol_pair(sym))
        return float(t["last"])
    except Exception:
        return None


def get_funding(sym: str) -> str:
    """Funding rate for the perpetual swap of `sym` (e.g. BTC/USDT:USDT)."""
    sym = sym.upper().split("/")[0]
    try:
        fr = exchange.fetch_funding_rate(f"{sym}/{QUOTE}:{QUOTE}")
        rate = fr.get("fundingRate")
        if rate is None:
            return f"No funding data for {sym}."
        pct = rate * 100
        nxt = fr.get("fundingDatetime") or ""
        ann = pct * 3 * 365  # ~3 funding windows/day
        return (f"{sym} perp funding: <b>{pct:+.4f}%</b> / 8h "
                f"(~{ann:+.1f}%/yr)\nnext: {nxt}")
    except Exception:
        return f"Funding not available for {sym} on {EXCHANGE_ID}."


# ---------------- command parsing ----------------
HELP = (
    "<b>CryptoAlert Bot</b>\n"
    "/price BTC — current price (multi: /price BTC ETH SOL)\n"
    "/funding BTC — perpetual funding rate\n"
    "/alert BTC &gt; 70000 — alert above\n"
    "/alert ETH &lt; 3000 — alert below\n"
    "/alert BTC +5% — alert on +5% move\n"
    "/alert BTC -5% — alert on -5% move\n"
    "/list — your alerts\n"
    "/del 2 — delete alert #2\n"
)


def add_alert(chat_id: str, parts: list[str]) -> str:
    global _next_id
    # parts after "/alert": SYMBOL OP VALUE  e.g. ["BTC", ">", "70000"]
    # or compact pct: ["BTC", "+5%"]
    if len(parts) < 2:
        return "Format: /alert BTC > 70000  |  /alert BTC +5%"
    sym = parts[0].upper()

    joined = "".join(parts[1:])
    price = get_price(sym)
    if price is None:
        return f"Unknown symbol or exchange down: {sym}/{QUOTE}"

    # percent move
    if joined.endswith("%"):
        try:
            pct = float(joined.rstrip("%"))
        except ValueError:
            return "Bad percent. Example: /alert BTC +5%"
        with _lock:
            a = {"id": _next_id, "symbol": sym, "kind": "pct",
                 "value": pct, "base": price, "hit": False}
            _alerts.setdefault(chat_id, []).append(a)
            _next_id += 1
            save()
        target = price * (1 + pct / 100)
        return (f"✅ Alert #{a['id']}: {sym} {pct:+g}% from {price:g} "
                f"(target ≈ {target:g})")

    # threshold above/below
    if len(parts) < 3:
        return "Format: /alert BTC > 70000"
    op = parts[1]
    try:
        val = float(parts[2].replace(",", ""))
    except ValueError:
        return "Bad number. Example: /alert BTC > 70000"
    if op in (">", ">=", "above"):
        kind = "above"
    elif op in ("<", "<=", "below"):
        kind = "below"
    else:
        return "Use > or <. Example: /alert BTC > 70000"
    with _lock:
        a = {"id": _next_id, "symbol": sym, "kind": kind,
             "value": val, "base": price, "hit": False}
        _alerts.setdefault(chat_id, []).append(a)
        _next_id += 1
        save()
    arrow = "above" if kind == "above" else "below"
    return f"✅ Alert #{a['id']}: notify when {sym} {arrow} {val:g} (now {price:g})"


def list_alerts(chat_id: str) -> str:
    with _lock:
        items = _alerts.get(chat_id, [])
        if not items:
            return "No active alerts. Add one: /alert BTC > 70000"
        lines = []
        for a in items:
            if a["kind"] == "above":
                desc = f"{a['symbol']} &gt; {a['value']:g}"
            elif a["kind"] == "below":
                desc = f"{a['symbol']} &lt; {a['value']:g}"
            else:
                desc = f"{a['symbol']} {a['value']:+g}% (from {a['base']:g})"
            lines.append(f"#{a['id']}  {desc}")
    return "Your alerts:\n" + "\n".join(lines)


def del_alert(chat_id: str, parts: list[str]) -> str:
    if not parts:
        return "Format: /del 2"
    try:
        aid = int(parts[0])
    except ValueError:
        return "Format: /del 2"
    with _lock:
        items = _alerts.get(chat_id, [])
        before = len(items)
        _alerts[chat_id] = [a for a in items if a["id"] != aid]
        save()
    return f"Deleted #{aid}" if len(_alerts.get(chat_id, [])) < before else f"No alert #{aid}"


def handle(chat_id: str, text: str) -> None:
    text = text.strip()
    if not text.startswith("/"):
        return
    parts = text.split()
    cmd = parts[0].split("@")[0].lower()
    args = parts[1:]

    if cmd in ("/start", "/help"):
        send(chat_id, HELP)
    elif cmd == "/price":
        if not args:
            send(chat_id, "Format: /price BTC  (or /price BTC ETH SOL)")
            return
        lines = []
        for s in args[:10]:
            p = get_price(s)
            lines.append(f"{s.upper()}/{QUOTE}: {p:g}" if p else f"{s.upper()}: ?")
        send(chat_id, "\n".join(lines))
    elif cmd == "/funding":
        if not args:
            send(chat_id, "Format: /funding BTC")
            return
        send(chat_id, get_funding(args[0]))
    elif cmd == "/alert":
        send(chat_id, add_alert(chat_id, args))
    elif cmd == "/list":
        send(chat_id, list_alerts(chat_id))
    elif cmd == "/del":
        send(chat_id, del_alert(chat_id, args))
    else:
        send(chat_id, "Unknown command. /help")


# ---------------- price-check loop (background) ----------------
def checker() -> None:
    while True:
        try:
            with _lock:
                snapshot = {c: list(v) for c, v in _alerts.items()}
            # collect symbols needed
            symbols = {a["symbol"] for items in snapshot.values() for a in items
                       if not a["hit"]}
            prices = {s: get_price(s) for s in symbols}

            for chat_id, items in snapshot.items():
                for a in items:
                    if a["hit"]:
                        continue
                    price = prices.get(a["symbol"])
                    if price is None:
                        continue
                    fired = False
                    msg = ""
                    if a["kind"] == "above" and price >= a["value"]:
                        fired = True
                        msg = f"🔔 {a['symbol']} is {price:g} — above {a['value']:g}"
                    elif a["kind"] == "below" and price <= a["value"]:
                        fired = True
                        msg = f"🔔 {a['symbol']} is {price:g} — below {a['value']:g}"
                    elif a["kind"] == "pct":
                        change = (price - a["base"]) / a["base"] * 100
                        if (a["value"] >= 0 and change >= a["value"]) or (
                            a["value"] < 0 and change <= a["value"]
                        ):
                            fired = True
                            msg = (f"🔔 {a['symbol']} moved {change:+.2f}% "
                                   f"({a['base']:g} → {price:g})")
                    if fired:
                        send(chat_id, msg)
                        with _lock:
                            for real in _alerts.get(chat_id, []):
                                if real["id"] == a["id"]:
                                    real["hit"] = True
                            save()
        except Exception:
            traceback.print_exc()
        time.sleep(POLL_SEC)


# ---------------- telegram long-poll ----------------
def poll() -> None:
    offset = None
    while True:
        try:
            r = requests.get(
                f"{API}/getUpdates",
                params={"timeout": 30, "offset": offset},
                timeout=40,
            )
            for upd in r.json().get("result", []):
                offset = upd["update_id"] + 1
                msg = upd.get("message") or upd.get("edited_message")
                if not msg or "text" not in msg:
                    continue
                handle(str(msg["chat"]["id"]), msg["text"])
        except Exception:
            traceback.print_exc()
            time.sleep(3)


def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("Set BOT_TOKEN env var (get it from @BotFather)")
    load()
    print(f"CryptoAlert Bot up. exchange={EXCHANGE_ID} quote={QUOTE} poll={POLL_SEC}s")
    threading.Thread(target=checker, daemon=True).start()
    poll()


if __name__ == "__main__":
    main()
