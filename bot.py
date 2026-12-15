import os, time, calendar, html, requests, feedparser

TOKEN = os.environ["TG_TOKEN"]
CHAT = "@notiomarkets"
HOURS = 3      # باید با فاصله cron یکی باشد
MAX_POSTS = 3

FEEDS = [
    "https://www.cnbc.com/id/10000664/device/rss/rss.html",
    "https://feeds.content.dowjones.io/public/rss/mw_marketpulse",
    "https://www.fxstreet.com/rss/news",
    "https://www.federalreserve.gov/feeds/press_all.xml",
]

now = time.time()
items = []
for url in FEEDS:
    for e in feedparser.parse(url).entries:
        t = e.get("published_parsed") or e.get("updated_parsed")
        if t and now - calendar.timegm(t) <= HOURS * 3600:
            items.append((calendar.timegm(t), e))

items.sort(key=lambda x: x[0], reverse=True)
for _, e in items[:MAX_POSTS]:
    text = f"📰 <b>{html.escape(e.title)}</b>\n\n🔗 {e.link}\n\n@notiomarkets"
    r = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"chat_id": CHAT, "text": text, "parse_mode": "HTML"},
        timeout=30,
    )
    print(r.status_code, r.text[:100])
