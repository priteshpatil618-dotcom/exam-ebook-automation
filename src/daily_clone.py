"""रोज एक video: आधी Release मधील video चा नवीन version, संपल्यावर mathreason पुस्तकातील प्रश्न."""
import ast, glob, hashlib, json, math, operator, os, subprocess, sys, time, wave
from array import array
import requests
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import shorts

W, H, FPS = 720, 1280, 30
INK, DIM, MINT, AMB, WHITE = (10,14,24), (120,132,150), (74,222,200), (255,166,61), (248,250,252)
COL = {"white": WHITE, "mint": MINT, "amber": AMB}
TAG, SLOT_IST = "source-videos", "12:30"
LOG, FAILED, STYLE_FILE = "data/clone_log.json", "data/clone_failed.json", "data/clone_style.json"
BOOK = "data/book_mathreason.json"
MODELS = ["gemini-3-flash-preview", "gemini-2.5-flash", "gemini-3.1-flash-lite"]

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

def ask(parts):
    err = ""
    for model in MODELS:
        r = requests.post(f"{shorts.GEMINI_API}/models/{model}:generateContent", headers=key(), timeout=600,
            json={"contents": [{"parts": parts}],
                  "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3}})
        if r.status_code == 200:
            return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
        err = f"{model}: {r.status_code} {r.text[:200]}"
        print(" ", err)
    raise ConnectionError(err)

EXAMPLE_SCENES = [
 {"heading": "उदाहरण १", "style": "pill",
  "narration": "आधी हे बघा. A आणि B मिळून काम १० दिवसांत करतात. B एकटा १५ दिवसांत. तर A एकटा किती दिवसांत? वर गुणाकार, खाली फरक. उत्तर तीस दिवस!",
  "caption": "वर *गुणाकार,* खाली *फरक*",
  "items": [
   {"kind": "card", "label": "A + B", "value": "10 दिवस", "both": True, "cue": "A आणि B मिळून"},
   {"kind": "card", "label": "B एकटा", "value": "15 दिवस", "cue": "B एकटा"},
   {"kind": "card", "label": "A एकटा", "value": "? दिवस", "final": "30 दिवस", "highlight": True, "cue": "तर A एकटा", "final_cue": "उत्तर"},
   {"kind": "bars", "bars": [{"label": "दोघे", "value": 10, "text": "10 दिवस", "extra": {"value": 5, "text": "5 फरक"}}, {"label": "B", "value": 15, "text": "15 दिवस"}], "cue": "वर गुणाकार"},
   {"kind": "frac", "top": "10 × 15", "bottom": "15 − 10", "result_top": "150", "result_bottom": "5", "cue": "खाली फरक"}]},
 {"heading": "का बरं?", "style": "big",
  "narration": "समजा काम तीस भाग आहे. दोघे रोज तीन भाग करतात, B रोज दोन भाग. म्हणजे A रोज एक भाग. म्हणून तीस दिवस.",
  "caption": "का *बरं?* रोजचा *वाटा* काढा",
  "items": [
   {"kind": "line", "text": "काम = 30 भाग", "color": "white", "cue": "समजा काम"},
   {"kind": "grid", "columns": 10, "rows": [{"count": 2, "color": "mint"}, {"count": 1, "color": "amber"}], "cue": "दोघे रोज"},
   {"kind": "line", "text": "दोघे 3 − B 2 = A 1 भाग", "color": "amber", "cue": "म्हणजे A रोज"}]}]
SCHEMA = """Return ONLY JSON:
{"maths": true, "title": "Marathi topic title, max 40 chars",
 "scenes": [{"heading": "max 22 chars", "style": "pill|big", "narration": "simple spoken Marathi",
             "caption": "max 40 chars, wrap 1-2 key words in *stars*", "items": [ITEM, ...]}],
 "checks": [["12*18/(18-12)", 36]], "answer_option": 0}
ITEM kinds (every item needs "cue" = an exact 2-5 word phrase copied from the scene narration, spoken
at the moment the item should appear):
 {"kind":"card","label":"..","value":"..","both":false,"highlight":false,"final":"optional answer text","final_cue":"phrase"}
 {"kind":"line","text":"max 30 chars","color":"white|mint|amber"}
 {"kind":"frac","top":"12 × 18","bottom":"18 − 12","result_top":"216","result_bottom":"6"}
 {"kind":"bars","bars":[{"label":"..","value":12,"text":"..","extra":{"value":6,"text":"6 फरक"}}]}
 {"kind":"table","rows":[["1³","1"]]}   (max 9 rows)
 {"kind":"grid","columns":10,"rows":[{"count":2,"color":"mint"},{"count":1,"color":"amber"}]}  (columns*rows <= 60)
 {"kind":"answer","text":".."}   {"kind":"comment","text":".."}   {"kind":"badge","text":".."}
Scene order to follow: 1) hook with cards (last card has "?" and highlight) 2) two or three worked examples,
each with cards, bars when it helps, frac, and the answer revealed inside the "?" card via "final"
3) a "why it works" scene with a grid 4) viewer's turn: cards, empty "?" card, then comment item.
4 to 7 scenes, at most 6 items per scene, 110-170 narration words in total. No outro/subscribe scene.
"checks": arithmetic expressions (numbers and + - * / ** ( ) only) with their values, covering every answer
shown. All visible text Marathi (digits 0-9, letters A/B allowed).
Style example of two scenes (copy the style, never the content):
""" + json.dumps(EXAMPLE_SCENES, ensure_ascii=False)

VIDEO_PROMPT = """Watch this maths short. Teach the SAME method with the same order of ideas (hook, examples,
why it works, viewer's turn), but write every sentence yourself in Marathi, choose completely NEW numbers,
and do not reuse the creator's names, brand, slogans or wording. Set "maths": false if this is not a maths
or reasoning-calculation lesson that you can verify with arithmetic.
""" + SCHEMA

def book_prompt(it):
    style = shorts.load(STYLE_FILE, None)
    return f"""Explain this exam question as a maths-trick short in Marathi.
Question: {it['q']}
Options: {it['options']}
Book answer: option {it['answer']}
Book explanation: {it.get('explanation', '')}
Solve it yourself first and put your option number in "answer_option". Set "maths": false if it cannot be
verified with arithmetic or needs a figure.
Follow the scene pattern of this earlier lesson (order and item kinds, not its content): {json.dumps(style, ensure_ascii=False)}
""" + SCHEMA

# ---------- तपासणी ----------
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Pow: operator.pow}

def calc(n):
    if isinstance(n, ast.Constant) and type(n.value) in (int, float): return n.value
    if isinstance(n, ast.BinOp) and type(n.op) in OPS:
        a, b = calc(n.left), calc(n.right)
        if isinstance(n.op, ast.Pow) and abs(b) > 10: raise ValueError("power motha")
        return OPS[type(n.op)](a, b)
    raise ValueError("expression chalnar nahi")

KINDS = {"card","line","frac","bars","table","grid","answer","comment","badge"}

def validate(spec):
    assert spec.get("maths") is True, "maths lesson nahi"
    assert 3 <= len(spec["scenes"]) <= 8 and spec["title"], "scenes chukiche"
    assert spec.get("checks"), "hisab tapasta yet nahi"
    for expr, val in spec["checks"]:
        got = calc(ast.parse(str(expr), mode="eval").body)
        assert abs(got - float(val)) < 1e-6, f"chukicha hisab: {expr} != {val}"
    for s in spec["scenes"]:
        assert s["narration"].strip() and s["caption"] and len(s["items"]) <= 7, "scene apurna"
        for it in s["items"]:
            assert it.get("kind") in KINDS, "ajnat item " + str(it.get("kind"))

# ---------- चित्र ----------
def find(name):
    g = glob.glob("/usr/share/fonts/**/" + name, recursive=True)
    if not g: sys.exit("font nahi mila: " + name)
    return g[0]

@__import__("functools").lru_cache(None)
def font(size):
    return ImageFont.truetype(find("FreeSansBold.ttf"), int(size), layout_engine=ImageFont.Layout.RAQM)

def text(d, x, y, s, size, color, maxw=640):
    s = str(s)
    w = font(size).getlength(s)
    if w > maxw: size = max(10, size * maxw / w)
    d.text((x, y), s, font=font(size), fill=color + (255,), anchor="mm")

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

def put(it, key, color, y, s, d, part):
    """card: part = base | value | final"""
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

def item(d, it, y, s, part="all"):
    """item काढतो आणि उंची परत करतो. part फक्त card साठी (base/value/final)."""
    k = it["kind"]
    if k == "card":
        c = AMB if it.get("highlight") else MINT
        if part in ("all", "base"): put(it, k, c, y, s, d, "base")
        if part in ("all", "value"): put(it, k, c, y, s, d, "value")
        if part == "final": put(it, k, c, y, s, d, "final")
        return 128*s + 18*s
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
            text(d, 98, yy+35*s, b["label"], 24*s, DIM, 90)
            x1 = 180 + 460*float(b["value"])/top
            box(d, 180, yy, x1, yy+70*s, MINT, 12)
            text(d, (180+x1)/2, yy+35*s, b["text"], 30*s, WHITE, max(40, x1-190))
            ex = b.get("extra")
            if ex:
                x2 = x1 + 460*float(ex["value"])/top
                box(d, x1+6, yy, x2, yy+70*s, AMB, 12, dash=True)
                text(d, (x1+x2)/2+3, yy+35*s, ex["text"], 24*s, AMB, max(40, x2-x1-10))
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
    return 0

def background():
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).ellipse([60, 180, 660, 820], fill=110)
    return Image.composite(Image.new("RGB", (W, H), (16, 44, 52)), Image.new("RGB", (W, H), INK),
                           m.filter(ImageFilter.GaussianBlur(150))).convert("RGBA")

