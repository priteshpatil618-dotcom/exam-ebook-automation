import asyncio, datetime, functools, glob, hashlib, json, os, re
import shutil, subprocess, sys, time, traceback
import requests
from PIL import Image, ImageDraw, ImageFont, features

W, H = 1080, 1920
SLOT = 3.9       # har sawal ka total time
HOLD = 2.95      # jawab dikhne se pehle ka time
AUD_MAX = 2.8    # voiceover ka max time
OUTRO = 5.0
LETTERS = ["अ", "ब", "क", "ड"]
OUTRO_TEXT = ("याची एक हजार प्रश्नांची संपूर्ण ई-बुक डिस्क्रिप्शनमध्ये "
              "दिलेल्या लिंकवर मोफत वाचा.")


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


# ---------- fonts / drawing ----------
def find_fonts():
    fs = sorted(glob.glob("/usr/share/fonts/**/NotoSansDevanagari*.ttf", recursive=True))
    fs = [f for f in fs if "UI" not in f] or fs
    if not fs:
        raise SystemExit("Devanagari font nahi mila")
    bold = next((f for f in fs if "Bold" in f and "Semi" not in f and "Extra" not in f), fs[0])
    reg = next((f for f in fs if "Regular" in f), fs[0])
    return bold, reg


@functools.lru_cache(maxsize=None)
def mf(path, size):
    return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)


def wrap(text, f, maxw):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for w in para.split():
            t = (cur + " " + w).strip()
            if f.getlength(t) <= maxw:
                cur = t
            else:
                if cur:
                    lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def fit(text, path, maxw, maxh, sizes, lh=1.4):
    for s in sizes:
        f = mf(path, s)
        lines = wrap(text, f, maxw)
        if len(lines) * s * lh <= maxh:
            return f, lines, s
    f = mf(path, sizes[-1])
    return f, wrap(text, f, maxw), sizes[-1]


def center(d, text, f, y, fill, width=W):
    d.text(((width - f.getlength(text)) / 2, y), text, font=f, fill=fill)


