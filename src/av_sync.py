"""Gemini आवाज + आधीच माहीत असलेली Marathi script -> प्रत्येक शब्दाची सुरुवात/शेवट (CTC forced alignment).

ASR / अंदाज नाही: Meta MMS चे acoustic model दर 20 ms ला अक्षरांची शक्यता देते आणि दिलेला मजकूर त्यावर
सर्वोत्तम क्रमाने बसवला जातो (Viterbi).  Model: MahmoudAshraf/mms-300m-1130-forced-aligner
(license CC-BY-NC 4.0: फक्त non-commercial वापर).

लागणारे:  pip install torch --index-url https://download.pytorch.org/whl/cpu
          pip install "transformers<5" uroman numpy

daily_clone.py हे आपोआप वापरते. तयार video पुन्हा जुळवायला (आवाज तोच राहतो):
          python src/av_sync.py video.mp4 video-spec.json fixed.mp4
"""
import functools, math, os, re, subprocess, sys
from array import array

MODEL = os.environ.get("SYNC_MODEL") or "MahmoudAshraf/mms-300m-1130-forced-aligner"
STEP = .02                                           # model चे एक frame = 20 ms

# ---------- script -> बोलले जाणारे शब्द ----------
MR = ("शून्य एक दोन तीन चार पाच सहा सात आठ नऊ दहा अकरा बारा तेरा चौदा पंधरा सोळा सतरा अठरा एकोणीस वीस "
      "एकवीस बावीस तेवीस चोवीस पंचवीस सव्वीस सत्तावीस अठ्ठावीस एकोणतीस तीस एकतीस बत्तीस तेहतीस चौतीस पस्तीस "
      "छत्तीस सदतीस अडतीस एकोणचाळीस चाळीस एक्केचाळीस बेचाळीस त्रेचाळीस चव्वेचाळीस पंचेचाळीस सेहेचाळीस "
      "सत्तेचाळीस अठ्ठेचाळीस एकोणपन्नास पन्नास एक्कावन्न बावन्न त्रेपन्न चोपन्न पंचावन्न छप्पन्न सत्तावन्न "
      "अठ्ठावन्न एकोणसाठ साठ एकसष्ट बासष्ट त्रेसष्ट चौसष्ट पासष्ट सहासष्ट सदुसष्ट अडुसष्ट एकोणसत्तर सत्तर "
      "एक्काहत्तर बाहत्तर त्र्याहत्तर चौऱ्याहत्तर पंच्याहत्तर शहात्तर सत्याहत्तर अठ्ठ्याहत्तर एकोणऐंशी ऐंशी "
      "एक्क्याऐंशी ब्याऐंशी त्र्याऐंशी चौऱ्याऐंशी पंच्याऐंशी शहाऐंशी सत्त्याऐंशी अठ्ठ्याऐंशी एकोणनव्वद नव्वद "
      "एक्क्याण्णव ब्याण्णव त्र्याण्णव चौऱ्याण्णव पंच्याण्णव शहाण्णव सत्त्याण्णव अठ्ठ्याण्णव नव्याण्णव").split()
EN = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
      "seventeen eighteen nineteen").split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
SYMBOLS = {"×": "गुणिले", "÷": "भागिले", "+": "अधिक", "−": "वजा", "=": "बरोबर", "%": "टक्के",
           "√": "square root", "∛": "cube root", "²": "square", "³": "cube",
           "₹": "रुपये", "°": "डिग्री", "π": "पाय"}

