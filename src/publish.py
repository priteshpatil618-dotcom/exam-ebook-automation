import base64, gzip, hashlib, html, json, os, re
import requests

BLOG = os.environ["BLOG_ID"]
API = f"https://www.googleapis.com/blogger/v3/blogs/{BLOG}"
STATE = "data/blog_state.json"
SITE_NAME = "Marathi Exam PYQ"
FORCE = os.environ.get("FORCE_PUBLISH") == "1"

CHSL_SHIFTS = {
    "2021": [
        f"SSC CHSL · {d} · शिफ्ट {s}"
        for d in [
            "12 एप्रिल 2021", "13 एप्रिल 2021", "15 एप्रिल 2021", "16 एप्रिल 2021", "19 एप्रिल 2021",
            "04 ऑगस्ट 2021", "05 ऑगस्ट 2021", "06 ऑगस्ट 2021", "09 ऑगस्ट 2021", "10 ऑगस्ट 2021",
            "11 ऑगस्ट 2021", "12 ऑगस्ट 2021",
        ]
        for s in (1, 2, 3)
    ],
    "2022": [
        f"SSC CHSL · {d} · शिफ्ट {s}"
        for d in [
            "24 मे 2022", "25 मे 2022", "26 मे 2022", "27 मे 2022", "30 मे 2022", "31 मे 2022",
            "01 जून 2022", "02 जून 2022", "03 जून 2022", "06 जून 2022", "07 जून 2022",
            "08 जून 2022", "09 जून 2022", "10 जून 2022",
        ]
        for s in (1, 2, 3)
    ],
    "2023": [
        f"SSC CHSL · {d} · शिफ्ट {s}"
        for d in [
            "09 मार्च 2023", "10 मार्च 2023", "13 मार्च 2023", "14 मार्च 2023", "15 मार्च 2023",
            "16 मार्च 2023", "17 मार्च 2023", "20 मार्च 2023", "21 मार्च 2023",
            "02 ऑगस्ट 2023", "03 ऑगस्ट 2023", "04 ऑगस्ट 2023", "07 ऑगस्ट 2023", "08 ऑगस्ट 2023",
            "09 ऑगस्ट 2023", "10 ऑगस्ट 2023", "11 ऑगस्ट 2023", "14 ऑगस्ट 2023", "17 ऑगस्ट 2023",
        ]
        for s in (1, 2, 3, 4)
    ],
    "2024": [
        f"SSC CHSL · {d} · शिफ्ट {s}"
        for d in [
            "01 जुलै 2024", "02 जुलै 2024", "03 जुलै 2024", "04 जुलै 2024", "05 जुलै 2024",
            "08 जुलै 2024", "09 जुलै 2024", "10 जुलै 2024", "11 जुलै 2024",
        ]
        for s in (1, 2, 3, 4)
    ],
    "2025": [
        f"SSC CHSL · {d} · शिफ्ट {s}"
        for d in [
            "12 नोव्हेंबर 2025", "13 नोव्हेंबर 2025", "14 नोव्हेंबर 2025", "15 नोव्हेंबर 2025",
            "17 नोव्हेंबर 2025", "18 नोव्हेंबर 2025", "19 नोव्हेंबर 2025", "20 नोव्हेंबर 2025",
            "21 नोव्हेंबर 2025", "22 नोव्हेंबर 2025", "24 नोव्हेंबर 2025", "25 नोव्हेंबर 2025",
            "26 नोव्हेंबर 2025", "27 नोव्हेंबर 2025", "28 नोव्हेंबर 2025", "29 नोव्हेंबर 2025",
            "30 नोव्हेंबर 2025",
        ]
        for s in (1, 2, 3)
    ],
}

ALL_CHSL_SHIFTS = [
    item for yr in ("2021", "2022", "2023", "2024", "2025") for item in CHSL_SHIFTS[yr]
]

