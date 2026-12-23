"""रोज एक video: Release मधील video चे नवीन version; संपल्यावर पुस्तकातील प्रश्न (त्याच topic च्या style मध्ये)."""
import ast, base64, collections, functools, glob, hashlib, io, json, math, operator, os, re, subprocess, sys, time, wave
from array import array
import requests
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import shorts

W, H, FPS = 720, 1280, 30
INK, DIM, MINT, AMB, WHITE, PINK = (10,14,24), (120,132,150), (74,222,200), (255,166,61), (248,250,252), (251,113,133)
COL = {"white": WHITE, "mint": MINT, "amber": AMB, "pink": PINK, "dim": DIM}
TAG, SLOT_IST = "source-videos", "12:30"
LOG, FAILED, STYLES, TOPICS = "data/clone_log.json", "data/clone_failed.json", "data/clone_styles.json", "data/clone_topics.json"
BOOK = "data/book_mathreason.json"
MODELS = ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3-flash-preview"]
XF, OY = 0.88, 22            # YouTube च्या बटणांपासून दूर राहण्यासाठी content थोडा लहान आणि डावीकडे
CAPX = 317

# ---------- Release ----------
def gh(url, **kw):
    tok = os.environ.get("SOURCE_TOKEN") or os.environ.get("GITHUB_TOKEN", "")
    h = {"Authorization": "Bearer " + tok, "Accept": kw.pop("accept", "application/vnd.github+json")}
    r = requests.get(url, headers=h, timeout=600, **kw)
    r.raise_for_status()
    return r

def release_videos():
    repo = os.environ.get("SOURCE_REPO") or os.environ["GITHUB_REPOSITORY"]
    rel = gh(f"https://api.github.com/repos/{repo}/releases/tags/{TAG}").json()
    assets = gh(rel["assets_url"], params={"per_page": 100}).json()
    return sorted((a for a in assets if a["name"].lower().endswith((".mp4", ".mov", ".webm"))),
                  key=lambda a: (a["created_at"], a["name"]))

# ---------- Gemini ----------
def key():
    return {"x-goog-api-key": os.environ["GEMINI_API_KEY"]}

def gemini_file(path):
    size = os.path.getsize(path)
    r = requests.post("https://generativelanguage.googleapis.com/upload/v1beta/files",
        headers={**key(), "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
                 "X-Goog-Upload-Header-Content-Length": str(size),
                 "X-Goog-Upload-Header-Content-Type": "video/mp4"},
        json={"file": {"display_name": "source"}}, timeout=60)
    r.raise_for_status()
    with open(path, "rb") as f:
        r = requests.post(r.headers["X-Goog-Upload-URL"], data=f, timeout=900,
            headers={"X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize"})
    r.raise_for_status()
    info = r.json()["file"]
    for _ in range(60):
        if info.get("state") == "ACTIVE": return info["uri"]
        time.sleep(5)
        info = requests.get(f"{shorts.GEMINI_API}/{info['name']}", headers=key(), timeout=60).json()
    raise RuntimeError("Gemini ne video process nahi kiya")

DEVDIG = str.maketrans("०१२३४५६७८९", "0123456789")

def norm(o):
    """Marathi आकडे (१२३) -> English (123), सर्वत्र."""
    if isinstance(o, str): return o.translate(DEVDIG)
    if isinstance(o, list): return [norm(x) for x in o]
    if isinstance(o, dict): return {k: norm(v) for k, v in o.items()}
    return o

