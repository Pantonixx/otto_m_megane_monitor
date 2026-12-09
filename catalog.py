import html as htmllib, json, os, re, urllib.request, urllib.error
from urllib.parse import urljoin

STATE_FILE = "catalog_state.json"
TOPIC = os.environ.get("NTFY_TOPIC", "")
ERROR_THRESHOLD = 3  # consecutive failed checks before an error alert

def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept-Language": "en",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")

def clean(s):
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", htmllib.unescape(s)).strip()

def cut_section(page_html, rule):
    start = rule.get("start")
    if not start:
        return page_html
    i = page_html.find(start)
    if i < 0:
        return None
    end = rule.get("end")
    j = page_html.find(end, i + len(start)) if end else -1
    return page_html[i:j] if j >= 0 else page_html[i:]

def parse_products(chunk, base_url):
    products = {}
    for m in re.finditer(r"<article\b[^>]*product-miniature[^>]*>.*?</article>", chunk, re.S):
        block = m.group(0)
        idm = re.search(r'data-id-product="(\d+)"', block)
        if not idm:
            continue
        name = re.search(r"<h2[^>]*>(.*?)</h2>", block, re.S)
        price = re.search(r'<span[^>]*class="[^"]*\bprice\b[^"]*"[^>]*>(.*?)</span>', block, re.S)
        link = re.search(r'href="([^"]*/\d+-[^"]*\.html)"', block)
        flags = [clean(f) for f in re.findall(r"<li[^>]*product-flags__flag[^>]*>(.*?)</li>", block, re.S)]
        btn = re.search(r"<button[^>]*add-to-cart[^>]*>", block)
        products[idm.group(1)] = {
            "name": clean(name.group(1)) if name else "?",
            "price": clean(price.group(1)) if price else "",
            "flags": flags,
            "buyable": bool(btn and "disabled" not in btn.group(0)),
            "url": urljoin(base_url, link.group(1)) if link else base_url,
        }
    return products

def describe(p):
    bits = [p["name"], p["price"]]
    if p["flags"]:
        bits.append("[" + ", ".join(p["flags"]) + "]")
    if not p["buyable"]:
        bits.append("(not buyable)")
    return " | ".join(b for b in bits if b)

def diff(old, new):
    added = [new[i] for i in new if i not in old]
    removed = [old[i] for i in old if i not in new]
    changed = []
    for i in new:
        if i in old:
            parts = [f"{k}: {old[i].get(k)} -> {new[i][k]}"
                     for k in ("name", "price", "flags", "buyable")
                     if old[i].get(k) != new[i][k]]
            if parts:
                changed.append((new[i], "; ".join(parts)))
    return added, removed, changed

def notify(title, message, url, priority="high", tags="package"):
    if not TOPIC:
        print("NTFY_TOPIC not set, skipping notification")
        return
    req = urllib.request.Request(
        f"https://ntfy.sh/{TOPIC}", data=message[:3500].encode("utf-8"),
        headers={"Title": title, "Click": url, "Priority": priority, "Tags": tags})
    urllib.request.urlopen(req, timeout=30)

def main():
    pages = json.load(open("catalog_watchlist.json", encoding="utf-8"))
    try:
        state = json.load(open(STATE_FILE))
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}

    for page in pages:
        url, name = page["url"], page["name"]
        st = state.get(url) or {}
        st.setdefault("problems", 0)
        st.setdefault("notified", False)
        problem, new = None, {}
        try:
            chunk = cut_section(fetch(url), page)
            if chunk is None:
                problem = "Section marker not found on the page (layout changed?)"
            else:
                new = parse_products(chunk, url)
                if not new and st.get("products") and not page.get("allow_empty"):
                    problem = "No products found on the page (layout changed or blocked?)"
        except urllib.error.HTTPError as e:
            problem = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            problem = f"Connection error: {e}"

        if problem:
            st["problems"] += 1
            print(f"[PROBLEM {st['problems']}] {name}: {problem}")
            if st["problems"] >= ERROR_THRESHOLD and not st["notified"]:
                notify("Check failed: " + name, problem, url, priority="default", tags="warning")
                st["notified"] = True
        else:
            st["problems"], st["notified"] = 0, False
            old = st.get("products")
            print(f"[OK] {name}: {len(new)} products found")
            if old is None:
                print("     first run: baseline saved, no alert")
                if not new:
                    print("     WARNING: 0 products parsed, check the start/end markers")
            else:
                added, removed, changed = diff(old, new)
                if added or removed or changed:
                    lines = []
                    lines += ["NEW: " + describe(p) for p in added]
                    lines += ["CHANGED: " + describe(p) + " (" + d + ")" for p, d in changed]
                    lines += ["REMOVED: " + describe(p) for p in removed]
                    print("\n".join("     " + l for l in lines))
                    link = added[0]["url"] if len(added) == 1 and not (removed or changed) else url
                    notify("Catalog change: " + name, "\n".join(lines), link,
                           priority="high" if added else "default")
            st["products"] = new
        state[url] = st

    json.dump(state, open(STATE_FILE, "w"), indent=2, ensure_ascii=False)

if __name__ == "__main__":
    main()
