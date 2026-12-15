import os, re, sys, time, calendar, html, requests, feedparser
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.environ["TG_TOKEN"]
CHAT = "@notiomarkets"
TZ = "Asia/Tehran"                 # منطقه زمانی ساعت‌های ارسال
SLOTS = [8, 11, 14, 17, 20, 23]    # ساعت‌های ارسال
MIN_SCORE = 6                      # حد نصاب مهم بودن (بالاتر = سخت‌گیرتر)

# (آدرس RSS, امتیاز اضافه برای منبع رسمی)
FEEDS = [
    ("https://www.federalreserve.gov/feeds/press_all.xml", 3),
    ("https://www.ecb.europa.eu/rss/press.html", 3),
    ("https://www.cnbc.com/id/20910258/device/rss/rss.html", 0),   # Economy
    ("https://www.cnbc.com/id/10000664/device/rss/rss.html", 0),   # Finance
    ("https://www.cnbc.com/id/100003114/device/rss/rss.html", 0),  # Top news
    ("https://feeds.content.dowjones.io/public/rss/mw_topstories", 0),
    ("https://feeds.content.dowjones.io/public/rss/mw_marketpulse", 0),
    ("https://oilprice.com/rss/main", 0),
    ("https://cointelegraph.com/rss", 0),
    ("https://www.coindesk.com/arc/outboundfeeds/rss/", 0),
]

# دسته‌ها: کلیدواژه -> وزن
CATEGORIES = {
    "#اقتصاد #بانک_مرکزی": {
        r"federal reserve|\bfed\b|fomc|powell": 5,
        r"rate cut|rate hike|interest rate|rates? decision": 5,
        r"\bcpi\b|inflation|\bpce\b|nonfarm|payrolls|jobs report|unemployment": 5,
        r"\bgdp\b|recession|tariff|treasury yield|debt ceiling": 4,
        r"\becb\b|lagarde|bank of japan|\bboj\b|bank of england|\bboe\b|\bpboc\b": 4,
    },
    "#بورس": {
        r"s&p 500|nasdaq|dow jones|wall street": 3,
        r"stock market|stocks (?:plunge|tumble|surge|rally|jump|fall|slide)": 4,
        r"record high|sell-?off|crash|plunge|circuit breaker": 3,
        r"earnings|nvidia|apple|tesla|microsoft|\bipo\b": 2,
    },
    "#نفت": {
        r"\bopec\+?\b": 5,
        r"crude|brent|\bwti\b|oil price|oil prices": 4,
        r"oil (?:surge|jump|plunge|tumble|fall|rise)|strait of hormuz": 3,
        r"\boil\b|refinery|\bshale\b": 2,
    },
    "#کریپتو": {
        r"bitcoin|\bbtc\b|ethereum|\beth\b": 3,
        r"\betf\b|\bsec\b|regulation|ban|hack|exploit|liquidat": 3,
        r"all-time high|record high|crash|plunge|surge": 3,
        r"binance|coinbase|stablecoin|tether|\bcrypto\b": 2,
    },
}

# محتوای کلیکی و غیرخبری
PENALTY = r"stocks? to buy|best stocks|how to|should you|top \d+|motley|\bopinion\b|\bsponsored\b|podcast|\bwatch\b:|here's why you"

def score(title, summary):
    text = f"{title} {summary}".lower()
    best_tag, best_score, total = "", 0, 0
    for tag, kws in CATEGORIES.items():
        s = sum(w for pat, w in kws.items() if re.search(pat, text))
        total += s
        if s > best_score:
            best_tag, best_score = tag, s
    if re.search(PENALTY, text):
        total -= 6
    return total, best_tag

local_hour = datetime.now(ZoneInfo(TZ)).hour
manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"

if not manual and local_hour not in SLOTS:
    print(f"ساعت {local_hour} جزو ساعت‌های ارسال نیست.")
    sys.exit(0)

# اولین نوبت صبح، اخبار شب را هم پوشش می‌دهد
hours = 24 if manual else (9 if local_hour == SLOTS[0] else 3)

now = time.time()
candidates = []
for url, bonus in FEEDS:
    try:
        feed = feedparser.parse(url, agent="Mozilla/5.0")
    except Exception as ex:
        print("خطا در", url, ex)
        continue
    for e in feed.entries:
        t = e.get("published_parsed") or e.get("updated_parsed")
        if not t or now - calendar.timegm(t) > hours * 3600:
            continue
        summary = re.sub(r"<[^>]+>", " ", e.get("summary", ""))
        s, tag = score(e.title, summary)
        s += bonus if s > 0 else 0
        candidates.append((s, calendar.timegm(t), tag, e))

candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
print([(c[0], c[3].title[:60]) for c in candidates[:5]])

if not candidates or candidates[0][0] < MIN_SCORE:
    print("خبر مهمی پیدا نشد؛ این نوبت ارسال نمی‌شود.")
    sys.exit(0)

_, _, tag, e = candidates[0]
text = (f"📰 <b>{html.escape(e.title)}</b>\n\n"
        f"{tag}\n🔗 {e.link}\n\n@notiomarkets")
r = requests.post(
    f"https://api.telegram.org/bot{TOKEN}/sendMessage",
    json={"chat_id": CHAT, "text": text, "parse_mode": "HTML"},
    timeout=30,
)
print(r.status_code, r.text[:150])
