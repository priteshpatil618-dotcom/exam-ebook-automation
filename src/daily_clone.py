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
MODELS = ["gemini-3-flash-preview", "gemini-2.5-flash", "gemini-3.1-flash-lite"]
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
 {"heading": "उदाहरण 1", "style": "pill",
  "narration": "आधी हे बघा. A आणि B मिळून काम 10 दिवसांत करतात. B एकटा 15 दिवसांत. तर A एकटा किती दिवसांत? वर गुणाकार, खाली फरक. उत्तर तीस दिवस!",
  "caption": "वर *गुणाकार,* खाली *फरक*",
  "items": [
   {"kind": "card", "label": "A + B", "value": "10 दिवस", "both": True, "cue": "A आणि B मिळून"},
   {"kind": "card", "label": "B एकटा", "value": "15 दिवस", "cue": "B एकटा"},
   {"kind": "card", "label": "A एकटा", "value": "? दिवस", "final": "30 दिवस", "highlight": True, "cue": "तर A एकटा", "final_cue": "उत्तर"},
   {"kind": "bars", "bars": [{"label": "दोघे", "value": 10, "text": "10 दिवस", "extra": {"value": 5, "text": "5 फरक"}}, {"label": "B", "value": 15, "text": "15 दिवस"}], "cue": "वर गुणाकार"},
   {"kind": "frac", "top": "10 × 15", "bottom": "15 − 10", "result_top": "150", "result_bottom": "5", "cue": "खाली फरक"}]},
 {"heading": "का बरं?", "style": "big",
  "narration": "समजा काम 30 भाग आहे. दोघे रोज 3 भाग करतात, B रोज 2 भाग. म्हणजे A रोज 1 भाग. म्हणून 30 दिवस.",
  "caption": "का *बरं?* रोजचा *वाटा* काढा",
  "items": [
   {"kind": "line", "text": "काम = 30 भाग", "color": "white", "cue": "समजा काम"},
   {"kind": "grid", "columns": 10, "rows": [{"count": 2, "color": "mint"}, {"count": 1, "color": "amber"}], "cue": "दोघे रोज"},
   {"kind": "line", "text": "दोघे 3 − B 2 = A 1 भाग", "color": "amber", "cue": "म्हणजे A रोज"}]},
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
             "caption": "max 40 chars, wrap 1-2 key words in *stars*", "items": [ITEM, ...]}],
 "checks": [["12*18/(18-12)", 36]], "answer_option": 0}
Every ITEM has "cue" = an exact 2-5 word phrase copied from that scene's narration, spoken at the moment
the item should appear. ITEM kinds:
 {"kind":"card","label":"max 3 words","value":"number + unit","both":false,"highlight":false,"final":"answer text","final_cue":"phrase"}
 {"kind":"line","text":"max 34 chars","color":"white|mint|amber|pink"}
 {"kind":"frac","top":"12 × 18","bottom":"18 − 12","result_top":"216","result_bottom":"6"}
 {"kind":"bars","bars":[{"label":"..","value":12,"text":"..","extra":{"value":6,"text":"6 फरक"}}]}
 {"kind":"table","rows":[["1³","1"]]}   (max 9 rows)
 {"kind":"grid","columns":10,"rows":[{"count":2,"color":"mint"},{"count":1,"color":"amber"}]}
 {"kind":"answer","text":".."}   {"kind":"comment","text":".."}   {"kind":"badge","text":".."}
 {"kind":"drawing","height":420,"shapes":[SHAPE,...]}  a free diagram for topics that need one (geometry, hexagon,
   digit mappings, number lines, tables of arrows). Canvas is 600 wide x height (max 520), origin top-left,
   angles in degrees clockwise from 3 o'clock. SHAPE (each with its own "cue", so the diagram builds up while
   the teacher talks, and optional "until": phrase when it disappears):
   {"t":"circle","cx":,"cy":,"r":,"color":,"fill":false}  {"t":"line","x1":,"y1":,"x2":,"y2":,"color":}
   {"t":"poly","points":[[x,y],...],"color":,"fill":true}  {"t":"arc","cx":,"cy":,"r":,"a0":,"a1":,"color":}
   {"t":"sector","cx":,"cy":,"r":,"a0":,"a1":,"color":}   {"t":"dot","cx":,"cy":,"color":}
   {"t":"node","cx":,"cy":,"label":"sin","color":}        {"t":"text","x":,"y":,"text":"..","size":28,"color":}
