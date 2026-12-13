import asyncio, base64, datetime, functools, glob, hashlib, json, math, os, re
import shutil, subprocess, sys, time, traceback, wave
from urllib.parse import urlparse
import requests
from PIL import Image, ImageDraw, ImageFont, features

W, H = 1080, 1920
XL, XR = 40, 900            # safe zone (daayein taraf YouTube ke buttons hote hain)
MIN_Q, MAX_Q = 3, 5
HARD_MAX = 170
OUTRO_MIN = 5.0
TIMER = 5            # ginti 5 se 1 tak (5 number)
TIMER_TOTAL = 2.4    # poori ginti 2.4 sec me khatam (tez aur crisp pacing)
TICK = TIMER_TOTAL / TIMER
LETTERS = ["A", "B", "C", "D"]
SAY = ["ए", "बी", "सी", "डी"]
OUTRO_TEXT = ("याची एक हजार प्रश्नांची संपूर्ण ई-बुक, डिस्क्रिप्शनमध्ये "
              "दिलेल्या लिंकवर मोफत वाचा! चॅनेल प्रोफाईलमध्येही लिंक आहे.")
GSTYLE = ("Speak in an energetic, clear, natural male Marathi voice like an enthusiastic "
          "teacher hosting a rapid-fire quiz. Crisp Marathi and English pronunciation, fast lively pace, no long pauses.")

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
BACKEND = "edge"
GDEAD = set()          # jin Gemini TTS models ka quota khatam / band hai (is run me dobara try nahi)
GBUDGET = 300          # Gemini TTS par poore run me zyada se zyada itne second, phir edge-tts
GT = {"t0": None}

# Male Energetic + Fast Voice Settings (~1.52x - 1.56x effective speed, zero dead gaps)
EDGE_VOICE = "mr-IN-ManoharNeural"  # energetic male Marathi awaaz
EDGE_RATE = "+22%"                  # sawal padhne ki brisk rate
EDGE_PITCH = "+3Hz"                 # clear, alert male tone
OPT_RATE = "+26%"                   # options aur answer bolte waqt aur zyada energetic speed
OPT_PITCH = "+6Hz"                  # options bolte waqt bright, energetic pitch lift
DEFAULT_ATEMPO = 1.24               # aur tez chahiye to 1.30 karein, thoda kam chahiye to 1.18 karein

NW = ("शून्य एक दोन तीन चार पाच सहा सात आठ नऊ दहा अकरा बारा तेरा चौदा पंधरा सोळा सतरा अठरा "
      "एकोणीस वीस एकवीस बावीस तेवीस चोवीस पंचवीस सव्वीस सत्तावीस अठ्ठावीस एकोणतीस तीस "
      "एकतीस बत्तीस तेहतीस चौतीस पस्तीस छत्तीस सदतीस अडतीस एकोणचाळीस चाळीस "
      "एक्केचाळीस बेचाळीस त्रेचाळीस चव्वेचाळीस पंचेचाळीस सेहेचाळीस सत्तेचाळीस अठ्ठेचाळीस "
      "एकोणपन्नास पन्नास एक्कावन्न बावन्न त्रेपन्न चौपन्न पंचावन्न छप्पन्न सत्तावन्न "
      "अठ्ठावन्न एकोणसाठ साठ एकसष्ठ बासष्ठ त्रेसष्ठ चौसष्ठ पासष्ठ सहासष्ठ सदुसष्ठ "
      "अडुसष्ठ एकोणसत्तर सत्तर एक्काहत्तर बाहत्तर त्र्याहत्तर चौऱ्याहत्तर पंचाहत्तर "
      "शहात्तर सत्त्याहत्तर अठ्ठ्याहत्तर एकोणऐंशी ऐंशी एक्याऐंशी ब्याऐंशी त्र्याऐंशी "
      "चौऱ्याऐंशी पंच्याऐंशी शहाऐंशी सत्त्याऐंशी अठ्ठ्याऐंशी एकोणनव्वद नव्वद एक्याण्णव "
      "ब्याण्णव त्र्याण्णव चौऱ्याण्णव पंच्याण्णव शहाण्णव सत्त्याण्णव अठ्ठ्याण्णव "
      "नव्व्याण्णव").split()
