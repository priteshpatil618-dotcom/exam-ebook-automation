"""Audio आणि visuals चा sync: narration मधील प्रत्येक वाक्यांश आवाजातील नेमक्या pause शी जुळवतो.

1) daily_clone.py हे आपोआप वापरते (src/ मध्ये ठेवा), म्हणजे पुढचे सर्व video.
2) आधीच बनलेला video दुरुस्त करायला (आवाज तोच राहतो, फक्त visuals नव्याने लागतात):
      python src/av_sync.py video.mp4 video-spec.json fixed.mp4
   अचूक sync साठी: pip install edge-tts numpy (आवाज Gemini चाच राहतो).
3) पर्याय: edge-tts चाच आवाज वापरायचा असेल तर
      python src/av_sync.py --voice video-spec.json fixed.mp4
"""
import asyncio, difflib, functools, os, re, subprocess, sys, time
from array import array

HOP = .02
STOPS = ".?!।"

def units(text):
    """मजकूर बोलायला लागणारा अंदाजे वेळ (syllable). अंक अक्षरांत कमी पण बोलायला लांब असतात."""
    total = 0.0
    for tok in re.findall(r"\d+|[\u0900-\u097F]+|[A-Za-z]+|[×÷=+√∛²³%]", text):
        if tok.isdigit():
            total += {1: 2, 2: 2.6, 3: 4.5, 4: 6.5}.get(len(tok), 8)
        elif re.match("[\u0900-\u097F]", tok):
            total += max(1, len(re.findall("[\u0904-\u0939\u0958-\u0961]", tok)) - tok.count("\u094d"))
        elif tok.isascii():
            total += max(1, len(re.findall("[aeiouy]+", tok.lower().rstrip("e"))))
        else:
            total += 2
    return total

def weights(text):
    """अक्षर-स्थानापर्यंतचा बोलण्याचा वेळ (syllable); नेहमी वाढत जाणारा."""
    w = [0.0] * len(text)
    for m in re.finditer(r"\d+|[\u0900-\u097F]+|[A-Za-z]+|[×÷=+√∛²³%]", text):
        w[m.start():m.end()] = [units(m.group()) / len(m.group())] * len(m.group())
    total = [0.0]
    for x in w: total.append(total[-1] + x)
    return total

def pauses(pcm, rate, min_len=.12):
    """-> (आवाज सुरू, आवाज संपतो, [(pause सुरू, pause संपतो)])"""
    hop = int(rate * HOP)
    env = [sum(abs(x) for x in pcm[i:i+hop:4]) / max(1, len(pcm[i:i+hop:4])) for i in range(0, len(pcm), hop)]
    thr = .08 * sorted(env)[int(len(env)*.95)] if env else 0
    voiced = [i for i, v in enumerate(env) if v > thr]
    if not voiced: return 0.0, len(pcm)/rate, []
    start, end = voiced[0]*HOP, min(len(pcm)/rate, (voiced[-1]+1)*HOP)
    gaps = [(a*HOP + HOP, b*HOP) for a, b in zip(voiced, voiced[1:]) if (b - a - 1)*HOP >= min_len]
    return start, end, gaps

def align(narration, start, end, gaps):
    """वाक्यांश आणि pause यांची सर्वोत्तम क्रमवार जोडणी (dynamic programming) -> [(phrase index, gap index)]."""
    cuts = [m for m in re.finditer(r"[.?!।,:!]+\s+", narration)]
    edges = [0] + [m.end() for m in cuts] + [len(narration)]
    n, g = len(edges) - 1, len(gaps)
    u = [units(narration[a:b]) for a, b in zip(edges, edges[1:])]
    U = [sum(u[:i]) for i in range(n+1)]
    dead = [0.0]
    for a, b in gaps: dead.append(dead[-1] + b - a)
    speech = max(.1, end - start - dead[-1])
    r = speech / max(1, U[-1])                                   # एका syllable ला सरासरी वेळ
    stop = [narration[m.start()] in STOPS for m in cuts]

    def point(k, j):                                             # j वी pause (0 = सुरुवात, g+1 = शेवट)
        if j == 0: return start, start
        if j == g+1: return end, end
        return gaps[j-1]

    best = {(0, 0): (0.0, None)}
    for k in range(1, n+1):
        for j in ([g+1] if k == n else range(1, g+1)):
            top = None
            for (pk, pj), (cost, _) in list(best.items()):
                if pk >= k or pj >= j: continue
                spoken = point(k, j)[0] - point(pk, pj)[1] - (dead[j-1] - dead[pj])
                want = r * (U[k] - U[pk])
                c = cost + (spoken - want)**2 / (.25*want + .12)
                c += sum(1.2 if stop[i-1] else .3 for i in range(pk+1, k))          # pause न मिळालेली विरामचिन्हे
                c += sum(4 * max(0, b - a - .22) for a, b in gaps[pj:j-1])          # न वापरलेली मोठी pause
                if k < n:
                    a, b = gaps[j-1]
                    c -= (2.5 if stop[k-1] else .8) * min(b - a, .7)
                if top is None or c < top[0]: top = (c, (pk, pj))
            if top: best[(k, j)] = top
    path, node = [], (n, g+1)
    while node:
        path.append(node); node = best[node][1]
    return edges, path[::-1], point

