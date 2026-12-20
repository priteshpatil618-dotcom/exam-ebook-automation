import asyncio, base64, datetime, functools, glob, hashlib, json, math, os, re
import shutil, subprocess, sys, time, traceback, wave
from array import array
from urllib.parse import urlparse
import requests
from PIL import Image, ImageDraw, ImageFont, features

W, H = 1080, 1920
XL, XR = 40, 900            # safe zone (daayein taraf YouTube ke buttons hote hain)
MID = (XL + XR) // 2
GAP = 16
MAXV = 49.0                 # video isse chhota rahegi (hard limit 50)
LETTERS = ["A", "B", "C", "D"]
SAY = ["ए", "बी", "सी", "डी"]

# ---- awaaz ki settings (BILKUL UNCHANGED) ----
EDGE_VOICE = "mr-IN-ManoharNeural"
EDGE_RATE = "+25%"
EDGE_PITCH = "-3Hz"
GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
GEMINI_VOICE = "Charon"
GEMINI_TEMPO = 1.12
GEMINI_API = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_TEXT_MODEL = "gemini-2.5-flash"
RATE = 24000
PAUSE_SEC = 0.25
END_PAD = 0.5
AUDIO_FX = ("volume=0.8,highpass=f=70,acompressor=threshold=0.089:ratio=3:attack=5:release=60,"
            "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000")
STYLE = ("You are a professional Marathi television news anchor delivering a quick bulletin. "
         "Everything below is written in simple, everyday Marathi, so read EVERY word with Marathi "
         "pronunciation and Marathi intonation. Never switch to Hindi and never use Hindi words or "
         "Hindi pronunciation. Use a confident, friendly, energetic tone and a brisk, fluent pace, "
         "like a prime-time news bulletin. Emphasise numbers, dates and key names slightly. Keep "
         "pauses short and natural: a very brief pause at commas and a short pause at full stops. "
         "Do not add or change anything:\n\n")

# ---- Dark Split-Screen Theme (Normal vs SSC Student) ----
BG = (11, 15, 26)
CARD = (20, 27, 45)
CARD_DIM = (15, 20, 34)
INK = (245, 248, 255)
MUT = (150, 162, 185)
CYAN = (34, 211, 238)
CYAN_BG = (14, 42, 56)
GOLD = (250, 204, 21)
GOLD_BG = (52, 42, 14)
LINE = (42, 54, 82)
WHITE = (255, 255, 255)
GRN = (34, 197, 94)

FACE = {}
WM = None

ONES = ["शून्य", "एक", "दोन", "तीन", "चार", "पाच", "सहा", "सात", "आठ", "नऊ",
        "दहा", "अकरा", "बारा", "तेरा", "चौदा", "पंधरा", "सोळा", "सतरा", "अठरा", "एकोणीस",
        "वीस", "एकवीस", "बावीस", "तेवीस", "चोवीस", "पंचवीस", "सव्वीस", "सत्तावीस", "अठ्ठावीस", "एकोणतीस",
        "तीस", "एकतीस", "बत्तीस", "तेहतीस", "चौतीस", "पस्तीस", "छत्तीस", "सदतीस", "अडतीस", "एकोणचाळीस",
        "चाळीस", "एक्केचाळीस", "बेचाळीस", "त्रेचाळीस", "चव्वेचाळीस", "पंचेचाळीस", "सेहेचाळीस", "सत्तेचाळीस",
        "अठ्ठेचाळीस", "एकोणपन्नास",
        "पन्नास", "एक्कावन्न", "बावन्न", "त्रेपन्न", "चौपन्न", "पंचावन्न", "छप्पन्न", "सत्तावन्न",
        "अठ्ठावन्न", "एकोणसाठ",
        "साठ", "एकसष्ट", "बासष्ट", "त्रेसष्ट", "चौसष्ट", "पासष्ठ", "सहासष्ठ", "सदुसष्ट", "अडुसष्ट", "एकोणसत्तर",
        "सत्तर", "एकाहत्तर", "बहात्तर", "त्र्याहत्तर", "चौऱ्याहत्तर", "पंच्याहत्तर", "शहात्तर", "सत्त्याहत्तर",
        "अठ्ठ्याहत्तर", "एकोणऐंशी",
        "ऐंशी", "एक्क्याऐंशी", "ब्याऐंशी", "त्र्याऐंशी", "चौऱ्याऐंशी", "पंच्याऐंशी", "शहाऐंशी", "सत्त्याऐंशी",
        "अठ्ठ्याऐंशी", "एकोणनव्वद",
        "नव्वद", "एक्क्याण्णव", "ब्याण्णव", "त्र्याण्णव", "चौऱ्याण्णव", "पंच्याण्णव", "शहाण्णव",
        "सत्त्याण्णव", "अठ्ठ्याण्णव", "नव्व्याण्णव"]