TOP, BOTTOM = 175, 935

def measure(scene, s):
    d = ImageDraw.Draw(Image.new("RGBA", (W, 3000)))
    return sum(item(d, it, 0, s) for it in scene["items"])

def layers(scene):
    """[(layer_image, item_index, start_kind, end_with_next)] — heading: index -1"""
    style = scene.get("style") or ("big" if "?" in scene.get("heading", "") else "pill")
    head_h = 120
    avail = BOTTOM - TOP - head_h
    s = 1.0
    for cand in (1.25, 1.15, 1.05, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5):
        if measure(scene, cand) <= avail: s = cand; break
    else: s = 0.5
    gap = max(0, min(26, (avail - measure(scene, s)) / max(1, len(scene["items"]))))
    out = []
    hd = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(hd)
    if style == "pill":
        w = font(36).getlength(scene["heading"]) + 70
        box(d, 360-w/2, TOP-10, 360+w/2, TOP+54, MINT, 32)
        text(d, 360, TOP+22, scene["heading"], 34, MINT)
    else:
        text(d, 360, TOP+30, scene["heading"], 66, AMB)
    out.append(("head", -1, hd))
    y = TOP + head_h
    for i, it in enumerate(scene["items"]):
        parts = ("base", "value", "final") if it["kind"] == "card" and it.get("final") else \
                ("base", "value") if it["kind"] == "card" else ("all",)
        for p in parts:
            im = Image.new("RGBA", (W, H))
            item(ImageDraw.Draw(im), it, y, s, p)
            out.append((p, i, im))
        y += item(ImageDraw.Draw(Image.new("RGBA", (W, 3000))), it, 0, s) + gap
    return out