def skeleton(text):
    """जुळवण्यासाठी फक्त व्यंजने/अक्षरे: मात्रा, विरामचिन्हे, spelling मधले छोटे फरक गाळतो. -> (अक्षरे, मूळ स्थान)"""
    keep, at = [], []
    for i, c in enumerate(text.lower()):
        if "\u0904" <= c <= "\u0939" or "\u0958" <= c <= "\u0961" or (c.isascii() and c.isalnum()):
            keep.append(c); at.append(i)
    return "".join(keep), at

@functools.lru_cache(None)
def whisper_model():
    """faster-whisper (pip install faster-whisper). नसेल / download न झाल्यास None."""
    try:
        from faster_whisper import WhisperModel
        return WhisperModel(os.environ.get("SYNC_MODEL") or "small", device="cpu", compute_type="int8")
    except Exception as e:
        print("  sync: whisper uplabdh nahi, fakt pauses varun (andaj):", str(e)[:120])
        return None

def heard_words(pcm, rate, narration):
    """आवाजातील शब्द -> [(शब्द, सुरू, संपतो)]. narration दिले की अंक/इंग्रजी शब्द त्याच रूपात येतात."""
    import numpy as np
    a = np.frombuffer(array("h", pcm).tobytes(), dtype=np.int16).astype(np.float32) / 32768
    n = int(len(a) * 16000 / rate)
    a = np.interp(np.linspace(0, len(a), n, endpoint=False), np.arange(len(a)), a).astype(np.float32)
    segments, _ = whisper_model().transcribe(a, language="mr", word_timestamps=True, initial_prompt=narration,
                                             condition_on_previous_text=False, temperature=0.0)
    return [(w.word, w.start, w.end) for seg in segments for w in (seg.words or [])]

def word_map(words, narration, total, min_cover=.45):
    """ऐकलेले शब्द narration शी जुळवून अक्षर-स्थान -> वेळ. पुरेसे जुळले नाही तर None. -> (at, coverage)"""
    heard, times = "", []
    for w, t0, t1 in words:
        k = skeleton(w)[0]
        for i in range(len(k)):
            times.append((t0 + (t1 - t0) * i / len(k), t0 + (t1 - t0) * (i + 1) / len(k)))
        heard += k
    want, pos = skeleton(narration)
    if not want or not heard: return None, 0.0
    anchors, matched = [], 0
    for m in difflib.SequenceMatcher(None, want, heard, autojunk=False).get_matching_blocks():
        if m.size < 3: continue                                    # एखादे अक्षर योगायोगाने जुळते
        matched += m.size
        anchors += [(pos[m.a + i], times[m.b + i][0]) for i in range(m.size)]
    cover = matched / len(want)
    if cover < min_cover: return None, cover
    clean = [(0, min(words[0][1], anchors[0][1]))]
    for p, t in anchors:
        if p > clean[-1][0]: clean.append((p, max(clean[-1][1], min(total, t))))
    last = max(clean[-1][1], min(total, words[-1][2]))
    if len(narration) > clean[-1][0]: clean.append((len(narration), last))

    W = weights(narration)

    def at(p):
        p = min(len(narration), max(0, p))
        for (p0, t0), (p1, t1) in zip(clean, clean[1:]):
            if p <= p1:
                span = W[p1] - W[p0]
                f = (W[int(p)] - W[p0]) / span if span else (p - p0) / max(1, p1 - p0)
                return t0 + (t1 - t0) * min(1.0, max(0.0, f))
        return clean[-1][1]
    return at, cover

# ---------- Gemini चाच आवाज, अचूक वेळ: edge-tts चा "संदर्भ" आवाज (video मध्ये नसतो) + DTW ----------
HOP_D = .02