CAPS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                "ए बी सी डी ई एफ जी एच आय जे के एल एम एन ओ पी क्यू आर एस टी यू व्ही "
                "डब्ल्यू एक्स वाय झेड".split()))
ABBR = {"SSC": "एसएससी", "CHSL": "सीएचएसएल", "GK": "जीके", "GS": "जीएस", "PYQ": "पीवायक्यू",
        "ISRO": "इस्रो", "NATO": "नाटो", "UNESCO": "युनेस्को", "UNICEF": "युनिसेफ",
        "NASA": "नासा", "SAARC": "सार्क", "ASEAN": "आसियान", "OPEC": "ओपेक",
        "BRICS": "ब्रिक्स", "FIFA": "फिफा", "AIIMS": "एम्स"}


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(" ".join(cmd[:2]) + " fail: " + r.stderr[-500:])


def duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


# ---------- fonts (Marathi + English alag font) ----------
def find1(names):
    for n in names:
        g = glob.glob(f"/usr/share/fonts/**/{n}", recursive=True)
        if g:
            return g[0]
    return None


def load_faces():
    dev = sorted(glob.glob("/usr/share/fonts/**/NotoSansDevanagari*.ttf", recursive=True))
    dev = [f for f in dev if "UI" not in f] or dev
    if not dev:
        raise SystemExit("Devanagari font nahi mila")
    db = next((f for f in dev if "Bold" in f and "Semi" not in f and "Extra" not in f), dev[0])
    dr = next((f for f in dev if "Regular" in f), dev[0])
    lb = find1(["NotoSans-Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"])
    lr = find1(["NotoSans-Regular.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"])
    if not lb or not lr:
        raise SystemExit("English font nahi mila")
    FACE["b"] = (db, lb)
    FACE["r"] = (dr, lr)


@functools.lru_cache(maxsize=None)
def mf(path, size):
    return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)


def script(ch):
    o = ord(ch)
    return "D" if (0x0900 <= o <= 0x097F or o in (0x200C, 0x200D)) else "L"


def split_runs(text):
    runs, cur, cs = [], "", None
    for ch in text:
        s = (cs or "D") if ch == " " else script(ch)
        if cs is None:
            cs = s
        if s != cs:
            runs.append((cs, cur))
            cur, cs = "", s
        cur += ch
    if cur:
        runs.append((cs, cur))
    return runs


def fnt(face, size, s):
    return mf(FACE[face][0 if s == "D" else 1], size)


def tlen(text, face, size):
    return sum(fnt(face, size, s).getlength(t) for s, t in split_runs(text))


def dtext(d, x, base, text, face, size, fill):
    for s, t in split_runs(text):
        f = fnt(face, size, s)
        d.text((x, base), t, font=f, fill=fill, anchor="ls")
        x += f.getlength(t)


def mid_base(cy, size):
    return int(cy + size * 0.34)


def line_base(top, lh, size):
    return int(top + lh / 2 + size * 0.34)


def ctext(d, text, face, size, cy, fill, x0=XL, x1=XR):
    w = tlen(text, face, size)
    dtext(d, x0 + (x1 - x0 - w) / 2, mid_base(cy, size), text, face, size, fill)


def cfit(d, text, face, sizes, cy, fill, x0=XL, x1=XR, pad=20):
    maxw = (x1 - x0) - 2 * pad
    sz = sizes[-1]
    for sz in sizes:
        if tlen(text, face, sz) <= maxw:
            break
    ctext(d, text, face, sz, cy, fill, x0, x1)


def wrap(text, face, size, maxw):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for w in para.split():
            t = (cur + " " + w).strip()
            if tlen(t, face, size) <= maxw:
                cur = t
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    return lines