def cue_times(scene, dur):
    """प्रत्येक item कधी दिसावा: narration मधील cue शब्दांच्या स्थानावरून."""
    prep = lambda t: shorts.tts_prep(t)
    narr = prep(scene["narration"])
    n, times, last = len(scene["items"]), {}, 0.2
    def frac(cue):
        if not cue: return None
        p = narr.find(prep(cue))
        return None if p < 0 else p / max(1, len(narr))
    for i, it in enumerate(scene["items"]):
        f = frac(it.get("cue"))
        t = 0.2 + (dur-0.9) * (f if f is not None else i/max(1, n)) * 0.92
        last = max(last + 0.35, t)
        times[(i, "base")] = times[(i, "all")] = last
        times[(i, "value")] = last + 0.15
        ff = frac(it.get("final_cue"))
        times[(i, "final")] = max(last + 0.8, 0.2 + (dur-0.9) * (ff if ff is not None else 0.8) * 0.92)
    return times

def fade(base, layer, p):
    if p >= 1: base.alpha_composite(layer)
    elif p > 0:
        part = layer.copy()
        part.putalpha(part.getchannel("A").point(lambda a: int(a*p)))
        base.alpha_composite(part, (0, int(20*(1-p))))

def caption(im, s):
    d = ImageDraw.Draw(im)
    f = font(40)
    words, on, rows, cur, width = str(s).split(), False, [], [], 0
    for w in words:
        if w.startswith("*"): on = True
        clean, n = w.replace("*", ""), f.getlength(w.replace("*", "") + " ")
        if cur and width + n > 560: rows.append((cur, width)); cur, width = [], 0
        cur.append((clean, on, n)); width += n
        if w.endswith("*"): on = False
    rows.append((cur, width))
    for j, (row, width) in enumerate(rows):
        x = 345 - width/2
        for word, hi, n in row:
            d.text((x, 1010 + j*56), word, font=f, fill=(AMB if hi else WHITE) + (255,), anchor="lm")
            x += n
    text(d, 535, 60, "Marathi Exam PYQ", 24, MINT)