Rules: 4 to 8 scenes, at most 7 items per scene (a drawing counts as one), 100-190 narration words in total.
Keep text SHORT so it is readable on a phone. No outro/subscribe scene. ALL digits must be 0-9 (never Marathi
digits). "checks": arithmetic expressions (numbers and + - * / ** ( ) only) with their values, covering every
numeric answer shown. All visible text Marathi (A/B/x/sin etc. allowed).
Scene order: hook, worked examples (with the answer revealed inside the "?" card via "final"), a "why it works"
scene, the viewer's turn (empty "?" card, then comment item).
Style example scenes (copy the style only, never the content):
""" + json.dumps(EXAMPLE_SCENES, ensure_ascii=False)

VIDEO_PROMPT = """Watch this maths short. Teach the SAME method and the same order of ideas, with similar kinds
of visuals (use "drawing" to rebuild its diagram), but write every sentence yourself in Marathi, choose
completely NEW numbers and examples, and do not reuse the creator's names, brand, slogans or wording.
Set "maths": false if it is not a maths lesson that can be checked. Also add "spoken_transcript": the words the
creator speaks (any language, used only to measure speaking speed), and "energy" (calm|friendly|energetic).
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
KINDS = {"card","line","frac","bars","table","grid","answer","comment","badge","drawing"}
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
                         ("result_top", 14), ("result_bottom", 14)):
                short(it, f, n)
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
    if part == "base":
        box(d, 50, y, 650, y+h, color)
        if it.get("both"):
            worker(d, 100, y+h*0.48, AMB, s); worker(d, 148, y+h*0.48, MINT, s)
        else: worker(d, 112, y+h*0.48, color, s)
        text(d, 350, y+h/2, it["label"], 38*s, WHITE, 240)
    else:
        v = it["value"] if part == "value" else it["final"]
        text(d, 548, y+h/2, v, 46*s, color if part == "final" or str(v).startswith("?") else WHITE, 190)
        if part == "final":
            d.line([(470, y+h-22*s), (630, y+h-27*s)], fill=color + (255,), width=6)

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
        r = 24*s; x, y = X(sh["cx"]), Y(sh["cy"])
        d.ellipse([x-r, y-r, x+r, y+r], fill=INK+(255,), outline=c+(255,), width=3)
        text(d, x, y, sh.get("label", ""), 22*s, c, 2*r-6)
    elif t == "text":
        text(d, X(sh["x"]), Y(sh["y"]), sh["text"], float(sh.get("size", 28))*s, c, 600*s)

def item(d, it, y, s, part="all"):
    """item काढतो आणि उंची परत करतो."""
    k = it["kind"]
    if k == "card":
        c = AMB if it.get("highlight") else MINT
        if part in ("all", "base"): card_part(it, c, y, s, d, "base")
        if part in ("all", "value"): card_part(it, c, y, s, d, "value")
        if part == "final": card_part(it, c, y, s, d, "final")
        return 146*s
    if k == "badge":
        w = font(34*s).getlength(it["text"]) + 60*s
        box(d, 360-w/2, y, 360+w/2, y+62*s, MINT, 30*s)
        text(d, 360, y+31*s, it["text"], 32*s, MINT)
        return 80*s
    if k == "line":
        text(d, 350, y+34*s, it["text"], 44*s, COL.get(it.get("color"), WHITE))
        return 76*s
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

def measure(scene, s):
    d = ImageDraw.Draw(Image.new("RGBA", (W, 4))) ; return sum(item(d, it, 0, s) for it in scene["items"])

def place(im):
    """layer थोडा लहान करून YouTube च्या बटणांपासून दूर ठेवतो."""
    small = im.convert("RGBa").resize((int(W*XF), int(H*XF)), Image.LANCZOS).convert("RGBA")
    out = Image.new("RGBA", (W, H)); out.paste(small, (0, OY)); return out