def watermark():
    global WM
    if WM is None:
        layer = Image.new("RGBA", (420, 80), (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((0, 10), "Marathi Exam PYQ",
                                   font=mf(FACE["b"][1], 34), fill=(255, 255, 255, 16))
        layer = layer.rotate(24, expand=True, resample=Image.BICUBIC)
        wm = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        row = 0
        for y in range(-100, H, 360):
            for x in range(-120, W, 450):
                wm.paste(layer, (x + (row % 2) * 220, y), layer)
            row += 1
        WM = wm
    return WM


def finish(im):
    return Image.alpha_composite(im.convert("RGBA"), watermark()).convert("RGB")


# ---------- Gemini se Dual-Method (Normal vs SSC Student) Script ----------
def generate_compare_data(it, is_math):
    key = os.environ.get("GEMINI_API_KEY")
    q = it["q"]
    opts = it["options"]
    ans_txt = opts[it["answer"] - 1]
    exp = (it.get("explanation") or "").strip()

    fallback = {
        "title": q[:42] + ("..." if len(q) > 42 else ""),
        "normal_steps": [
            "पर्याय तपासून पहा" if not is_math else "सामान्य लांब पद्धत",
            f"अंदाज लावणे / रट्टा",
            exp[:36] if exp else ans_txt
        ],
        "shortcut_steps": [
            "मुख्य कीवर्ड शोधा" if not is_math else "स्मार्ट शॉर्टकट ट्रिक",
            f"योग्य उत्तर: {ans_txt}",
            exp[:36] if exp else "वेळ वाचतो!"
        ],
        "answer": ans_txt,
        "cta_q": "अशीच पुढची ट्रिक हवी का?",
        "hook_vo": "Normal student आणि SSC student मधला फरक बघा!",
        "normal_vo": f"Normal student लांब पद्धतीने किंवा रट्टा मारून वेळ घालवतो. उत्तर {ans_txt} येतं, पण वेळ जातो.",
        "shortcut_vo": f"SSC student स्मार्ट ट्रिकने लगेच ओळखतो. {exp or ans_txt}. बरोबर उत्तर {ans_txt}.",
        "outro_vo": "संपूर्ण 1000 प्रश्न मोफत वाचण्यासाठी चॅनेल प्रोफाईलमधील लिंकवर क्लिक करा. आणि सेव्ह करायला विसरू नका!"
    }
    if not key:
        return fallback

    mode = "MATH/REASONING calculation" if is_math else "GK/GS factual memory"
    prompt = f"""You are a Marathi SSC exam Shorts script writer.
Convert this question into a "Normal student vs SSC student" split-screen comparison JSON in simple Marathi.
Type: {mode}
Question: {q}
Options: {opts}
Correct Answer: {ans_txt}
Explanation: {exp}

Return ONLY valid JSON with these exact keys (no markdown fences):
{{
  "title": "Short crisp title/question for top of screen (max 38 chars)",
  "normal_steps": ["step 1 (max 28 chars)", "step 2 (max 28 chars)", "step 3 (max 28 chars)"],
  "shortcut_steps": ["trick step 1 (max 28 chars)", "trick step 2 (max 28 chars)", "trick step 3 (max 28 chars)"],
  "answer": "{ans_txt}",
  "cta_q": "A short practice question for viewer comments (max 40 chars)",
  "hook_vo": "Short punchy Marathi hook comparing Normal vs SSC student (1 line)",
  "normal_vo": "Short Marathi voiceover explaining Normal student's slow/long/ratta way (2 short lines)",
  "shortcut_vo": "Short Marathi voiceover explaining SSC student's fast smart trick and final answer (2 short lines)",
  "outro_vo": "Short Marathi CTA asking viewer to comment the cta_q answer, save video, and check link in bio"
}}
Rules: Never mention 'SSC CHSL', always say 'SSC student'."""

    try:
        r = requests.post(
            f"{GEMINI_API}/models/{GEMINI_TEXT_MODEL}:generateContent",
            headers={"x-goog-api-key": key},
            json={"contents": [{"parts": [{"text": prompt}]}],
                  "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4}},
            timeout=60)
        if r.status_code == 200:
            raw = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            data = json.loads(raw)
            if all(k in data for k in ("title", "normal_steps", "shortcut_steps", "hook_vo", "normal_vo", "shortcut_vo", "outro_vo")):
                return data
    except Exception as e:
        print("  Gemini compare JSON fallback:", type(e).__name__, str(e)[:120])
    return fallback


# ---------- Drawing (Dark Split-Screen: Normal vs SSC Student) ----------
def top_bar(d, cfg, tag):
    d.rounded_rectangle([XL, 130, XR, 210], radius=32, fill=CARD, outline=LINE, width=2)
    d.rounded_rectangle([XL + 16, 146, XL + 64, 194], radius=14, fill=GOLD)
    ctext(d, "म", "b", 30, 170, BG, XL + 16, XL + 64)
    dtext(d, XL + 82, mid_base(170, 30), cfg.get("channel_name", "Marathi Exam PYQ"), "b", 30, INK)
    w = tlen(tag, "b", 26)
    dtext(d, XR - 24 - w, mid_base(170, 26), tag, "b", 26, CYAN)


def split_headers(d, y, left_active=True, right_active=True):
    lw = (XR - XL - GAP) // 2
    lbox = [XL, y, XL + lw, y + 76]
    rbox = [XL + lw + GAP, y, XR, y + 76]

    d.rounded_rectangle(lbox, radius=24, fill=CYAN_BG if left_active else CARD_DIM,
                        outline=CYAN if left_active else LINE, width=3 if left_active else 2)
    ctext(d, "Normal", "b", 38, y + 38, CYAN if left_active else MUT, lbox[0], lbox[2])

    d.rounded_rectangle(rbox, radius=24, fill=GOLD_BG if right_active else CARD_DIM,
                        outline=GOLD if right_active else LINE, width=3 if right_active else 2)
    ctext(d, "SSC Student", "b", 36, y + 38, GOLD if right_active else MUT, rbox[0], rbox[2])

    # center VS badge
    cx, cy = XL + lw + GAP // 2, y + 38
    d.ellipse([cx - 28, cy - 28, cx + 28, cy + 28], fill=BG, outline=LINE, width=3)
    ctext(d, "VS", "b", 22, cy, WHITE, cx - 28, cx + 28)
    return lbox, rbox


def draw_steps(d, x0, y0, x1, y1, steps, active, color, bg_fill, ans_text=None):
    d.rounded_rectangle([x0, y0, x1, y1], radius=28,
                        fill=bg_fill if active else CARD_DIM,
                        outline=color if active else LINE, width=3 if active else 2)
    maxw = (x1 - x0) - 40
    cy = y0 + 56
    for i, st in enumerate(steps[:4]):
        lines = wrap(str(st), "b" if i == len(steps) - 1 else "r", 32, maxw)
        lh = 46
        box_h = max(68, len(lines) * lh + 26)
        if cy + box_h > y1 - 120:
            break
        d.rounded_rectangle([x0 + 18, cy, x1 - 18, cy + box_h], radius=18,
                            fill=(12, 18, 30) if active else CARD_DIM,
                            outline=LINE if not active else color, width=1)
        ty = cy + box_h / 2 - (len(lines) * lh) / 2
        for j, ln in enumerate(lines):
            ctext(d, ln, "b" if i == len(steps) - 1 else "r", 30, ty + j * lh + lh / 2,
                  INK if active else MUT, x0 + 22, x1 - 22)
        cy += box_h + 22

    if ans_text and active:
        by = y1 - 102
        d.rounded_rectangle([x0 + 20, by, x1 - 20, by + 80], radius=22,
                            fill=color)
        cfit(d, str(ans_text), "b", [38, 34, 30, 26], by + 40, BG, x0 + 24, x1 - 24, pad=10)


def bottom_brand(d, host):
    d.rounded_rectangle([XL, 1380, XR, 1468], radius=34, fill=CARD, outline=GOLD, width=2)
    ctext(d, "संपूर्ण 1000 प्रश्न मोफत वाचा · Link in Bio", "b", 30, 1412, GOLD)
    ctext(d, host, "r", 24, 1446, MUT)


def render_frame(data, cfg, host, phase, tag):
    """phase: 'hook' | 'normal' | 'shortcut' | 'outro'"""
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    top_bar(d, cfg, tag)

    if phase == "outro":
        d.rounded_rectangle([XL, 310, XR, 720], radius=40, fill=CARD, outline=CYAN, width=4)
        ctext(d, "आता तुमची पाळी!", "b", 54, 410, CYAN)
        lines = wrap(data.get("cta_q", "पुढचा प्रश्न कमेंट करा!"), "b", 48, XR - XL - 80)
        ty = 540 - (len(lines) * 62) / 2
        for j, ln in enumerate(lines):
            ctext(d, ln, "b", 48, ty + j * 62 + 31, WHITE)

        d.rounded_rectangle([XL, 760, XR, 1180], radius=40, fill=GOLD_BG, outline=GOLD, width=4)
        ctext(d, "SSC ची तयारी करत आहात?", "b", 48, 860, GOLD)
        ctext(d, "उत्तर कमेंट करा  ·  व्हिडिओ सेव्ह करा", "b", 34, 960, WHITE)
        d.rounded_rectangle([XL + 60, 1020, XR - 60, 1110], radius=35, fill=GOLD)
        ctext(d, "Link in Bio · मोफत 1000 PYQ", "b", 36, 1065, BG)
        bottom_brand(d, host)
        return finish(im)

    # Top Question Title
    tlines = wrap(data["title"], "b", 52, XR - XL - 60)
    th = max(130, len(tlines) * 68 + 44)
    d.rounded_rectangle([XL, 240, XR, 240 + th], radius=32, fill=CARD, outline=LINE, width=2)
    ty = 240 + th / 2 - (len(tlines) * 68) / 2
    for j, ln in enumerate(tlines):
        ctext(d, ln, "b", 50, ty + j * 68 + 34, WHITE)

    hy = 240 + th + 28
    left_on = phase in ("hook", "normal")
    right_on = phase in ("hook", "shortcut")
    lbox, rbox = split_headers(d, hy, left_on, right_on)

    cy0, cy1 = hy + 98, 1340
    if phase == "hook":
        draw_steps(d, lbox[0], cy0, lbox[2], cy1, ["लांब पद्धत...", "वेळ जातो..."], True, CYAN, CYAN_BG)
        draw_steps(d, rbox[0], cy0, rbox[2], cy1, ["स्मार्ट ट्रिक...", "फक्त काही सेकंद!"], True, GOLD, GOLD_BG)
    elif phase == "normal":
        draw_steps(d, lbox[0], cy0, lbox[2], cy1, data["normal_steps"], True, CYAN, CYAN_BG, data.get("answer"))
        draw_steps(d, rbox[0], cy0, rbox[2], cy1, ["..."], False, GOLD, CARD_DIM)
    elif phase == "shortcut":
        draw_steps(d, lbox[0], cy0, lbox[2], cy1, data["normal_steps"], False, CYAN, CARD_DIM)
        draw_steps(d, rbox[0], cy0, rbox[2], cy1, data["shortcut_steps"], True, GOLD, GOLD_BG, data.get("answer"))

    bottom_brand(d, host)
    return finish(im)


# ---------- text saaf karna (awaaz ke liye - UNCHANGED) ----------
def nwords(n):
    if len(ONES) != 100:
        return str(n)
    if n < 100:
        return ONES[n]
    if n < 1000:
        h, r = divmod(n, 100)
        if h == 1:
            return "शंभर" if r == 0 else "एकशे " + ONES[r]
        return ONES[h] + "शे" + (" " + ONES[r] if r else "")
    if n < 10000 and 1100 <= n <= 1999:
        h, r = divmod(n, 100)
        return ONES[h] + "शे" + (" " + ONES[r] if r else "")
    if n < 100000:
        t, r = divmod(n, 1000)
        return ONES[t] + " हजार" + (" " + nwords(r) if r else "")
    return " ".join(ONES[int(c)] for c in str(n))


def _num(m):
    s = m.group(0).replace(",", "")
    if "." in s:
        a, b = s.split(".", 1)
        return nwords(int(a)) + " पूर्णांक " + " ".join(ONES[int(c)] for c in b)
    return nwords(int(s))


def tts_prep(t):
    t = t.replace("\n", ". ")
    t = re.sub(r"[_\.…]{2,}", " रिकामी जागा ", t)
    if len(ONES) == 100:
        t = re.sub(r"\d[\d,]*(?:\.\d+)?", lambda m: " " + _num(m) + " ", t)
    t = re.sub(r"\b[A-Z]{2,}\b",
               lambda m: ABBR.get(m.group(0)) or "".join(CAPS[c] for c in m.group(0)), t)
    t = re.sub(r"\b[A-Z]\b", lambda m: CAPS[m.group(0)], t)
    t = t.replace("%", " टक्के ")
    t = re.sub(r"[()\[\]{}\"“”‘’'*]", " ", t)
    t = re.sub(r"\s*[-–—/]\s*", ", ", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def end_dot(t, keep=".?!"):
    t = t.strip()
    return t if (t and t[-1] in keep) else t.rstrip(" ,;:") + "."


# ---------- awaaz (1 Gemini call - UNCHANGED) ----------
def silence(sec):
    return b"\x00\x00" * int(RATE * sec)


def clean_pcm(pcm, tempo):
    trim = "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05"
    af = f"atempo={tempo},{trim},areverse,{trim},areverse"
    return subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "1",
         "-i", "-", "-af", af, "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-"],
        input=pcm, capture_output=True, check=True).stdout


def atempo_pcm(pcm, f):
    return subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "1",
         "-i", "-", "-af", f"atempo={f:.4f}", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-"],
        input=pcm, capture_output=True, check=True).stdout


def gemini_pcm(text, key):
    prompt = STYLE + text
    for attempt in range(3):
        try:
            r = requests.post(
                f"{GEMINI_API}/models/{GEMINI_TTS_MODEL}:generateContent",
                headers={"x-goog-api-key": key},
                json={"contents": [{"parts": [{"text": prompt}]}],
                      "generationConfig": {
                          "responseModalities": ["AUDIO"],
                          "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {
                              "voiceName": GEMINI_VOICE}}}}},
                timeout=180)
            data = r.json()
            if "candidates" in data:
                p = data["candidates"][0]["content"]["parts"][0]
                blob = p.get("inlineData") or p.get("inline_data")
                raw = base64.b64decode(blob["data"])
                if raw[:4] == b"RIFF":
                    i = raw.find(b"data")
                    raw = raw[i + 8:] if i > 0 else raw[44:]
                return raw
            print("GEMINI TTS ERROR:", r.status_code, str(r.text)[:160])
            if r.status_code == 429:
                return None
        except Exception as e:
            print("GEMINI TTS RETRY", attempt + 1, type(e).__name__)
        time.sleep(5 * (attempt + 1))
    return None


