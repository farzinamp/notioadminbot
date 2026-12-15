import os, re, sys, json, time, calendar, html, requests, feedparser
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.environ["TG_TOKEN"]
GEMINI_KEY = os.environ["GEMINI_API_KEY"]
CHAT = "@notiomarkets"
TZ = "Asia/Tehran"
SLOTS = [8, 11, 14, 17, 20, 23]
MIN_SCORE = 6

# (آدرس RSS, امتیاز منبع رسمی, نام منبع برای نمایش)
FEEDS = [
    ("https://www.federalreserve.gov/feeds/press_all.xml", 3, "فدرال رزرو"),
    ("https://www.ecb.europa.eu/rss/press.html", 3, "بانک مرکزی اروپا"),
    ("https://www.cnbc.com/id/20910258/device/rss/rss.html", 0, "CNBC"),
    ("https://www.cnbc.com/id/10000664/device/rss/rss.html", 0, "CNBC"),
    ("https://www.cnbc.com/id/100003114/device/rss/rss.html", 0, "CNBC"),
    ("https://feeds.content.dowjones.io/public/rss/mw_topstories", 0, "MarketWatch"),
    ("https://feeds.content.dowjones.io/public/rss/mw_marketpulse", 0, "MarketWatch"),
    ("https://oilprice.com/rss/main", 0, "OilPrice"),
    ("https://cointelegraph.com/rss", 0, "Cointelegraph"),
    ("https://www.coindesk.com/arc/outboundfeeds/rss/", 0, "CoinDesk"),
]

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


def clean(raw):
    raw = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(raw)).strip()


def article_text(url, fallback):
    """متن مقاله را می‌گیرد؛ اگر نشد از خلاصه RSS استفاده می‌کند."""
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        txt = clean(r.text)
        if r.status_code == 200 and len(txt) > 600:
            return txt[:5000]
    except Exception as ex:
        print("دریافت متن مقاله ناموفق:", ex)
    return fallback


def gemini_models():
    """اول نام‌های پایدار (latest)، بعد بقیه‌ی مدل‌های flash غیرآزمایشی."""
    preferred = ["gemini-flash-latest", "gemini-flash-lite-latest"]
    try:
        r = requests.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            params={"key": GEMINI_KEY, "pageSize": 100}, timeout=30)
        names = [m["name"].split("/")[-1] for m in r.json().get("models", [])
                 if "generateContent" in m.get("supportedGenerationMethods", [])]
    except Exception as ex:
        print("دریافت لیست مدل‌ها ناموفق:", ex)
        names = []
    bad = ("image", "tts", "live", "audio", "embedding", "robotics",
           "exp", "thinking", "omni", "preview", "vision", "computer", "customtools")
    extra = [n for n in names
             if "flash" in n and not any(b in n for b in bad) and n not in preferred]
    extra.sort(key=lambda n: ("lite" in n, n))
    return (preferred + extra)[:6]

PROMPT = """تو دبیر یک کانال تلگرامی خبر اقتصادی فارسی هستی. بر اساس خبر زیر یک پست بنویس.

قواعد:
- فقط بر اساس اطلاعات متن خبر بنویس و هیچ عدد یا ادعایی از خودت اضافه نکن.
- فارسی روان و ساده؛ نام‌ها و اصطلاحات رایج (Fed، S&P 500، OPEC، ETF) را می‌توانی به همان شکل بنویسی.
- title: عنوان فارسی کوتاه و گویا.
- body: توضیح خبر. اگر خبر کوتاه یا کم‌اهمیت‌تر است ۲ تا ۳ خط، و اگر مفصل و مهم است تا ۸ خط. هر خط یک جمله کامل باشد و خط‌ها با \\n جدا شوند.
- impact: اثر احتمالی روی بازار (دلار، طلا، سهام، نفت، کریپتو؛ هر کدام که مرتبط است) در ۱ تا ۳ خط، با لحن احتمالی مثل «ممکن است» یا «محتمل است».
- هیچ توصیه خرید یا فروش نکن.
- خروجی فقط JSON معتبر با کلیدهای title و body و impact باشد.

منبع: {source}
عنوان انگلیسی: {title}
متن خبر:
{text}
"""

def ask_gemini(source, title, text):
    prompt = PROMPT.format(source=source, title=title, text=text)
    for model in gemini_models():
        for attempt in range(2):
            try:
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    params={"key": GEMINI_KEY},
                    json={"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"responseMimeType": "application/json",
                                               "temperature": 0.4}},
                    timeout=90)
                j = r.json()
                if "candidates" not in j:
                    print(f"مدل {model} (کد {r.status_code}):", r.text[:300])
                    if r.status_code in (429, 500, 503) and attempt == 0:
                        time.sleep(30)
                        continue
                    break
                raw = j["candidates"][0]["content"]["parts"][0]["text"]
                raw = re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip()
                data = json.loads(raw)
                if all(data.get(k) for k in ("title", "body", "impact")):
                    print("مدل استفاده‌شده:", model)
                    return data
                print(f"مدل {model}: خروجی ناقص:", raw[:200])
                break
            except Exception as ex:
                print(f"مدل {model} ناموفق بود:", ex)
                break
    return None

local_hour = datetime.now(ZoneInfo(TZ)).hour
manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"

if not manual and local_hour not in SLOTS:
    print(f"ساعت {local_hour} جزو ساعت‌های ارسال نیست.")
    sys.exit(0)

hours = 24 if manual else (9 if local_hour == SLOTS[0] else 3)

now = time.time()
candidates = []
for url, bonus, name in FEEDS:
    try:
        feed = feedparser.parse(url, agent="Mozilla/5.0")
    except Exception as ex:
        print("خطا در", url, ex)
        continue
    for e in feed.entries:
        t = e.get("published_parsed") or e.get("updated_parsed")
        if not t or now - calendar.timegm(t) > hours * 3600:
            continue
        summary = clean(e.get("summary", ""))
        s, tag = score(e.title, summary)
        s += bonus if s > 0 else 0
        candidates.append((s, calendar.timegm(t), tag, name, summary, e))

candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
print([(c[0], c[3], c[5].title[:50]) for c in candidates[:5]])

if not candidates or candidates[0][0] < MIN_SCORE:
    print("خبر مهمی پیدا نشد؛ این نوبت ارسال نمی‌شود.")
    sys.exit(0)

_, _, tag, source, summary, e = candidates[0]
text = article_text(e.link, summary)
post = ask_gemini(source, e.title, text)

if not post:
    print("خطا: Gemini پاسخ معتبر نداد. چیزی ارسال نشد.")
    sys.exit(1)

esc = lambda s: html.escape(str(s).strip())
msg = (f"📰 <b>{esc(post['title'])}</b>\n\n"
       f"{esc(post['body'])}\n\n"
       f"📊 <b>اثر احتمالی بر بازار</b>\n{esc(post['impact'])}\n\n"
       f"{tag}\n"
       f"📌 منبع: {source}\n\n"
       f"@notiomarkets")

r = requests.post(
    f"https://api.telegram.org/bot{TOKEN}/sendMessage",
    json={"chat_id": CHAT, "text": msg, "parse_mode": "HTML",
          "disable_web_page_preview": True},
    timeout=30,
)
print(r.status_code, r.text[:150])
