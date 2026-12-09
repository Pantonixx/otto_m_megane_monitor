import json, os, re, sys, urllib.request, urllib.error

STATE_FILE = "state.json"
TOPIC = os.environ.get("NTFY_TOPIC", "")
TEST = "--test" in sys.argv

def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept-Language": "en",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")

def is_available(html, rule):
    if "in_stock_regex" in rule:
        return re.search(rule["in_stock_regex"], html, re.I) is not None
    return re.search(rule["out_of_stock_regex"], html, re.I) is None

def notify(title, message, url):
    if not TOPIC:
        print("NTFY_TOPIC not set, skipping notification")
        return
    req = urllib.request.Request(
        f"https://ntfy.sh/{TOPIC}", data=message.encode("utf-8"),
        headers={"Title": title, "Click": url, "Priority": "high", "Tags": "shopping_cart"})
    urllib.request.urlopen(req, timeout=30)

def main():
    items = json.load(open("watchlist.json", encoding="utf-8"))
    try:
        state = json.load(open(STATE_FILE))
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}

    for item in items:
        url = item["url"]
        try:
            html = fetch(url)
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"[ERROR] {item['name']}: {e}")
            continue  # keep previous state, try again next run
        available = is_available(html, item)
        was = state.get(url)
        print(f"[{'AVAILABLE' if available else 'unavailable'}] {item['name']}")
        if available and was is not True:
            notify("Available: " + item["name"], "Open the page and add it to your basket!", url)
        state[url] = available

    json.dump(state, open(STATE_FILE, "w"), indent=2)

if __name__ == "__main__":
    main()
