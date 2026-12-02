"""ربات قیمت لحظه‌ای — @arztimebazibot
منابع: Wallex (تتر تومان)، open.er-api (نسبت ارزهای جهانی)، CoinGecko (رمزارزها)
"""
import asyncio
import logging
import os
import time

import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

TOKEN = "9269334838:***"

WALLEX_MARKETS = "https://api.wallex.ir/v1/markets"
FX_RATES = "https://open.er-api.com/v6/latest/USD"
COINGECKO = "https://api.coingecko.com/api/v3"

CACHE_TTL = 60  # ثانیه
_cache: dict[str, tuple[float, object]] = {}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("arztime")

client = httpx.AsyncClient(timeout=12, headers={"User-Agent": "Mozilla/5.0"})


async def cached(key: str, fetch):
    """کش ساده ۶۰ ثانیه‌ای"""
    now = time.time()
    if key in _cache and now - _cache[key][0] < CACHE_TTL:
        return _cache[key][1]
    val = await fetch()
    _cache[key] = (now, val)
    return val


def fa_num(n) -> str:
    """عدد با جداکننده هزارگان"""
    try:
        return f"{float(n):,.0f}"
    except (TypeError, ValueError):
        return str(n)


def _disp_len(s: str) -> int:
    """عرض واقعی متن: کاراکترهای فارسی تقریباً دو برابر عرض دارن"""
    return sum(2 if "\u0600" <= ch <= "\u06FF" else 1 for ch in s)


def _pad(s: str, w: int) -> str:
    return s + " " * max(0, w - _disp_len(s))


def _rpad(s: str, w: int) -> str:
    return " " * max(0, w - _disp_len(s)) + s


def _table(header: list[str], rows: list[list[str]], aligns: list[str]) -> str:
    """جدول monospace: aligns = 'l' چپ یا 'r' راست"""
    widths = []
    for i, h in enumerate(header):
        w = _disp_len(h)
        for row in rows:
            w = max(w, _disp_len(str(row[i])))
        widths.append(w)
    lines = []
    sep = "  ".join("─" * w for w in widths)
    lines.append(sep)
    lines.append("  ".join(
        _pad(h, widths[i]) if aligns[i] == "l" else _rpad(h, widths[i])
        for i, h in enumerate(header)
    ).rstrip())
    lines.append(sep)
    for row in rows:
        cells = []
        for i, c in enumerate(row):
            c = str(c)
            cells.append(_pad(c, widths[i]) if aligns[i] == "l" else _rpad(c, widths[i]))
        lines.append("  ".join(cells).rstrip())
    lines.append(sep)
    return "\n".join(lines)


# ---------- منابع داده ----------

async def fetch_usdt_toman() -> dict:
    """تتر به تومان از والکس (بازار واقعی ایران)"""
    async def _f():
        r = await client.get(WALLEX_MARKETS)
        r.raise_for_status()
        sym = r.json()["result"]["symbols"]["USDTTMN"]["stats"]
        return {
            "last": float(sym["lastPrice"]),
            "bid": float(sym["bidPrice"]),
            "ask": float(sym["askPrice"]),
        }
    return await cached("usdt", _f)


async def fetch_fx() -> dict:
    """نسبت ارزهای جهانی نسبت به دلار"""
    async def _f():
        r = await client.get(FX_RATES)
        r.raise_for_status()
        rates = r.json()["rates"]
        return {"EUR": float(rates["EUR"]), "TRY": float(rates["TRY"])}
    return await cached("fx", _f)


async def fetch_coins(ids: list[str]) -> dict:
    """قیمت لحظه‌ای رمزارز به دلار"""
    async def _f():
        q = ",".join(ids)
        r = await client.get(f"{COINGECKO}/simple/price",
                             params={"ids": q, "vs_currencies": "usd"})
        r.raise_for_status()
        return r.json()
    return await cached("coins:" + ",".join(ids), _f)


