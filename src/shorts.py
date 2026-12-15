import asyncio, base64, datetime, functools, glob, hashlib, json, math, os, re
import shutil, subprocess, sys, time, traceback, wave
from array import array
from urllib.parse import urlparse
import requests
from PIL import Image, ImageDraw, ImageFont, features

W, H = 1080, 1920
XL, XR = 40, 900            # safe zone (daayein taraf YouTube ke buttons hote hain)
N_Q = 3
TIMER = 5
TICK_STEP = 0.6             # 5 number x 0.6 = 3 second
TIMER_SEC = TIMER * TICK_STEP
MAXV = 49.0                 # video isse chhota rahegi (hard limit 50)
LETTERS = ["A", "B", "C", "D"]
SAY = ["ए", "बी", "सी", "डी"]

# ---- awaaz ki settings (aapke doosre automation jaisi) ----
EDGE_VOICE = "mr-IN-ManoharNeural"
EDGE_RATE = "+25%"
EDGE_PITCH = "-3Hz"
GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
GEMINI_VOICE = "Charon"
GEMINI_TEMPO = 1.12
GEMINI_API = "https://generativelanguage.googleapis.com/v1beta"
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

HOOK_REP = "SSC CHSL चे वारंवार रिपीट होणारे 3 GK प्रश्न. किती येतात ते तपासा!"
HOOK_NORM = "SSC CHSL चे मागील पेपरमधील 3 GK प्रश्न. किती येतात ते तपासा!"
OUTRO_TEXT = "संपूर्ण 1000 प्रश्न मोफत वाचण्यासाठी चॅनेल प्रोफाईलमधील लिंकवर क्लिक करा."

BG = (246, 247, 251)
CARD = (255, 255, 255)
INK = (20, 33, 61)
MUT = (91, 100, 120)
PRI = (232, 89, 12)
LINE = (228, 231, 238)
SHADOW = (226, 229, 238)
GRN = (22, 163, 74)
GRNBG = (221, 243, 229)
WHITE = (255, 255, 255)
SOFT = (255, 235, 210)

HOOKS = ["पहिला", "पहिली", "पहिले", "सर्वात", "सर्वाधिक", "सर्वोच्च", "प्रसिद्ध",
         "जनक", "शोध", "स्थापना", "राजधानी", "एकमेव", "कोणत्या वर्षी", "कोणी"]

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
        "साठ", "एकसष्ट", "बासष्ट", "त्रेसष्ट", "चौसष्ट", "पासष्ट", "सहासष्ट", "सदुसष्ट", "अडुसष्ट", "एकोणसत्तर",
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


def cfit(d, text, face, sizes, cy, fill, maxw=XR - XL - 60):
    sz = sizes[-1]
    for sz in sizes:
        if tlen(text, face, sz) <= maxw:
            break
    ctext(d, text, face, sz, cy, fill)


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
        lines.append(cur)
    return lines


QW = XR - XL - 80
OW = XR - 24 - (XL + 24 + 64 + 22)


def fact_layout(text):
    for s, maxl in [(40, 4), (36, 4), (32, 5)]:
        lines = wrap(text, "r", s, QW)
        if len(lines) <= maxl and all(tlen(l, "r", s) <= QW for l in lines):
            return (s, lines)
    return None


def layout(it):
    for s in [54, 50, 46, 42, 38, 34, 32]:
        lh = int(s * 1.4)
        lines = wrap(it["q"], "b", s, QW)
        if len(lines) * lh <= 250 and all(tlen(l, "b", s) <= QW for l in lines):
            break
    else:
        return None
    opts = []
    for o in it["options"]:
        for s2 in [42, 38, 34, 30, 27]:
            ls = wrap(o, "r", s2, OW)
            if len(ls) <= (1 if s2 >= 34 else 2) and all(tlen(x, "r", s2) <= OW for x in ls):
                opts.append((s2, ls))
                break
        else:
            return None
    fl = fact_layout((it.get("explanation") or "").strip())
    if not fl:
        return None
    return {"qs": s, "qlh": lh, "qlines": lines, "opts": opts, "fact": fl}