def ask(parts):
    err, bad = "", 0
    for model in MODELS:
        try:
            r = requests.post(f"{shorts.GEMINI_API}/models/{model}:generateContent", headers=key(), timeout=600,
                json={"contents": [{"parts": parts}],
                      "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3}})
        except requests.RequestException as e:
            err = f"{model}: {e}"; print(" ", err[:200]); continue
        if r.status_code == 200:
            try:
                return norm(json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"]))
            except (KeyError, IndexError, ValueError) as e:
                bad += 1; err = f"{model}: bad json {e}"; print(" ", err[:200]); continue
        err = f"{model}: {r.status_code} {r.text[:200]}"
        print(" ", err)
    if bad == len(MODELS): raise ValueError("Gemini ne chukicha JSON dila")
    raise ConnectionError(err)

# ---------- prompts ----------
EXAMPLE_SCENES = [
 {"heading": "घनमूळ ट्रिक", "style": "big",
  "narration": "4,913 चे घनमूळ किती? कॅल्क्युलेटर विसरा. फक्त 3 सेकंदात उत्तर.",
  "caption": "*3 सेकंदात* उत्तर",
  "items": [
   {"kind": "line", "text": "∛4,913 = ?", "size": 84, "color": "white", "cue": "4,913 चे घनमूळ"},
   {"kind": "crossed", "text": "Calculator", "strike_cue": "विसरा", "cue": "कॅल्क्युलेटर"},
   {"kind": "stopwatch", "text": "3 सेकंद", "cue": "फक्त 3 सेकंदात"}]},
 {"heading": "शेवटच्या अंकाचे रहस्य", "style": "pill",
  "narration": "घनाचा शेवटचा अंक बघा. 1, 4, 5, 6, 9 तोच राहतो. फक्त 2 आणि 8, तसेच 3 आणि 7 उलटतात.",
  "caption": "फक्त *2↔8* आणि *3↔7* उलटतात",
  "items": [
   {"kind": "mapping", "top_label": "संख्येचा शेवटचा अंक", "bottom_label": "घनाचा शेवटचा अंक",
    "top": ["0","1","2","3","4","5","6","7","8","9"], "bottom": ["0","1","2","3","4","5","6","7","8","9"],
    "links": [{"a": 1, "b": 1, "color": "mint", "cue": "तोच राहतो"}, {"a": 4, "b": 4, "color": "mint"},
              {"a": 2, "b": 8, "color": "amber", "cue": "फक्त 2 आणि 8"}, {"a": 8, "b": 2, "color": "amber"},
              {"a": 3, "b": 7, "color": "amber", "cue": "तसेच 3 आणि 7"}, {"a": 7, "b": 3, "color": "amber"}],
    "cue": "घनाचा शेवटचा अंक"}]},
 {"heading": "उदाहरण 1", "style": "pill",
  "narration": "4,913. पहिली पायरी: शेवटचा अंक 3, उलटा होऊन 7. दुसरी पायरी: शेवटचे 3 अंक लपवा, उरले 4. 1³ = 1 आणि 2³ = 8, 4 यांच्या मध्ये. म्हणून दशक 1. उत्तर 17.",
  "caption": "उत्तर *17*",
  "items": [
   {"kind": "tag", "text": "STEP 1 • शेवटचा अंक", "color": "mint", "cue": "पहिली पायरी"},
   {"kind": "tag", "text": "STEP 2 • 3 अंक लपवा", "color": "amber", "cue": "दुसरी पायरी"},
   {"kind": "digits", "number": "4913", "split": 3, "left_label": "बाकी", "right_label": "शेवटचे 3",
    "mark_cue": "शेवटचा अंक 3", "cover_cue": "लपवा", "cue": "4,913"},
   {"kind": "numberline", "points": [{"v": 1, "label": "1³"}, {"v": 8, "label": "2³"}], "marker": {"v": 4, "label": "4"},
    "marker_cue": "उरले 4", "cue": "1³ = 1"},
   {"kind": "card", "label": "दशक | एकक", "value": "? | 7", "final": "1 | 7", "highlight": True, "cue": "शेवटचा अंक 3", "final_cue": "म्हणून दशक"},
   {"kind": "answer", "text": "∛4,913 = 17", "cue": "उत्तर 17"}]},
 {"heading": "उदाहरण 2", "style": "pill",
  "narration": "आधी हे बघा. A आणि B मिळून काम 10 दिवसांत करतात. B एकटा 15 दिवसांत. तर A एकटा किती दिवसांत? वर गुणाकार, खाली फरक. उत्तर तीस दिवस!",
  "caption": "वर *गुणाकार,* खाली *फरक*",
  "items": [
   {"kind": "card", "label": "A + B", "value": "10 दिवस", "icon": "both", "cue": "A आणि B मिळून"},
   {"kind": "card", "label": "B एकटा", "value": "15 दिवस", "icon": "person", "cue": "B एकटा"},
   {"kind": "card", "label": "A एकटा", "value": "? दिवस", "icon": "person", "final": "30 दिवस", "highlight": True, "cue": "तर A एकटा", "final_cue": "उत्तर"},
   {"kind": "bars", "bars": [{"label": "दोघे", "value": 10, "text": "10 दिवस", "extra": {"value": 5, "text": "5 फरक"}}, {"label": "B", "value": 15, "text": "15 दिवस"}], "cue": "वर गुणाकार"},
   {"kind": "frac", "top": "10 × 15", "bottom": "15 − 10", "result_top": "150", "result_bottom": "5", "cue": "खाली फरक"}]},
 {"heading": "वर्तुळाचे भाग", "style": "pill",
  "narration": "हे वर्तुळ. मधला बिंदू केंद्र. केंद्रापासून काठापर्यंत रेषा म्हणजे त्रिज्या.",
  "caption": "केंद्र आणि *त्रिज्या*",
  "items": [{"kind": "drawing", "height": 420, "shapes": [
   {"t": "circle", "cx": 300, "cy": 210, "r": 170, "color": "mint", "cue": "हे वर्तुळ"},
   {"t": "dot", "cx": 300, "cy": 210, "color": "amber", "cue": "मधला बिंदू"},
   {"t": "text", "x": 300, "y": 245, "text": "केंद्र", "size": 28, "color": "white", "cue": "केंद्र."},
   {"t": "line", "x1": 300, "y1": 210, "x2": 470, "y2": 210, "color": "amber", "cue": "रेषा म्हणजे"},
   {"t": "text", "x": 390, "y": 185, "text": "त्रिज्या", "size": 28, "color": "amber", "cue": "त्रिज्या"}]}]}]

SCHEMA = """Return ONLY JSON:
{"maths": true, "topic": "english-slug like cube-root", "title": "Marathi topic title, max 40 chars",
 "energy": "calm|friendly|energetic",
 "scenes": [{"heading": "max 22 chars", "style": "pill|big", "narration": "simple spoken Marathi",
             "caption": "max 40 chars, key words in *stars*", "items": [ITEM, ...]}],
 "checks": [["12*18/(18-12)", 36]], "answer_option": 0}
Every ITEM has "cue" = an exact 2-5 word phrase copied from that scene's narration, spoken at the moment the
item should appear. ITEM kinds (use the SPECIALISED kinds whenever the original uses such a visual; use plain
"line" items only for short statements, never to replace a visual):
 {"kind":"line","text":"max 34 chars","size":44,"color":"white|mint|amber|pink"}   (size up to 96 for the big question)
 {"kind":"card","label":"max 3 words","value":"number + unit","icon":"none|person|both","highlight":false,
   "final":"answer text","final_cue":"phrase"}   icon "none" for numbers/maths, person icons ONLY for people/workers
 {"kind":"digits","number":"5832","split":3,"left_label":"..","right_label":"..","mark_cue":"phrase for highlighting
   the last digit","cover_cue":"phrase when the last `split` digits are hidden","cover_text":"लपवा"}
 {"kind":"mapping","top":["0","1"],"bottom":["0","1"],"top_label":"..","bottom_label":"..",
   "links":[{"a":2,"b":8,"color":"amber","cue":"phrase"}]}   two rows of circles joined by lines (a, b are indexes)
 {"kind":"numberline","points":[{"v":1,"label":"1³"},{"v":8,"label":"2³"}],"marker":{"v":4,"label":"4"},"marker_cue":".."}
 {"kind":"stopwatch","text":"3 सेकंद"}   {"kind":"crossed","text":"Calculator","strike_cue":"phrase"}
 {"kind":"tag","text":"STEP 1 • शेवटचा अंक","color":"mint|amber|pink"}  top label that replaces the heading and the
   previous tag (no space used); use one per step
 {"kind":"frac","top":"12 × 18","bottom":"18 − 12","result_top":"216","result_bottom":"6"}
 {"kind":"bars","bars":[{"label":"..","value":12,"text":"..","extra":{"value":6,"text":"6 फरक"}}]}
 {"kind":"table","rows":[["1³","1"]]}   (max 9 rows)
 {"kind":"grid","columns":10,"rows":[{"count":2,"color":"mint"},{"count":1,"color":"amber"}]}
 {"kind":"answer","text":".."}   {"kind":"comment","text":".."}   {"kind":"badge","text":".."}
 {"kind":"drawing","height":420,"shapes":[SHAPE,...]}  free diagram for topics no other kind covers (geometry,
   hexagon...). Canvas 600 wide x height (max 520), origin top-left, angles in degrees clockwise from 3 o'clock.
   SHAPE has its own "cue" and optional "until":
   {"t":"circle","cx":,"cy":,"r":,"color":,"fill":false}  {"t":"line","x1":,"y1":,"x2":,"y2":,"color":}
   {"t":"poly","points":[[x,y],...],"color":,"fill":true}  {"t":"arc","cx":,"cy":,"r":,"a0":,"a1":,"color":}
   {"t":"sector","cx":,"cy":,"r":,"a0":,"a1":,"color":}   {"t":"dot","cx":,"cy":,"color":}
   {"t":"node","cx":,"cy":,"label":"sin","color":}        {"t":"text","x":,"y":,"text":"..","size":28,"color":}
Rules: 4 to 9 scenes, at most 8 items per scene, 100-200 narration words in total. Keep text SHORT. No
outro/subscribe scene. ALL digits must be 0-9. "checks": arithmetic expressions (numbers and + - * / ** ( ) only)
with their values covering every numeric answer shown. All visible text Marathi (A/B/x/sin allowed).
Scene order: hook (big question + any stopwatch/crossed-out devices the original has), the rule/table scenes the
original has, worked examples with step tags, the answer revealed inside a "?" card via "final", a "why"
scene if the original has one, and the viewer's turn (a new question with an empty "?" and a comment item).
Style example scenes (copy the style only, never the content or numbers):
""" + json.dumps(EXAMPLE_SCENES, ensure_ascii=False)

VIDEO_PROMPT = """Watch this maths short carefully, scene by scene. Remake it: teach the SAME method in the SAME
order, rebuilding EVERY visual device it uses (digit boxes, hidden digits, mapping lines, number lines, stopwatch,
crossed-out calculator, step tags, tables, bars, diagrams...) with the item kinds below. Write every sentence
yourself in Marathi, choose completely NEW numbers, and do not reuse the creator's names, brand, slogans or
wording. Set "maths": false if it is not a maths lesson that can be checked. Also add "spoken_transcript": the
FULL words the creator speaks, every sentence (any language; used only to measure speaking speed) and "energy".
""" + SCHEMA

def book_prompt(it, style):
    return f"""Explain this exam question as a maths-trick short in Marathi.
Question: {it['q']}
Options: {it['options']}
Book answer: option {it['answer']}
Book explanation: {it.get('explanation', '')}
Solve it yourself first and put your option number in "answer_option". Set "maths": false if it cannot be
verified with arithmetic or needs a figure. Teach it exactly in the style of this earlier lesson on the same
topic (same scene order, same kinds of visuals, same teaching rhythm) but with this question's own numbers:
{json.dumps(style['spec'], ensure_ascii=False)}
""" + SCHEMA

# ---------- तपासणी ----------
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Pow: operator.pow}
KINDS = {"card","line","frac","bars","table","grid","answer","comment","badge","drawing","digits","mapping","numberline","stopwatch","crossed","tag"}
SHAPES = {"circle","line","poly","arc","sector","dot","node","text"}

def calc(n):
    if isinstance(n, ast.Constant) and type(n.value) in (int, float): return n.value
    if isinstance(n, ast.BinOp) and type(n.op) in OPS:
        a, b = calc(n.left), calc(n.right)
        if isinstance(n.op, ast.Pow) and abs(b) > 10: raise ValueError("power motha")
        return OPS[type(n.op)](a, b)
    raise ValueError("expression chalnar nahi")

def short(it, field, n):
    v = it.get(field)
    if isinstance(v, list): return
    assert v is None or len(str(v)) <= n, f"'{field}' kharach motha: {v}"

def validate(spec):
    assert spec.get("maths") is True, "maths lesson nahi"
    assert spec.get("topic") and spec.get("title"), "topic/title nahi"
    sc = spec["scenes"]
    assert 3 <= len(sc) <= 9, "scenes chukiche"
    assert 80 <= sum(len(s["narration"].split()) for s in sc) <= 240, "narration lamb/lahan"
    assert spec.get("checks"), "hisab tapasta yet nahi"
    for expr, val in spec["checks"]:
        got = calc(ast.parse(str(expr), mode="eval").body)
        assert abs(got - float(val)) < 1e-6, f"chukicha hisab: {expr} != {val}"
    for s in sc:
        assert s["narration"].strip() and s["caption"] and 1 <= len(s["items"]) <= 8, "scene apurna"
        short(s, "heading", 26); short(s, "caption", 56)
        for it in s["items"]:
            k = it.get("kind")
            assert k in KINDS, "ajnat item " + str(k)
            for f, n in (("label", 26), ("value", 18), ("final", 18), ("text", 36), ("top", 18), ("bottom", 18),
                         ("result_top", 14), ("result_bottom", 14), ("strike_cue", 40)):
                short(it, f, n)
            if k == "digits":
                assert str(it.get("number", "")).isdigit() and 2 <= len(str(it["number"])) <= 9, "digits number chukicha"
                assert 0 <= int(it.get("split", 0)) < len(str(it["number"])), "digits split chukicha"
            if k == "mapping":
                assert 2 <= len(it["top"]) <= 12 and 2 <= len(it["bottom"]) <= 12 and len(it.get("links", [])) <= 24, "mapping motha"
                assert all(0 <= int(l["a"]) < len(it["top"]) and 0 <= int(l["b"]) < len(it["bottom"]) for l in it.get("links", [])), "mapping link chukicha"
            if k == "numberline":
                assert len(it["points"]) >= 2 and all(float(p["v"]) == float(p["v"]) for p in it["points"]), "numberline chukicha"
                if it.get("marker"):
                    assert "v" in it["marker"] and float(it["marker"]["v"]) == float(it["marker"]["v"]), "numberline marker chukicha"
            if k == "line": assert 20 <= int(it.get("size", 44)) <= 100, "line size"
            if k == "drawing":
                assert 0 < int(it.get("height", 0)) <= 540 and 1 <= len(it["shapes"]) <= 45, "drawing motha"
                for sh in it["shapes"]:
                    assert sh.get("t") in SHAPES, "ajnat shape"
    assert not re.search("[०-९]", json.dumps(spec, ensure_ascii=False)), "Marathi aakde"

# ---------- चित्र ----------
def find(name):
    g = glob.glob("/usr/share/fonts/**/" + name, recursive=True)
    if not g: sys.exit("font nahi mila: " + name)
    return g[0]

@functools.lru_cache(None)
def font(size):
    return ImageFont.truetype(find("FreeSansBold.ttf"), int(size), layout_engine=ImageFont.Layout.RAQM)

def text(d, x, y, s, size, color, maxw=640):
    s = str(s)
    w = font(size).getlength(s)
    if w > maxw: size = max(10, size * maxw / w)
    d.text((x, y), s, font=font(size), fill=tuple(color) + (255,), anchor="mm")

def box(d, x0, y0, x1, y1, color, r=20, dash=False):
    if dash:
        d.rounded_rectangle([x0, y0, x1, y1], r, fill=color + (40,))
        for x in range(int(x0), int(x1), 18):
            for y in (y0, y1): d.line([(x, y), (min(x+10, x1), y)], fill=color + (255,), width=3)
        for y in range(int(y0), int(y1), 18):
            for x in (x0, x1): d.line([(x, y), (x, min(y+10, y1))], fill=color + (255,), width=3)
    else:
        d.rounded_rectangle([x0, y0, x1, y1], r, fill=color + (40,), outline=color + (230,), width=3)

def worker(d, x, y, c, s):
    c += (255,)
    d.ellipse([x-12*s, y-18*s, x+12*s, y+6*s], outline=c, width=3)
    d.pieslice([x-16*s, y-30*s, x+16*s, y+2*s], 180, 360, fill=c)
    d.rectangle([x-19*s, y-15*s, x+19*s, y-11*s], fill=c)
    d.arc([x-23*s, y+9*s, x+23*s, y+55*s], 180, 360, fill=c, width=4)

def card_part(it, color, y, s, d, part):
    h = 128*s
    icon = it.get("icon") or ("both" if it.get("both") else "none")
    if part == "base":
        box(d, 50, y, 650, y+h, color)
        if icon == "both":
            worker(d, 100, y+h*0.48, AMB, s); worker(d, 148, y+h*0.48, MINT, s)
        elif icon == "person": worker(d, 112, y+h*0.48, color, s)
        text(d, 350 if icon != "none" else 250, y+h/2, it["label"], 38*s, WHITE, 240 if icon != "none" else 320)
    else:
        v = it["value"] if part == "value" else it["final"]
        text(d, 545, y+h/2, v, 46*s, color if part == "final" or str(v).startswith("?") else WHITE, 180)
        if part == "final":
            d.line([(465, y+h-22*s), (625, y+h-27*s)], fill=color + (255,), width=6)

def draw_shape(d, sh, y0, s):
    c = COL.get(sh.get("color"), MINT)
    X = lambda x: 360 - 300*s + float(x)*s
    Y = lambda y: y0 + float(y)*s
    t, wd = sh["t"], max(2, int(5*s))
    if t in ("circle", "arc", "sector"):
        r = float(sh["r"]); bb = [X(sh["cx"]-r), Y(sh["cy"]-r), X(sh["cx"]+r), Y(sh["cy"]+r)]
        if t == "circle": d.ellipse(bb, outline=c+(255,), width=wd, fill=c+(55,) if sh.get("fill") else None)
        elif t == "arc": d.arc(bb, float(sh["a0"]), float(sh["a1"]), fill=c+(255,), width=wd)
        else: d.pieslice(bb, float(sh["a0"]), float(sh["a1"]), fill=c+(90,), outline=c+(255,), width=3)
    elif t == "line":
        d.line([(X(sh["x1"]), Y(sh["y1"])), (X(sh["x2"]), Y(sh["y2"]))], fill=c+(255,), width=wd)
    elif t == "poly":
        pts = [(X(p[0]), Y(p[1])) for p in sh["points"]]
        if sh.get("fill"): d.polygon(pts, fill=c+(80,))
        d.line(pts + [pts[0]], fill=c+(255,), width=wd)
    elif t == "dot":
        r = 9*s; d.ellipse([X(sh["cx"])-r, Y(sh["cy"])-r, X(sh["cx"])+r, Y(sh["cy"])+r], fill=c+(255,))
    elif t == "node":
        r = 28*s; x, y = X(sh["cx"]), Y(sh["cy"])
        d.ellipse([x-r, y-r, x+r, y+r], fill=INK+(255,), outline=c+(255,), width=3)
        text(d, x, y, sh.get("label", ""), 24*s, c, 2*r-8)
    elif t == "text":
        text(d, X(sh["x"]), Y(sh["y"]), sh["text"], float(sh.get("size", 28))*s, c, 600*s)

def digits_part(d, it, y, s, part):
    num = str(it["number"]); n, k = len(num), int(it.get("split", 0))
    nl = n - k
    bw, bh, gp, gg = 66*s, 88*s, 9*s, 38*s
    total = n*bw + (n-1)*gp + ((gg-gp) if k else 0)
    xs, x = [], 360 - total/2
    for i in range(n):
        if k and i == nl: x += gg - gp
        xs.append(x); x += bw + gp
    if part == "base":
        for i, ch in enumerate(num):
            c = MINT if (k and i >= nl) else AMB
            box(d, xs[i], y, xs[i]+bw, y+bh, c, 12)
            text(d, xs[i]+bw/2, y+bh/2, ch, 54*s, WHITE)
        if it.get("left_label") and k: text(d, (xs[0]+xs[nl-1]+bw)/2, y+bh+24*s, it["left_label"], 24*s, DIM, 200)
        if it.get("right_label") and k: text(d, (xs[nl]+xs[-1]+bw)/2, y+bh+24*s, it["right_label"], 24*s, DIM, 260)
    elif part == "mark":
        d.rounded_rectangle([xs[-1], y, xs[-1]+bw, y+bh], 12, fill=(40,14,28,255), outline=PINK+(255,), width=5)
        text(d, xs[-1]+bw/2, y+bh/2, num[-1], 54*s, PINK)
    elif part == "cover" and k:
        x0, x1 = xs[nl]-6, xs[-1]+bw+6
        d.rounded_rectangle([x0, y-6, x1, y+bh+6], 14, fill=(22,36,56,255))
        box(d, x0, y-6, x1, y+bh+6, (170,100,255), 14, dash=True)
        text(d, (x0+x1)/2, y+bh/2, it.get("cover_text", "लपवा"), 34*s, WHITE, x1-x0-10)
    return bh + 56*s

def map_xy(it, s, y, row, i):
    lst = it["top"] if row == 0 else it["bottom"]
    return 360 - 290*s + (i + 0.5) * (580*s / len(lst)), y + (62*s if row == 0 else 262*s)

def mapping_part(d, it, y, s, part, link=None):
    rad = min(24*s, 580*s/len(it["top"])*0.42)
    if part == "base":
        for row, lst in ((0, it["top"]), (1, it["bottom"])):
            for i, ch in enumerate(lst):
                x, yy = map_xy(it, s, y, row, i)
                d.ellipse([x-rad, yy-rad, x+rad, yy+rad], fill=INK+(255,), outline=MINT+(255,), width=3)
                text(d, x, yy, ch, 26*s, WHITE, 2*rad-6)
        if it.get("top_label"): text(d, 360, y+6*s, it["top_label"], 24*s, DIM, 580*s)
        if it.get("bottom_label"): text(d, 360, y+318*s, it["bottom_label"], 24*s, DIM, 580*s)
    elif link:
        x1, y1 = map_xy(it, s, y, 0, int(link["a"])); x2, y2 = map_xy(it, s, y, 1, int(link["b"]))
        L = math.hypot(x2-x1, y2-y1) or 1
        ux, uy = (x2-x1)/L, (y2-y1)/L
        d.line([(x1+ux*rad, y1+uy*rad), (x2-ux*rad, y2-uy*rad)], fill=COL.get(link.get("color"), AMB)+(255,), width=max(3, int(5*s)))
    return 340*s

def numberline_part(d, it, y, s, part):
    vals = [float(p["v"]) for p in it["points"]] + ([float(it["marker"]["v"])] if it.get("marker") else [])
    lo, hi = min(vals), max(vals); span = (hi - lo) or 1
    X = lambda v: 360 - 290*s + 580*s*(float(v) - lo)/span
    ly = y + 96*s
    if part == "base":
        d.line([(X(lo)-20*s, ly), (X(hi)+20*s, ly)], fill=WHITE+(255,), width=4)
        for p in it["points"]:
            d.line([(X(p["v"]), ly-14*s), (X(p["v"]), ly+14*s)], fill=AMB+(255,), width=5)
            text(d, X(p["v"]), ly+44*s, p.get("label", ""), 34*s, AMB, 160)
    elif part == "marker" and it.get("marker"):
        m = it["marker"]; x = X(m["v"]); r = 12*s
        d.ellipse([x-r, ly-r, x+r, ly+r], fill=PINK+(255,))
        box(d, x-44*s, ly-86*s, x+44*s, ly-34*s, PINK, 14)
        text(d, x, ly-60*s, m.get("label", ""), 36*s, WHITE, 84*s)
    return 186*s

def stopwatch_part(d, it, y, s):
    cx, cy, r = 270, y + 64*s, 52*s
    d.ellipse([cx-r, cy-r, cx+r, cy+r], outline=AMB+(255,), width=7)
    d.rectangle([cx-9*s, cy-r-16*s, cx+9*s, cy-r-3*s], fill=AMB+(255,))
    d.line([(cx, cy), (cx+30*s, cy-28*s)], fill=WHITE+(255,), width=6)
    text(d, 470, cy, it["text"], 54*s, AMB, 260)
    return 140*s

def crossed_part(d, it, y, s, part):
    w = font(40*s).getlength(it["text"]) + 90*s
    if part == "base":
        box(d, 360-w/2, y, 360+w/2, y+78*s, DIM, 30)
        text(d, 360, y+39*s, it["text"], 38*s, WHITE)
    else:
        d.line([(360-w/2+10, y+66*s), (360+w/2-10, y+12*s)], fill=PINK+(255,), width=8)
    return 100*s

def item(d, it, y, s, part="all"):
    """item काढतो आणि उंची परत करतो."""
    k = it["kind"]
    if k == "card":
        c = AMB if it.get("highlight") else MINT
        if part in ("all", "base"): card_part(it, c, y, s, d, "base")
        if part in ("all", "value"): card_part(it, c, y, s, d, "value")
        if part == "final": card_part(it, c, y, s, d, "final")
        return 146*s
    if k == "digits": return digits_part(d, it, y, s, "base" if part == "all" else part)
    if k == "mapping": return mapping_part(d, it, y, s, "base" if part == "all" else part)
    if k == "numberline": return numberline_part(d, it, y, s, "base" if part == "all" else part)
    if k == "stopwatch": return stopwatch_part(d, it, y, s)
    if k == "crossed": return crossed_part(d, it, y, s, "base" if part == "all" else part)
    if k == "badge":
        w = font(34*s).getlength(it["text"]) + 60*s
        box(d, 360-w/2, y, 360+w/2, y+62*s, MINT, 30*s)
        text(d, 360, y+31*s, it["text"], 32*s, MINT)
        return 80*s
    if k == "line":
        sz = float(it.get("size", 44))
        text(d, 360, y+sz*0.8*s, it["text"], sz*s, COL.get(it.get("color"), WHITE))
        return (sz*1.7)*s
    if k == "frac":
        for x, a, b, w in ((210, it["top"], it["bottom"], 130), (520, it.get("result_top"), it.get("result_bottom"), 85)):
            if a is None or b is None: continue
            text(d, x, y+40*s, a, 62*s, WHITE, 2*w*s*1.7)
            d.line([(x-w*s*1.1, y+88*s), (x+w*s*1.1, y+88*s)], fill=WHITE + (255,), width=5)
            text(d, x, y+138*s, b, 62*s, AMB, 2*w*s*1.7)
        if it.get("result_top") is not None: text(d, 375, y+88*s, "=", 58*s, DIM)
        return 196*s
    if k == "bars":
        bars = it["bars"][:3]
        top = max(float(b["value"]) + float((b.get("extra") or {}).get("value", 0)) for b in bars) or 1
        for i, b in enumerate(bars):
            yy = y + i*92*s
            text(d, 98, yy+35*s, b["label"], 26*max(s, .8), DIM, 90)
            x1 = 180 + 460*float(b["value"])/top
            box(d, 180, yy, x1, yy+70*s, MINT, 12)
            text(d, (180+x1)/2, yy+35*s, b["text"], 30*max(s, .8), WHITE, max(40, x1-190))
            ex = b.get("extra")
            if ex:
                x2 = x1 + 460*float(ex["value"])/top
                box(d, x1+6, yy, x2, yy+70*s, AMB, 12, dash=True)
                text(d, (x1+x2)/2+3, yy+35*s, ex["text"], 24*max(s, .8), AMB, max(40, x2-x1-10))
        return len(bars)*92*s + 14*s
    if k == "table":
        rows = it["rows"][:9]
        for i, (a, b) in enumerate(rows):
            text(d, 240, y+30*s+i*60*s, a, 42*s, MINT, 200)
            text(d, 350, y+30*s+i*60*s, "=", 38*s, DIM)
            text(d, 470, y+30*s+i*60*s, b, 42*s, WHITE, 200)
        return len(rows)*60*s + 16*s
    if k == "grid":
        cols = max(1, min(14, int(it.get("columns") or 10)))
        rows = it.get("rows") or [{"count": 1, "color": "mint"}]
        n = sum(int(r["count"]) for r in rows)
        step = min(52*s, 560/cols)
        x0 = 350 - step*cols/2
        for c in range(cols):
            yy = y
            for r in rows:
                for _ in range(int(r["count"])):
                    d.rounded_rectangle([x0+c*step, yy, x0+c*step+step-7, yy+step-7], 7, fill=COL.get(r.get("color"), MINT) + (255,))
                    yy += step
        return n*step + 18*s
    if k == "answer":
        box(d, 110, y, 590, y+110*s, AMB)
        text(d, 350, y+55*s, it["text"], 54*s, AMB, 450)
        return 130*s
    if k == "comment":
        d.rounded_rectangle([140, y, 560, y+90*s], 24, fill=AMB + (255,))
        d.polygon([(220, y+89*s), (265, y+89*s), (215, y+122*s)], fill=AMB + (255,))
        text(d, 350, y+45*s, it["text"], 40*s, INK, 380)
        return 140*s
    if k == "drawing":
        return (float(it["height"]) + 24) * s
    return 0

def background():
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).ellipse([60, 180, 660, 820], fill=110)
    return Image.composite(Image.new("RGB", (W, H), (16, 44, 52)), Image.new("RGB", (W, H), INK),
                           m.filter(ImageFilter.GaussianBlur(150))).convert("RGBA")

TOP, BOTTOM = 175, 960
SCRATCH = ImageDraw.Draw(Image.new("RGBA", (W, 4)))

def measure(items, s):
    return sum(item(SCRATCH, it, 0, s) for it in items)

def place(im):
    """layer थोडा लहान करून YouTube च्या बटणांपासून दूर ठेवतो."""
    small = im.convert("RGBa").resize((int(W*XF), int(H*XF)), Image.LANCZOS).convert("RGBA")
    out = Image.new("RGBA", (W, H)); out.paste(small, (0, OY)); return out

def pill(d, text_, color, y, size=34):
    w = font(size).getlength(text_) + 70
    box(d, 360-w/2, y, 360+w/2, y+64, color, 32)
    text(d, 360, y+32, text_, size, color)

def layers(scene):
    style = scene.get("style") or ("big" if "?" in scene.get("heading", "") else "pill")
    items = [it for it in scene["items"] if it["kind"] != "tag"]
    head_h = 120
    avail = BOTTOM - TOP - head_h
    s = 0.5
    for cand in (1.2, 1.1, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5):
        if measure(items, cand) <= avail: s = cand; break
    free = avail - measure(items, s)
    gap = max(0, min(30, free / max(1, len(items))))
    y = TOP + head_h + max(0, free - gap*len(items)) * 0.3
    hd = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(hd)
    if style == "pill": pill(d, scene["heading"], MINT, TOP-10)
    else: text(d, 360, TOP+30, scene["heading"], 66, AMB)
    out = [{"kind": "head", "im": place(hd), "item": -1}]
    for i, it in enumerate(scene["items"]):
        if it["kind"] == "tag":
            im = Image.new("RGBA", (W, H)); pill(ImageDraw.Draw(im), it["text"], COL.get(it.get("color"), MINT), TOP-10)
            out.append({"kind": "tag", "im": place(im), "item": i, "cue": it.get("cue")}); continue
        def new():
            im = Image.new("RGBA", (W, H)); return im, ImageDraw.Draw(im)
        k = it["kind"]
        def add(kind, part, cue, **kw):
            im, d = new(); item(d, it, y, s, part) if not kw.get("link") else mapping_part(d, it, y, s, "link", kw["link"])
            out.append({"kind": kind, "im": place(im), "item": i, "cue": cue, **{a: b for a, b in kw.items() if a != "link"}})
        if k == "card":
            add("base", "base", it.get("cue")); add("value", "value", it.get("cue"), with_prev=True)
            if it.get("final"): add("final", "final", it.get("final_cue"))
        elif k == "digits":
            add("all", "base", it.get("cue"))
            if it.get("mark_cue"): add("mark", "mark", it["mark_cue"])
            if it.get("cover_cue"): add("cover", "cover", it["cover_cue"])
        elif k == "mapping":
            add("all", "base", it.get("cue"))
            for l in it.get("links", []): add("link", "link", l.get("cue"), link=l)
        elif k == "numberline":
            add("all", "base", it.get("cue"))
            if it.get("marker"): add("marker", "marker", it.get("marker_cue"))
        elif k == "crossed":
            add("all", "base", it.get("cue")); add("strike", "strike", it.get("strike_cue"))
        elif k == "drawing":
            for j, sh in enumerate(it["shapes"]):
                im, d = new(); draw_shape(d, sh, y, min(s, 1.15))
                out.append({"kind": "shape", "im": place(im), "item": i,
                            "cue": sh.get("cue") or (it.get("cue") if j == 0 else None), "until": sh.get("until")})
        else:
            add("all", "all", it.get("cue"))
        y += item(SCRATCH, it, 0, s) + gap
    return out

def timeline(scene, entries, dur):
    """प्रत्येक layer कधी दिसावा / जावा: narration मधील cue शब्दांवरून (sequential match)."""
    prep = shorts.tts_prep
    narr = prep(scene["narration"])
    last_pos = 0
    def at(cue, advance=True):
        nonlocal last_pos
        if not cue: return None
        q = prep(cue)
        p = narr.find(q, last_pos if advance else 0)
        if p < 0: p = narr.find(q)
        if p < 0: return None
        if advance: last_pos = p
        return 0.2 + (dur-0.9) * (p / max(1, len(narr))) * 0.92
    last, prev, finals = 0.2, 0.2, {}
    for e in entries:
        e["end"] = None
        if e["kind"] == "head": e["start"] = 0.0; continue
        if e["kind"] == "tag":
            c = at(e.get("cue"), advance=False)
            e["start"] = min(c if c is not None else last, dur - 0.7); continue
        if e.get("with_prev"): t = prev + 0.15
        else:
            c = at(e.get("cue"), advance=True)
            t = c if c is not None else last + 0.45
            t = max(t, last + (0.25 if e["kind"] in ("shape", "link") else 0.4))
            last = prev = t
        e["start"] = min(t, dur - 0.7)
        if e["kind"] == "final": finals[e["item"]] = e["start"]
    for e in entries:
        if e["kind"] == "value" and e["item"] in finals: e["end"] = finals[e["item"]]
        u = at(e.get("until"), advance=False)
        if u is not None and u > e["start"]: e["end"] = u
    tags = sorted((e for e in entries if e["kind"] == "tag"), key=lambda e: e["start"])
    for a, b in zip(tags, tags[1:]): a["end"] = b["start"]
    if tags: entries[0]["end"] = tags[0]["start"]
    return entries

def fade(base, layer, p):
    if p >= 1: base.alpha_composite(layer)
    elif p > 0:
        part = layer.copy()
        part.putalpha(part.getchannel("A").point(lambda a: int(a*p)))
        base.alpha_composite(part, (0, int(18*(1-p))))

MATHCH = re.compile(r"[0-9³²∛√×÷=<≤>≥→↔]")

def caption_layer(s, stars=()):
    """caption चा layer: अंक/चिन्हे आणि मुख्य शब्द पिवळे."""
    im = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(im)
    f = font(40)
    rows, cur, width = [], [], 0
    for w in str(s).replace("*", "").split():
        n = f.getlength(w + " ")
        if cur and width + n > 520: rows.append((cur, width)); cur, width = [], 0
        cur.append((w, bool(MATHCH.search(w)) or w.strip(".,?!:;|") in stars, n)); width += n
    rows.append((cur, width))
    for j, (row, width) in enumerate(rows[:2]):
        x = CAPX - width/2
        for word, hi, n in row:
            d.text((x, 915 + j*54), word, font=f, fill=(AMB if hi else WHITE) + (255,), anchor="lm")
            x += n
    return im

def brand_layer():
    im = Image.new("RGBA", (W, H)); text(ImageDraw.Draw(im), CAPX, 110, "Marathi Exam PYQ", 22, MINT); return im

def phrases(t):
    out = []
    for p in re.split(r"(?<=[.?!।,:])\s+", str(t).strip()):
        w = p.split()
        while len(w) > 8: out.append(" ".join(w[:5])); w = w[5:]
        if w: out.append(" ".join(w))
    merged = []
    for p in out:
        if merged and len(p.split()) <= 2 and len(merged[-1].split()) + len(p.split()) <= 8: merged[-1] += " " + p
        else: merged.append(p)
    return merged

def caption_track(scene, dur):
    """[(सुरुवातीची वेळ, caption layer)] — narration च्या प्रत्येक वाक्यखंडानुसार बदलणारा caption."""
    stars = {w.strip("*.,?!:;|") for w in re.findall(r"\*([^*]+)\*", scene.get("caption", "")) for w in w.split()}
    ph = phrases(scene["narration"]) or [scene["caption"]]
    wts = [max(1, len(shorts.tts_prep(p))) for p in ph]
    out, cum = [], 0
    for p, w in zip(ph, wts):
        out.append((max(0.0, (dur - 0.7) * cum / sum(wts)), caption_layer(p, stars))); cum += w
    return out

OUTRO = {"heading": "आणखी ट्रिक्स हव्यात?", "style": "big", "caption": "चॅनेल *सबस्क्राईब* करा",
         "narration": "अशाच ट्रिक्ससाठी चॅनेल सबस्क्राईब करा आणि व्हिडिओ सेव्ह करा.",
         "items": [{"kind": "answer", "text": "Link in Bio", "cue": "अशाच"},
                   {"kind": "line", "text": "सेव्ह करा • मित्राला पाठवा", "color": "amber", "cue": "सेव्ह"},
                   {"kind": "comment", "text": "Subscribe", "cue": "चॅनेल सबस्क्राईब"}]}

def final_frame(scene, bg):
    """scene ची शेवटची स्थिती (सर्व काही दिसत असताना) — QA साठी."""
    es = timeline(scene, layers(scene), 30.0)
    im = bg.copy()
    for e in es:
        if e.get("end") is None: im.alpha_composite(e["im"])
    im.alpha_composite(brand_layer()); im.alpha_composite(caption_layer(scene["caption"]))
    return im.convert("RGB")

# ---------- QA ----------
def jpeg(im):
    b = io.BytesIO(); im.resize((360, 640)).save(b, "JPEG", quality=82)
    return {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b.getvalue()).decode()}}