def layers(scene):
    style = scene.get("style") or ("big" if "?" in scene.get("heading", "") else "pill")
    head_h = 120
    avail = BOTTOM - TOP - head_h
    s = 0.5
    for cand in (1.25, 1.15, 1.05, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5):
        if measure(scene, cand) <= avail: s = cand; break
    gap = max(0, min(26, (avail - measure(scene, s)) / max(1, len(scene["items"]))))
    hd = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(hd)
    if style == "pill":
        w = font(36).getlength(scene["heading"]) + 70
        box(d, 360-w/2, TOP-10, 360+w/2, TOP+54, MINT, 32)
        text(d, 360, TOP+22, scene["heading"], 34, MINT)
    else:
        text(d, 360, TOP+30, scene["heading"], 66, AMB)
    out = [{"kind": "head", "im": place(hd), "item": -1}]
    y = TOP + head_h
    for i, it in enumerate(scene["items"]):
        def new(): 
            im = Image.new("RGBA", (W, H)); return im, ImageDraw.Draw(im)
        if it["kind"] == "card":
            parts = ["base", "value"] + (["final"] if it.get("final") else [])
            for p in parts:
                im, d = new(); item(d, it, y, s, p)
                out.append({"kind": p, "im": place(im), "item": i,
                            "cue": it.get("final_cue") if p == "final" else it.get("cue"),
                            "with_prev": p == "value"})
        elif it["kind"] == "drawing":
            for j, sh in enumerate(it["shapes"]):
                im, d = new(); draw_shape(d, sh, y, s)
                out.append({"kind": "shape", "im": place(im), "item": i,
                            "cue": sh.get("cue") or (it.get("cue") if j == 0 else None), "until": sh.get("until")})
        else:
            im, d = new(); item(d, it, y, s)
            out.append({"kind": "all", "im": place(im), "item": i, "cue": it.get("cue")})
        y += item(ImageDraw.Draw(Image.new("RGBA", (W, 4))), it, 0, s) + gap
    return out

def timeline(scene, entries, dur):
    """प्रत्येक layer कधी दिसावा / जावा: narration मधील cue शब्दांवरून."""
    prep = shorts.tts_prep
    narr = prep(scene["narration"])
    def at(cue):
        if not cue: return None
        p = narr.find(prep(cue))
        return None if p < 0 else 0.2 + (dur-0.9) * (p / max(1, len(narr))) * 0.92
    last, prev, finals = 0.2, 0.2, {}
    for e in entries:
        if e["kind"] == "head": e["start"], e["end"] = 0.0, None; continue
        if e.get("with_prev"): t = prev + 0.15
        else:
            c = at(e.get("cue"))
            t = c if c is not None else last + 0.35
            t = max(t, last + (0.25 if e["kind"] == "shape" else 0.4))
            last = prev = t
        e["start"] = min(t, dur - 0.7); e["end"] = None
        if e["kind"] == "final": finals[e["item"]] = e["start"]
    for e in entries:
        if e["kind"] == "value" and e["item"] in finals: e["end"] = finals[e["item"]]
        u = at(e.get("until"))
        if u is not None and u > e.get("start", 0): e["end"] = u
    return entries

def fade(base, layer, p):
    if p >= 1: base.alpha_composite(layer)
    elif p > 0:
        part = layer.copy()
        part.putalpha(part.getchannel("A").point(lambda a: int(a*p)))
        base.alpha_composite(part, (0, int(18*(1-p))))

def caption(im, s):
    d = ImageDraw.Draw(im)
    f = font(40)
    on, rows, cur, width = False, [], [], 0
    for w in str(s).split():
        if w.startswith("*"): on = True
        clean = w.replace("*", ""); n = f.getlength(clean + " ")
        if cur and width + n > 520: rows.append((cur, width)); cur, width = [], 0
        cur.append((clean, on, n)); width += n
        if w.endswith("*"): on = False
    rows.append((cur, width))
    for j, (row, width) in enumerate(rows[:2]):
        x = CAPX - width/2
        for word, hi, n in row:
            d.text((x, 915 + j*54), word, font=f, fill=(AMB if hi else WHITE) + (255,), anchor="lm")
            x += n
    text(d, CAPX, 110, "Marathi Exam PYQ", 22, MINT)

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
    caption(im, scene["caption"])
    return im.convert("RGB")