def find_silences(pcm):
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-f", "s16le", "-ar", str(RATE), "-ac", "1",
         "-i", "-", "-af", "silencedetect=noise=-35dB:d=0.15", "-f", "null", "-"],
        input=pcm, capture_output=True)
    txt = r.stderr.decode("utf-8", "ignore")
    st = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", txt)]
    en = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+)", txt)]
    return list(zip(st, en))


def seg_weight(text):
    return len(text) + 6 * len(re.findall(r"[.?!]", text))


def cut_slices(pcm, segs):
    dur = len(pcm) / (2 * RATE)
    sil = find_silences(pcm)
    w = [seg_weight(s["text"]) for s in segs]
    cuts, snapped = [0.0], 0
    for k in range(len(segs) - 1):
        est = cuts[-1] + (dur - cuts[-1]) * w[k] / sum(w[k:])
        best, bs = None, 9e9
        for a, b in sil:
            mid = (a + b) / 2
            if abs(mid - est) > 1.5 or mid < cuts[-1] + 0.5 or mid > dur - 0.4:
                continue
            sc = abs(mid - est) - 1.2 * min(b - a, 0.7)
            if sc < bs:
                best, bs = mid, sc
        if best is not None:
            snapped += 1
            cuts.append(best)
        else:
            cuts.append(min(max(est, cuts[-1] + 0.5), dur - 0.4))
    cuts.append(dur)
    out = []
    for c0, c1 in zip(cuts, cuts[1:]):
        out.append(pcm[int(c0 * RATE) * 2:int(c1 * RATE) * 2])
    return out, snapped, dur