def q_frame(it, n, total, reveal, bk, cfg, FB, FR):
    im = Image.new("RGB", (W, H), (15, 20, 32))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 140], fill=(23, 30, 46))
    d.text((60, 40), cfg["channel_name"], font=mf(FB, 44), fill=(255, 146, 43))
    cnt = f"{n}/{total}"
    f = mf(FB, 44)
    d.text((W - 60 - f.getlength(cnt), 40), cnt, font=f, fill=(238, 241, 248))
    d.rectangle([0, 140, W, 152], fill=(38, 48, 73))
    d.rectangle([0, 140, int(W * n / total), 152], fill=(232, 89, 12))
    d.text((60, 185), bk["label"], font=mf(FR, 38), fill=(154, 164, 184))

    f, lines, s = fit(it["q"], FB, 880, 420, [66, 60, 54, 48, 44, 40, 36])
    lh = int(s * 1.4)
    qh = len(lines) * lh + 70
    d.rounded_rectangle([50, 250, W - 50, 250 + qh], radius=36,
                        fill=(23, 30, 46), outline=(38, 48, 73), width=3)
    y = 285
    for ln in lines:
        d.text((90, y), ln, font=f, fill=(255, 255, 255))
        y += lh

    oy = max(250 + qh + 50, 720)
    for i, o in enumerate(it["options"]):
        top = oy + i * 157
        ok = reveal and (i + 1 == it["answer"])
        dim = reveal and not ok
        fill = (22, 163, 74) if ok else (23, 30, 46)
        line = (74, 222, 128) if ok else (38, 48, 73)
        tc = (255, 255, 255) if not dim else (110, 118, 135)
        d.rounded_rectangle([50, top, W - 50, top + 135], radius=30,
                            fill=fill, outline=line, width=4)
        d.ellipse([80, top + 30, 155, top + 105],
                  fill=(255, 255, 255) if ok else (38, 48, 73))
        lf = mf(FB, 42)
        d.text((117 - lf.getlength(LETTERS[i]) / 2, top + 36), LETTERS[i], font=lf,
               fill=(22, 163, 74) if ok else tc)
        of = mf(FB, 30)
        for sz in [50, 46, 42, 38, 34, 30]:
            of = mf(FB, sz)
            if of.getlength(o) <= 810:
                break
        d.text((190, top + (135 - of.size) // 2 - 8), o, font=of, fill=tc)

    foot = "संपूर्ण 1000 प्रश्न · डिस्क्रिप्शनमधील लिंकवर मोफत वाचा"
    ff, fl, _ = fit(foot, FB, 960, 60, [36, 32, 28])
    center(d, fl[0], ff, 1470, (255, 146, 43))
    return im


def outro_frame(bk, cfg, FB, FR):
    im = Image.new("RGB", (W, H), (15, 20, 32))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([140, 330, 940, 1130], radius=50, fill=(232, 89, 12))
    d.rounded_rectangle([140, 330, 200, 1130], radius=30, fill=(180, 60, 5))
    center(d, bk["title"], mf(FB, 110), 450, (255, 255, 255))
    center(d, bk["sub"], mf(FB, 84), 610, (255, 235, 210))
    center(d, "1000 प्रश्न", mf(FB, 96), 760, (255, 255, 255))
    center(d, "20 प्रकरणे · मोफत", mf(FB, 56), 920, (255, 235, 210))
    center(d, "संपूर्ण ई-बुक मोफत वाचा", mf(FB, 64), 1230, (255, 146, 43))
    center(d, "लिंक: डिस्क्रिप्शनमध्ये", mf(FB, 56), 1330, (238, 241, 248))
    center(d, cfg["channel_name"], mf(FR, 44), 1440, (154, 164, 184))
    return im


# ---------- voice ----------
async def _edge(text, voice, rate, path):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate=rate).save(path)


def tts(text, path, cfg, rate):
    last = None
    for _ in range(3):
        try:
            asyncio.run(_edge(text, cfg["voice"], rate, path))
            if os.path.getsize(path) > 1000:
                return
        except Exception as e:
            last = e
            time.sleep(3)
    try:
        from gtts import gTTS
        gTTS(text=text, lang="mr").save(path)
    except Exception as e:
        raise RuntimeError(f"TTS fail: {last} / {e}")


def spoken(it):
    q = re.sub(r"[_\.…]{2,}", " ", it["q"].replace("\n", " ")).strip()
    return q + " " + ", ".join(o.strip() for o in it["options"]) + "."


def short_ok(it):
    if "\n" in it["q"] or len(it["q"]) > 70:
        return False
    if any(len(o) > 30 for o in it["options"]):
        return False
    return len(it["q"]) + sum(len(o) for o in it["options"]) <= 90


def pick(items, used, cache, cfg, tmp, need, budget=150):
    os.makedirs(tmp, exist_ok=True)
    order = sorted(items, key=lambda x: hashlib.md5(x["id"].encode()).hexdigest())
    chosen, calls = [], 0
    for it in order:
        if len(chosen) >= need:
            break
        if it["id"] in used or not short_ok(it):
            continue
        c = cache.get(it["id"])
        if c == 0:
            continue
        if c is None:
            if calls >= budget:
                continue
            calls += 1
            p = f"{tmp}/{it['id']}.mp3"
            try:
                tts(spoken(it), p, cfg, "+30%")
                d = duration(p)
            except Exception as e:
                print("  tts fail:", str(e)[:120])
                continue
            cache[it["id"]] = round(d, 2) if d <= AUD_MAX * 1.25 else 0
            save("data/short_tts.json", cache)
            if cache[it["id"]] == 0:
                continue
        chosen.append(it)
    ok_total = sum(1 for v in cache.values() if v)
    print(f"  chhote sawal mile {len(chosen)}/{need} | jaanche gaye {len(cache)} | kul short-layak {ok_total}")
    return chosen


# ---------- video ----------
def build(items, bk, cfg, tmp, out_path):
    FB, FR = find_fonts()
    os.makedirs(tmp, exist_ok=True)
    seq, aud, total = [], [], len(items)
    for n, it in enumerate(items, 1):
        mp3 = f"{tmp}/{it['id']}.mp3"
        if not os.path.exists(mp3):
            tts(spoken(it), mp3, cfg, "+30%")
        t = max(1.0, duration(mp3) / AUD_MAX)
        sh(["ffmpeg", "-y", "-i", mp3, "-af",
            f"atempo={t:.3f},adelay=100|100,apad", "-t", str(SLOT),
            "-ar", "44100", "-ac", "2", f"{tmp}/a{n}.wav"])
        q_frame(it, n, total, False, bk, cfg, FB, FR).save(f"{tmp}/q{n}a.png")
        q_frame(it, n, total, True, bk, cfg, FB, FR).save(f"{tmp}/q{n}b.png")
        seq += [(f"q{n}a.png", HOLD), (f"q{n}b.png", round(SLOT - HOLD, 2))]
        aud.append(f"a{n}.wav")
    mp3 = f"{tmp}/outro.mp3"
    tts(OUTRO_TEXT, mp3, cfg, "+10%")
    t = max(1.0, duration(mp3) / (OUTRO - 0.4))
    sh(["ffmpeg", "-y", "-i", mp3, "-af", f"atempo={t:.3f},adelay=100|100,apad",
        "-t", str(OUTRO), "-ar", "44100", "-ac", "2", f"{tmp}/a_out.wav"])
    outro_frame(bk, cfg, FB, FR).save(f"{tmp}/outro.png")
    seq.append(("outro.png", OUTRO))
    aud.append("a_out.wav")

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
    print(f"  video taiyaar: {out_path} ({duration(out_path):.1f} sec)")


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
                        "tags": ["SSC CHSL", "Marathi", "PYQ", "Shorts", "Marathi Exam PYQ"],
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
    cfg = load("site/shorts.json", None)
    state = load("data/blog_state.json", {})
    used = load("data/used_in_shorts.json", {})
    cache = load("data/short_tts.json", {})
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
        print(f"[{sid}] book={key}")
        tmp = f"tmp/{slot['name']}"
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            items = pick(book_items(bk["data"]), set(used.get(key, [])), cache,
                         cfg, tmp, cfg["per_video"])
            if len(items) < cfg["per_video"]:
                raise RuntimeError("chhote sawal kam hain, agle run me aur jaanche jayenge")
            out = f"out/{sid}.mp4"
            build(items, bk, cfg, tmp, out)
            tok = tok or access_token()
            title = f"{bk['title']} {bk['sub']} PYQ – {len(items)} प्रश्न #Shorts"
            desc = (f"📚 संपूर्ण 1000 प्रश्नांची ई-बुक मोफत वाचा 👉 {url}\n\n"
                    f"#SSCCHSL #MarathiExamPyq #Shorts #PYQ")
            vid = upload(tok, out, title, desc, publish_at(date, slot["ist"]))
            print("  upload ho gaya:", vid)
            comment(tok, vid, f"संपूर्ण 1000 प्रश्नांची ई-बुक मोफत वाचा 👉 {url}")
            used.setdefault(key, []).extend(i["id"] for i in items)
            log.append({"slot": sid, "video": vid, "book": key,
                        "ids": [i["id"] for i in items]})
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
