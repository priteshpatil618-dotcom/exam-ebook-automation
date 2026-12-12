import asyncio, datetime, functools, glob, hashlib, json, os, re
import shutil, subprocess, sys, time, traceback
from urllib.parse import urlparse
import requests
from PIL import Image, ImageDraw, ImageFont, features

W, H = 1080, 1920
LIMIT = 53.5      # video ki max lambai (second)
OUTRO = 6.0
REVEAL = 1.2      # hare jawab ka time
PLAY_MAX = 6.5    # isse lambi awaaz tez ki jati hai
MAXSPEED = 1.45   # awaaz ki max speed-up
MAXAUD = 10.0     # isse lambi awaaz wale sawal chhode jate hain
MIN_Q = 4
LETTERS = ["अ", "ब", "क", "ड"]
OUTRO_TEXT = ("याची एक हजार प्रश्नांची संपूर्ण ई-बुक डिस्क्रिप्शनमध्ये "
              "दिलेल्या लिंकवर मोफत वाचा. चॅनेल प्रोफाईलमध्येही लिंक आहे.")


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


def cta_button(d, host, FB):
    d.rounded_rectangle([50, 1480, W - 50, 1610], radius=40, fill=(232, 89, 12))
    center(d, "संपूर्ण 1000 प्रश्न मोफत वाचा", mf(FB, 44), 1493, (255, 255, 255))
    hf = mf(FB, 40)
    for sz in [40, 36, 32, 28]:
        hf = mf(FB, sz)
        if hf.getlength(host) <= 940:
            break
    center(d, host, hf, 1548, (255, 235, 210))


