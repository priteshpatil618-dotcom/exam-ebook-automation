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

SCHEMA = """Return ONLY JSON:
{"maths": true, "title": "Marathi topic title, max 40 chars",
 "scenes": [{"heading": "max 24 chars", "narration": "simple spoken Marathi", "caption": "max 45 chars",
             "items": [ ITEM, ... ]}],
 "checks": [["12*18/(18-12)", 36]],
 "answer_option": 0}
ITEM is one of:
 {"kind":"card","label":"..","value":"..","highlight":false}
 {"kind":"line","text":"max 30 chars","color":"white|mint|amber"}
 {"kind":"frac","top":"12 × 18","bottom":"18 − 12","result_top":"216","result_bottom":"6"}
 {"kind":"bars","bars":[{"label":"..","value":12,"text":".."}]}
 {"kind":"table","rows":[["1³","1"]]}   (max 9 rows)
 {"kind":"grid","total":30,"parts":[2,1]}   (total up to 60)
 {"kind":"answer","text":".."}
 {"kind":"comment","text":".."}
Rules: 4 to 7 scenes, at most 5 items per scene, total narration 110 to 170 words. Do NOT add an outro
or subscribe scene. "checks" must hold arithmetic expressions (numbers and + - * / ** ( ) only) with
their value, covering every answer shown. All text in Marathi, digits 0-9."""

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

def validate(spec):
    assert spec.get("maths") is True, "maths lesson nahi"
    assert 3 <= len(spec["scenes"]) <= 8 and spec["title"], "scenes chukiche"
    assert spec.get("checks"), "hisab tapasta yet nahi"
    for expr, val in spec["checks"]:
        got = calc(ast.parse(str(expr), mode="eval").body)
        assert abs(got - float(val)) < 1e-6, f"chukicha hisab: {expr} != {val}"
    for s in spec["scenes"]:
        assert s["narration"].strip() and s["caption"] and len(s["items"]) <= 6, "scene apurna"

# ---------- चित्र ----------
def find(name):
    g = glob.glob("/usr/share/fonts/**/" + name, recursive=True)
    if not g: sys.exit("font nahi mila: " + name)
    return g[0]

def font(size):
    return ImageFont.truetype(find("FreeSansBold.ttf"), int(size), layout_engine=ImageFont.Layout.RAQM)

def text(d, x, y, s, size, color, maxw=600):
    s = str(s)
    w = font(size).getlength(s)
    if w > maxw: size = max(10, size * maxw / w)
    d.text((x, y), s, font=font(size), fill=color + (255,), anchor="mm")

def box(d, x0, y0, x1, y1, color, r=18):
    d.rounded_rectangle([x0, y0, x1, y1], r, fill=color + (40,), outline=color + (230,), width=3)

