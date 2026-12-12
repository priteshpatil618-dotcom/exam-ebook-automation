import asyncio, datetime, functools, glob, hashlib, json, math, os, re
import shutil, subprocess, sys, time, traceback
from urllib.parse import urlparse
import requests
from PIL import Image, ImageDraw, ImageFont, features

W, H = 1080, 1920
XL, XR = 40, 900            # safe zone (daayein taraf YouTube ke buttons hote hain)
MIN_Q, MAX_Q = 3, 5
HARD_MAX = 170              # Shorts 3 minute tak chalte hain
OUTRO_MIN = 6.0
LETTERS = ["अ", "ब", "क", "ड"]
OUTRO_TEXT = ("याची एक हजार प्रश्नांची संपूर्ण ई-बुक डिस्क्रिप्शनमध्ये "
              "दिलेल्या लिंकवर मोफत वाचा. चॅनेल प्रोफाईलमध्येही लिंक आहे.")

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
        if len(lines) * lh <= 316 and all(tlen(l, "b", s) <= QW for l in lines):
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


def header(d, cfg, right):
    shadow_rr(d, [XL, 165, W - XL, 265], 50, CARD)
    d.rounded_rectangle([60, 181, 128, 249], radius=18, fill=PRI)
    ctext(d, "म", "b", 40, 215, WHITE, 60, 128)
    dtext(d, 148, mid_base(215, 38), cfg["channel_name"], "b", 38, INK)
    w = tlen(right, "b", 34)
    dtext(d, W - 70 - w, mid_base(215, 34), right, "b", 34, PRI)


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


