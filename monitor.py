import json, os, re, sys, urllib.request, urllib.error
from urllib.parse import urlsplit

STATE_FILE = "state.json"
TOPIC = os.environ.get("NTFY_TOPIC", "")
ERROR_THRESHOLD = 3  # consecutive failed checks before an error alert

def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept-Language": "en",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace"), r.geturl()

def norm(u):
    p = urlsplit(u)
    return (p.netloc.lower(), p.path.rstrip("/"))

def is_available(html, rule):
    if "in_stock_regex" in rule:
        return re.search(rule["in_stock_regex"], html, re.I) is not None
    return re.search(rule["out_of_stock_regex"], html, re.I) is None

def notify(title, message, url, priority="high", tags="shopping_cart"):
    if not TOPIC:
        print("NTFY_TOPIC not set, skipping notification")
        return
    req = urllib.request.Request(
        f"https://ntfy.sh/{TOPIC}", data=message.encode("utf-8"),
        headers={"Title": title, "Click": url, "Priority": priority, "Tags": tags})
    urllib.request.urlopen(req, timeout=30)

def main():
    items = json.load(open("watchlist.json", encoding="utf-8"))
    try:
        state = json.load(open(STATE_FILE))
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}

    for item in items:
        url, name = item["url"], item["name"]
        st = state.get(url)
        if not isinstance(st, dict):  # migrate old format (plain true/false)
            st = {"available": st, "problems": 0, "notified": False}

        problem = None  # (text, how many consecutive failures before alerting)
        html = ""
        try:
            html, final = fetch(url)
            if item.get("warn_on_redirect") and norm(final) != norm(url):
                problem = (f"The page now redirects to {final}", 1)
        except urllib.error.HTTPError as e:
            problem = (f"The page returns HTTP {e.code}", ERROR_THRESHOLD)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            problem = (f"Connection error: {e}", ERROR_THRESHOLD)

        if problem:
            text, limit = problem
            st["problems"] = st.get("problems", 0) + 1
            print(f"[PROBLEM {st['problems']}] {name}: {text}")
            if st["problems"] >= limit and not st.get("notified"):
                notify("Check failed: " + name,
                       text + ". The page may have changed or be blocking the monitor.",
                       url, priority="default", tags="warning")
                st["notified"] = True
        else:
            st["problems"] = 0
            st["notified"] = False
            available = is_available(html, item)
            print(f"[{'AVAILABLE' if available else 'unavailable'}] {name}")
            if available and st.get("available") is not True:
                notify("Available: " + name,
                       item.get("message", "Open the page and add it to your basket!"), url)
            st["available"] = available

        state[url] = st

    json.dump(state, open(STATE_FILE, "w"), indent=2)

if __name__ == "__main__":
    main()