QA_PROMPT = """You are a strict maths teacher reviewing a Marathi maths YouTube Short before it is published.
You see the final frame of each scene of the REMAKE and its narration. Check:
1. Every number, step and answer is mathematically correct and the narration matches the screen.
2. The screen is readable on a phone: no overlapping or cut-off text, no tiny text, no cards whose label and
   value are mixed up, no meaningless boxes, drawings look like what they claim to be.
3. All digits are 0-9 (no Marathi digits). A person icon appears ONLY on cards about people.
4. A beginner could learn the method from it.
"""
FID_PROMPT = """5. FIDELITY: the first video above is the ORIGINAL. Its teaching visuals (digit boxes, hidden digits,
   mapping lines, number lines, stopwatch, crossed-out calculator, step tags, tables, bars, diagrams...) must all
   be present in the remake, drawn properly (not squeezed into plain text lines), in the same order and with a
   comparable hook, examples and viewer's-turn ending. List each missing or badly drawn visual as a concrete fix
   naming the item kind to use.
"""
RICH = {"digits", "mapping", "numberline", "stopwatch", "crossed", "tag", "drawing", "bars", "grid", "table", "frac"}

def kinds(spec):
    return {it["kind"] for sc in spec["scenes"] for it in sc["items"]}

def qa(spec, bg, uri=None):
    parts = [{"file_data": {"mime_type": "video/mp4", "file_uri": uri}}, {"text": "ORIGINAL VIDEO (above)."}] if uri else []
    for i, sc in enumerate(spec["scenes"], 1):
        parts += [{"text": f"Remake scene {i} narration: {sc['narration']}"}, jpeg(final_frame(sc, bg))]
    parts.append({"text": QA_PROMPT + (FID_PROMPT if uri else "") + "\nIgnore small aesthetic details. Return JSON: "
                  '{"ok": true|false, "problems": ["scene N: concrete problem or fix"]}'})
    return ask(parts)