def q_frame(it, n, total, reveal, bk, cfg, host, FB, FR):
    im = Image.new("RGB", (W, H), (15, 20, 32))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 140], fill=(23, 30, 46))
    d.text((60, 40), cfg["channel_name"], font=mf(FB, 44), fill=(255, 146, 43))
    cnt = f"{n}/{total}"
    f = mf(FB, 44)
    d.text((W - 60 - f.getlength(cnt), 40), cnt, font=f, fill=(238, 241, 248))
    d.rectangle([0, 140, W, 152], fill=(38, 48, 73))
    d.rectangle([0, 140, int(W * n / total), 152], fill=(232, 89, 12))
    d.text((60, 175), bk["label"], font=mf(FR, 36), fill=(154, 164, 184))
    hook = "किती उत्तरे बरोबर येतात?"
    hf = mf(FB, 48)
    d.text((W - 60 - hf.getlength(hook), 168), hook, font=hf, fill=(255, 146, 43))

    f, lines, s = fit(it["q"], FB, 880, 420, [64, 58, 52, 46, 42, 38, 34])
    lh = int(s * 1.4)
    qh = len(lines) * lh + 70
    d.rounded_rectangle([50, 250, W - 50, 250 + qh], radius=36,
                        fill=(23, 30, 46), outline=(38, 48, 73), width=3)
    y = 285
    for ln in lines:
        d.text((90, y), ln, font=f, fill=(255, 255, 255))
        y += lh

    oy = max(250 + qh + 45, 700)
    for i, o in enumerate(it["options"]):
        top = oy + i * 152
        ok = reveal and (i + 1 == it["answer"])
        dim = reveal and not ok
        fill = (22, 163, 74) if ok else (23, 30, 46)
        line = (74, 222, 128) if ok else (38, 48, 73)
        tc = (255, 255, 255) if not dim else (110, 118, 135)
        d.rounded_rectangle([50, top, W - 50, top + 132], radius=30,
                            fill=fill, outline=line, width=4)
        d.ellipse([80, top + 29, 154, top + 103],
                  fill=(255, 255, 255) if ok else (38, 48, 73))
        lf = mf(FB, 42)
        d.text((117 - lf.getlength(LETTERS[i]) / 2, top + 34), LETTERS[i], font=lf,
               fill=(22, 163, 74) if ok else tc)
        of = mf(FB, 30)
        for sz in [50, 46, 42, 38, 34, 30]:
            of = mf(FB, sz)
            if of.getlength(o) <= 810:
                break
        d.text((190, top + (132 - of.size) // 2 - 8), o, font=of, fill=tc)

    cta_button(d, host, FB)
    return im


def outro_frame(bk, cfg, host, FB, FR):
    im = Image.new("RGB", (W, H), (15, 20, 32))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([110, 300, 970, 1180], radius=50, fill=(232, 89, 12))
    center(d, bk["title"], mf(FB, 110), 400, (255, 255, 255))
    center(d, bk["sub"], mf(FB, 84), 560, (255, 235, 210))
    center(d, "1000 प्रश्न", mf(FB, 104), 720, (255, 255, 255))
    center(d, "20 प्रकरणे · मोफत", mf(FB, 56), 880, (255, 235, 210))
    center(d, "संपूर्ण ई-बुक मोफत वाचा", mf(FB, 66), 1020, (255, 255, 255))
    center(d, "लिंक: डिस्क्रिप्शनमध्ये", mf(FB, 56), 1260, (255, 146, 43))
    center(d, "आणि चॅनेल प्रोफाईलमध्ये", mf(FB, 50), 1345, (238, 241, 248))
    hf = mf(FB, 40)
    for sz in [44, 40, 36, 32, 28]:
        hf = mf(FB, sz)
        if hf.getlength(host) <= 960:
            break
    center(d, host, hf, 1450, (255, 235, 210))
    center(d, cfg["channel_name"], mf(FR, 44), 1550, (154, 164, 184))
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
    if "\n" in it["q"] or len(it["q"]) > 110:
        return False
    return all(len(o) <= 40 for o in it["options"])


def speed(d):
    return min(max(1.0, d / PLAY_MAX), MAXSPEED)


def cost(d):
    return d / speed(d) + 0.5 + REVEAL


def pick(items, used, cache, cfg, tmp, budget=60):
    os.makedirs(tmp, exist_ok=True)
    cand = [it for it in items if it["id"] not in used and short_ok(it)]
    cand.sort(key=lambda x: (len(spoken(x)), hashlib.md5(x["id"].encode()).hexdigest()))
    avail = LIMIT - OUTRO
    chosen, total, calls = [], 0.0, 0
    for it in cand:
        if avail - total < 4.0:
            break
        d = cache.get(it["id"])
        if d is None:
            if calls >= budget:
                break
            calls += 1
            p = f"{tmp}/{it['id']}.mp3"
            try:
                tts(spoken(it), p, cfg, "+30%")
                d = duration(p)
            except Exception as e:
                print("  tts fail:", str(e)[:120])
                continue
            cache[it["id"]] = round(d, 2)
            save("data/short_tts2.json", cache)
        if d > MAXAUD:
            continue
        c = cost(d)
        if total + c > avail:
            continue
        chosen.append(it)
        total += c
    vals = sorted(cache.values())
    if vals:
        short = sum(1 for v in vals if v <= MAXAUD)
        print(f"  awaaz: sabse chhoti {vals[0]:.1f}s | median {vals[len(vals)//2]:.1f}s | "
              f"{MAXAUD:.0f}s se chhoti {short}/{len(vals)}")
    print(f"  {len(chosen)} sawal chune | andaaza {total + OUTRO:.1f} sec | jaanche gaye {len(cache)}")
    return chosen


# ---------- video ----------
def build(items, bk, cfg, host, tmp, out_path):
    FB, FR = find_fonts()
    os.makedirs(tmp, exist_ok=True)
    seq, aud, total = [], [], len(items)
    for n, it in enumerate(items, 1):
        mp3 = f"{tmp}/{it['id']}.mp3"
        if not os.path.exists(mp3):
            tts(spoken(it), mp3, cfg, "+30%")
        d = duration(mp3)
        t = speed(d)
        hold = round(d / t + 0.5, 2)
        slot = round(hold + REVEAL, 2)
        sh(["ffmpeg", "-y", "-i", mp3, "-af",
            f"atempo={t:.3f},adelay=100|100,apad", "-t", str(slot),
            "-ar", "44100", "-ac", "2", f"{tmp}/a{n}.wav"])
        q_frame(it, n, total, False, bk, cfg, host, FB, FR).save(f"{tmp}/q{n}a.png")
        q_frame(it, n, total, True, bk, cfg, host, FB, FR).save(f"{tmp}/q{n}b.png")
        seq += [(f"q{n}a.png", hold), (f"q{n}b.png", REVEAL)]
        aud.append(f"a{n}.wav")
    mp3 = f"{tmp}/outro.mp3"
    tts(OUTRO_TEXT, mp3, cfg, "+10%")
    t = max(1.0, duration(mp3) / (OUTRO - 0.4))
    sh(["ffmpeg", "-y", "-i", mp3, "-af", f"atempo={t:.3f},adelay=100|100,apad",
        "-t", str(OUTRO), "-ar", "44100", "-ac", "2", f"{tmp}/a_out.wav"])
    outro_frame(bk, cfg, host, FB, FR).save(f"{tmp}/outro.png")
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
    dur = duration(out_path)
    print(f"  video taiyaar: {out_path} ({dur:.1f} sec)")
    if dur >= 55:
        raise RuntimeError(f"video {dur:.1f} sec ka hai, 55 se kam chahiye")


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
    cfg = load("site/shorts.json", None)
    state = load("data/blog_state.json", {})
    used = load("data/used_in_shorts.json", {})
    cache = load("data/short_tts2.json", {})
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
            items = pick(book_items(bk["data"]), set(used.get(key, [])), cache, cfg, tmp)
            if len(items) < MIN_Q:
                raise RuntimeError("chhote sawal kam mile, agle run me aur jaanche jayenge")
            out = f"out/{sid}.mp4"
            build(items, bk, cfg, host, tmp, out)
            tok = tok or access_token()
            title = f"{bk['title']} {bk['sub']} PYQ – {len(items)} प्रश्न, किती बरोबर? #Shorts"
            desc = (f"📚 संपूर्ण 1000 प्रश्नांची ई-बुक मोफत वाचा 👉 {url}\n\n"
                    f"या व्हिडिओमधील प्रश्न त्याच ई-बुकमधील आहेत. "
                    f"प्रकरणानुसार सराव करा, उत्तर लगेच तपासा.\n\n"
                    f"#SSCCHSL #MarathiExamPyq #Shorts #PYQ #GKGS")
            vid = upload(tok, out, title, desc, publish_at(date, slot["ist"]))
            print("  upload ho gaya:", vid)
            comment(tok, vid, f"📚 संपूर्ण 1000 प्रश्नांची ई-बुक मोफत वाचा 👉 {url}")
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
