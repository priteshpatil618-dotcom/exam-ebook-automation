import base64, gzip, hashlib, html, json, os, re
import requests

BLOG = os.environ["BLOG_ID"]
API = f"https://www.googleapis.com/blogger/v3/blogs/{BLOG}"
STATE = "data/blog_state.json"
SITE_NAME = "Marathi Exam PYQ"
FORCE = os.environ.get("FORCE_PUBLISH") == "1"

BOOT = ('(async function(){var r=document.getElementById("ebook-root");'
        'var u=function(s){return Uint8Array.from(atob(s),function(c){return c.charCodeAt(0)})};'
        'var t=async function(s){return await new Response(new Blob([u(s)]).stream()'
        '.pipeThrough(new DecompressionStream("gzip"))).text()};'
        'try{window.EBOOK=JSON.parse(await t(r.getAttribute("data-d")));'
        '(new Function(await t(r.getAttribute("data-c"))))()}'
        'catch(e){r.textContent="पुस्तक उघडता आले नाही. ब्राउझर अपडेट करून पुन्हा प्रयत्न करा."}})();')


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def z(text):
    return base64.b64encode(gzip.compress(text.encode("utf-8"), 9, mtime=0)).decode("ascii")


def access_token():
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
        "refresh_token": os.environ["GOOGLE_REFRESH_TOKEN"],
        "grant_type": "refresh_token"}, timeout=30)
    if r.status_code != 200:
        raise SystemExit("Token nahi mila: " + r.text[:300])
    return r.json()["access_token"]


def api(tok, method, path, body):
    r = requests.request(method, API + path, json=body, timeout=180,
                         headers={"Authorization": "Bearer " + tok})
    if r.status_code not in (200, 201):
        raise SystemExit(f"Blogger error {r.status_code}: {r.text[:400]}")
    return r.json()


def upsert(tok, kind, key, title, content, labels, state):
    h = hashlib.sha1((title + "|" + ",".join(labels) + "|" + content).encode("utf-8")).hexdigest()
    rec = state.setdefault(kind, {}).get(key)
    if rec and rec.get("h") == h and not FORCE:
        print("  (badlaav nahi, skip)")
        return rec["url"]
    body = {"kind": "blogger#post" if kind == "posts" else "blogger#page",
            "title": title, "content": content}
    if kind == "posts":
        body["labels"] = labels
    if rec:
        res = api(tok, "PUT", f"/{kind}/{rec['id']}", body)
    else:
        res = api(tok, "POST", f"/{kind}", body)
    state[kind][key] = {"id": res["id"], "url": res["url"], "h": h}
    save(STATE, state)
    return res["url"]


def book_content(book, js, css):
    d = load(book["data"], None)
    if not d or d.get("count") != 1000:
        return None
    chapters = []
    for ch in d["chapters"]:
        items = [[it.get("q_e") or it["q"],
                  it.get("options_e") or it["options"],
                  it["answer"],
                  it.get("explanation_e") or it.get("explanation") or ""]
                 for it in ch["items"]]
        chapters.append({"no": ch["no"], "title": ch["title"], "items": items})
    data = {"id": book["key"], "title": book["post_title"], "wm": SITE_NAME,
            "chapters": chapters}
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    out = (f"<style>{css}</style>"
           f'<div id="ebook-root" data-c="{z(js)}" data-d="{z(blob)}">'
           "<p>पुस्तक लोड होत आहे…</p></div>"
           f"<script>{BOOT}</script>")
    return out.replace("\n", " ")


def card_html(book, url):
    name, desc = html.escape(book["name"]), html.escape(book.get("desc", ""))
    if url:
        badge = "1000 प्रश्न · 20 प्रकरणे"
        btn = f'<a class="btn" href="{html.escape(url)}">वाचा</a>'
    else:
        badge = "लवकरच"
        btn = '<span class="btn off">लवकरच</span>'
    return (f'<div class="book-card"><span class="badge">{badge}</span>'
            f"<h3>{name}</h3><p>{desc}</p>{btn}</div>")


def main():
    exams = load("site/exams.json", [])
    js = open("site/viewer.js", encoding="utf-8").read()
    css = re.sub(r"\s+", " ", open("site/viewer.css", encoding="utf-8").read())
    state = load(STATE, {})
    tok = access_token()
    for ex in exams:
        cards, any_ready = [], False
        for b in ex["books"]:
            url = None
            content = book_content(b, js, css)
            if content:
                print(f"{b['post_title']}: post size {len(content):,} akshar")
                if len(content) > 900_000:
                    print("  CHETAVNI: post bahut badi hai")
                url = upsert(tok, "posts", f"{ex['slug']}-{b['key']}", b["post_title"],
                             content, [ex["name"], b["label"]], state)
                print("  post:", url)
                any_ready = True
            else:
                print(f"{b['post_title']}: book abhi taiyaar nahi, 'लवकरच' dikhega")
            cards.append(card_html(b, url))
        if not any_ready:
            print(f"{ex['name']}: koi book taiyaar nahi, page nahi banaya")
            continue
        page = (f"<style>{css}</style><div id=\"exam-root\">"
                f'<div class="exam-hero"><h2>{html.escape(ex["name"])} – मागील वर्षांचे प्रश्न</h2>'
                f'<div>{html.escape(ex["sub"])}</div></div>'
                f'<div class="book-grid">{"".join(cards)}</div></div>')
        purl = upsert(tok, "pages", ex["slug"], ex["name"], page, [], state)
        print("page:", purl)


if __name__ == "__main__":
    main()