def quality_gate(spec, bg, uri=None, ref=None):
    problems = []
    for attempt in range(3):
        v = qa(spec, bg, uri)
        problems = [] if v.get("ok") else list(v.get("problems") or ["unspecified"])
        if ref:                                   # पुस्तकातील प्रश्न: जुन्या lesson सारखेच visuals हवेत
            problems += [f"use the item kind '{k}' like the reference lesson" for k in sorted((kinds(ref) & RICH) - kinds(spec))]
        if not problems: return spec
        print("  QA samasya:", problems[:5])
        if attempt == 2: break
        spec = ask([{"text": "Fix ALL these problems in this lesson spec and return the full corrected spec JSON in the "
                     "same schema (keep topic, language, numbers and style; use the specialised item kinds).\nPROBLEMS: "
                     + json.dumps(problems, ensure_ascii=False) + "\nSPEC: " + json.dumps(spec, ensure_ascii=False)
                     + "\n" + SCHEMA}])
        validate(spec)
    raise AssertionError("QA pass zala nahi: " + "; ".join(map(str, problems[:3])))

# ---------- awaaz ----------
def speech_seconds(path):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af", "silencedetect=noise=-35dB:d=0.25",
                        "-f", "null", "-"], capture_output=True, text=True).stderr
    st = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r)]
    return max(8.0, shorts.duration(path) - sum(e - s_ for s_, e in zip(st, en)))