async def edge_save(text, path):
    import edge_tts
    await edge_tts.Communicate(text, EDGE_VOICE, rate=EDGE_RATE, pitch=EDGE_PITCH).save(path)


def mp3_to_pcm(path):
    return subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-i", path,
         "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-"],
        capture_output=True, check=True).stdout


def edge_slices(texts, tmp):
    out = []
    for t in texts:
        p = f"{tmp}/e.mp3"
        asyncio.run(edge_save(t, p))
        out.append(clean_pcm(mp3_to_pcm(p), 1.0) + silence(PAUSE_SEC))
    return out


def gtts_slices(texts, tmp):
    from gtts import gTTS
    out = []
    for t in texts:
        p = f"{tmp}/g.mp3"
        gTTS(text=t, lang="mr").save(p)
        out.append(clean_pcm(mp3_to_pcm(p), 1.12) + silence(PAUSE_SEC))
    return out


def make_voice(segs, cfg, tmp):
    texts = [s["text"] for s in segs]
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        raw = gemini_pcm(" ".join(texts), key)
        if raw:
            pcm = clean_pcm(raw, GEMINI_TEMPO)
            sl, snapped, dur = cut_slices(pcm, segs)
            chars = sum(len(t) for t in texts)
            print(f"  Voice: Gemini | audio {dur:.1f}s | {chars/dur:.1f} akshar/sec | "
                  f"pause par kate: {snapped}/{len(segs) - 1}")
            return sl, "gemini"
    print("  Gemini nahi chala, edge-tts try ho raha hai")
    try:
        sl = edge_slices(texts, tmp)
        print("  Voice: edge-tts")
        return sl, "edge"
    except Exception as e:
        print("  edge-tts fail:", type(e).__name__, str(e)[:200])
    if cfg.get("allow_gtts"):
        print("  Voice: gTTS (kharab awaaz)")
        return gtts_slices(texts, tmp), "gtts"
    raise RuntimeError("Gemini aur edge-tts dono fail. Quota reset hone par dobara chalegi.")