async def fetch_top10() -> list[dict]:
    """۱۰ رمزارز برتر مارکت"""
    async def _f():
        r = await client.get(f"{COINGECKO}/coins/markets",
                             params={"vs_currency": "usd", "per_page": 10, "page": 1})
        r.raise_for_status()
        return r.json()
    return await cached("top10", _f)


# ---------- پیام‌ها ----------

WELCOME = (
    "سلام! 👋 من ربات قیمت لحظه‌ای هستم.\n\n"
    "دستورها:\n"
    "📊 /price — همه قیمت‌ها باهم\n"
    "💵 /usdt — تتر (تومان)\n"
    "💱 /dollar — دلار | /lira — لیر | /euro — یورو\n"
    "🪙 /btc — بیت‌کوین | /eth — اتریوم\n"
    "🔎 /top — ۱۰ رمزارز برتر\n"
    "یا نام ارز رو بنویس: تتر، دلار، بیت‌کوین...\n\n"
    "قیمت‌ها هر ۶۰ ثانیه یک‌بار بروز میشه. ⏱️"
)


async def msg_usdt() -> str:
    u = await fetch_usdt_toman()
    t = _table(
        ["معامله", "قیمت (تومان)"],
        [["خرید (Bid)", fa_num(u["bid"])],
         ["فروش (Ask)", fa_num(u["ask"])],
         ["آخرین معامله", fa_num(u["last"])]],
        ["l", "r"],
    )
    return (
        "💵 *تتر USDT — بازار ایران*\n\n"
        f"`{t}`\n\n"
        "منبع: صرافی والکس | بروزرسانی هر ۶۰ ثانیه"
    )


async def msg_dollar() -> str:
    u = await fetch_usdt_toman()
    return (
        "💱 *دلار آمریکا*\n\n"
        f"نرخ بازار (بر اساس USDT): `{fa_num(u['last'])}` تومان\n\n"
        "_در بازار ایران، قیمت دلار معادل تتر معامله میشه._"
    )


async def msg_currency(fa: str, key: str) -> str:
    u = await fetch_usdt_toman()
    fx = await fetch_fx()
    rate = u["last"] / fx[key]
    return (
        f"💱 *{fa}*\n\n"
        f"نرخ تقریبی بازار: `{fa_num(rate)}` تومان\n\n"
        "_محاسبه: قیمت لحظه‌ای USDT × نسبت جهانی ارز_"
    )


async def msg_coin(fa: str, cg_id: str) -> str:
    u = await fetch_usdt_toman()
    data = await fetch_coins([cg_id])
    usd = data[cg_id]["usd"]
    toman = usd * u["last"]
    return (
        f"🪙 *{fa}*\n\n"
        f"دلار: `${fa_num(usd)}`\n"
        f"تومان: `{fa_num(toman)}` تومان\n\n"
        "منبع: CoinGecko | بروزرسانی هر ۶۰ ثانیه"
    )


async def msg_top() -> str:
    u = await fetch_usdt_toman()
    coins = await fetch_top10()
    rows = []
    for i, c in enumerate(coins, 1):
        usd = c["current_price"]
        rows.append([str(i), c["name"], c["symbol"].upper(),
                     fa_num(usd), fa_num(usd * u["last"])])
    t = _table(["#", "نام", "نماد", "دلار", "تومان"],
               rows, ["r", "l", "l", "r", "r"])
    return (
        "🏆 *۱۰ رمزارز برتر بازار*\n\n"
        f"`{t}`\n\n"
        "_منبع: CoinGecko | هر ۶۰ ثانیه بروز میشه_"
    )