def tempo_for(voice):
    w = (voice or {}).get("wps")
    if w: return round(min(1.3, max(1.0, float(w) / 2.5)), 2)
    return {"calm": 1.02, "friendly": 1.12, "energetic": 1.24}.get((voice or {}).get("energy"), 1.12)

def style_text(voice):
    mood = {"calm": "calm and clear", "friendly": "friendly and encouraging",
            "energetic": "upbeat and energetic"}.get((voice or {}).get("energy"), "friendly and encouraging")
    return ("You are a Marathi school maths teacher explaining an exam trick in a quick YouTube Short. "
            "Everything below is written in simple, everyday Marathi, so read EVERY word with Marathi "
            "pronunciation and Marathi intonation. Never switch to Hindi and never use Hindi words or Hindi "
            f"pronunciation. Use a {mood} tone, say numbers clearly, and keep natural short pauses at commas and "
            "full stops. Do not add or change anything:\n\n")

# ---------- video ----------
def build(spec, cfg, out):
    scenes = spec["scenes"] + [OUTRO]
    voice = spec.get("voice") or {}
    shorts.GEMINI_TEMPO, shorts.STYLE = tempo_for(voice), style_text(voice)
    print(f"  awaaz: tempo {shorts.GEMINI_TEMPO}, energy {voice.get('energy')}, wps {voice.get('wps')}")
    segs = [{"text": shorts.end_dot(shorts.tts_prep(s["narration"]))} for s in scenes]
    slices, how = shorts.make_voice(segs, cfg, "tmp")
    bg, pcm, rate = background(), array("h"), shorts.RATE
    bg.alpha_composite(brand_layer())
    p = subprocess.Popen(["ffmpeg","-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}",
        "-r",str(FPS),"-i","-","-c:v","libx264","-preset","veryfast","-crf","21","-pix_fmt","yuv420p",
        "tmp/silent.mp4"], stdin=subprocess.PIPE)
    for scene, vo in zip(scenes, slices):
        v = array("h"); v.frombytes(vo)
        frames = math.ceil((len(v)/rate + 0.7) * FPS)
        dur = frames / FPS
        es, caps = timeline(scene, layers(scene), dur), caption_track(scene, dur)
        acc, acc_key = None, None
        for i in range(frames):
            t = i / FPS
            done = [e for e in es if t >= e["start"] + 0.3 and (e["end"] is None or t < e["end"])]
            k = tuple(id(e) for e in done)
            if k != acc_key:
                acc = bg.copy()
                for e in done: acc.alpha_composite(e["im"])
                acc_key = k
            im = acc.copy()
            for e in es:
                if e["start"] <= t < e["start"] + 0.3 and (e["end"] is None or t < e["end"]):
                    fade(im, e["im"], (t - e["start"]) / 0.3)
            im.alpha_composite([c for st, c in caps if st <= t][-1])
            p.stdin.write(im.convert("RGB").tobytes())
        pcm += v + array("h", [0]) * max(0, int(dur*rate) - len(v))
    p.stdin.close()
    assert p.wait() == 0
    with wave.open("tmp/voice.wav", "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm.tobytes())
    shorts.sh(["ffmpeg","-y","-i","tmp/silent.mp4","-i","tmp/voice.wav","-c:v","copy","-af",shorts.AUDIO_FX,
               "-c:a","aac","-b:a","160k","-shortest","-movflags","+faststart",out])
    assert shorts.duration(out) <= 178, "video 3 minutes peksha motha"
    print(f"video: {out} ({shorts.duration(out):.1f}s), awaaz: {how}")

# ---------- काय बनवायचे ----------
def fail(failed, k, e):
    failed[k] = failed.get(k, 0) + 1
    shorts.save(FAILED, failed)
    print(f"  {k}: nahi jamle ({failed[k]}): {e}")

def from_video(path, bg):
    uri = gemini_file(path)
    spec = ask([{"file_data": {"mime_type": "video/mp4", "file_uri": uri}}, {"text": VIDEO_PROMPT}])
    words = len(str(spec.pop("spoken_transcript", "")).split())
    validate(spec)
    sp = speech_seconds(path)
    spec["voice"] = {"energy": spec.get("energy", "friendly"), "wps": round(words / sp, 2) if words > 20 else None}
    print(f"  original: {words} shabd, {sp:.0f}s bolne, wps {spec['voice']['wps']}")
    return quality_gate(spec, bg, uri=uri)

def book_items():
    return [it for ch in shorts.load(BOOK, {"chapters": []})["chapters"] for it in ch["items"]]

def classify(items, topics, cache):
    todo = [it for it in items if str(it["id"]) not in cache][:40]
    if not todo: return False
    lines = "\n".join(f"{it['id']} | {str(it['q'])[:160]} | {' / '.join(map(str, it['options']))[:110]}" for it in todo)
    res = ask([{"text": "Known maths lesson topics: " + json.dumps(topics) + "\nFor each question give the single best "
                "matching topic from that list, or \"none\" if it fits none or needs a figure.\n"
                'Return JSON {"labels": {"<id>": "<topic or none>"}}.\n' + lines}]).get("labels", {})
    for it in todo:
        t = res.get(str(it["id"]), "none")
        cache[str(it["id"])] = t if t in topics else "none"
    return True

def pick_book(log, failed, styles):
    items, topics = book_items(), sorted({s["topic"] for s in styles})
    cache, done = shorts.load(TOPICS, {}), {e["key"] for e in log}
    ok = lambda it: ("book:" + str(it["id"])) not in done and failed.get("book:" + str(it["id"]), 0) < 1
    cands = {}
    for _ in range(5):
        cands = {t: [it for it in items if cache.get(str(it["id"])) == t and ok(it)] for t in topics}
        if any(cands.values()) or not classify(items, topics, cache): break
    shorts.save(TOPICS, cache)
    used = collections.Counter(e.get("topic") for e in log if e["source"] == "book")
    have = [t for t in topics if cands.get(t)]
    if have:
        t = min(have, key=lambda t: (used[t], t))
        return cands[t][:4], t, [s for s in styles if s["topic"] == t][-1]
    print("  koni sawal kontyahi topic madhe basla nahi, sarvat shevtchi style vaparto")
    return [it for it in items if ok(it)][:4], styles[-1]["topic"], styles[-1]

def next_lesson(log, failed):
    bg = background()
    done = {e["key"] for e in log} | {e.get("sha") for e in log}
    for a in release_videos():
        k = a["name"]
        if k in done or failed.get(k, 0) >= 3: continue
        path = "tmp/source.mp4"
        with open(path, "wb") as f: f.write(gh(a["url"], accept="application/octet-stream").content)
        sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
        if sha in done:
            print(k, ": hi video aadhich zali aahe, skip"); continue
        print("Release video:", k)
        try:
            spec = from_video(path, bg)
            return spec, {"source": "release", "key": k, "sha": sha, "topic": spec["topic"]}
        except ConnectionError: raise
        except Exception as e: fail(failed, k, e)
    print("Release madhe navin video nahi, pustakatun prashna gheto")
    styles = shorts.load(STYLES, [])
    if not styles: sys.exit("Style library rikami aahe: adhi Release madhil videos tayar karayche aahet")
    cands, topic, style = pick_book(log, failed, styles)
    for it in cands:
        k = "book:" + str(it["id"])
        try:
            spec = ask([{"text": book_prompt(it, style)}])
            validate(spec)
            assert spec.get("answer_option") == it["answer"], "uttar pustakashi julat nahi"
            spec["voice"] = style["spec"].get("voice") or {}
            spec["topic"] = topic
            return quality_gate(spec, bg, ref=style["spec"]), {"source": "book", "key": k, "topic": topic}
        except ConnectionError: raise
        except Exception as e: fail(failed, k, e)
    sys.exit("Aaj sathi yogya video/prashna milala nahi")

def main():
    log, failed = shorts.load(LOG, []), shorts.load(FAILED, {})
    date, dry = shorts.target_date(), os.environ.get("DRY_RUN") == "true"
    if not dry and any(e["date"] == date for e in log):
        print(date, "cha video aadhich upload zala aahe"); return
    os.makedirs("tmp", exist_ok=True); os.makedirs("out", exist_ok=True)
    try:
        spec, info = next_lesson(log, failed)
    except ConnectionError as e:
        sys.exit("Gemini uplabdh nahi (quota/network), udya punha: " + str(e)[:200])
    out = f"out/{date}.mp4"
    json.dump(spec, open(f"out/{date}-spec.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    build(spec, shorts.load("site/shorts.json", {}), out)
    if dry:
        print("DRY_RUN: upload kela nahi"); return
    url = shorts.load("data/blog_state.json", {}).get("posts", {}).get("ssc-chsl-mathreason", {}).get("url", "")
    vid = shorts.upload(shorts.access_token(), out, f"{spec['title']} | गणित ट्रिक #Shorts",
                        f"{spec['title']}\n\n📚 मोफत PYQ प्रश्नसंच 👉 {url}\n\n#SSC #MarathiExamPyq #MathsTrick #Shorts",
                        shorts.publish_at(date, SLOT_IST))
    log.append({"date": date, "video": vid, **info})
    shorts.save(LOG, log)
    if info["source"] == "release":                       # ही style कायम लक्षात राहते
        styles = shorts.load(STYLES, [])
        styles.append({"source": info["key"], "topic": spec["topic"], "spec": spec})
        shorts.save(STYLES, styles)
    print("upload ho gaya:", vid)

if __name__ == "__main__":
    main()