# ---------- sawal chunna ----------
def choose_one(items, used, date):
    cands = [it for it in items if it["id"] not in used and len(it.get("q", "")) <= 120]
    if not cands:
        cands = items
    cands.sort(key=lambda it: hashlib.md5((it["id"] + date).encode()).hexdigest())
    return cands[0]


def build_segments(data):
    return [
        {"kind": "hook", "text": end_dot(tts_prep(data["hook_vo"]))},
        {"kind": "normal", "text": end_dot(tts_prep(data["normal_vo"]))},
        {"kind": "shortcut", "text": end_dot(tts_prep(data["shortcut_vo"]))},
        {"kind": "outro", "text": end_dot(tts_prep(data["outro_vo"]))},
    ]


def build_video(data, slices, cfg, host, tag, tmp, out_path):
    vtot = sum(len(s) for s in slices) / (2 * RATE)
    fixed = 0.25 * 3 + END_PAD
    print(f"  awaaz {vtot:.1f}s + pad {fixed:.1f}s = {vtot + fixed:.1f}s")
    if vtot + fixed > MAXV:
        f = vtot / (MAXV - fixed)
        if f > 1.2:
            raise RuntimeError(f"awaaz bahut lambi hai ({vtot:.1f}s), {f:.2f}x tez karni padegi")
        slices = [atempo_pcm(s, f) for s in slices]

    plan = [
        ("hook", slices[0] + silence(0.25)),
        ("normal", slices[1] + silence(0.25)),
        ("shortcut", slices[2] + silence(0.25)),
        ("outro", slices[3] + silence(END_PAD)),
    ]

    os.makedirs(tmp, exist_ok=True)
    for ph in ("hook", "normal", "shortcut", "outro"):
        render_frame(data, cfg, host, ph, tag).save(f"{tmp}/{ph}.png")

    with open(f"{tmp}/list.txt", "w") as f:
        for key, pcm in plan:
            f.write(f"file '{key}.png'\nduration {len(pcm) / (2 * RATE):.3f}\n")
        f.write(f"file '{plan[-1][0]}.png'\n")
    with wave.open(f"{tmp}/voice.wav", "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(p for _, p in plan))

    os.makedirs("out", exist_ok=True)
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", f"{tmp}/list.txt",
        "-i", f"{tmp}/voice.wav", "-vf", "fps=30,format=yuv420p", "-af", AUDIO_FX,
        "-shortest", "-c:v", "libx264", "-preset", "medium", "-crf", "23",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out_path])
    dur = duration(out_path)
    print(f"  video taiyaar: {out_path} ({dur:.1f} sec)")