# ---------- QA ----------
def jpeg(im):
    b = io.BytesIO(); im.resize((360, 640)).save(b, "JPEG", quality=82)
    return {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b.getvalue()).decode()}}

QA_PROMPT = """You are a strict maths teacher reviewing a Marathi maths YouTube Short before it is published.
You see the final frame of each scene and its narration. Check:
1. Every number, step and answer is mathematically correct and the narration matches the screen.
2. The screen is readable on a phone: no overlapping or cut-off text, no tiny text, no cards whose label and
   value are mixed up, no meaningless boxes, drawings look like what they claim to be.
3. All digits are 0-9 (no Marathi digits).
4. A beginner could learn the method from it.
Ignore small aesthetic details. Return JSON: {"ok": true|false, "problems": ["scene N: concrete problem"]}"""

def qa(spec, bg):
    parts = []
    for i, sc in enumerate(spec["scenes"], 1):
        parts += [{"text": f"Scene {i} narration: {sc['narration']}"}, jpeg(final_frame(sc, bg))]
    return ask(parts + [{"text": QA_PROMPT}])

def quality_gate(spec, bg):
    problems = []
    for attempt in range(3):
        v = qa(spec, bg)
        if v.get("ok"): return spec
        problems = v.get("problems") or ["unspecified"]
        print("  QA samasya:", problems[:4])
        if attempt == 2: break
        spec = ask([{"text": "Fix ALL these problems in this lesson spec and return the full corrected spec JSON "
                     "in the same schema (keep topic, language, style).\nPROBLEMS: " + json.dumps(problems, ensure_ascii=False)
                     + "\nSPEC: " + json.dumps(spec, ensure_ascii=False) + "\n" + SCHEMA}])
        validate(spec)
    raise AssertionError("QA pass zala nahi: " + "; ".join(map(str, problems[:3])))

# ---------- awaaz ----------
def tempo_for(voice):
    w = (voice or {}).get("wps")
    if w: return round(min(1.3, max(1.0, 1.12 * float(w) / 2.8)), 2)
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
    print(f"  awaaz: tempo {shorts.GEMINI_TEMPO}, energy {voice.get('energy')}")
    segs = [{"text": shorts.end_dot(shorts.tts_prep(s["narration"]))} for s in scenes]
    slices, how = shorts.make_voice(segs, cfg, "tmp")
    bg, pcm, rate = background(), array("h"), shorts.RATE
    p = subprocess.Popen(["ffmpeg","-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}",
        "-r",str(FPS),"-i","-","-c:v","libx264","-preset","veryfast","-crf","21","-pix_fmt","yuv420p",
        "tmp/silent.mp4"], stdin=subprocess.PIPE)
    for scene, vo in zip(scenes, slices):
        v = array("h"); v.frombytes(vo)
        frames = math.ceil((len(v)/rate + 0.7) * FPS)
        dur = frames / FPS
        es = timeline(scene, layers(scene), dur)
        base = bg.copy(); caption(base, scene["caption"])
        acc, acc_key = base, None
        for i in range(frames):
            t = i / FPS
            done = [e for e in es if t >= e["start"] + 0.3 and (e["end"] is None or t < e["end"])]
            k = tuple(id(e) for e in done)
            if k != acc_key:
                acc = base.copy()
                for e in done: acc.alpha_composite(e["im"])
                acc_key = k
            im = acc.copy()
            for e in es:
                if e["start"] <= t < e["start"] + 0.3 and (e["end"] is None or t < e["end"]):
                    fade(im, e["im"], (t - e["start"]) / 0.3)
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
    spec = ask([{"file_data": {"mime_type": "video/mp4", "file_uri": gemini_file(path)}}, {"text": VIDEO_PROMPT}])
    words = len(str(spec.pop("spoken_transcript", "")).split())
    validate(spec)
    dur = shorts.duration(path)
    spec["voice"] = {"energy": spec.get("energy", "friendly"),
                     "wps": round(words / max(8.0, dur - 4), 2) if words > 20 else None}
    return quality_gate(spec, bg)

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
            return quality_gate(spec, bg), {"source": "book", "key": k, "topic": topic}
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
