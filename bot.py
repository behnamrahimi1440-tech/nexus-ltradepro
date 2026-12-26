import os
import logging
import threading
from datetime import datetime, timezone

import requests
from flask import Flask
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO
)
log = logging.getLogger("nexus-flow")

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("Set TELEGRAM_BOT_TOKEN in your hosting environment.")

HTTP = requests.Session()
HTTP.headers.update({"User-Agent": "NEXUS-FLOW-PRO/1.0"})
app = Flask(__name__)

@app.get("/")
def home():
    return "NEXUS FLOW PRO is running", 200

@app.get("/health")
def health():
    return {"status": "ok", "service": "NEXUS FLOW PRO"}, 200

def get_json(url, timeout=15):
    response = HTTP.get(url, timeout=timeout)
    response.raise_for_status()
    return response.json()

def fmt_pct(value):
    try:
        return f"{float(value):+.2f}%"
    except (TypeError, ValueError):
        return "ناموجود"

def market_snapshot():
    # Binance public market data: no API key and no trading permissions.
    symbols = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
               "ADAUSDT", "DOGEUSDT", "LINKUSDT", "AVAXUSDT", "DOTUSDT"]
    data = get_json("https://api.binance.com/api/v3/ticker/24hr")
    by_symbol = {x.get("symbol"): x for x in data}
    rows = []
    for symbol in symbols:
        item = by_symbol.get(symbol)
        if item:
            rows.append({
                "symbol": symbol.replace("USDT", ""),
                "change": float(item.get("priceChangePercent", 0)),
                "quote_volume": float(item.get("quoteVolume", 0)),
                "price": float(item.get("lastPrice", 0))
            })
    return rows

def chain_snapshot():
    # DefiLlama chain TVL data. TVL change is a liquidity proxy, not a direct
    # wallet-to-wallet transfer or proof that BTC was swapped into SOL.
    data = get_json("https://api.llama.fi/v2/chains")
    wanted = {"Bitcoin", "Ethereum", "Solana", "BSC", "Arbitrum", "Base"}
    rows = []
    for item in data:
        name = item.get("name")
        if name in wanted:
            rows.append({
                "name": name,
                "tvl": float(item.get("tvl") or 0),
                "change_1d": item.get("change_1d"),
                "change_7d": item.get("change_7d")
            })
    return sorted(rows, key=lambda x: x["tvl"], reverse=True)

def money(value):
    if value >= 1_000_000_000:
        return f"${value/1_000_000_000:.2f}B"
    if value >= 1_000_000:
        return f"${value/1_000_000:.1f}M"
    return f"${value:,.0f}"

def build_scan():
    markets = market_snapshot()
    if not markets:
        return "داده بازار دریافت نشد؛ کمی بعد دوباره تلاش کن."
    markets.sort(key=lambda x: x["change"], reverse=True)
    leaders = markets[:5]
    laggards = list(reversed(markets[-5:]))
    btc = next((x for x in markets if x["symbol"] == "BTC"), None)
    lines = ["📊 NEXUS FLOW PRO | اسکن بازار", ""]
    if btc:
        lines.append(f"₿ BTC: {btc['change']:+.2f}% در ۲۴ ساعت")
    lines += ["", "🟢 قوی‌ترین تغییرات ۲۴ ساعته:"]
    lines += [f"• {x['symbol']}: {x['change']:+.2f}% | حجم: {money(x['quote_volume'])}"
              for x in leaders]
    lines += ["", "🔴 ضعیف‌ترین تغییرات ۲۴ ساعته:"]
    lines += [f"• {x['symbol']}: {x['change']:+.2f}% | حجم: {money(x['quote_volume'])}"
              for x in laggards]
    lines += ["", "⚠️ این رتبه‌بندی، تغییر قیمت و حجم بازار است؛ اثبات انتقال مستقیم سرمایه از BTC به SOL نیست."]
    return "\n".join(lines)

def build_flow():
    rows = chain_snapshot()
    if not rows:
        return "داده شبکه‌ها دریافت نشد؛ بعداً دوباره امتحان کن."
    lines = ["🌐 NEXUS FLOW PRO | وضعیت نقدینگی شبکه‌ها", "",
             "TVL و تغییرات آن، نمایی از نقدینگی DeFi است؛ نه جریان قطعی انتقال کوین بین شبکه‌ها.", ""]
    for x in rows:
        lines.append(
            f"• {x['name']}: TVL {money(x['tvl'])} | روزانه {fmt_pct(x['change_1d'])} | هفتگی {fmt_pct(x['change_7d'])}"
        )
    lines += ["", "منبع: DefiLlama (داده عمومی)."]
    return "\n".join(lines)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = (
        "🚀 به NEXUS FLOW PRO خوش آمدی.\n\n"
        "ربات فعال است. از دکمه‌های زیر استفاده کن یا دستور بفرست:\n"
        "/scan — قدرت نسبی و حجم بازار\n"
        "/flow — وضعیت نقدینگی شبکه‌ها\n"
        "/help — راهنما\n\n"
        "این نسخه فقط داده عمومی می‌خواند و هیچ دسترسی برداشت یا معامله ندارد."
    )
    await update.message.reply_text(msg)

async def scan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("در حال دریافت داده بازار...")
    try:
        await update.message.reply_text(build_scan())
    except Exception as exc:
        log.exception("scan failed")
        await update.message.reply_text(f"خطا در دریافت داده بازار: {type(exc).__name__}. بعداً دوباره تلاش کن.")

async def flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("در حال بررسی داده شبکه‌ها...")
    try:
        await update.message.reply_text(build_flow())
    except Exception as exc:
        log.exception("flow failed")
        await update.message.reply_text(f"خطا در دریافت داده شبکه‌ها: {type(exc).__name__}. بعداً دوباره تلاش کن.")

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "راهنمای NEXUS FLOW PRO\n"
        "/start شروع\n/scan اسکن بازار و قدرت نسبی\n/flow تغییرات TVL شبکه‌ها\n/help راهنما\n\n"
        "توجه: تغییر قیمت، حجم و TVL معادل انتقال مستقیم BTC به SOL نیست."
    )

def run_health_server():
    port = int(os.getenv("PORT", "10000"))
    app.run(host="0.0.0.0", port=port, use_reloader=False)

def main():
    threading.Thread(target=run_health_server, daemon=True).start()
    application = Application.builder().token(TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("scan", scan))
    application.add_handler(CommandHandler("flow", flow))
    application.add_handler(CommandHandler("help", help_cmd))
    log.info("NEXUS FLOW PRO polling started")
    application.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