# ---------- YouTube ----------
def access_token():
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
        "refresh_token": os.environ["GOOGLE_REFRESH_TOKEN"],
        "grant_type": "refresh_token"}, timeout=30)
    if r.status_code != 200:
        raise SystemExit("Token nahi mila: " + r.text[:300])
    return r.json()["access_token"]


def upload(tok, path, title, desc, publish_at):
    meta = {"snippet": {"title": title[:100], "description": desc,
                        "tags": ["SSC", "SSC Student", "Marathi", "PYQ", "Shorts", "Exam Trick"],
                        "categoryId": "27", "defaultLanguage": "mr",
                        "defaultAudioLanguage": "mr"},
            "status": {"privacyStatus": "private", "publishAt": publish_at,
                       "selfDeclaredMadeForKids": False}}
    r = requests.post("https://www.googleapis.com/upload/youtube/v3/videos",
                      params={"uploadType": "resumable", "part": "snippet,status"},
                      headers={"Authorization": "Bearer " + tok,
                               "X-Upload-Content-Type": "video/mp4",
                               "Content-Type": "application/json; charset=UTF-8"},
                      data=json.dumps(meta, ensure_ascii=False).encode("utf-8"), timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"upload start {r.status_code}: {r.text[:400]}")
    with open(path, "rb") as f:
        r2 = requests.put(r.headers["Location"], data=f,
                          headers={"Content-Type": "video/mp4"}, timeout=900)
    if r2.status_code not in (200, 201):
        raise RuntimeError(f"upload {r2.status_code}: {r2.text[:400]}")
    return r2.json()["id"]