async def msg_price_all() -> str:
    u = await fetch_usdt_toman()
    fx = await fetch_fx()
    btc_data = await fetch_coins(["bitcoin", "ethereum"])
    btc, eth = btc_data["bitcoin"]["usd"], btc_data["ethereum"]["usd"]
    euro = u["last"] / fx["EUR"]
    lira = u["last"] / fx["TRY"]
    t1 = _table(
        ["ارز", "نرخ (تومان)"],
        [["دلار/تتر", fa_num(u["last"])],
         ["یورو", fa_num(euro)],
         ["لیر", fa_num(lira)]],
        ["l", "r"],
    )
    t2 = _table(
        ["رمزارز", "دلار", "تومان"],
        [["بیت‌کوین", fa_num(btc), fa_num(btc * u["last"])],
         ["اتریوم", fa_num(eth), fa_num(eth * u["last"])]],
        ["l", "r", "r"],
    )
    return (
        "📊 *جدول قیمت لحظه‌ای*\n\n"
        f"`{t1}`\n\n`{t2}`\n\n"
        "_هر ۶۰ ثانیه بروز میشه ⏱️_"
    )


# ---------- هندلرها ----------

bot = Bot(TOKEN)
dp = Dispatcher()

TEXT_MAP = {
    "تتر": msg_usdt, "usdt": msg_usdt,
    "دلار": msg_dollar, "dollar": msg_dollar, "usd": msg_dollar,
    "یورو": lambda: msg_currency("یورو EUR", "EUR"),
    "euro": lambda: msg_currency("یورو EUR", "EUR"),
    "لیر": lambda: msg_currency("لیر ترکیه TRY", "TRY"),
    "lira": lambda: msg_currency("لیر ترکیه TRY", "TRY"),
    "بیت‌کوین": lambda: msg_coin("بیت‌کوین BTC", "bitcoin"),
    "bitcoin": lambda: msg_coin("بیت‌کوین BTC", "bitcoin"),
    "btc": lambda: msg_coin("بیت‌کوین BTC", "bitcoin"),
    "اتریوم": lambda: msg_coin("اتریوم ETH", "ethereum"),
    "ethereum": lambda: msg_coin("اتریوم ETH", "ethereum"),
    "eth": lambda: msg_coin("اتریوم ETH", "ethereum"),
    "قیمت": msg_price_all, "price": msg_price_all,
    "کمک": lambda: _welcome(), "help": lambda: _welcome(),
}


async def _welcome() -> str:
    return WELCOME


@dp.message(CommandStart())
async def cmd_start(m: Message):
    await m.answer(WELCOME)


@dp.message(Command("help"))
async def cmd_help(m: Message):
    await m.answer(WELCOME)


@dp.message(Command("price"))
async def cmd_price(m: Message):
    await m.answer(await msg_price_all(), parse_mode="Markdown")


@dp.message(Command("usdt"))
async def cmd_usdt(m: Message):
    await m.answer(await msg_usdt(), parse_mode="Markdown")


@dp.message(Command("dollar"))
async def cmd_dollar(m: Message):
    await m.answer(await msg_dollar(), parse_mode="Markdown")


@dp.message(Command("lira"))
async def cmd_lira(m: Message):
    await m.answer(await msg_currency("لیر ترکیه TRY", "TRY"), parse_mode="Markdown")


@dp.message(Command("euro"))
async def cmd_euro(m: Message):
    await m.answer(await msg_currency("یورو EUR", "EUR"), parse_mode="Markdown")


@dp.message(Command("btc"))
async def cmd_btc(m: Message):
    await m.answer(await msg_coin("بیت‌کوین BTC", "bitcoin"), parse_mode="Markdown")


@dp.message(Command("eth"))
async def cmd_eth(m: Message):
    await m.answer(await msg_coin("اتریوم ETH", "ethereum"), parse_mode="Markdown")


@dp.message(Command("top"))
async def cmd_top(m: Message):
    await m.answer(await msg_top(), parse_mode="Markdown")


@dp.message(F.text)
async def text_handler(m: Message):
    txt = (m.text or "").strip().lower().lstrip("/")
    fn = TEXT_MAP.get(txt)
    if fn:
        await m.answer(await fn(), parse_mode="Markdown")
    else:
        await m.answer("دستور نامفهومه 😅 — /help رو بزن لیست دستورها رو ببینی.")


async def main():
    log.info("bot starting (long polling)...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())