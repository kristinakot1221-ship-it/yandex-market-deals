import asyncio, os, sqlite3
from datetime import datetime
from pathlib import Path
import pandas as pd
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message, FSInputFile
from dotenv import load_dotenv
from parser import collect

load_dotenv()
TOKEN=os.getenv("BOT_TOKEN")
MIN_DISCOUNT=int(os.getenv("MIN_DISCOUNT","80"))
PAGES=int(os.getenv("MAX_PAGES_PER_QUERY","2"))
INTERVAL=int(os.getenv("SCAN_INTERVAL_MINUTES","180"))
dp=Dispatcher()
bot=Bot(TOKEN) if TOKEN else None
last_file=None
DB="subscribers.sqlite3"

def init_db():
    with sqlite3.connect(DB) as con:
        con.execute("CREATE TABLE IF NOT EXISTS subscribers (chat_id INTEGER PRIMARY KEY)")

def add_subscriber(chat_id):
    with sqlite3.connect(DB) as con:
        con.execute("INSERT OR IGNORE INTO subscribers(chat_id) VALUES (?)",(chat_id,))

def get_subscribers():
    with sqlite3.connect(DB) as con:
        return [r[0] for r in con.execute("SELECT chat_id FROM subscribers").fetchall()]

def queries():
    return [x.strip() for x in Path("queries.txt").read_text(encoding="utf-8").splitlines()
            if x.strip() and not x.lstrip().startswith("#")]

def export(items):
    name=f"market_deals_{datetime.now():%Y%m%d_%H%M}.xlsx"
    cols=["discount_pct","title","price","old_price","url","query","source"]
    pd.DataFrame(items,columns=cols).to_excel(name,index=False)
    return name

def summary(items):
    if not items: return "Пока не нашёл карточек с подтверждаемой скидкой от 80%."
    lines=[f"🔥 Найдено: {len(items)} товаров со скидкой от {MIN_DISCOUNT}%"]
    for x in items[:20]:
        lines.append(f"\n-{x['discount_pct']}% — {x['title'][:110]}\n{x['price']:,} ₽ вместо {x['old_price']:,} ₽\n{x['url']}")
    return "\n".join(lines)

async def run_scan():
    items=await collect(queries(),PAGES)
    return [x for x in items if x["discount_pct"]>=MIN_DISCOUNT]

@dp.message(Command("start"))
async def start(m:Message):
    await m.answer("Привет! Я ищу на Яндекс Маркете товары со скидкой от 80%.\nКоманды: /scan — запустить поиск, /help — помощь.")

@dp.message(Command("help"))
async def help_cmd(m:Message):
    await m.answer(" /scan — поиск по списку категорий из queries.txt.\nРезультат: ссылки в Telegram и Excel-файл. Скидка считается по старой и текущей цене, показанным на карточке. Это предварительный фильтр, не гарантия истории цены.")

@dp.message(Command("scan"))
async def scan(m:Message):
    await m.answer("Запускаю поиск. Это может занять несколько минут…")
    try:
        items=await run_scan()
        await m.answer(summary(items), disable_web_page_preview=True)
        if items:
            f=export(items)
            await m.answer_document(FSInputFile(f), caption="Excel со всеми найденными карточками")
    except Exception as e:
        await m.answer("Поиск не завершился. Возможно, Маркет запросил проверку или изменил разметку. Подробности: "+str(e)[:500])

async def scheduled():
    while True:
        await asyncio.sleep(INTERVAL*60)
        try:
            items=await run_scan()
            if items:
                f=export(items)
                caption=f"Автопоиск: найдено {len(items)} товаров со скидкой от {MIN_DISCOUNT}%."
                for chat_id in get_subscribers():
                    try:
                        await bot.send_message(chat_id, summary(items), disable_web_page_preview=True)
                        await bot.send_document(chat_id, FSInputFile(f), caption=caption)
                    except Exception as send_error:
                        print("Telegram delivery failed:", chat_id, send_error)
        except Exception as e: print("Scheduled scan error:",e)

async def main():
    if not TOKEN: raise RuntimeError("Set BOT_TOKEN in .env")
    init_db()
    asyncio.create_task(scheduled())
    await dp.start_polling(bot)

if __name__=="__main__": asyncio.run(main())