# ---------- drawing ----------
def shadow_rr(d, box, r, fill, outline=None, width=0):
    x0, y0, x1, y1 = box
    d.rounded_rectangle([x0, y0 + 6, x1, y1 + 6], radius=r, fill=SHADOW)
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def header(d, bk, cfg, right):
    shadow_rr(d, [XL, 165, W - XL, 285], 50, CARD)
    d.rounded_rectangle([60, 185, 140, 265], radius=22, fill=PRI)
    ctext(d, "म", "b", 46, 225, WHITE, 60, 140)
    title = f"{bk['title']} · {bk['sub']}"
    sz = 44
    for sz in [44, 40, 36, 32]:
        if tlen(title, "b", sz) <= 600:
            break
    dtext(d, 160, mid_base(213, sz), title, "b", sz, INK)
    dtext(d, 160, mid_base(257, 28), cfg["channel_name"], "r", 28, MUT)
    w = tlen(right, "b", 38)
    dtext(d, W - 70 - w, mid_base(225, 38), right, "b", 38, PRI)


def watermark():
    global WM
    if WM is None:
        layer = Image.new("RGBA", (420, 80), (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((0, 10), "Marathi Exam PYQ",
                                   font=mf(FACE["b"][1], 36), fill=(20, 33, 61, 30))
        layer = layer.rotate(24, expand=True, resample=Image.BICUBIC)
        wm = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        row = 0
        for y in range(-100, H, 330):
            for x in range(-120, W, 430):
                wm.paste(layer, (x + (row % 2) * 215, y), layer)
            row += 1
        WM = wm
    return WM


def finish(im):
    return Image.alpha_composite(im.convert("RGBA"), watermark()).convert("RGB")


def cta_bar(d, host):
    shadow_rr(d, [XL, 1340, XR, 1428], 40, PRI)
    ctext(d, "संपूर्ण 1000 प्रश्न मोफत वाचा", "b", 36, 1370, WHITE)
    ctext(d, host, "b", 30, 1405, SOFT)


def hook_frame(bk, cfg, host, repeated):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    header(d, bk, cfg, "3 प्रश्न")
    shadow_rr(d, [XL, 340, XR, 1180], 50, PRI)
    ctext(d, bk["title"], "b", 104, 470, WHITE)
    ctext(d, "GK रॅपिड-फायर", "b", 70, 590, SOFT)
    ctext(d, "3 प्रश्न", "b", 130, 770, WHITE)
    line_a = "मागील पेपर्समध्ये वारंवार रिपीट होणारे" if repeated else "मागील पेपर्समधील GK प्रश्न"
    cfit(d, line_a, "b", [52, 46, 40, 36], 925, SOFT)
    cfit(d, "यापैकी किती येतात ते तपासा!", "b", [58, 52, 46, 40], 1015, WHITE)
    ctext(d, "प्रत्येक प्रश्नाला 3 सेकंद", "r", 40, 1110, SOFT)
    cta_bar(d, host)
    return finish(im)


def q_frame(it, lay, n, total, phase, tnum, host, bk, cfg):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    header(d, bk, cfg, f"{n}/{total}")
    d.rounded_rectangle([XL, 301, W - XL, 309], radius=4, fill=LINE)
    d.rounded_rectangle([XL, 301, XL + int((W - 2 * XL) * n / total), 309], radius=4, fill=PRI)

    lines, s, lh = lay["qlines"], lay["qs"], lay["qlh"]
    qh = 74 + len(lines) * lh + 30
    block = qh + 18 + 88 + 12 + 478
    top = 325 + min(60, max(0, (1320 - 325 - block) // 2))
    shadow_rr(d, [XL, top, XR, top + qh], 36, CARD, LINE, 2)
    dtext(d, XL + 40, mid_base(top + 38, 30), f"प्रश्न {n}", "b", 30, PRI)
    for i, ln in enumerate(lines):
        dtext(d, XL + 40, line_base(top + 74 + i * lh, lh, s), ln, "b", s, INK)

    sy = top + qh + 18
    ans = it["answer"] - 1
    if phase == "A":
        ctext(d, "किती उत्तरे बरोबर येतात?" if n == 1 else "प्रश्न नीट ऐका",
              "b", 40, sy + 44, PRI)
    elif phase == "B":
        ctext(d, "पर्याय ऐका", "b", 40, sy + 44, PRI)
    elif phase == "T":
        d.rounded_rectangle([XL, sy, XR, sy + 88], radius=30, fill=(255, 243, 232))
        pw = max(70, int((XR - XL) * tnum / TIMER))
        d.rounded_rectangle([XL, sy, XL + pw, sy + 88], radius=30, fill=(255, 214, 180))
        d.rounded_rectangle([XL, sy, XR, sy + 88], radius=30, outline=PRI, width=3)
        dtext(d, XL + 30, mid_base(sy + 44, 40), "उत्तर निवडा", "b", 40, INK)
        cx, cy = XR - 56, sy + 44
        d.ellipse([cx - 40, cy - 40, cx + 40, cy + 40], fill=PRI)
        ctext(d, str(tnum), "b", 50, cy, WHITE, cx - 40, cx + 40)
    else:
        d.rounded_rectangle([XL, sy, XR, sy + 88], radius=30, fill=GRNBG, outline=GRN, width=3)
        ctext(d, f"बरोबर उत्तर: {LETTERS[ans]}", "b", 42, sy + 44, GRN)

    oy0 = sy + 88 + 12
    order = [ans] if phase == "C" else range(4)
    for k, i in enumerate(order):
        t = oy0 + k * 122
        box = [XL, t, XR, t + 112]
        if phase == "A":
            d.rounded_rectangle(box, radius=30, fill=(236, 238, 245), outline=LINE, width=2)
            continue
        ok = phase == "C"
        if ok:
            d.rounded_rectangle(box, radius=30, fill=GRNBG, outline=GRN, width=4)
        else:
            d.rounded_rectangle(box, radius=30, fill=CARD, outline=LINE, width=3)
        cx0 = XL + 24
        d.ellipse([cx0, t + 24, cx0 + 64, t + 88], fill=GRN if ok else LINE)
        ctext(d, LETTERS[i], "b", 34, t + 56, WHITE if ok else INK, cx0, cx0 + 64)
        s2, ls = lay["opts"][i]
        lh2 = int(s2 * 1.3)
        ty = t + 56 - len(ls) * lh2 / 2
        for j, l in enumerate(ls):
            dtext(d, cx0 + 64 + 22, line_base(ty + j * lh2, lh2, s2), l, "r", s2, INK)

    if phase == "C":
        fs, fl = lay["fact"]
        flh = int(fs * 1.45)
        fy = oy0 + 112 + 22
        fh = 70 + len(fl) * flh + 30
        shadow_rr(d, [XL, fy, XR, fy + fh], 30, (255, 247, 237), PRI, 3)
        dtext(d, XL + 36, mid_base(fy + 38, 34), "परीक्षेसाठी महत्त्वाचे", "b", 34, PRI)
        for j, l in enumerate(fl):
            dtext(d, XL + 36, line_base(fy + 70 + j * flh, flh, fs), l, "r", fs, INK)

    cta_bar(d, host)
    return finish(im)


def outro_frame(bk, cfg, host):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    header(d, bk, cfg, "मोफत")
    shadow_rr(d, [XL, 340, XR, 960], 50, PRI)
    ctext(d, bk["title"], "b", 100, 460, WHITE)
    ctext(d, bk["sub"], "b", 76, 580, SOFT)
    ctext(d, "1000 प्रश्न", "b", 104, 730, WHITE)
    ctext(d, "20 प्रकरणे · मोफत", "r", 52, 860, SOFT)
    shadow_rr(d, [XL, 1000, XR, 1330], 50, CARD, LINE, 2)
    ctext(d, "संपूर्ण प्रश्नसंच मोफत वाचा", "b", 54, 1070, INK)
    ctext(d, "लिंक: चॅनेल प्रोफाईल आणि डिस्क्रिप्शनमध्ये", "r", 34, 1140, MUT)
    d.rounded_rectangle([XL + 60, 1200, XR - 60, 1290], radius=45, fill=PRI)
    sz = 40
    for sz in [40, 36, 32, 28, 24]:
        if tlen(host, "b", sz) <= XR - XL - 160:
            break
    ctext(d, host, "b", sz, 1245, WHITE)
    return finish(im)


# ---------- text saaf karna (awaaz ke liye) ----------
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


def spoken_parts(it):
    q = end_dot(tts_prep(it["q"]))
    o = " ".join(f"{SAY[i]}, {end_dot(tts_prep(x), '.')}" for i, x in enumerate(it["options"]))
    ans = it["answer"] - 1
    fact = end_dot(tts_prep((it.get("explanation") or "").strip()))
    a = f"बरोबर उत्तर, {SAY[ans]}, {end_dot(tts_prep(it['options'][ans]), '.')} {fact}"
    return q, o, a


# ---------- awaaz (1 Gemini call) ----------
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
    raise RuntimeError("Gemini aur edge-tts dono fail. Kharab awaaz wali video nahi banayi. "
                       "Quota reset hone par dobara chalegi.")


# ---------- sawal chunna ----------
def repeat_ids():
    rep = load("data/book_report.json", {}).get("duplicates_removed", [])
    vid = {x["id"]: x.get("video") for x in load("data/final_gkgs.json", [])}
    out = set()
    for r in rep:
        a, b = vid.get(r.get("removed")), vid.get(r.get("kept"))
        if a and b and a != b:
            out.add(r["kept"])
    return out


def rapid_ok(it):
    q = it["q"]
    e = (it.get("explanation") or "").strip()
    return ("\n" not in q and len(q) <= 70
            and all(len(o) <= 28 for o in it["options"])
            and 20 <= len(e) <= 110)


def score(it, date):
    s = sum(2 for w in HOOKS if w in it["q"])
    if 15 <= len(it["q"]) <= 70:
        s += 2
    s += int(hashlib.md5((it["id"] + date).encode()).hexdigest()[:4], 16) / 65535 * 3
    return s


def choose(items, used, cfg, date):
    rep = repeat_ids()
    cands = []
    for it in items:
        if it["id"] in used or not rapid_ok(it):
            continue
        lay = layout(it)
        if not lay:
            continue
        parts = spoken_parts(it)
        n = sum(len(p) for p in parts)
        if n <= 210:
            cands.append((score(it, date), it, lay, parts, n))
    cands.sort(key=lambda x: (-(x[1]["id"] in rep), -x[0]))
    n_rep = sum(1 for c in cands if c[1]["id"] in rep)
    print(f"  rapid-fire layak sawal: {len(cands)} | un me repeat wale: {n_rep}")
    b0 = cfg.get("q_char_budget", 460)
    for budget in (b0, b0 + 70, b0 + 140):
        for mode in ("rep", "div", "any"):
            chosen, total = [], 0
            for sc, it, lay, parts, n in cands[:200]:
                if len(chosen) >= N_Q:
                    break
                if mode == "rep" and it["id"] not in rep:
                    continue
                if mode == "div" and any(c["it"].get("subject") == it.get("subject")
                                         for c in chosen):
                    continue
                left = N_Q - len(chosen) - 1
                if total + n + left * 90 > budget:
                    continue
                chosen.append({"it": it, "lay": lay, "parts": parts})
                total += n
            if len(chosen) == N_Q:
                all_rep = all(c["it"]["id"] in rep for c in chosen)
                print(f"  {N_Q} sawal chune | repeat-hook: {all_rep} | bole jane wale akshar: {total}")
                return chosen, all_rep
    raise RuntimeError("chhote budget me 3 sawal nahi mile")


def build_segments(chosen, repeated):
    segs = [{"kind": "hook", "text": end_dot(tts_prep(HOOK_REP if repeated else HOOK_NORM))}]
    for c in chosen:
        q, o, a = c["parts"]
        segs += [{"kind": "q", "text": q}, {"kind": "o", "text": o}, {"kind": "a", "text": a}]
    segs.append({"kind": "outro", "text": end_dot(tts_prep(OUTRO_TEXT))})
    return segs


# ---------- video ----------
def tick_chunk():
    n = int(RATE * TICK_STEP)
    buf = array("h", [0]) * n
    L = int(RATE * 0.07)
    for j in range(min(L, n)):
        env = 1 - j / L
        buf[j] = int(9000 * env * math.sin(2 * math.pi * 1300 * j / RATE))
    return buf.tobytes()


def build(chosen, repeated, slices, bk, cfg, host, tmp, out_path):
    nq = len(chosen)
    vtot = sum(len(s) for s in slices) / (2 * RATE)
    fixed = TIMER_SEC * nq + 0.15 + 0.25 * nq + END_PAD
    print(f"  awaaz {vtot:.1f}s + timer/pad {fixed:.1f}s = {vtot + fixed:.1f}s")
    if vtot + fixed > MAXV:
        f = vtot / (MAXV - fixed)
        if f > 1.15:
            raise RuntimeError(f"awaaz bahut lambi hai ({vtot:.1f}s), {f:.2f}x tez karni padegi")
        print(f"  video lambi thi, awaaz {f:.2f}x tez ki gayi")
        slices = [atempo_pcm(s, f) for s in slices]

    tick = tick_chunk()
    plan = [("hook", slices[0] + silence(0.15))]
    for n in range(1, nq + 1):
        q, o, a = slices[1 + 3 * (n - 1): 4 + 3 * (n - 1)]
        plan += [(f"q{n}A", q), (f"q{n}B", o)]
        for s in range(TIMER, 0, -1):
            plan.append((f"q{n}T{s}", tick))
        plan.append((f"q{n}C", a + silence(0.25)))
    plan.append(("outro", slices[-1] + silence(END_PAD)))

    os.makedirs(tmp, exist_ok=True)
    hook_frame(bk, cfg, host, repeated).save(f"{tmp}/hook.png")
    for n, c in enumerate(chosen, 1):
        it, lay = c["it"], c["lay"]
        for ph in ("A", "B", "C"):
            q_frame(it, lay, n, nq, ph, None, host, bk, cfg).save(f"{tmp}/q{n}{ph}.png")
        for s in range(TIMER, 0, -1):
            q_frame(it, lay, n, nq, "T", s, host, bk, cfg).save(f"{tmp}/q{n}T{s}.png")
    outro_frame(bk, cfg, host).save(f"{tmp}/outro.png")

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
    if dur > 50.0:
        raise RuntimeError(f"video {dur:.1f} sec ki hai, 50 se kam chahiye")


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
                        "tags": ["SSC CHSL", "Marathi", "PYQ", "Shorts",
                                 "Marathi Exam PYQ", "GK GS"],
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
        print(f"[{sid}] book={key}")
        tmp = f"tmp/{slot['name']}"
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            os.makedirs(tmp, exist_ok=True)
            chosen, repeated = choose(book_items(bk["data"]), set(used.get(key, [])), cfg, date)
            segs = build_segments(chosen, repeated)
            slices, how = make_voice(segs, cfg, tmp)
            out = f"out/{sid}.mp4"
            build(chosen, repeated, slices, bk, cfg, host, tmp, out)
            print(f"  awaaz: {how}")
            tok = tok or access_token()
            if repeated:
                title = f"{bk['title']} GK – वारंवार रिपीट होणारे 3 प्रश्न, किती येतात? #Shorts"
            else:
                title = f"{bk['title']} GK – मागील पेपरमधील 3 प्रश्न, किती येतात? #Shorts"
            desc = (f"📚 संपूर्ण 1000 PYQ प्रश्नसंच मोफत वाचा 👉 {url}\n\n"
                    f"या व्हिडिओमधील प्रश्न त्याच प्रश्नसंचातील आहेत. "
                    f"प्रकरणानुसार सराव करा, उत्तर लगेच तपासा.\n\n"
                    f"#SSCCHSL #MarathiExamPyq #Shorts #PYQ #GKGS")
            at = publish_at(date, slot["ist"])
            vid = upload(tok, out, title, desc, at)
            print("  upload ho gaya:", vid)
            ids = [c["it"]["id"] for c in chosen]
            used.setdefault(key, []).extend(ids)
            log.append({"slot": sid, "video": vid, "book": key, "ids": ids, "at": at,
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