CAPS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                "ए बी सी डी ई एफ जी एच आय जे के एल एम एन ओ पी क्यू आर एस टी यू व्ही "
                "डब्ल्यू एक्स वाय झेड".split()))
ABBR = {
    "ISRO": "इस्रो", "NATO": "नाटो", "UNESCO": "युनेस्को", "UNICEF": "युनिसेफ",
    "NASA": "नासा", "SAARC": "सार्क", "ASEAN": "आसियान", "OPEC": "ओपेक",
    "BRICS": "ब्रिक्स", "FIFA": "फिफा", "AIIMS": "एम्स", "RAM": "रॅम", "ROM": "रॉम",
    "SSC": "एस एस सी", "CGL": "सी जी एल", "CHSL": "सी एच एस एल", "MTS": "एम टी एस",
    "RRB": "आर आर बी", "NTPC": "एन टी पी सी", "GK": "जी के", "GS": "जी एस",
    "GDP": "जी डी पी", "GNP": "जी एन पी", "GST": "जी एस टी", "RBI": "आर बी आय",
    "SBI": "एस बी आय", "SEBI": "सेबी", "NITI": "नीती", "DNA": "डी एन ए",
    "RNA": "आर एन ए", "AIDS": "एड्स", "COVID": "कोविड", "BCG": "बी सी जी",
    "ECG": "ई सी जी", "EEG": "ई ई जी", "MRI": "एम आर आय", "LED": "एल ई डी",
    "LCD": "एल सी डी", "CPU": "सी पी यू", "GPU": "जी पी यू", "USB": "यू एस बी",
    "URL": "यू आर एल", "HTML": "एच टी एम एल", "PDF": "पी डी एफ", "SIM": "सिम",
    "GPS": "जी पी एस", "ATM": "ए टी एम", "UPI": "यू पी आय", "PAN": "पॅन",
    "PIN": "पिन", "OTP": "ओ टी पी", "FIR": "एफ आय आर", "IPC": "आय पी सी",
    "CBI": "सी बी आय", "CAG": "कॅग", "UPSC": "यू पी एस सी", "MPSC": "एम पी एस सी",
    "BCCI": "बी सी सी आय", "ICC": "आय सी सी", "IPL": "आय पी एल", "WPL": "डब्ल्यू पी एल",
    "WHO": "डब्ल्यू एच ओ", "WTO": "डब्ल्यू टी ओ", "IMF": "आय एम एफ", "UNO": "यु नो",
}
ROMAN_MAP = {
    "II": "दोन", "III": "तीन", "IV": "चार", "VI": "सहा",
    "VII": "सात", "VIII": "आठ", "IX": "नऊ", "XI": "अकरा", "XII": "बारा",
}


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
    return {"qs": s, "qlh": lh, "qlines": lines, "opts": opts}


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


def q_frame(it, lay, n, total, phase, tnum, host, bk, cfg, nopt=4):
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
    for i in range(4):
        t = oy0 + i * 122
        box = [XL, t, XR, t + 112]
        if phase == "A" or (phase == "B" and i >= nopt):
            d.rounded_rectangle(box, radius=30, fill=(236, 238, 245), outline=LINE, width=2)
            continue
        ok = phase == "C" and i == ans
        now = phase == "B" and i == nopt - 1      # jo option abhi bola ja raha hai
        if ok:
            d.rounded_rectangle(box, radius=30, fill=GRNBG, outline=GRN, width=4)
        elif now:
            d.rounded_rectangle(box, radius=30, fill=(255, 243, 232), outline=PRI, width=4)
        else:
            d.rounded_rectangle(box, radius=30, fill=CARD, outline=LINE, width=3)
        cx0 = XL + 24
        d.ellipse([cx0, t + 24, cx0 + 64, t + 88], fill=GRN if ok else LINE)
        ctext(d, LETTERS[i], "b", 34, t + 56, WHITE if ok else INK, cx0, cx0 + 64)
        s2, ls = lay["opts"][i]
        lh2 = int(s2 * 1.3)
        ty = t + 56 - len(ls) * lh2 / 2
        col = MUT if (phase == "C" and not ok) else INK
        for j, l in enumerate(ls):
            dtext(d, cx0 + 64 + 22, line_base(ty + j * lh2, lh2, s2), l, "r", s2, col)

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
    ctext(d, "संपूर्ण ई-बुक मोफत वाचा", "b", 54, 1070, INK)
    ctext(d, "लिंक: डिस्क्रिप्शन आणि चॅनेल प्रोफाईलमध्ये", "r", 34, 1140, MUT)
    d.rounded_rectangle([XL + 60, 1200, XR - 60, 1290], radius=45, fill=PRI)
    sz = 40
    for sz in [40, 36, 32, 28, 24]:
        if tlen(host, "b", sz) <= XR - XL - 160:
            break
    ctext(d, host, "b", sz, 1245, WHITE)
    return finish(im)