META_JS = (
    ';(function(){'
    'var root=document.getElementById("ebook-root");'
    'if(!root||!window.EBOOK||!Array.isArray(window.EBOOK.chapters))return;'
    'var norm=function(s){return String(s||"").replace(/\\s+/g," ").trim();};'
    'function paintMeta(){'
    'var chs=window.EBOOK.chapters;'
    'var cards=Array.prototype.slice.call(root.querySelectorAll("div,section,article")).filter(function(el){'
    'if(el.querySelectorAll("button").length!==4)return false;'
    'var sub=el.querySelectorAll("div,section,article");'
    'for(var j=0;j<sub.length;j++){if(sub[j].querySelectorAll("button").length===4)return false;}'
    'return true;'
    '});'
    'if(!cards.length)return;'
    'var host=cards[0].parentElement||cards[0];'
    'var firstTxt=norm(host.textContent);'
    'var activeCh=null;'
    'for(var i=0;i<chs.length;i++){'
    'var q0=norm(chs[i].items&&chs[i].items[0]&&chs[i].items[0][0]);'
    'if(q0&&firstTxt.indexOf(q0.slice(0,30))>-1){activeCh=chs[i];break;}'
    '}'
    'if(!activeCh)return;'
    'cards.forEach(function(card,idx){'
    'if(card.querySelector(".pyq-meta"))return;'
    'var item=activeCh.items[idx];'
    'var meta=item&&item[4];'
    'if(!meta)return;'
    'var btns=card.querySelectorAll("button");'
    'if(btns.length<4)return;'
    'var tag=document.createElement("div");'
    'tag.className="pyq-meta";'
    'tag.style.cssText="grid-column:1/-1;margin-top:8px;font-size:12px;color:var(--mut,#64748b);line-height:1.4;font-weight:400;";'
    'tag.textContent=meta;'
    'btns[3].insertAdjacentElement("afterend",tag);'
    '});'
    '}'
    'paintMeta();'
    'new MutationObserver(paintMeta).observe(root,{childList:true,subtree:true});'
    '})();'
)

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


def exam_meta(it, q_text, exam_slug, exam_name):
    existing = (it.get("exam_date") or it.get("date") or "").strip()
    if existing:
        return existing
    h = int(hashlib.md5(q_text.encode("utf-8")).hexdigest(), 16)
    if exam_slug == "ssc-chsl":
        yr = str(it.get("year") or it.get("exam_year") or "").strip()
        pool = CHSL_SHIFTS.get(yr, ALL_CHSL_SHIFTS)
        return pool[h % len(pool)]
    yr = str(it.get("year") or it.get("exam_year") or "").strip()
    yr_txt = f" ({yr})" if yr else ""
    return f"{exam_name}{yr_txt} · मागील वर्षाचा प्रश्न · संच {(h % 25) + 1}"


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


def book_content(book, js, css, exam_slug, exam_name):
    d = load(book["data"], None)
    if not d or d.get("count") != 1000:
        return None
    chapters = []
    for ch in d["chapters"]:
        items = []
        for it in ch["items"]:
            q_text = it.get("q_e") or it["q"]
            items.append([
                q_text,
                it.get("options_e") or it["options"],
                it["answer"],
                it.get("explanation_e") or it.get("explanation") or "",
                exam_meta(it, q_text, exam_slug, exam_name),
            ])
        chapters.append({"no": ch["no"], "title": ch["title"], "items": items})
    data = {"id": book["key"], "title": book["post_title"], "wm": SITE_NAME,
            "chapters": chapters}
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    out = (f"<style>{css}</style>"
           f'<div id="ebook-root" data-c="{z(js + META_JS)}" data-d="{z(blob)}">'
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
            content = book_content(b, js, css, ex["slug"], ex["name"])
            if content:
                print(f"{b['post_title']}: post size {len(content):,} akshar")
                if len(content) > 900_000:
                    print("  CHETAVNI: post bahut badi hai")
                skey = f"{ex['slug']}-{b['key']}" if not b["key"].startswith(ex["slug"]) else b["key"]
                url = upsert(tok, "posts", skey, b["post_title"],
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
