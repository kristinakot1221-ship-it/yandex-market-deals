import asyncio, json, re
from urllib.parse import quote, urljoin
from playwright.async_api import async_playwright

BASE = "https://market.yandex.ru"

def money(s):
    if not s: return None
    s = s.replace("\u202f", " ").replace("\xa0", " ")
    m = re.search(r"(\d[\d ]*)\s*₽", s)
    return int(m.group(1).replace(" ", "")) if m else None

async def scan_query(browser, query, pages=2):
    found = []
    page = await browser.new_page(locale="ru-RU")
    try:
        for n in range(pages):
            url = f"{BASE}/search?text={quote(query)}&page={n+1}"
            await page.goto(url, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(2500)
            # Сначала ищем ссылки на карточки товаров; разметка Маркета меняется,
            # поэтому используем несколько общих признаков вместо одного CSS-класса.
            data_rows = await page.locator('article, [data-auto="snippet-card"], [data-zone-name="snippet-card"]').evaluate_all("""els => els.map(el => ({
              text: el.innerText || '',
              href: el.querySelector('a[href*="/product--"]')?.href || ''
            }))""")
            if not data_rows:
                data_rows = await page.locator('a[href*="/product--"]').evaluate_all("""els => {
                  const seen = new Set(), out=[];
                  for (const a of els) {
                    if (seen.has(a.href)) continue;
                    seen.add(a.href);
                    const box=a.closest('article') || a.parentElement?.parentElement || a;
                    out.push({text: box.innerText || a.innerText || '', href:a.href});
                  }
                  return out;
                }""")
            for data in data_rows:
                item = parse_card(data, query)
                if item: found.append(item)
            await page.wait_for_timeout(1200)
    finally:
        await page.close()
    return found

def parse_card(data, query):
    text = re.sub(r"\\s+", " ", data.get("text","")).strip()
    href = data.get("href","")
    if not href or not text: return None
    prices = [int(x.replace(" ","")) for x in re.findall(r"(\d[\d ]*)\s*₽", text)]
    prices = list(dict.fromkeys(prices))
    if len(prices) < 2: return None
    current, old = min(prices), max(prices)
    if old <= current: return None
    discount = round((old-current)/old*100)
    if discount < 80: return None
    title = text[:220]
    return {"query":query, "title":title, "price":current, "old_price":old,
            "discount_pct":discount, "url":href, "source":"Яндекс Маркет"}

async def collect(queries, pages=2):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=["--no-sandbox"])
        all_items=[]
        try:
            for q in queries:
                try:
                    all_items.extend(await scan_query(browser,q,pages))
                except Exception as e:
                    print("Query failed:", q, str(e)[:180])
                await asyncio.sleep(3)  # бережная частота запросов
        finally:
            await browser.close()
    unique={}
    for x in all_items:
        unique[x["url"]]=x
    return sorted(unique.values(), key=lambda x:(-x["discount_pct"], x["price"]))