def q_frame(it, lay, n, total, phase, tnum, host, cfg):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    header(d, cfg, f"{n}/{total}")
    d.rounded_rectangle([XL, 281, W - XL, 289], radius=4, fill=LINE)
    d.rounded_rectangle([XL, 281, XL + int((W - 2 * XL) * n / total), 289], radius=4, fill=PRI)

    lines, s, lh = lay["qlines"], lay["qs"], lay["qlh"]
    qh = 74 + len(lines) * lh + 30
    block = qh + 18 + 88 + 12 + 478
    top = 305 + min(100, max(0, (1320 - 305 - block) // 2))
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
        dtext(d, XL + 10, mid_base(sy + 44, 40),
              "उत्तर निवडा" if tnum else "पर्याय ऐका", "b", 40, INK)
        if tnum:
            cx, cy = XR - 50, sy + 44
            d.ellipse([cx - 38, cy - 38, cx + 38, cy + 38], fill=CARD, outline=PRI, width=8)
            ctext(d, str(tnum), "b", 40, cy, PRI, cx - 38, cx + 38)
    else:
        d.rounded_rectangle([XL, sy, XR, sy + 88], radius=30, fill=GRNBG, outline=GRN, width=3)
        ctext(d, f"बरोबर उत्तर: {LETTERS[ans]}", "b", 42, sy + 44, GRN)

    oy0 = sy + 88 + 12
    for i in range(4):
        t = oy0 + i * 122
        box = [XL, t, XR, t + 112]
        if phase == "A":
            d.rounded_rectangle(box, radius=30, fill=(236, 238, 245), outline=LINE, width=2)
            continue
        ok = phase == "C" and i == ans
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
        col = MUT if (phase == "C" and not ok) else INK
        for j, l in enumerate(ls):
            dtext(d, cx0 + 64 + 22, line_base(ty + j * lh2, lh2, s2), l, "r", s2, col)

    cta_bar(d, host)
    return finish(im)


def outro_frame(bk, cfg, host):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    header(d, cfg, "मोफत")
    shadow_rr(d, [XL, 330, XR, 960], 50, PRI)
    ctext(d, bk["title"], "b", 100, 450, WHITE)
    ctext(d, bk["sub"], "b", 76, 570, SOFT)
    ctext(d, "1000 प्रश्न", "b", 104, 720, WHITE)
    ctext(d, "20 प्रकरणे · मोफत", "r", 52, 850, SOFT)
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


# ---------- voice ----------
async def _edge(text, voice, rate, path):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate=rate).save(path)


def tts(text, path, cfg):
    last = None
    for _ in range(3):
        try:
            asyncio.run(_edge(text, cfg["voice"], cfg.get("voice_rate", "+0%"), path))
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


def clean_sp(t):
    t = t.replace("\n", ". ")
    t = re.sub(r"[_\.…]{2,}", " रिकामी जागा ", t)
    return t.strip()


def sp_q(it):
    return clean_sp(it["q"])


def sp_o(it):
    return " ".join(f"{LETTERS[i]}, {clean_sp(o)}." for i, o in enumerate(it["options"]))


def sp_a(it):
    i = it["answer"] - 1
    return f"बरोबर उत्तर, {LETTERS[i]}, {clean_sp(it['options'][i])}."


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


def prep(it, lay, tmp, cfg):
    base = f"{tmp}/{it['id']}"
    tts(sp_q(it), base + "_q.mp3", cfg)
    tts(sp_o(it), base + "_o.mp3", cfg)
    tts(sp_a(it), base + "_a.mp3", cfg)
    dq, do, da = (duration(base + k) for k in ("_q.mp3", "_o.mp3", "_a.mp3"))
    dur_a = round(max(2.0, dq + 0.8), 2)
    t = int(min(9, max(5, math.ceil(do + 1.2))))
    dur_c = round(max(2.6, da + 0.9), 2)
    return {"it": it, "lay": lay, "base": base, "durA": dur_a, "T": t,
            "durC": dur_c, "total": dur_a + t + dur_c}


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
                info = prep(it, lay, tmp, cfg)
            except Exception as e:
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
    sh(["ffmpeg", "-y", "-i", src, "-af", f"adelay={ms}|{ms},apad",
        "-t", str(dur), "-ar", "44100", "-ac", "2", out])


def build(chosen, bk, cfg, host, tmp, out_path):
    seq, aud, total = [], [], len(chosen)
    for n, c in enumerate(chosen, 1):
        it, lay, base = c["it"], c["lay"], c["base"]
        seg_audio(base + "_q.mp3", 0.15, c["durA"], f"{tmp}/a{n}A.wav")
        seg_audio(base + "_o.mp3", 0.4, c["T"], f"{tmp}/a{n}B.wav")
        seg_audio(base + "_a.mp3", 0.2, c["durC"], f"{tmp}/a{n}C.wav")
        aud += [f"a{n}A.wav", f"a{n}B.wav", f"a{n}C.wav"]
        q_frame(it, lay, n, total, "A", None, host, cfg).save(f"{tmp}/q{n}A.png")
        seq.append((f"q{n}A.png", c["durA"]))
        for s in range(c["T"], 0, -1):
            name = f"q{n}B{s}.png"
            q_frame(it, lay, n, total, "B", s if s <= 5 else None, host, cfg).save(f"{tmp}/{name}")
            seq.append((name, 1.0))
        q_frame(it, lay, n, total, "C", None, host, cfg).save(f"{tmp}/q{n}C.png")
        seq.append((f"q{n}C.png", c["durC"]))

    mp3 = f"{tmp}/outro.mp3"
    tts(OUTRO_TEXT, mp3, cfg)
    od = round(max(OUTRO_MIN, duration(mp3) + 1.0), 2)
    seg_audio(mp3, 0.2, od, f"{tmp}/a_out.wav")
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
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", f"{tmp}/list.txt",
        "-i", f"{tmp}/all.wav", "-vf", "fps=30,format=yuv420p",
        "-c:v", "libx264", "-preset", "medium", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k", "-shortest",
        "-movflags", "+faststart", out_path])
    dur = duration(out_path)
    print(f"  video taiyaar: {out_path} ({dur:.1f} sec)")
    if dur >= 178:
        raise RuntimeError(f"video {dur:.1f} sec ka hai, Shorts 3 minute se kam chahiye")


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
        print("  comment:", r.status_code)
    except Exception as e:
        print("  comment fail:", e)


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
            chosen = choose(book_items(bk["data"]), set(used.get(key, [])), cfg, tmp, date)
            if len(chosen) < MIN_Q:
                raise RuntimeError("3 sawal bhi nahi mile")
            out = f"out/{sid}.mp4"
            build(chosen, bk, cfg, host, tmp, out)
            tok = tok or access_token()
            title = f"{bk['title']} {bk['sub']} PYQ – {len(chosen)} प्रश्न, किती बरोबर? #Shorts"
            desc = (f"📚 संपूर्ण 1000 प्रश्नांची ई-बुक मोफत वाचा 👉 {url}\n\n"
                    f"या व्हिडिओमधील प्रश्न त्याच ई-बुकमधील आहेत. "
                    f"प्रकरणानुसार सराव करा, उत्तर लगेच तपासा.\n\n"
                    f"#SSCCHSL #MarathiExamPyq #Shorts #PYQ #GKGS")
            vid = upload(tok, out, title, desc, publish_at(date, slot["ist"]))
            print("  upload ho gaya:", vid)
            comment(tok, vid, f"📚 संपूर्ण 1000 प्रश्नांची ई-बुक मोफत वाचा 👉 {url}")
            ids = [c["it"]["id"] for c in chosen]
            used.setdefault(key, []).extend(ids)
            log.append({"slot": sid, "video": vid, "book": key, "ids": ids})
            save("data/used_in_shorts.json", used)
            save("data/shorts_log.json", log)
        except Exception:
            traceback.print_exc()
            failed += 1
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