def item(d, it, y):
    """y पासून item काढतो आणि त्याची उंची परत करतो."""
    k = it["kind"]
    if k == "card":
        c = AMB if it.get("highlight") else MINT
        box(d, 70, y, 630, y+100, c)
        d.ellipse([112, y+24, 138, y+50], outline=c+(255,), width=4)
        d.arc([100, y+54, 150, y+106], 180, 360, fill=c+(255,), width=4)
        text(d, 310, y+50, it["label"], 34, WHITE, 290)
        text(d, 540, y+50, it["value"], 42, c, 160)
        return 118
    if k == "line":
        text(d, 350, y+32, it["text"], 40, COL.get(it.get("color"), WHITE))
        return 72
    if k == "frac":
        for x, a, b in ((220, it["top"], it["bottom"]), (520, it.get("result_top"), it.get("result_bottom"))):
            if a is None or b is None: continue
            text(d, x, y+35, a, 54, WHITE, 260 if x < 300 else 170)
            d.line([(x-110 if x < 300 else x-80, y+78), (x+110 if x < 300 else x+80, y+78)], fill=WHITE+(255,), width=5)
            text(d, x, y+122, b, 54, AMB, 260 if x < 300 else 170)
        if it.get("result_top") is not None: text(d, 385, y+78, "=", 54, DIM)
        return 175
    if k == "bars":
        bars = it["bars"][:4]
        top = max(float(b["value"]) for b in bars) or 1
        for i, b in enumerate(bars):
            yy = y + i*88
            text(d, 115, yy+34, b["label"], 24, DIM, 130)
            x1 = 200 + max(110, 430*float(b["value"])/top)
            box(d, 200, yy, x1, yy+68, MINT, 10)
            text(d, (200+x1)/2, yy+34, b["text"], 30, WHITE, x1-210)
        return len(bars)*88 + 12
    if k == "table":
        rows = it["rows"][:9]
        for i, (a, b) in enumerate(rows):
            text(d, 240, y+30+i*58, a, 40, MINT, 200)
            text(d, 350, y+30+i*58, "=", 36, DIM)
            text(d, 470, y+30+i*58, b, 40, WHITE, 200)
        return len(rows)*58 + 16
    if k == "grid":
        total = max(1, min(60, int(it["total"])))
        parts = [int(p) for p in it.get("parts") or [total]]
        cols, per = min(10, total), max(1, sum(parts))
        owner = [MINT if i % per < parts[0] else AMB for i in range(total)]
        for i, c in enumerate(owner):
            x, yy = 350 - cols*26 + (i % cols)*52, y + (i//cols)*52
            d.rounded_rectangle([x, yy, x+44, yy+44], 7, fill=c+(255,))
        return math.ceil(total/cols)*52 + 16
    if k == "answer":
        box(d, 110, y, 590, y+104, AMB)
        text(d, 350, y+52, it["text"], 52, AMB, 450)
        return 124
    if k == "comment":
        d.rounded_rectangle([150, y, 550, y+84], 22, fill=AMB+(255,))
        d.polygon([(220, y+83), (260, y+83), (215, y+112)], fill=AMB+(255,))
        text(d, 350, y+42, it["text"], 36, INK, 370)
        return 128
    return 0

def background():
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).ellipse([60, 180, 660, 820], fill=110)
    return Image.composite(Image.new("RGB", (W, H), (16,44,52)), Image.new("RGB", (W, H), INK),
                           m.filter(ImageFilter.GaussianBlur(150))).convert("RGBA")

def layers(scene):
    """heading + प्रत्येक item चा वेगळा layer (एकामागून एक दिसण्यासाठी)."""
    head = Image.new("RGBA", (W, 2000))
    d = ImageDraw.Draw(head)
    text(d, 350, 160, scene.get("heading", ""), 46, AMB)
    out, y = [head], 230
    for it in scene["items"]:
        im = Image.new("RGBA", (W, 2000))
        y += item(ImageDraw.Draw(im), it, y)
        out.append(im)
    if y > 930:                                   # जास्त उंच असेल तर लहान करा
        k = 930 / y
        for i, im in enumerate(out):
            small = im.resize((int(W*k), int(2000*k)))
            out[i] = Image.new("RGBA", (W, 2000))
            out[i].paste(small, (int(350*(1-k)), 0))
    return [im.crop((0, 0, W, H)) for im in out]

def fade(base, layer, p):
    if p >= 1: base.alpha_composite(layer)
    elif p > 0:
        part = layer.copy()
        part.putalpha(part.getchannel("A").point(lambda a: int(a*p)))
        base.alpha_composite(part, (0, int(24*(1-p))))

def caption(im, s):
    d = ImageDraw.Draw(im)
    rows, cur = [], ""
    for w in str(s).split():
        if cur and font(34).getlength(cur + " " + w) > 560:
            rows.append(cur); cur = w
        else: cur = (cur + " " + w).strip()
    for i, row in enumerate(rows + [cur]):
        text(d, 345, 990 + i*48, row, 34, WHITE)
    text(d, 535, 60, "Marathi Exam PYQ", 24, MINT)

OUTRO = {"heading": "आणखी ट्रिक्स हव्यात?", "caption": "चॅनेल सबस्क्राईब करा",
         "narration": "अशाच ट्रिक्ससाठी चॅनेल सबस्क्राईब करा आणि व्हिडिओ सेव्ह करा.",
         "items": [{"kind": "answer", "text": "Link in Bio"}, {"kind": "line", "text": "Marathi Exam PYQ", "color": "mint"},
                   {"kind": "comment", "text": "Subscribe"}]}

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
        ls = layers(scene)
        step = frames/FPS*0.75 / max(1, len(ls)-1)
        base = bg.copy(); caption(base, scene["caption"])
        for i in range(frames):
            im = base.copy()
            for n, layer in enumerate(ls):
                fade(im, layer, (i/FPS - (n-1)*step - 0.1)/0.35 if n else 1)
            p.stdin.write(im.convert("RGB").tobytes())
        pcm += v + array("h", [0]) * max(0, int(frames/FPS*rate) - len(v))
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