def features(x, rate):
    """आवाजाची दर 20 ms ची ओळख (MFCC + बदल + आवाजाची ताकद); बोलणाऱ्याचा सूर बराचसा वजा होतो."""
    import numpy as np
    hop, win, nfft = int(rate*HOP_D), int(rate*.04), 2048
    x = np.append(x[0], x[1:] - .97*x[:-1])
    x = np.pad(x, (win//2, win))
    n = max(1, (len(x) - win) // hop)
    frames = np.stack([x[i*hop:i*hop+win] for i in range(n)]) * np.hanning(win)
    power = np.abs(np.fft.rfft(frames, nfft))**2
    mel = lambda f: 2595*np.log10(1 + f/700)
    edges = 700*(10**(np.linspace(mel(80), mel(min(7600, rate/2)), 28)/2595) - 1)
    f = np.fft.rfftfreq(nfft, 1/rate)
    bank = np.stack([np.clip(np.minimum((f-a)/(b-a), (c-f)/(c-b)), 0, None)
                     for a, b, c in zip(edges, edges[1:], edges[2:])])
    logmel = np.log(power @ bank.T + 1e-8)
    k = np.arange(26)
    dct = np.cos(np.pi/26*(k + .5)[None, :]*np.arange(1, 14)[:, None])
    c = logmel @ dct.T
    c = (c - c.mean(0)) / (c.std(0) + 1e-6)
    d = np.gradient(c, axis=0) * 2 if n > 1 else c*0
    e = np.log((frames**2).sum(1) + 1e-8)
    loud = (e > np.percentile(e, 95) - 3.5).astype(float)       # बोलणे / शांतता
    feat = np.hstack([c, d])
    feat /= np.linalg.norm(feat, axis=1, keepdims=True) + 1e-6
    return feat, loud

def dtw_path(a, b):
    """दोन आवाजांचे frames क्रमाने जुळवते -> (path, सरासरी फरक)."""
    import numpy as np
    (fa, la), (fb, lb) = a, b
    cost = (1 - fa @ fb.T) * np.minimum(la[:, None], lb[None, :]) + 1.5*np.abs(la[:, None] - lb[None, :]) + .05
    n, m = cost.shape
    acc = np.full((n+1, m+1), np.inf); acc[0, 0] = 0
    for d in range(2, n+m+1):                                   # तिरप्या रेषेने: numpy ने झटपट
        i = np.arange(max(1, d-m), min(n, d-1) + 1); j = d - i
        best = np.minimum(np.minimum(acc[i-1, j-1], acc[i-1, j] + .1), acc[i, j-1] + .1)
        acc[i, j] = cost[i-1, j-1] + best
    path, i, j = [], n, m
    while i > 0 and j > 0:
        path.append((i-1, j-1))
        step = int(np.argmin((acc[i-1, j-1], acc[i-1, j] + .1, acc[i, j-1] + .1)))
        i, j = i - (step != 2), j - (step != 1)
    return path[::-1], acc[n, m] / len(path)

def warp(ref_pcm, pcm, rate):
    """संदर्भ आवाजातील वेळ -> खऱ्या आवाजातील वेळ. -> (function, फरक)"""
    import numpy as np
    wave = lambda p: np.frombuffer(array("h", p).tobytes(), dtype=np.int16).astype(float) / 32768
    path, score = dtw_path(features(wave(ref_pcm), rate), features(wave(pcm), rate))
    where = {}
    for i, j in path: where.setdefault(i, []).append(j)
    xs = np.array(sorted(where)) * HOP_D
    ys = np.array([max(where[i]) if len(where[i]) > 1 else where[i][0] for i in sorted(where)]) * HOP_D
    start, end, gaps = pauses(pcm, rate, .2)

    def to_real(t):
        y = float(np.interp(t + HOP_D, xs, ys))                  # शब्दाची सुरुवात
        for a, b in gaps:                                        # शांततेत पडले तर पुढचा शब्द सुरू होतो तिथे
            if a - .06 <= y < b + .1: return b
        return min(len(pcm)/rate, max(start, y))
    return to_real, score

def reference_map(pcm, rate, narration):
    """edge-tts संदर्भ + DTW -> अक्षर-स्थान -> वेळ. जमले नाही तर None."""
    try: import edge_tts, numpy                                  # noqa: F401
    except ImportError:
        print("  sync: edge-tts / numpy nahi (pip install edge-tts numpy)"); return None
    try:
        audio, marks = asyncio.run(_speak(narration, os.environ.get("EDGE_VOICE") or "mr-IN-ManoharNeural",
                                          "+12%", "+0Hz"))
        ref = array("h", decode(audio, rate))
        at_ref = exact_map(marks, narration, len(ref)/rate)
        to_real, score = warp(ref, pcm, rate)
        assert score < .65, f"awaaz jamli nahi (farak {score:.2f})"
    except Exception as e:
        print("  sync: reference jamla nahi:", str(e)[:150]); return None
    print(f"  sync: exact (reference alignment, farak {score:.2f})")
    return lambda pos: to_real(at_ref(pos))

def decode(audio, rate):
    return subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"],
                          input=audio, check=True, capture_output=True).stdout

def speech_map(pcm, rate, narration):
    """narration मधील अक्षर-स्थान -> आवाजातील वेळ (sec): reference -> whisper -> pauses."""
    if narration and len(pcm):
        at = reference_map(pcm, rate, narration)
        if at: return at
    if narration and len(pcm) and whisper_model():
        try:
            at, cover = word_map(heard_words(pcm, rate, narration), narration, len(pcm) / rate)
            if at:
                print(f"  sync: whisper ({cover:.0%} julale)"); return at
            print(f"  sync: whisper kami julale ({cover:.0%}), pauses vaparto")
        except Exception as e:
            print("  sync: whisper error, pauses vaparto:", str(e)[:120])
    return pause_map(pcm, rate, narration)

def pause_map(pcm, rate, narration):
    """Whisper नसताना: विरामचिन्हे आणि आवाजातील pause जुळवून अंदाज."""
    start, end, gaps = pauses(pcm, rate)
    if not narration: return lambda pos: start
    edges, path, point = align(narration, start, end, gaps)

    segs = []                                                    # (पहिले अक्षर, शेवटचे, [(बोलण्याचे तुकडे)])
    for (k0, j0), (k1, j1) in zip(path, path[1:]):
        t0, t1 = point(k0, j0)[1], point(k1, j1)[0]
        inner = [x for x in gaps if x[0] >= t0 and x[1] <= t1]
        pieces = list(zip([t0] + [b for _, b in inner], [a for a, _ in inner] + [t1]))
        segs.append((edges[k0], edges[k1], pieces))

    W = weights(narration)

    def at(pos):
        pos = min(len(narration), max(0, pos))
        for p0, p1, pieces in segs:
            if pos < p1 or p1 == edges[-1]:
                total = (W[p1] - W[p0]) or 1
                left = min(1.0, max(0.0, W[max(p0, int(pos))] - W[p0]) / total) * sum(b - a for a, b in pieces)
                for a, b in pieces:
                    if left < b - a - 1e-9: return a + left
                    left -= b - a
                return pieces[-1][1]
        return end
    return at

# ---------- अचूक sync: आवाज स्वतःच प्रत्येक शब्दाची वेळ सांगतो (edge-tts) ----------
def exact_map(marks, narration, total):
    """marks = [(शब्द, सुरू, संपतो)] -> अक्षर-स्थान -> वेळ. अंदाज नाही: प्रत्येक शब्दाच्या सुरुवातीला त्याचीच वेळ."""
    pts, cur, hit = [(0, 0.0)], 0, 0
    for word, t0, t1 in marks:
        word = word.strip(" .,?!।:")
        i = narration.find(word, cur, cur + len(word) + 60) if word else -1
        if i < 0: continue
        if i == 0: pts[0] = (0, t0)
        else: pts.append((i, t0))
        pts.append((i + len(word), t1)); cur = i + len(word); hit += 1
    words = len(narration.split())
    assert hit >= .8 * words, f"edge-tts: {words} paiki fakt {hit} shabdanchi vel milali"
    if len(narration) > pts[-1][0]: pts.append((len(narration), min(total, pts[-1][1])))

    def at(p):
        for (p0, t0), (p1, t1) in zip(pts, pts[1:]):
            if p0 <= p < p1: return t0 + (t1 - t0) * (p - p0) / (p1 - p0)
        return pts[-1][1]
    return at

async def _speak(text, voice, speed, pitch):
    import edge_tts
    try: com = edge_tts.Communicate(text, voice, rate=speed, pitch=pitch, boundary="WordBoundary")
    except TypeError: com = edge_tts.Communicate(text, voice, rate=speed, pitch=pitch)   # जुनी आवृत्ती
    audio, marks = bytearray(), []
    async for c in com.stream():
        if c["type"] == "audio": audio += c["data"]
        elif c["type"] == "WordBoundary":                          # वेळ 100 nanosecond मध्ये
            marks.append((c["text"], c["offset"] / 1e7, (c["offset"] + c["duration"]) / 1e7))
    return bytes(audio), marks

def edge_voice(narrations, rate):
    """प्रत्येक scene चा आवाज -> (pcm bytes list, at_pos list)."""
    voice = os.environ.get("EDGE_VOICE") or "mr-IN-ManoharNeural"     # स्त्री आवाज: mr-IN-AarohiNeural
    speed, pitch = os.environ.get("EDGE_RATE") or "+12%", os.environ.get("EDGE_PITCH") or "+4Hz"
    slices, maps = [], []
    for n, text in enumerate(narrations):
        for attempt in range(4):
            try:
                audio, marks = asyncio.run(_speak(text, voice, speed, pitch))
                assert audio and marks, "rikama awaaz / shabdanchya vela nahit"
                break
            except ImportError: sys.exit("edge-tts install nahi: pip install edge-tts")
            except Exception as e:
                if attempt == 3: sys.exit(f"edge-tts chalale nahi (scene {n+1}): {str(e)[:200]}")
                time.sleep(5 * (attempt + 1))
        raw = decode(audio, rate)
        keep = int((marks[-1][2] + .3) * rate) * 2                 # शेवटची लांब शांतता कापा
        raw = raw[:keep]
        slices.append(raw); maps.append(exact_map(marks, text, len(raw) / 2 / rate))
    return slices, maps

def revoice(spec_path, out):
    """तयार spec पासून नवीन video: नवा आवाज + शब्दागणिक अचूक visuals."""
    import json
    os.environ["VOICE_ENGINE"] = "edge"
    import daily_clone as dc
    import shorts
    os.makedirs("tmp", exist_ok=True)
    dc.build(json.load(open(spec_path, encoding="utf-8")), shorts.load("site/shorts.json", {}), out)

def retime(video, spec_path, out):
    """बनलेल्या video चा आवाज तसाच ठेवून visuals त्याच्याशी पुन्हा जुळवतो."""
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

    # scene कुठे संपते: जिथे सर्वात लांब pause आणि बोलण्याच्या लांबीचा अंदाज जुळतो
    start, end, gaps = pauses(pcm, rate, .5)
    total = len(pcm) / rate
    U = [units(x) for x in narrs]
    dead = lambda t: sum(min(b, t) - a for a, b in gaps if a < t)
    r = (end - start - dead(end)) / sum(U)
    n, g = len(scenes), len(gaps)
    best = {(0, -1): (0.0, None)}
    for k in range(1, n):
        for j in range(g):
            for (pk, pj), (cost, _) in list(best.items()):
                if pk != k-1 or pj >= j: continue
                t0 = gaps[pj][1] if pj >= 0 else start
                t1 = gaps[j][0]
                spoken = t1 - t0 - (dead(t1) - dead(t0))
                c = cost + (spoken - r*U[k-1])**2 / (.25*r*U[k-1] + .2) - 6*min(gaps[j][1]-gaps[j][0], 1.2)
                if (k, j) not in best or c < best[(k, j)][0]: best[(k, j)] = (c, (pk, pj))
    ends = [(cost + (end - gaps[j][1] - (dead(end) - dead(gaps[j][1])) - r*U[-1])**2 / (.25*r*U[-1] + .2), (k, j))
            for (k, j), (cost, _) in best.items() if k == n-1]
    assert ends, "scene chya pauses sapadlya nahit: ha video ya spec cha ahe ka?"
    node, picks = min(ends)[1], []
    while node[0]:
        picks.append(node[1]); node = best[node][1]
    bounds = [0.0] + [gaps[j][1] - .08 for j in picks[::-1]] + [total]     # पुढचे वाक्य सुरू होताच scene बदलते

    bg = dc.background(); bg.alpha_composite(dc.brand_layer())
    os.makedirs("tmp", exist_ok=True)
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{dc.W}x{dc.H}", "-r", str(dc.FPS), "-i", "-", "-i", video, "-map", "0:v", "-map", "1:a",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-tune", "animation", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    done = 0
    for scene, narr, t0, t1 in zip(scenes, narrs, bounds, bounds[1:]):
        frames = round(t1*dc.FPS) - done; done += frames
        dc.render_scene(proc.stdin, bg, scene, narr, pcm[int(t0*rate):int(t1*rate)], rate, frames)
        print(f"  scene {t0:6.2f} - {t1:6.2f}  {scene.get('heading', '')}")
    proc.stdin.close()
    assert proc.wait() == 0
    print("video:", out)

if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--voice":
        revoice(*sys.argv[2:]); sys.exit()
    if len(sys.argv) != 4: sys.exit(__doc__)
    retime(*sys.argv[1:])