# ---------- text saaf karna (Marathi + English pronunciation fix) ----------
def nwords(n):
    if len(NW) != 100:
        return str(n)
    if n < 100:
        return NW[n]
    if n < 1000:
        h, r = divmod(n, 100)
        if h == 1:
            return "शंभर" if r == 0 else "एकशे " + NW[r]
        return NW[h] + "शे" + (" " + NW[r] if r else "")
    if n < 10000 and 1100 <= n <= 1999:
        h, r = divmod(n, 100)
        return NW[h] + "शे" + (" " + NW[r] if r else "")
    if n < 100000:
        t, r = divmod(n, 1000)
        return NW[t] + " हजार" + (" " + nwords(r) if r else "")
    return " ".join(NW[int(c)] if len(NW) == 100 else c for c in str(n))


def _num(m):
    s = m.group(0).replace(",", "")
    if "." in s:
        a, b = s.split(".", 1)
        return (nwords(int(a)) + " पूर्णांक " +
                " ".join(NW[int(c)] if len(NW) == 100 else c for c in b))
    return nwords(int(s))


def tts_prep(t):
    t = t.replace("\n", " ")
    t = re.sub(r"[_\.…]{2,}", " रिकामी जागा ", t)

    # Marathi ordinal numbers (1ल्या -> पहिल्या, 2ऱ्या -> दुसऱ्या)
    t = re.sub(r"\b1ल्या\b", " पहिल्या ", t)
    t = re.sub(r"\b2ऱ्या\b", " दुसऱ्या ", t)
    t = re.sub(r"\b3ऱ्या\b", " तिसऱ्या ", t)
    t = re.sub(r"\b4थ्या\b", " चौथ्या ", t)

    # Chemical formulas & scientific units (pehle handle karein taaki numbers na bigdein)
    chem = {
        "H2SO4": "एच टू एस ओ फोर", "NaCl": "एन ए सी एल", "CaCO3": "सी ए सी ओ थ्री",
        "H2O": "एच टू ओ", "CO2": "सी ओ टू", "O2": "ओ टू", "N2": "एन टू", "H2": "एच टू",
    }
    for k, v in chem.items():
        t = re.sub(rf"\b{k}\b", f" {v} ", t)
    t = re.sub(r"\bpH\b", " पी एच ", t)
    t = t.replace("°C", " अंश सेल्सिअस ").replace("°F", " अंश फॅरेनहाइट ")
    t = re.sub(r"(\d+)\s*km/h\b", r"\1 किलोमीटर प्रति तास", t, flags=re.I)
    t = re.sub(r"(\d+)\s*km\b", r"\1 किलोमीटर", t, flags=re.I)
    t = re.sub(r"(\d+)\s*cm\b", r"\1 सेंटीमीटर", t, flags=re.I)
    t = re.sub(r"(\d+)\s*mm\b", r"\1 मिलीमीटर", t, flags=re.I)
    t = re.sub(r"(\d+)\s*kg\b", r"\1 किलोग्रॅम", t, flags=re.I)
    t = re.sub(r"(\d+)\s*mg\b", r"\1 मिलीग्रॅम", t, flags=re.I)

    # Roman numerals (II, III, IV -> दोन, तीन, चार)
    t = re.sub(r"\b(?:XII|XI|IX|VIII|VII|VI|IV|III|II)\b",
               lambda m: " " + ROMAN_MAP[m.group(0)] + " ", t)

    # Numbers -> Marathi words
    t = re.sub(r"\d[\d,]*(?:\.\d+)?", lambda m: " " + _num(m) + " ", t)

    # Acronyms & Single English Capitals
    t = re.sub(r"\b[A-Z]{2,}\b",
               lambda m: ABBR.get(m.group(0)) or " ".join(CAPS[c] for c in m.group(0)), t)
    t = re.sub(r"\b[A-Z]\b", lambda m: CAPS[m.group(0)], t)

    t = t.replace("%", " टक्के ")
    t = re.sub(r"[()\[\]{}\"“”‘’'*]", " ", t)
    t = re.sub(r"\s*[-–—/]\s*", ", ", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def sp_q(it, n):
    q_clean = tts_prep(it["q"])
    if not q_clean.endswith(("?", ".", "!", "।")):
        q_clean += "?"
    return f"प्रश्न {nwords(n)}, {q_clean}"


def sp_o(it):
    return " ".join(f"{SAY[i]}! {tts_prep(o)}." for i, o in enumerate(it["options"]))


def sp_opt(it, i):
    # Exclamation mark gives energetic upward pitch on option letter without artificial pause
    return f"{SAY[i]}! {tts_prep(it['options'][i])}."


def sp_a(it):
    i = it["answer"] - 1
    return f"बरोबर उत्तर आहे, {SAY[i]}! {tts_prep(it['options'][i])}."


# ---------- voice ----------
async def _edge(text, voice, rate, pitch, path):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(path)


def write_audio(data, path):
    if data[:4] == b"RIFF":
        with open(path, "wb") as f:
            f.write(data)
        return
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(data)


def _retry_after(text):
    m = re.search(r"retry in ([\d.]+)s", text) or re.search(r'"retryDelay":\s*"(\d+)s"', text)
    return float(m.group(1)) if m else None


def sarvam_tts(text, path, cfg):
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        raise RuntimeError("SARVAM_API_KEY nahi mila")
    body = {
        "text": text[:500],
        "target_language_code": "mr-IN",
        "speaker": cfg.get("sarvam_speaker", "shubh"),
        "model": cfg.get("sarvam_model", "bulbul:v3"),
        "pace": float(cfg.get("sarvam_pace", 1.3)),
        "enable_preprocessing": True,
    }
    r = requests.post("https://api.sarvam.ai/text-to-speech",
                      headers={"api-subscription-key": key, "Content-Type": "application/json"},
                      json=body, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"Sarvam HTTP {r.status_code}: {r.text[:200]}")
    audios = r.json().get("audios") or []
    if not audios:
        raise RuntimeError("Sarvam audio empty")
    with open(path, "wb") as f:
        f.write(base64.b64decode(audios[0]))


def gemini_tts(text, path, cfg):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY workflow me nahi mila")
    style = cfg.get("gemini_style", GSTYLE)
    raw_models = list(cfg.get("gemini_tts_models", []))
    for fb in ["gemini-2.5-flash-preview-tts", "gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"]:
        if fb not in raw_models:
            raw_models.append(fb)
    models = [m for m in raw_models if m not in GDEAD]
    if not models:
        raise RuntimeError("Gemini TTS: saare models ka quota khatam/band, edge-tts par ja rahe hain")
    if GT["t0"] is None:
        GT["t0"] = time.time()
    last = ""
    for model in models:
        use_style = True
        for attempt in range(2):
            if time.time() - GT["t0"] > GBUDGET:
                raise RuntimeError("Gemini TTS ka time budget khatam: " + last)
            part = {"text": text}
            if use_style:
                part["speechMetadata"] = {"style": style}
            body = {"contents": [{"role": "user", "parts": [part]}],
                    "generationConfig": {
                        "responseModalities": ["AUDIO"],
                        "speechConfig": {"voiceConfig": {
                            "voice": cfg.get("gemini_voice", "Puck")}}}}
            try:
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": key}, json=body, timeout=120)
            except requests.RequestException as e:
                last = f"{model} network: {e}"
                time.sleep(5)
                continue
            if r.status_code == 200:
                try:
                    p = r.json()["candidates"][0]["content"]["parts"][0]
                    blob = p.get("inlineData") or p.get("inline_data")
                    write_audio(base64.b64decode(blob["data"]), path)
                    time.sleep(1.5)
                    return
                except (KeyError, IndexError, TypeError):
                    last = f"{model} audio nahi mila: {r.text[:150]}"
                    break
            last = f"{model} HTTP {r.status_code}: {r.text[:200]}"
            print("  ", last)
            if r.status_code == 400 and use_style:
                use_style = False
                continue
            if r.status_code in (403, 404):
                GDEAD.add(model)
                break
            if r.status_code == 429:
                wait = _retry_after(r.text)
                if wait is not None and wait <= 25 and attempt == 0:
                    time.sleep(wait + 1)
                    continue
                GDEAD.add(model)
                print(f"   {model}: quota khatam, ab skip")
                break
            if r.status_code in (500, 503):
                time.sleep(6 * (attempt + 1))
                continue
            break
    raise RuntimeError("Gemini TTS fail: " + last)


def get_speed(cfg):
    return max(1.18, float(cfg.get("atempo", DEFAULT_ATEMPO)))


def tts(text, path, cfg, role="q"):
    if BACKEND == "sarvam":
        return sarvam_tts(text, path, cfg)
    if BACKEND == "gemini":
        return gemini_tts(text, path, cfg)
    # Male voice (ManoharNeural): options & answer me thodi zyada pitch aur speed taaki energetic lage
    voice = EDGE_VOICE
    if role in ("opt", "ans"):
        raw_rate = OPT_RATE
        pitch = OPT_PITCH
    else:
        raw_rate = EDGE_RATE
        pitch = EDGE_PITCH
    last = None
    for _ in range(3):
        try:
            asyncio.run(_edge(text, voice, raw_rate, pitch, path))
            if os.path.getsize(path) > 1000:
                return
        except Exception as e:
            last = e
            time.sleep(3)
    try:
        from gtts import gTTS
        print("  (edge-tts fail, gTTS use hua, awaaz kam natural hogi)")
        gTTS(text=text, lang="mr").save(path)
    except Exception as e:
        raise RuntimeError(f"TTS fail: {last} / {e}")


def clean_clip(raw_mp3, clean_wav, sp):
    """edge-tts ke shuru, beech aur aakhir ke extra silent gaps kaat kar crisp speed lagata hai."""
    af = (
        "silenceremove=start_periods=1:start_duration=0.02:start_threshold=-45dB:"
        "stop_periods=-1:stop_duration=0.14:stop_threshold=-45dB,"
        f"apad=pad_dur=0.04,atempo={sp:.3f}"
    )
    sh(["ffmpeg", "-y", "-i", raw_mp3, "-af", af, "-ar", "44100", "-ac", "2", clean_wav])


# ---------- sawal chunna ----------
def score(it, date):
    s = sum(2 for w in HOOKS if w in it["q"])
    n = len(it["q"])
    if 30 <= n <= 150:
        s += 2
    if "\n" in it["q"]:
        s -= 2
    s += int(hashlib.md5((it["id"] + date).encode()).hexdigest()[:4], 16) / 65535 * 3
    return s


def prep(it, lay, tmp, cfg, n):
    sp = get_speed(cfg)
    base = f"{tmp}/{it['id']}"

    tts(sp_q(it, n), base + "_q_raw.mp3", cfg, role="q")
    clean_clip(base + "_q_raw.mp3", base + "_q.wav", sp)

    for i in range(4):
        tts(sp_opt(it, i), f"{base}_o{i}_raw.mp3", cfg, role="opt")
        clean_clip(f"{base}_o{i}_raw.mp3", f"{base}_o{i}.wav", sp)

    tts(sp_a(it), base + "_a_raw.mp3", cfg, role="ans")
    clean_clip(base + "_a_raw.mp3", base + "_a.wav", sp)

    dq = duration(base + "_q.wav")
    dos = [duration(f"{base}_o{i}.wav") for i in range(4)]
    da = duration(base + "_a.wav")

    # Bilkul tight gaps: sawal ke turant baad option A, aur options ke beech 0.06s
    dur_a = round(dq + 0.12, 2)
    dur_o = [round(d + 0.08, 2) for d in dos]
    dur_c = round(max(1.8, da + 0.35), 2)
    return {"it": it, "lay": lay, "base": base, "durA": dur_a, "durO": dur_o,
            "durC": dur_c, "total": dur_a + sum(dur_o) + TIMER_TOTAL + dur_c}


def choose(items, used, cfg, tmp, date):
    os.makedirs(tmp, exist_ok=True)
    maxsec = cfg.get("max_seconds", 120)
    cands = []
    for it in items:
        if it["id"] in used:
            continue
        lay = layout(it)
        if lay:
            cands.append((score(it, date), it, lay))
    cands.sort(key=lambda x: -x[0])
    print(f"  screen par fit hone wale sawal: {len(cands)}")
    chosen, subjects, total, tries = [], set(), OUTRO_MIN, 0
    for diverse in (True, False):
        for sc, it, lay in cands:
            if len(chosen) >= MAX_Q or tries >= 16:
                break
            if any(c["it"]["id"] == it["id"] for c in chosen):
                continue
            if diverse and it.get("subject") in subjects:
                continue
            tries += 1
            try:
                info = prep(it, lay, tmp, cfg, len(chosen) + 1)
            except Exception as e:
                if BACKEND in ("gemini", "sarvam"):
                    raise
                print("  tts fail:", str(e)[:120])
                continue
            limit = HARD_MAX if len(chosen) < MIN_Q else maxsec
            if total + info["total"] > limit:
                continue
            chosen.append(info)
            subjects.add(it.get("subject"))
            total += info["total"]
    print(f"  {len(chosen)} sawal chune | andaaza {total:.0f} sec")
    return chosen


# ---------- video ----------
def seg_audio(src, delay, dur, out):
    ms = int(delay * 1000)
    f = f"adelay={ms}|{ms},apad"
    sh(["ffmpeg", "-y", "-i", src, "-af", f, "-t", str(dur),
        "-ar", "44100", "-ac", "2", out])


def build(chosen, bk, cfg, host, tmp, out_path):
    sp = get_speed(cfg)
    seq, aud, total = [], [], len(chosen)
    sh(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=1200:duration=0.07",
        "-af", "volume=0.35,apad", "-t", f"{TICK:.2f}", "-ar", "44100", "-ac", "2", f"{tmp}/tick.wav"])
    for n, c in enumerate(chosen, 1):
        it, lay, base = c["it"], c["lay"], c["base"]
        seg_audio(base + "_q.wav", 0.03, c["durA"], f"{tmp}/a{n}A.wav")
        for i in range(4):
            seg_audio(f"{base}_o{i}.wav", 0.02, c["durO"][i], f"{tmp}/a{n}B{i}.wav")
        seg_audio(base + "_a.wav", 0.05, c["durC"], f"{tmp}/a{n}C.wav")
        aud += [f"a{n}A.wav"] + [f"a{n}B{i}.wav" for i in range(4)] + ["tick.wav"] * TIMER + [f"a{n}C.wav"]
        q_frame(it, lay, n, total, "A", None, host, bk, cfg).save(f"{tmp}/q{n}A.png")
        seq.append((f"q{n}A.png", c["durA"]))
        for i in range(4):   # option bolte hi ek-ek karke screen par aata hai
            q_frame(it, lay, n, total, "B", None, host, bk, cfg, nopt=i + 1).save(f"{tmp}/q{n}B{i}.png")
            seq.append((f"q{n}B{i}.png", c["durO"][i]))
        for s in range(TIMER, 0, -1):
            name = f"q{n}T{s}.png"
            q_frame(it, lay, n, total, "T", s, host, bk, cfg).save(f"{tmp}/{name}")
            seq.append((name, round(TICK, 2)))
        q_frame(it, lay, n, total, "C", None, host, bk, cfg).save(f"{tmp}/q{n}C.png")
        seq.append((f"q{n}C.png", c["durC"]))

    raw_mp3 = f"{tmp}/outro_raw.mp3"
    out_wav = f"{tmp}/outro.wav"
    tts(OUTRO_TEXT, raw_mp3, cfg, role="ans")
    clean_clip(raw_mp3, out_wav, sp)
    od = round(max(OUTRO_MIN, duration(out_wav) + 0.45), 2)
    seg_audio(out_wav, 0.05, od, f"{tmp}/a_out.wav")
    aud.append("a_out.wav")
    outro_frame(bk, cfg, host).save(f"{tmp}/outro.png")
    seq.append(("outro.png", od))

    with open(f"{tmp}/list.txt", "w") as f:
        for name, sec in seq:
            f.write(f"file '{name}'\nduration {sec}\n")
        f.write(f"file '{seq[-1][0]}'\n")
    with open(f"{tmp}/alist.txt", "w") as f:
        for name in aud:
            f.write(f"file '{name}'\n")
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", f"{tmp}/alist.txt",
        "-c", "copy", f"{tmp}/all.wav"])
    os.makedirs("out", exist_ok=True)
    # Crisp male broadcast EQ: chest warmth + vocal presence + loudnorm
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", f"{tmp}/list.txt",
        "-i", f"{tmp}/all.wav", "-vf", "fps=30,format=yuv420p",
        "-c:v", "libx264", "-preset", "medium", "-crf", "23",
        "-af", "highpass=f=80,equalizer=f=160:t=q:w=1.2:g=2.5,equalizer=f=3000:t=q:w=1.2:g=2.2,equalizer=f=6500:t=q:w=2.0:g=-2.0,loudnorm=I=-16:TP=-1.5:LRA=11",
        "-c:a", "aac", "-b:a", "128k", "-shortest",
        "-movflags", "+faststart", out_path])
    dur = duration(out_path)
    print(f"  video taiyaar: {out_path} ({dur:.1f} sec)")
    if dur >= 178:
        raise RuntimeError(f"video {dur:.1f} sec ka hai, Shorts 3 minute se kam chahiye")