def comment(tok, vid, text):
    try:
        r = requests.post("https://www.googleapis.com/youtube/v3/commentThreads",
                          params={"part": "snippet"},
                          headers={"Authorization": "Bearer " + tok},
                          json={"snippet": {"videoId": vid, "topLevelComment": {
                              "snippet": {"textOriginal": text}}}}, timeout=30)
        print(f"  comment {vid}: {r.status_code}")
        return r.status_code == 200
    except Exception as e:
        print("  comment fail:", e)
        return False


def retry_comments(tok, log):
    now = datetime.datetime.utcnow()
    for e in log:
        if e.get("commented") or not e.get("at") or not e.get("text"):
            continue
        at = datetime.datetime.strptime(e["at"], "%Y-%m-%dT%H:%M:00.000Z")
        if now < at + datetime.timedelta(minutes=15):
            continue
        if comment(tok, e["video"], e["text"]):
            e["commented"] = True


def publish_at(date_str, hhmm):
    h, m = map(int, hhmm.split(":"))
    ist = datetime.datetime.strptime(date_str, "%Y-%m-%d").replace(hour=h, minute=m)
    return (ist - datetime.timedelta(hours=5, minutes=30)).strftime("%Y-%m-%dT%H:%M:00.000Z")


def target_date():
    if os.environ.get("TARGET_DATE"):
        return os.environ["TARGET_DATE"]
    ist = datetime.datetime.utcnow() + datetime.timedelta(hours=5, minutes=30)
    return (ist + datetime.timedelta(days=1)).strftime("%Y-%m-%d")


def book_items(path):
    d = load(path, None)
    if not d:
        return []
    return [it for ch in d["chapters"] for it in ch["items"]]


def main():
    if not features.check("raqm"):
        raise SystemExit("Pillow me raqm nahi hai, Marathi akshar bigdenge")
    load_faces()
    cfg = load("site/shorts.json", None)
    state = load("data/blog_state.json", {})
    used = load("data/used_in_shorts.json", {})
    log = load("data/shorts_log.json", [])
    date = target_date()
    tok, failed = None, 0

    for slot in cfg["slots"]:
        sid = f"{date}-{slot['name']}"
        if any(l["slot"] == sid for l in log):
            print(sid, "pehle ho chuka, skip")
            continue
        key = slot["book"]
        for _ in range(2):
            bk = cfg["books"].get(key)
            url = bk and state.get("posts", {}).get(bk["state_key"], {}).get("url")
            if bk and url and os.path.exists(bk["data"]):
                break
            key = cfg["fallback_book"]
        else:
            print(sid, ": E-book abhi publish nahi hui, Shorts nahi bane")
            failed += 1
            continue
        host = urlparse(url).netloc
        is_math = "math" in key.lower() or "reason" in key.lower()
        tag = "MATHS TRICK" if is_math else "GK TRICK"
        print(f"[{sid}] book={key} ({tag})")
        tmp = f"tmp/{slot['name']}"
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            os.makedirs(tmp, exist_ok=True)
            it = choose_one(book_items(bk["data"]), set(used.get(key, [])), date)
            data = generate_compare_data(it, is_math)
            segs = build_segments(data)
            slices, how = make_voice(segs, cfg, tmp)
            out = f"out/{sid}.mp4"
            build_video(data, slices, cfg, host, tag, tmp, out)
            print(f"  awaaz: {how}")
            tok = tok or access_token()
            title = f"Normal vs SSC Student | {data['title']} #Shorts"
            desc = (f"📚 संपूर्ण 1000 PYQ प्रश्नसंच मोफत वाचा 👉 {url}\n\n"
                    f"Normal student आणि SSC student मधला फरक पहा आणि स्मार्ट ट्रिकने वेळ वाचवा!\n\n"
                    f"#SSC #SSCStudent #MarathiExamPyq #Shorts #PYQ")
            at = publish_at(date, slot["ist"])
            vid = upload(tok, out, title, desc, at)
            print("  upload ho gaya:", vid)
            used.setdefault(key, []).append(it["id"])
            log.append({"slot": sid, "video": vid, "book": key, "ids": [it["id"]], "at": at,
                        "text": f"📚 संपूर्ण 1000 PYQ प्रश्नसंच मोफत वाचा 👉 {url}",
                        "commented": False})
            save("data/used_in_shorts.json", used)
            save("data/shorts_log.json", log)
        except Exception:
            traceback.print_exc()
            failed += 1
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    try:
        if any(not e.get("commented") and e.get("at") for e in log):
            tok = tok or access_token()
            retry_comments(tok, log)
            save("data/shorts_log.json", log)
    except Exception as e:
        print("comment retry fail:", e)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