OUTRO = {"heading": "आणखी ट्रिक्स हव्यात?", "style": "big", "caption": "चॅनेल *सबस्क्राईब* करा",
         "narration": "अशाच ट्रिक्ससाठी चॅनेल सबस्क्राईब करा आणि व्हिडिओ सेव्ह करा.",
         "items": [{"kind": "answer", "text": "Link in Bio", "cue": "अशाच"},
                   {"kind": "line", "text": "सेव्ह करा • मित्राला पाठवा", "color": "amber", "cue": "सेव्ह"},
                   {"kind": "comment", "text": "Subscribe", "cue": "चॅनेल सबस्क्राईब"}]}

def build(spec, cfg, out):
    scenes = spec["scenes"] + [OUTRO]
    segs = [{"text": shorts.end_dot(shorts.tts_prep(s["narration"]))} for s in scenes]
    slices, how = shorts.make_voice(segs, cfg, "tmp")
    bg, pcm, rate = background(), array("h"), shorts.RATE
    p = subprocess.Popen(["ffmpeg","-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}",
        "-r",str(FPS),"-i","-","-c:v","libx264","-preset","veryfast","-crf","21","-pix_fmt","yuv420p",
        "tmp/silent.mp4"], stdin=subprocess.PIPE)
    for scene, voice in zip(scenes, slices):
        v = array("h"); v.frombytes(voice)
        frames = math.ceil((len(v)/rate + 0.7) * FPS)
        dur = frames / FPS
        ls, times = layers(scene), cue_times(scene, dur)
        base = bg.copy(); caption(base, scene["caption"])
        for i in range(frames):
            t, im = i / FPS, base.copy()
            for part, idx, layer in ls:
                if idx < 0: fade(im, layer, 1); continue
                st = times[(idx, part)]
                if part == "value" and scene["items"][idx].get("final") and t >= times[(idx, "final")]:
                    continue                                      # '?' ची जागा answer घेतो
                fade(im, layer, (t - st) / 0.35)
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
    print(f"  {k}: nahi jamle ({failed[k]}/3): {e}")

def next_lesson(log, failed):
    done = {e["key"] for e in log} | {e.get("sha") for e in log}
    for a in release_videos():
        k = a["name"]
        if k in done or failed.get(k, 0) >= 3: continue
        path = "tmp/source.mp4"
        with open(path, "wb") as f:
            f.write(gh(a["url"], accept="application/octet-stream").content)
        sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
        if sha in done:
            print(k, ": hi video aadhich zali aahe, skip"); continue
        print("Release video:", k)
        try:
            spec = ask([{"file_data": {"mime_type": "video/mp4", "file_uri": gemini_file(path)}},
                        {"text": VIDEO_PROMPT}])
            validate(spec)
            shorts.save(STYLE_FILE, [{"heading": s.get("heading"), "items": [i["kind"] for i in s["items"]]}
                                     for s in spec["scenes"]])
            return spec, {"source": "release", "key": k, "sha": sha}
        except ConnectionError:
            raise                                  # Gemini quota: उद्या हीच video पुन्हा
        except Exception as e:
            fail(failed, k, e)
    print("Release madhe navin video nahi, pustakatun prashna gheto")
    items = [it for ch in shorts.load(BOOK, {"chapters": []})["chapters"] for it in ch["items"]]
    tried = 0
    for it in items:
        k = "book:" + str(it["id"])
        if k in done or failed.get(k, 0) >= 1: continue
        try:
            spec = ask([{"text": book_prompt(it)}])
            validate(spec)
            assert spec.get("answer_option") == it["answer"], "uttar pustakashi julat nahi"
            return spec, {"source": "book", "key": k}
        except ConnectionError:
            raise
        except Exception as e:
            fail(failed, k, e)
        tried += 1
        if tried >= 8: break
    sys.exit("Aaj sathi yogya video/prashna milala nahi")

def main():
    log, failed = shorts.load(LOG, []), shorts.load(FAILED, {})
    date, dry = shorts.target_date(), os.environ.get("DRY_RUN") == "true"
    if not dry and any(e["date"] == date for e in log):
        print(date, "cha video aadhich upload zala aahe"); return
    os.makedirs("tmp", exist_ok=True); os.makedirs("out", exist_ok=True)
    spec, info = next_lesson(log, failed)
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
    print("upload ho gaya:", vid)

if __name__ == "__main__":
    main()