# ---------- YouTube ----------
class UploadLimit(Exception):
    """YouTube ne channel ki 24 ghante ki upload seema laga di (uploadLimitExceeded)."""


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
        if "uploadLimitExceeded" in r.text:
            raise UploadLimit(r.text[:200])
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
    global BACKEND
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
            backends = []
            if os.environ.get("SARVAM_API_KEY"):
                backends.append("sarvam")
            first = cfg.get("tts", "edge")
            if first not in backends:
                backends.append(first)
            if "edge" not in backends:
                backends.append("edge")
            out = f"out/{sid}.mp4"
            chosen, last_err = None, None
            for be in backends:
                BACKEND = be
                try:
                    shutil.rmtree(tmp, ignore_errors=True)
                    chosen = choose(book_items(bk["data"]), set(used.get(key, [])),
                                    cfg, tmp, date)
                    if len(chosen) < MIN_Q:
                        raise RuntimeError("3 sawal bhi nahi mile")
                    build(chosen, bk, cfg, host, tmp, out)
                    print(f"  awaaz: {be}")
                    break
                except Exception as e:
                    last_err, chosen = e, None
                    print(f"  [{be}] fail: {str(e)[:300]}")
            if not chosen:
                raise last_err or RuntimeError("video nahi bani")
            tok = tok or access_token()
            title = f"{bk['title']} {bk['sub']} PYQ – {len(chosen)} प्रश्न, किती बरोबर? #Shorts"
            desc = (f"📚 संपूर्ण 1000 प्रश्नांची ई-बुक मोफत वाचा 👉 {url}\n\n"
                    f"या व्हिडिओमधील प्रश्न त्याच ई-बुकमधील आहेत. "
                    f"प्रकरणानुसार सराव करा, उत्तर लगेच तपासा.\n\n"
                    f"#SSCCHSL #MarathiExamPyq #Shorts #PYQ #GKGS")
            at = publish_at(date, slot["ist"])
            vid = upload(tok, out, title, desc, at)
            print("  upload ho gaya:", vid)
            ids = [c["it"]["id"] for c in chosen]
            used.setdefault(key, []).extend(ids)
            log.append({"slot": sid, "video": vid, "book": key, "ids": ids, "at": at,
                        "text": f"📚 संपूर्ण 1000 प्रश्नांची ई-बुक मोफत वाचा 👉 {url}",
                        "commented": False})
            save("data/used_in_shorts.json", used)
            save("data/shorts_log.json", log)
        except UploadLimit:
            print("  YouTube upload seema (uploadLimitExceeded): is channel par 24 ghante ki limit lag gayi hai.")
            print("  Baaki slots abhi nahi banenge. 24 ghante baad run dobara chalao (ya channel verify karo).")
            print(f"  Video file Actions ke 'shorts' artifact me hai: {out}")
            failed += 1
            break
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