def number_words(n, lang):
    if lang == "mr":
        if n < 100: return MR[n]
        for size, name in ((10**7, "कोटी"), (10**5, "लाख"), (1000, "हजार")):
            if n >= size:
                return f"{number_words(n//size, lang)} {name}" + (f" {number_words(n % size, lang)}" if n % size else "")
        h, r = divmod(n, 100)
        head = "शंभर" if n == 100 else MR[h] + "शे"
        return head + (f" {MR[r]}" if r else "")
    if n < 20: return EN[n]
    if n < 100: return TENS[n//10 - 2] + (f" {EN[n % 10]}" if n % 10 else "")
    for size, name in ((10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= size:
            return f"{number_words(n//size, lang)} {name}" + (f" {number_words(n % size, lang)}" if n % size else "")

def spoken(token, lang):
    """एका शब्दाचे बोलले जाणारे रूप (अंक -> शब्द)."""
    def num(m):
        whole, _, frac = m.group().replace(",", "").partition(".")
        out = number_words(int(whole), lang)
        if frac: out += (" पूर्णांक " if lang == "mr" else " point ") + " ".join(number_words(int(d), lang) for d in frac)
        return f" {out} "
    token = re.sub(r"\d+(?:,\d+)*(?:\.\d+)?", num, token)
    for s, w in SYMBOLS.items(): token = token.replace(s, f" {w} ")
    return token

@functools.lru_cache(None)
def uroman():
    import uroman as ur
    return ur.Uroman()

def romanize(text):
    return re.sub(r"[^a-z']", "", uroman().romanize_string(text, lcode="mar").lower())

# ---------- model ----------
@functools.lru_cache(None)
def model():
    import torch
    from transformers import AutoFeatureExtractor, AutoModelForCTC, AutoTokenizer
    torch.set_num_threads(os.cpu_count() or 2)
    net = AutoModelForCTC.from_pretrained(MODEL).eval()
    vocab = AutoTokenizer.from_pretrained(MODEL).get_vocab()
    blank = vocab.get("<blank>", net.config.pad_token_id)
    return net, AutoFeatureExtractor.from_pretrained(MODEL), vocab, blank

def emissions(pcm, rate):
    """आवाज -> (log probability [frames x अक्षरे], vocab, blank). मोठा आवाज तुकड्यांत (बाजूचा संदर्भ ठेवून)."""
    import numpy as np, torch
    net, extract, vocab, blank = model()
    raw = subprocess.run(["ffmpeg", "-v", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "-",
                          "-f", "f32le", "-ar", "16000", "-"], input=array("h", pcm).tobytes(),
                         capture_output=True, check=True).stdout
    wave = np.frombuffer(raw, np.float32)
    wave = (wave - wave.mean()) / (wave.std() + 1e-7) if extract.do_normalize else wave
    size, ctx, out = 20*16000, 2*16000, []
    for s in range(0, len(wave), size):
        a, b = max(0, s - ctx), min(len(wave), s + size + ctx)
        piece = wave[a:b]
        if len(piece) < 800: piece = np.pad(piece, (0, 800 - len(piece)))
        with torch.inference_mode():
            logp = torch.log_softmax(net(torch.from_numpy(piece.copy())[None]).logits[0], -1).numpy()
        first = (s - a) // 320
        out.append(logp[first: first + (min(len(wave), s + size) - s) // 320])
    return np.concatenate(out), vocab, blank

# ---------- CTC forced alignment ----------
def viterbi(logp, tokens, blank):
    """logp [T x V] वर tokens क्रमाने बसवतो -> प्रत्येक token साठी (पहिला frame, शेवटचा frame, सरासरी probability)."""
    import numpy as np
    T, N = len(logp), len(tokens)
    states = np.full(2*N + 1, blank); states[1::2] = tokens
    S = len(states)
    skip = np.zeros(S, bool)                          # मधला blank वगळता येतो (दोन अक्षरे वेगळी असतील तरच)
    skip[3::2] = states[3::2] != states[1:-2:2]
    score = np.full(S, -np.inf); score[0] = logp[0, blank]; score[1] = logp[0, states[1]]
    back = np.zeros((T, S), np.int8)
    for t in range(1, T):
        step = np.full(S, -np.inf); step[1:] = score[:-1]
        jump = np.full(S, -np.inf); jump[2:] = score[:-2]; jump[~skip] = -np.inf
        options = np.stack([score, step, jump])
        choice = options.argmax(0)
        back[t] = choice
        score = options[choice, np.arange(S)] + logp[t, states]
    s = S - 1 if score[S-1] >= score[S-2] else S - 2
    assert np.isfinite(score[s]), "alignment jamle nahi: script awaajapeksha khup lamb aahe"
    frames = [[] for _ in range(N)]
    for t in range(T - 1, -1, -1):
        if s % 2: frames[s // 2].append(t)
        s -= int(back[t, s])
    return [(f[-1], f[0], float(np.exp(logp[f, tokens[i]].mean()))) for i, f in enumerate(frames)]

def align_words(pcm, rate, text):
    """-> [(मूळ text मधील अक्षर-स्थान, शब्द, सुरू sec, संपतो sec, विश्वास)]"""
    logp, vocab, blank = emissions(pcm, rate)
    words = [(m.start(), m.group()) for m in re.finditer(r"\S+", text)]
    best = None
    for lang in ("mr", "en"):                         # आवाज अंक मराठीत की इंग्रजीत वाचतो ते audio ठरवतो
        tokens, spans = [], []
        for pos, w in words:
            ids = [vocab[c] for c in romanize(spoken(w, lang)) if c in vocab]
            if ids:
                spans.append((pos, w, len(tokens), len(tokens) + len(ids))); tokens += ids
        assert tokens, "script madhe bolnyasarkhe shabd nahit"
        hit = viterbi(logp, tokens, blank)
        total = sum(h[2] for h in hit) / len(hit)
        if best is None or total > best[0]:
            best = (total, [(pos, w, hit[a][0]*STEP, (hit[b-1][1] + 1)*STEP,
                             sum(h[2] for h in hit[a:b]) / (b - a)) for pos, w, a, b in spans])
        if not re.search(r"\d", text): break
    total, out = best
    assert total >= float(os.environ.get("SYNC_MIN_SCORE") or .25), \
        f"alignment vishwas khup kami ({total:.2f}): awaaz aani script julat nahit"
    return out

def word_times(words, length):
    """align_words चे निकाल -> अक्षर-स्थान -> वेळ. शब्दाच्या सुरुवातीला तंतोतंत त्याच शब्दाची वेळ."""
    pts = [(0, words[0][2])]
    for pos, w, t0, t1, _ in words:
        if pos: pts.append((pos, t0))
        else: pts[0] = (0, t0)
        pts.append((pos + len(w), t1))
    pts.append((max(length, pts[-1][0]) + 1, pts[-1][1]))

    def at(p):
        for (p0, a), (p1, b) in zip(pts, pts[1:]):
            if p0 <= p < p1: return a + (b - a) * (p - p0) / (p1 - p0)
        return pts[-1][1]
    at.exact = True                                   # timeline() शब्दाआधी काहीही हलवत नाही
    at.words = words
    return at

def speech_map(pcm, rate, narration):
    """एका scene चा आवाज + script -> अक्षर-स्थान -> वेळ. अंदाजाकडे गुपचूप जात नाही: जमले नाही तर थांबतो."""
    try:
        return word_times(align_words(pcm, rate, narration), len(narration))
    except ImportError as e:
        sys.exit(f"sync sathi package nahi: {e.name}. Workflow madhe torch, transformers, uroman install kara.")

# ---------- संपूर्ण video ची वेळ ----------
def plan(pcm, rate, narrs, fps):
    """संपूर्ण आवाज एकदाच align -> प्रत्येक scene साठी (at, सुरू sec, संपतो sec, frames).
    scene ची सीमाही शब्दांच्या वेळेवरून ठरते, आवाज चुकीच्या जागी कापला गेला असला तरी visual शब्दासोबत राहते."""
    words = align_words(pcm, rate, " ".join(narrs))
    per, offset = [], 0
    for narr in narrs:
        part = [(p - offset, w, a, b, c) for p, w, a, b, c in words if offset <= p < offset + len(narr)]
        assert part, "ek scene sathi shabd sapadle nahit: ha video ya spec cha aahe ka?"
        per.append(part); offset += len(narr) + 1
    score = sum(w[4] for w in words) / len(words)
    weak = ", ".join(f"{w[1]}@{w[2]:.1f}s({w[4]:.2f})" for w in sorted(words, key=lambda w: w[4])[:5])
    print(f"  sync: CTC forced alignment, {len(words)} shabd, vishwas {score:.2f}; sarvat kami: {weak}")

    ends = [max(prev[-1][3], nxt[0][2] - .08) for prev, nxt in zip(per, per[1:])] + [len(pcm) / rate]
    out, done = [], 0
    for narr, part, end in zip(narrs, per, ends):
        t0 = done / fps                                # गोलाई साचू नये म्हणून खरी frame वेळ
        last = len(out) == len(narrs) - 1
        frames = (math.ceil(end * fps) if last else round(end * fps)) - done
        done += frames
        at = word_times([(p, w, a - t0, b - t0, c) for p, w, a, b, c in part], len(narr))
        out.append((at, t0, done / fps, frames))
    return out

# ---------- तयार video पुन्हा जुळवणे ----------
def retime(video, spec_path, out):
    import json
    import daily_clone as dc
    import shorts
    rate = shorts.RATE
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"],
                         check=True, capture_output=True).stdout
    pcm = array("h"); pcm.frombytes(raw)
    spec = json.load(open(spec_path, encoding="utf-8"))
    scenes = spec["scenes"] + [dc.outro(spec)]
    narrs = [shorts.tts_prep(s["narration"]) for s in scenes]
    timing = plan(pcm, rate, narrs, dc.FPS)

    bg = dc.background(); bg.alpha_composite(dc.brand_layer())
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{dc.W}x{dc.H}", "-r", str(dc.FPS), "-i", "-", "-i", video, "-map", "0:v", "-map", "1:a",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-tune", "animation", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    for scene, narr, (at, t0, t1, frames) in zip(scenes, narrs, timing):
        print(f"  scene {t0:6.2f} - {t1:6.2f}  {scene.get('heading', '')}")
        dc.render_scene(proc.stdin, bg, scene, narr, pcm[int(t0*rate):int(t1*rate)], rate, frames, at, t0)
    proc.stdin.close()
    assert proc.wait() == 0
    print("video:", out)

if __name__ == "__main__":
    if len(sys.argv) != 4: sys.exit(__doc__)
    try: retime(*sys.argv[1:])
    except ImportError as e:
        sys.exit(f"sync sathi package nahi: {e.name}. torch, transformers, uroman install kara.")
