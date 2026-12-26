"""रोज एक video: Release मधील video चे नवीन version; संपल्यावर पुस्तकातील प्रश्न (त्याच topic च्या style मध्ये)."""
import ast, base64, collections, functools, glob, hashlib, io, json, math, operator, os, random, re, subprocess, sys, time, wave
from array import array
from fractions import Fraction
import requests
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import shorts

W, H, FPS = 720, 1280, 30
# Marathi Exam PYQ चा कायमचा (locked) brand theme. MINT = cyan रेषा, AMB = golden heading/highlight
INK, PANEL, WHITE, DIM = (15, 23, 42), (16, 30, 46), (248, 250, 252), (148, 163, 184)
MINT, AMB = (56, 224, 248), (255, 196, 61)
CARD_EDGE, CTA = (56, 189, 248), (250, 204, 21)
PINK, VIOLET, BLUE = (251, 113, 133), (167, 139, 250), (96, 165, 250)
BG_TOP, BG_BOTTOM, GRID = (11, 19, 32), (6, 10, 18), (20, 38, 56)
COL = {"white": WHITE, "mint": MINT, "amber": AMB, "pink": PINK, "dim": DIM}
TAG, SLOT_IST = "source-videos", "12:30"
SPECS = "data/specs/*.json"                  # हाताने तयार lesson: Gemini ने लिहिण्याची गरज नाही
PENDING = "data/clone_pending.json"          # तयार spec: पुढच्या run मध्ये Gemini quota पुन्हा खर्च नको
LOG, FAILED, STYLES, TOPICS = "data/clone_log.json", "data/clone_failed.json", "data/clone_styles.json", "data/clone_topics.json"
BOOK = "data/book_mathreason.json"
# नाव बदलल्यास workflow मध्ये GEMINI_MODELS="a,b,c" द्या
MODELS = [m.strip() for m in (os.environ.get("GEMINI_MODELS") or
          "gemini-3.8-flash,gemini-3.6-flash,gemini-3-flash-preview").split(",") if m.strip()]
# lite model फक्त सोप्या कामासाठी (topic वर्गीकरण); spec / drawing / QA साठी कधीही नाही
LITE_MODEL = "gemini-3.5-flash-lite"
ASK_TIMEOUT = 150
CAPTIONS = os.environ.get("SHOW_CAPTIONS") == "true"     # खालचे subtitle: default बंद
ASK_BUDGET = 900                             # एका प्रश्नासाठी busy असताना जास्तीत जास्त एकूण वेळ (sec)
SPENT = set()                                # आजचा quota संपलेले models
SLOW = collections.Counter()                 # model -> सलग busy / timeout

# YouTube Shorts safe zone (720x1280): वर search/back, उजवीकडे Like/Comment, खाली title/channel
CX = 320                                   # डावीकडे सरकलेला मध्य
BRAND_Y, TAG_Y, HEAD_Y = 108, 154, 220
BODY = (40, 268, 600, 884)                 # x0, y0, x1, y1
CAP_Y, CAP_W = 938, 540

class Unavailable(Exception):
    """quota / network / model बंद — हा video चा दोष नाही, failed मध्ये मोजू नका."""

# ---------- Release ----------
def gh(url, **kw):
    tok = os.environ.get("SOURCE_TOKEN") or os.environ.get("GITHUB_TOKEN", "")
    h = {"Authorization": "Bearer " + tok, "Accept": kw.pop("accept", "application/vnd.github+json")}
    for attempt in range(3):
        try:
            r = requests.get(url, headers=h, timeout=600, **kw)
            if r.status_code < 500 and r.status_code != 429:
                r.raise_for_status(); return r
            err = f"GitHub {r.status_code}"
        except (requests.ConnectionError, requests.Timeout) as e:
            err = str(e)
        time.sleep(10 * (attempt + 1))
    raise Unavailable(err)

def release_videos():
    repo = os.environ.get("SOURCE_REPO") or os.environ["GITHUB_REPOSITORY"]
    rel = gh(f"https://api.github.com/repos/{repo}/releases/tags/{TAG}").json()
    assets, page = [], 1
    while True:
        part = gh(rel["assets_url"], params={"per_page": 100, "page": page}).json()
        assets += part
        if len(part) < 100: break
        page += 1
    natural = lambda s: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", s)]
    return sorted((a for a in assets if a["name"].lower().endswith((".mp4", ".mov", ".webm"))),
                  key=lambda a: (a["created_at"], natural(a["name"])))

# ---------- Gemini ----------
def key():
    return {"x-goog-api-key": os.environ["GEMINI_API_KEY"]}

def gemini_file(path):
    size = os.path.getsize(path)
    mime = {"mov": "video/quicktime", "webm": "video/webm"}.get(path.rsplit(".", 1)[-1].lower(), "video/mp4")
    try:
        r = requests.post("https://generativelanguage.googleapis.com/upload/v1beta/files",
            headers={**key(), "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
                     "X-Goog-Upload-Header-Content-Length": str(size),
                     "X-Goog-Upload-Header-Content-Type": mime},
            json={"file": {"display_name": "source"}}, timeout=60)
        r.raise_for_status()
        with open(path, "rb") as f:
            r = requests.post(r.headers["X-Goog-Upload-URL"], data=f, timeout=900,
                headers={"X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize"})
        r.raise_for_status()
        info = r.json()["file"]
        for _ in range(90):
            if info.get("state") == "ACTIVE": return info["uri"]
            if info.get("state") == "FAILED": raise ValueError("Gemini ne video process nahi kiya")
            time.sleep(5)
            info = requests.get(f"{shorts.GEMINI_API}/{info['name']}", headers=key(), timeout=60).json()
    except requests.RequestException as e:
        raise Unavailable(f"file upload: {e}")
    raise Unavailable("video processing timeout")

DEVDIG = str.maketrans("०१२३४५६७८९", "0123456789")

def norm(o):
    """Marathi आकडे (१२३) -> English (123), सर्वत्र."""
    if isinstance(o, str): return o.translate(DEVDIG)
    if isinstance(o, list): return [norm(x) for x in o]
    if isinstance(o, dict): return {k: norm(v) for k, v in o.items()}
    return o

def json_values(t):
    """मजकुरातील सर्व JSON object / array (आधीचा-नंतरचा जास्तीचा मजकूर सोडून)."""
    dec, i = json.JSONDecoder(), 0
    while i < len(t):
        if t[i] in "{[":
            try:
                o, end = dec.raw_decode(t, i)
                yield o; i = end; continue
            except ValueError: pass
        i += 1

def parse_json(r, want=("scenes", "maths")):
    """want मधील किमान एक key असलेला object. अर्धवट JSON मधला आतला तुकडा स्वीकारत नाही."""
    ps = r.json()["candidates"][0]["content"]["parts"]
    t = "".join(p.get("text", "") for p in ps if not p.get("thought")).strip()
    for o in json_values(t):
        if isinstance(o, list):
            # QA ने {"problems": [...]} ऐवजी थेट array दिला तर
            if "problems" in want and all(isinstance(x, dict) and "fix" in x for x in o):
                return norm({"problems": o})
            o = next((x for x in o if isinstance(x, dict) and any(k in x for k in want)), None)
        if isinstance(o, dict) and any(k in o for k in want):
            return norm(o)
    raise ValueError("object nahi")

def ask(parts, want=("scenes", "maths"), lite_ok=False):
    errs, bad, dead, overloaded = [], 0, set(), False
    models = [m for m in MODELS if "lite" not in m]
    if lite_ok: models.append(LITE_MODEL)
    deadline = time.time() + ASK_BUDGET
    for wait in (0, 20, 45, 90, 150, 150):           # 429/503 साठी थांबून पुन्हा
        if wait:
            if time.time() + wait > deadline: break
            print(f"  Gemini busy, {wait}s thambto"); time.sleep(wait)
        busy = False
        for model in sorted(models, key=lambda m: SLOW[m]):     # वारंवार अडकणारा model मागे
            if model in dead or model in SPENT: continue
            try:
                r = requests.post(f"{shorts.GEMINI_API}/models/{model}:generateContent", headers=key(),
                    timeout=ASK_TIMEOUT,
                    json={"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json"}})
            except requests.RequestException as e:
                busy = overloaded = True; SLOW[model] += 1
                errs.append(f"{model}: {e}"); print(" ", errs[-1][:160]); continue
            if r.status_code == 200:
                try:
                    out = parse_json(r, want); SLOW[model] = 0; return out
                except (KeyError, IndexError, TypeError, ValueError) as e:
                    bad += 1; errs.append(f"{model}: bad json {e}"); print(" ", errs[-1][:160]); continue
            errs.append(f"{model}: {r.status_code} {r.text[:200]}"); print(f"  {model}: {r.status_code}")
            if r.status_code == 429 and "PerDay" in r.text:      # थांबून उपयोग नाही
                SPENT.add(model); overloaded = True; print(f"  {model}: aajcha quota sampla"); continue
            if r.status_code in (429, 500, 502, 503, 504): busy = overloaded = True; SLOW[model] += 1
            else: dead.add(model); print(" ", errs[-1])          # 404 / 400 / 403: पुन्हा प्रयत्न नको
        if not busy: break
    # एखादा model busy / timeout असेल तर तो video चा दोष नाही
    if bad and not overloaded: raise ValueError("Gemini ne chukicha JSON dila")
    raise Unavailable(errs[-1] if errs else "model nahi")

# ---------- prompts ----------
EXAMPLE_SCENES = [
 {"heading": "∛4,913 = ?", "style": "big", "narration": "4,913 चे घनमूळ किती? कॅल्क्युलेटर विसरा. फक्त 3 सेकंदात उत्तर.",
  "caption": "*3 सेकंदात* उत्तर", "items": [
   {"kind": "crossed", "text": "Calculator", "strike_cue": "विसरा", "cue": "कॅल्क्युलेटर"},
   {"kind": "stopwatch", "text": "3 सेकंद", "cue": "फक्त 3 सेकंदात"}]},
 {"heading": "शेवटचा अंक", "style": "pill", "narration": "4,913 मध्ये शेवटचा अंक 3, उलटा होऊन 7. आता शेवटचे 3 अंक लपवा.",
  "caption": "*3 → 7*", "items": [
   {"kind": "digits", "number": "4913", "split": 3, "cue": "4,913 मध्ये", "mark_cue": "शेवटचा अंक 3", "cover_cue": "3 अंक लपवा"},
   {"kind": "mapping", "top": ["2", "3", "7", "8"], "bottom": ["2", "3", "7", "8"], "cue": "उलटा होऊन",
    "links": [{"a": 1, "b": 2, "color": "amber", "cue": "उलटा होऊन 7"}]}]},
 {"heading": "√87 = ?", "style": "big", "narration": "9 गुणिले 9 म्हणजे 81 चौकोन. 6 उरले. हे काठावर वाटा.",
  "caption": "81 चौकोन, *6 उरले*", "items": [
   {"kind": "tiles", "side": 9, "extra": 6, "center": "81", "extra_label": "6 उरले", "strip_label": "{1|3}",
    "cue": "9 गुणिले 9", "extra_cue": "6 उरले", "strip_cue": "काठावर वाटा"},
   {"kind": "eq", "text": "9 + *{6|18}*", "cue": "काठावर"}]},
 {"heading": "300 चे 5%", "style": "big", "narration": "दोन शून्य कापा. मग 3 गुणिले 5. उत्तर 15.", "caption": "दोन *शून्य* कापा",
  "items": [{"kind": "cancel", "parts": ["3", "00", " × ", "5", "%"], "strikes": [{"part": 1, "cue": "दोन शून्य कापा"}],
             "cue": "दोन शून्य"}, {"kind": "eq", "text": "3 × 5 = *15*", "size": 72, "cue": "3 गुणिले 5"}]}]

SCHEMA = """Return ONLY JSON:
{"maths": true, "lesson_type": "numeric|concept", "source_visuals": ["short note of each visual device, in order"],
 "topic": "english-slug like cube-root", "title": "Marathi topic title, max 40 chars", "energy": "calm|friendly|energetic",
 "recap": "one-line formula or rule for the end card, max 30 chars",
 "source_beats": ["every teaching point of the original, one entry per example / formula / step, in order"],
 "scenes": [{"heading": "max 22 chars", "style": "pill|big", "narration": "simple spoken Marathi", "beats": [0],
             "caption": "max 40 chars, key words in *stars*", "items": [ITEM, ...]}],
 "checks": [["12*18/(18-12)", 36]], "answer_option": 0}

TEXT MARKUP (any visible text): √{87} draws a real root sign, {6|18} draws a stacked fraction, *5* highlights in amber.
Every ITEM and sub-step has "cue" = an exact 2-5 word phrase copied from that scene's narration, spoken at the moment
it should appear. ITEM kinds (use the SPECIALISED kind whenever the original shows such a visual):
 {"kind":"eq","text":"√{87} = 9 + *{1|3}*","size":64,"color":"white"}     maths lines and formulas (size up to 96)
 {"kind":"line","text":"short statement","size":40,"color":"white|mint|amber|pink|dim"}
 {"kind":"tiles","side":9,"extra":6,"center":"81","extra_label":"6 उरले","strip_label":"{1|3}","extra_cue":"..",
   "strip_cue":".."}   square of side x side unit tiles (side 2-15), leftover tiles beside it, edges light up
 {"kind":"cancel","parts":["3","00"," × ","5","%"],"strikes":[{"part":1,"cue":".."}]}  big expression, parts get struck
 {"kind":"decimal","digits":"486","hop_cues":["..",".."],"result":"4.86","result_cue":".."}  point hops left per cue
 {"kind":"hand","hands":[{"up":[1,1,1,1,1],"thumb":"left|right","labels":["90°","60°","45°","30°","0°"],
   "boxes":["16","8","4","2","1"],"highlight":[4],"counts":["","","","",""]}],"states":[{"cue":"..","hands":[...]}]}
   1 or 2 cartoon hands. All 5-element lists are LEFT TO RIGHT as drawn. up 0 = finger folded. labels = bubbles above
   fingers, boxes = small squares under them, counts = numbers on the fingers. Each state replaces the whole picture.
 {"kind":"triangle","cevians":2,"horizontals":0,"base_cue":"number the base parts","side_cue":"number the horizontal
   levels","shade":[0,1],"shade_cue":".."}  triangle counting. For a hook showing many: {"kind":"triangle",
   "figures":[{"cevians":1},{"horizontals":2}]}
 {"kind":"ptable","cols":["0°","30°","45°","60°","90°"],"rows":["sin","cos","tan"],
   "cells":[{"r":0,"c":0,"v":"0"},{"r":0,"c":1,"v":"{1|2}","cue":".."}]}  table that fills up. Cells already filled in
   an earlier scene are repeated WITHOUT cue.
 {"kind":"chips","labels":["केंद्र","त्रिज्या"],"done":1,"add":[{"index":1,"cue":".."}]}  progress checklist (max 10)
 {"kind":"steps","title":"3 पायऱ्या","steps":[{"text":"..","cue":".."}]}   numbered rule box (max 4)
 {"kind":"scatter","texts":["6-8 REAL short formulas / facts of this topic"],"fade_cue":".."}   HOOK visual: the formulas
   pop in one by one ("so many to memorise?") and go faint at fade_cue. "texts" is REQUIRED.
 {"kind":"card","label":"max 3 words","value":"number + unit","icon":"none|person|both","highlight":false,
   "final":"answer text","final_cue":".."}   person icons ONLY for people/workers
 {"kind":"digits","number":"5832","split":3,"left_label":"..","right_label":"..","mark_cue":"highlight last digit",
   "cover_cue":"hide the last split digits","cover_text":"लपवा"}
 {"kind":"mapping","top":["0","1"],"bottom":["0","1"],"top_label":"..","bottom_label":"..",
   "links":[{"a":1,"b":0,"color":"amber","cue":".."}]}   (a, b are indexes)
 {"kind":"numberline","points":[{"v":1,"label":"1³"},{"v":8,"label":"2³"}],"marker":{"v":4,"label":"4"},"marker_cue":".."}
 {"kind":"stopwatch","text":"3 सेकंद"}   {"kind":"crossed","text":"Calculator","strike_cue":".."}
 {"kind":"tag","text":"उदाहरण 1","color":"mint|amber|pink"}   small label above the heading
 {"kind":"frac","top":"12 × 18","bottom":"18 − 12","result_top":"216","result_bottom":"6"}
 {"kind":"bars","bars":[{"label":"..","value":12,"text":"..","extra":{"value":6,"text":"6 फरक"}}]}
 {"kind":"table","rows":[["1³","1"]]}  (max 9)   {"kind":"grid","columns":10,"rows":[{"count":2,"color":"mint"}]}
 {"kind":"answer","text":".."}   {"kind":"comment","text":".."}   {"kind":"badge","text":".."}
 {"kind":"hexagon","left_cue":"..","right_cue":"..","center_cue":"..","shade_cue":"..","reciprocal_cue":"..",
   "arrows_cue":"..","highlights":[{"type":"reciprocal|quotient|product|square","vertex":"tan","cue":".."}]}
   trigonometry super hexagon, drawn automatically. vertex = sin|cos|tan|cot|sec|cosec. "square": vertex sin, tan or cot
   picks its identity. The formula of every highlight is written automatically and stays listed (max 3 per scene).
   The three Pythagorean triangles are lightly shaded (from shade_cue if given); use three "square" highlights, one cue
   each, to light them one by one. While only BUILDING the diagram use left_cue (sin, tan, sec), right_cue (cos, cot,
   cosec), center_cue (the 1) and shade_cue, and NO highlights.
 {"kind":"clock","hour":3,"minute":30,"angle_cue":"..","image":"mirror|water","image_cue":".."}  analog clock.
   angle_cue shows the angle between the hands (computed). image + image_cue show the mirror / water image.
 {"kind":"dice","view":"cube","faces":["1","2","3"],"marks":[{"face":0,"cue":".."}]}  faces = top, front, right.
 {"kind":"dice","view":"net","faces":["1","2","3","4","5","6"],"marks":[{"face":0,"cue":".."}]}  cross shaped net:
   face 0 on top of face 2; faces 1,2,3,4 in one row left to right; face 5 under face 2. A mark lights the face AND its
   opposite (pairs 0-5, 1-3, 2-4).
 {"kind":"venn","sets":["चहा","कॉफी"],"regions":{"A":"12","B":"8","AB":"5","outside":"3"},
   "highlights":[{"region":"AB","cue":".."}]}  2 or 3 sets. Region keys: A, B, C = only that set; AB, AC, BC = only those
   two; ABC = all three; outside.
 {"kind":"compass","unit":"किमी","steps":[{"dir":"N|NE|E|SE|S|SW|W|NW","dist":4,"cue":".."}],"distance_cue":".."}
   path from A to B (1-6 steps). distance_cue shows the dotted A-B line, its length is computed.
 {"kind":"pie","unit":"percent|degree","slices":[{"label":"भाडे","value":25,"cue":".."}]}  2-6 slices,
   total at most 100 (percent) or 360 (degree)
 {"kind":"tree","mode":"ci","principal":10000,"rate":10,"years":2,"year_cues":["..",".."],"total_cue":".."}  compound
   interest, years 2 or 3, all amounts computed (rate = % per year)
 {"kind":"tree","mode":"probability","branches":["H","T"],"years":2,"highlights":[{"path":[0,1],"cue":".."}]}  years =
   number of tosses / draws (2 or 3); path = branch index at each level
 {"kind":"alligation","cheaper":20,"dearer":30,"mean":24,"unit":"₹","mean_cue":"..","cross_cue":"..","ratio_cue":".."}
   mixture X diagram; differences and ratio are computed (cheaper < mean < dearer)
 {"kind":"series","terms":["2","6","10","?"],"jumps":[{"from":0,"label":"+4","cue":".."}],"answer":"14",
   "answer_cue":".."}  number or letter series (3-8 terms), jump from term "from" to the next one
 {"kind":"code_map","top":["C","A","T"],"bottom":["E","C","V"],"shifts":[{"index":0,"label":"+2","cue":".."}]}
   coding-decoding (max 9 letters or short words per row)
 {"kind":"track","mode":"opposite|same|boat","a":{"label":"ट्रेन A","speed":60},"b":{"label":"ट्रेन B","speed":40},
   "unit":"किमी/ता","move_cue":"..","relative_cue":".."}  moving objects; relative speed is computed. For "boat":
   a = boat in still water, b = stream (a.speed > b.speed)
 {"kind":"neargap","a":97,"b":96,"a_cue":"..","b_cue":"..","gap_a_cue":"..","gap_b_cue":"..","cross_cue":"..",
   "sub_cue":"..","first_cue":"..","mul_cue":"..","last_cue":"..","carry_cue":"..","answer_cue":".."}
   multiplying two numbers 80-99 by their gaps from 100. ONE animated board that does all 3 steps (numbers fly into
   boxes, gaps, dashed cross arrow, both calculations, first/last digit slots, carry, answer). Use it for every such
   worked example: ONE scene per example, never split the steps over scenes, add no eq/line/drawing beside it. All
   numbers are computed. Cues must be phrases of this narration in this order.
 {"kind":"area","a":97,"b":96,"square_cue":"..","cut_a_cue":"..","cut_b_cue":"..","corner_cue":"..","sum_cue":"..",
   "total_cue":".."}   WHY that trick works: 100x100 tile square, two strips are cut off, the corner cut twice is added
   back, equations build up. a, b 80-99. ONE scene, no other visual beside it.
 {"kind":"cubes","cue":".."}   the cubes of 1 to 9 as cards popping in one by one (nothing to fill in)
 {"kind":"cuberoot","n":12167,"split_cue":"..","last_cue":"..","pair_cue":"..","unit_cue":"..","drop_cue":"..",
   "line_cue":"..","high_cue":"..","low_cue":"..","tens_cue":"..","answer_cue":".."}   cube root of a perfect cube
   (2-digit root). ONE animated board: split off the last 3 digits, circle the last digit, last digit of the root,
   cross out, number line between two cubes, first digit, answer. ONE scene per example, never split it, add no
   eq/line beside it. Cues are phrases of this narration in this order. In the viewer's turn give only "n" and
   "split_cue". For the 0-9 last digit table use "mapping" with links (color "amber" only for the swapped pairs).
 {"kind":"drawing","height":420,"shapes":[SHAPE,...]}  free diagram (geometry, circle parts, chips, lamps, machines).
   Canvas 600 wide x height (max 520), origin top-left, angles in degrees clockwise from 3 o'clock. SHAPE has "cue",
   optional "until" (phrase when it disappears) and "dim":true (faint, already explained). A shape with NO cue is
   visible from the start of the scene: use this to carry the diagram over from the previous scene, so that one figure
   keeps growing across scenes like the original.
   SHAPE "t" MUST be exactly one of: circle, line, poly, arc, sector, segment, dot, node, pill, text. Any other value
   (rect, path, arrow, ellipse, image ...) is rejected: draw a rectangle as "poly", an arrow as "line" shapes.
   {"t":"circle","cx":,"cy":,"r":,"color":,"fill":false}  {"t":"line","x1":,"y1":,"x2":,"y2":,"color":}
   {"t":"poly","points":[[x,y],...],"color":,"fill":true}  {"t":"arc","cx":,"cy":,"r":,"a0":,"a1":,"color":}
   {"t":"sector","cx":,"cy":,"r":,"a0":,"a1":,"color":}  {"t":"segment",same fields as sector: region cut off by a chord}
   {"t":"dot","cx":,"cy":,"color":}  {"t":"node","cx":,"cy":,"label":"sin","color":}
   {"t":"pill","x":,"y":,"text":"त्रिज्या","color":}  {"t":"text","x":,"y":,"text":"..","size":28,"color":}

Rules: 4 to 18 scenes, at most 6 items per scene (split crowded ideas into more scenes), 90-380 narration words in
total. One big central visual per scene, little text. The screen must never be empty: the first item's cue is in the
first few words. No outro/subscribe scene. ALL digits 0-9. All visible text Marathi (A/B/x/sin allowed).
"checks": arithmetic (numbers, + - * / **, sqrt(), cbrt()) with values, covering every numeric answer shown; rounded
answers must be within 0.005. For a pure "concept" lesson (e.g. parts of a circle, coding, series of letters, venn or
dice logic) checks may be [].
Scene order: hook, rule, worked examples, recap, viewer's turn (new question + comment item) — following the original.
NO SUBTITLES are shown: everything the viewer must read is in the items. Never name any colour in narration or text (the
video uses its own colours); say "रंगवलेला भाग" instead. If the original explains with hands, a table, a pizza-like
picture or another drawing, use that item ("hand" with one state per example, "drawing", ...) from the FIRST attempt.
NO REPETITION: hexagon, alligation, clock, tree, tiles, track, frac, compass, series, code_map, venn, pie, table and steps
write their own text and formulas. NEVER add an "eq" or "line" item that repeats or rewrites a formula, ratio, total or
result that such a visual already shows (e.g. no "sin = {1|cosec}" under a hexagon reciprocal highlight).
SYNC: a highlight, mark or cue appears ONLY while the narration is saying exactly that fact. A scene that only introduces
or builds a diagram has no highlights and no formulas.
VIEWER'S TURN (last scene): show only the clear question (an "eq" ending in "= ?", or a question figure with its unknown
as "?") and a "comment" item. No highlights, no formula, rule, hint or answer on screen, in the caption or in narration.
PACE: something new must appear or light up every 2 to 4 seconds (about every 6-10 narration words). Give the cues for
that, spread evenly through each narration; split a long explanation into more cues or scenes.
HOOK: the first scene shows the real problem (real formulas with "scatter" texts, a real big expression, or the real
figure), never decorative shapes.
Style example scenes (copy the style only, never the content or numbers):
""" + json.dumps(EXAMPLE_SCENES, ensure_ascii=False)

VIDEO_PROMPT = """Watch this maths short carefully, scene by scene, both picture and sound. First list its visual
devices in "source_visuals". Then make an ORIGINAL Marathi lesson that teaches the same method with the same kind of
visuals and teaching rhythm. Write every sentence yourself (do not translate line by line), use completely NEW example
numbers and a fresh hook sentence, and never use the creator's name, brand, website, slogans or follow lines. Where the
facts are fixed (trig values, names of circle parts) keep the facts correct and use your own explanation and examples.
Set "maths": false only if it is not a maths or reasoning lesson. Also add "energy".
FIRST write "source_beats": watch to the end and list EVERY teaching point, one entry for each example, formula, step,
shortcut and recap point (if a rule is shown with 3 examples, that is 3 entries). THEN make scenes that cover all of them
in the same order; each scene lists the indexes it teaches in "beats". Never summarise ("so we get 6 formulas"): say and
show each one, exactly as many as the original does. Narration must be about as long as the original's and explain WHY /
HOW each step works as clearly as the original, in an excited news-anchor style with short punchy sentences.
For every scene of the original, note what is on screen at each spoken sentence and keep that pairing: build-up sentences
show the figure being built, rule sentences light exactly the parts named. Do not copy its colours, brand or wording.
""" + SCHEMA

def book_prompt(it, style):
    return f"""Explain this exam question as a maths-trick short in Marathi.
Question: {it['q']}
Options: {it['options']}
Book answer: option {it['answer']}
Book explanation: {it.get('explanation', '')}
Solve it yourself first and put your option number in "answer_option". Set "maths": false if it cannot be
verified or needs a figure that no ITEM kind can draw. Teach it exactly in the style of this earlier lesson on the same
topic (same scene order, same kinds of visuals, same teaching rhythm) but with this question's own numbers:
{json.dumps(style['spec'], ensure_ascii=False)}
""" + SCHEMA

# ---------- तपासणी ----------
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Pow: operator.pow}
FUNCS = {"sqrt": math.sqrt, "cbrt": lambda v: math.copysign(abs(v) ** (1 / 3), v)}
REQUIRED = {"eq": ["text"], "line": ["text"], "tiles": ["side"], "cancel": ["parts"], "decimal": ["digits"],
    "hand": ["hands"], "triangle": [], "ptable": ["cols", "rows"], "chips": ["labels"], "steps": ["steps"],
    "scatter": [], "card": ["label", "value"], "digits": ["number"], "mapping": ["top", "bottom"],
    "numberline": ["points"], "stopwatch": ["text"], "crossed": ["text"], "tag": ["text"], "frac": ["top", "bottom"],
    "bars": ["bars"], "table": ["rows"], "grid": [], "answer": ["text"], "comment": ["text"], "badge": ["text"],
    "drawing": ["shapes"], "linkbtn": [], "savebtn": [], "brandpill": [], "subscribe": [],
    "hexagon": [], "clock": ["hour", "minute"], "dice": ["faces"], "venn": ["sets"], "compass": ["steps"],
    "pie": ["slices"], "tree": ["years"], "alligation": ["cheaper", "dearer", "mean"], "series": ["terms"],
    "code_map": ["top", "bottom"], "track": ["a", "b"],
    "neargap": ["a", "b"], "area": ["a", "b"],
    "cuberoot": ["n"], "cubes": []}
SHAPES = {"circle","line","poly","arc","sector","segment","dot","node","pill","text"}

HEX = ["tan", "sin", "cos", "cot", "cosec", "sec"]      # डावीकडून घड्याळाच्या दिशेने
HEX_SQUARE = {"sin": ((1, 2, None), "sin²θ + cos²θ = 1"), "tan": ((0, None, 5), "1 + tan²θ = sec²θ"),
              "cot": ((None, 3, 4), "1 + cot²θ = cosec²θ")}
DIRS = {"N": (0, -1), "NE": (1, -1), "E": (1, 0), "SE": (1, 1), "S": (0, 1), "SW": (-1, 1), "W": (-1, 0),
        "NW": (-1, -1)}
VENN_KEYS = {2: {"A", "B", "AB", "outside"}, 3: {"A", "B", "C", "AB", "AC", "BC", "ABC", "outside"}}
STEP_OP = re.compile(r"^\s*([+\-−×÷])\s*(\d+(?:\.\d+)?)\s*$")

def num(v):
    """'1,000' / 60 -> float"""
    return float(str(v).replace(",", ""))

def fmt(v):
    return str(int(round(v))) if abs(v - round(v)) < 1e-9 else f"{v:.2f}".rstrip("0").rstrip(".")

def step_ok(a, label, b):
    """'+4' सारखी उडी a पासून b देते का? तपासता न येणाऱ्या (उदा. ?, ×2+1) साठी True."""
    m = STEP_OP.match(str(label))
    if not m: return True
    op, n = m.group(1), float(m.group(2))
    a, b = str(a).strip(), str(b).strip()
    if re.fullmatch("[A-Z]", a) and re.fullmatch("[A-Z]", b):
        if op not in "+-−": return True
        return (ord(a) + int(n if op == "+" else -n) - ord(b)) % 26 == 0
    try: x, y = num(a), num(b)
    except ValueError: return True
    if op == "÷" and n == 0: return False
    got = x + n if op == "+" else x - n if op in "-−" else x * n if op == "×" else x / n
    return abs(got - y) <= .006

def calc(n):
    if isinstance(n, ast.Constant) and type(n.value) in (int, float): return n.value
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub): return -calc(n.operand)
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS and len(n.args) == 1:
        return FUNCS[n.func.id](calc(n.args[0]))
    if isinstance(n, ast.BinOp) and type(n.op) in OPS:
        a, b = calc(n.left), calc(n.right)
        if isinstance(n.op, ast.Pow) and abs(b) > 10: raise ValueError("power motha")
        return OPS[type(n.op)](a, b)
    raise ValueError("expression chalnar nahi")

# ---------- cue शोधणे + आपोआप दुरुस्ती ----------
def find_cue(narr, cue):
    """tts_prep केलेल्या narration मध्ये cue कुठे आहे (timeline आणि तपासणी दोघांसाठी एकच नियम). नसेल तर -1."""
    c = shorts.tts_prep(str(cue or "")).strip(" .,?!।:")
    words = c.split()
    for probe in (c, " ".join(words[:2]), words[0] if words else ""):
        p = narr.find(probe) if probe else -1
        if p >= 0: return p
    return -1

QUIZ_HEAD = re.compile("ओळखा|तुमची पाळी|आता तुम्ही|सोडवून पाहा")
RELATION = re.compile("गुणिले|गुणाकार|भागिले|भागाकार|बरोबर|म्हणजे|अधिक|वर्ग|बेरीज|छेद|व्यस्त|समोर|शेजार|[×÷=+/²]")
ALIAS = {"sin": "साइन|साईन", "cos": "कॉस", "tan": "टॅन", "cot": "कॉट", "sec": "सेक", "cosec": "कोसेक"}
TRIG = re.compile("sin|cos|tan|cot|sec")
# हे builders स्वतःचा मजकूर / सूत्र लिहितात: त्याखाली तेच पुन्हा नको
SELF_TEXT = {"hexagon", "alligation", "clock", "tree", "tiles", "track", "frac", "compass", "code_map", "series",
             "venn", "pie", "decimal", "digits", "card", "bars", "table", "ptable", "steps", "neargap", "area", "cuberoot", "cubes"}
TEXT_LOG = None      # list असेल तर text() काढलेला प्रत्येक मजकूर यात नोंदवतो

def is_quiz(i, n, scene):
    """शेवटच्या दोन scene पैकी 'तुमची पाळी' वाली."""
    return i >= n - 2 and (any(it.get("kind") == "comment" for it in scene["items"])
                           or bool(QUIZ_HEAD.search(str(scene.get("heading", "")))))

def canon(s):
    """तुलनेसाठी: '*sinθ* = {1|cosecθ}' आणि 'sin = 1/cosec' सारखेच."""
    s = str(s).translate(DEVDIG).lower().replace("(θ)", "").replace("^2", "²").replace("−", "-")
    s = re.sub(r"\{([^{}|]*)\|([^{}|]*)\}", r"\1/\2", s)
    s = re.sub(r"(?<=\d),(?=\d)", "", s)
    return re.sub(r"[*{}θ\s]", "", s)

def hex_parts(h):
    """highlight -> (शिरोबिंदू क्रमांक (None = मधला 1), लिहायचे सूत्र)."""
    i = HEX.index(h["vertex"]); typ = h["type"]
    v = lambda j: HEX[(i+j) % 6]
    if typ == "quotient": return [i, (i+1) % 6, (i+2) % 6], f"{v(0)}θ = {{{v(1)}θ|{v(2)}θ}}"
    if typ == "product": return [(i-1) % 6, i, (i+1) % 6], f"{v(0)}θ = {v(-1)}θ × {v(1)}θ"
    if typ == "reciprocal":
        label = f"{v(0)}θ × {v(3)}θ = 1" if h.get("form") == "product" else f"{v(0)}θ = {{1|{v(3)}θ}}"
        return [i, None, (i+3) % 6], label
    return list(HEX_SQUARE[h["vertex"]][0]), HEX_SQUARE[h["vertex"]][1]

def hex_forms(h):
    """एकाच सूत्राची सर्व रूपे."""
    ids, label = hex_parts(h)
    out = {canon(label)}
    i = HEX.index(h["vertex"]); v = lambda j: HEX[(i+j) % 6]
    if h["type"] == "reciprocal":
        a, b = v(0), v(3)
        out |= {f"{a}=1/{b}", f"{b}=1/{a}", f"{a}×{b}=1", f"{b}×{a}=1", f"1={a}×{b}", f"1={b}×{a}"}
    elif h["type"] == "product":
        out.add(f"{v(0)}={v(1)}×{v(-1)}")
    elif h["type"] == "square":
        left, right = canon(label).split("=")
        a, b = left.split("+")
        out |= {f"{b}+{a}={right}", f"{right}={a}+{b}"}
    return out

def hex_question(h):
    """quiz साठी उत्तर न दाखवणारा प्रश्न."""
    i = HEX.index(h["vertex"]); v = lambda j: HEX[(i+j) % 6] + "θ"
    if h["type"] == "reciprocal": return f"{v(0)} × {v(3)} = ?"
    if h["type"] == "quotient": return f"{{{v(1)}|{v(2)}}} = ?"
    if h["type"] == "product": return f"{v(-1)} × {v(1)} = ?"
    return HEX_SQUARE[h["vertex"]][1].split("=")[0].strip() + " = ?"

def fix_highlights(scene):
    """narration मध्ये ते नाते सांगितलेलेच नसेल तर hexagon highlight काढून टाका (उदा. आकृती बनवणारी scene)."""
    narr = shorts.tts_prep(scene["narration"])
    for it in scene["items"]:
        if it.get("kind") != "hexagon": continue
        keep = []
        for h in it.get("highlights") or []:
            if h.get("vertex") not in HEX or h.get("type") not in ("reciprocal", "quotient", "product", "square"):
                keep.append(h); continue                              # _check_new चूक दाखवेल
            p = find_cue(narr, h.get("cue"))
            near = " ".join(re.split(r"(?<=[.?!।])\s+", narr[:p])[-2:]) + re.split(r"[.?!।]", narr[p:])[0] if p >= 0 else narr
            names = [h["vertex"]] + ([HEX[(HEX.index(h["vertex"])+3) % 6]] if h["type"] == "reciprocal" else [])
            said = any(re.search(rf"(?<![a-z]){n}(?![a-z])|{ALIAS[n]}", narr, re.I) for n in names)
            if h["type"] == "reciprocal" and p >= 0:          # पडद्यावर तेच रूप जे बोलले जाते
                parts = re.split(r"(?<=[.?!।])\s+", narr)
                ends, here = 0, narr
                for s in parts:
                    ends += len(s) + 1
                    if p < ends: here = s; break
                spoken = here if re.search("गुणिले|गुणाकार|छेद|भागिले|[×/]", here) else near
                h["form"] = "product" if re.search("गुणिले|गुणाकार|×", spoken) and not re.search("छेद|भागिले", here) else "fraction"
            if RELATION.search(near) and said: keep.append(h)
            else: print(f"  highlight kadhla (narration julat nahi): {h['type']} {h['vertex']}")
        it["highlights"] = keep

def fix_quiz(scene):
    """प्रेक्षकांचा प्रश्न: highlight, सूत्र, उत्तर काहीही दिसणार नाही."""
    asked = [canon(it.get("text", "")).split("=")[0] for it in scene["items"]
             if it.get("kind") in ("eq", "line") and "?" in str(it.get("text", ""))]
    items = []
    for it in scene["items"]:
        k = it.get("kind")
        if k == "answer": continue
        if k == "cuberoot":                         # फक्त प्रश्न आणि विभागणी; पायऱ्या / उत्तर नाही
            it["quiz"] = True
            for c in CUBE_CUES[1:]: it.pop(c, None)
        if k == "cubes": continue
        if k in ("neargap", "area"):                # पूर्ण सोडवणूक दाखवते: quiz मध्ये फक्त प्रश्न
            if not asked:
                items.append({"kind": "eq", "text": f"{it.get('a')} × {it.get('b')} = ?", "cue": it.get("a_cue")})
                asked.append("")
            continue
        if k == "hexagon":                         # फक्त स्वच्छ प्रश्न; नसेल तर highlight वरून बनवा
            hs = [h for h in it.get("highlights") or [] if h.get("vertex") in HEX and
                  (h.get("type") in ("reciprocal", "quotient", "product") or h.get("vertex") in HEX_SQUARE)]
            if not asked and hs:
                items.append({"kind": "eq", "text": hex_question(hs[-1]), "cue": hs[-1].get("cue")}); asked.append("")
            continue
        if k in ("eq", "line") and "?" not in str(it.get("text", "")):
            c = canon(it.get("text", ""))
            general = "=" in c and not re.search(r"[03-9]", c)          # आकडे नसलेले सूत्र = hint
            if general or ("=" in c and c.split("=")[0] in asked): continue
        for f in {"clock": ("angle_cue", "image_cue"), "compass": ("distance_cue",), "tree": ("total_cue", "result"),
                  "track": ("relative_cue",), "decimal": ("result", "hop_cues"), "tiles": ("strip_cue",),
                  "card": ("final",), "frac": ("result_top", "result_bottom"), "series": ("answer", "jumps"),
                  "venn": ("highlights",), "dice": ("marks",), "mapping": ("links",)}.get(k, ()):
            it.pop(f, None)
        if k == "tree": it.pop("highlights", None)
        if k in ("alligation", "code_map", "tree"): it["quiz"] = True
        items.append(it)
    scene["items"] = items

def fill_scatter(spec):
    """hook मध्ये रिकाम्या चौकोनांऐवजी खरी सूत्रे."""
    all_items = [it for s in spec["scenes"] for it in s["items"]]
    for it in all_items:
        if it.get("kind") != "scatter" or it.get("texts"): continue
        if any(x.get("kind") == "hexagon" for x in all_items):
            found = [hex_parts({"type": t, "vertex": v})[1] for t, v in (("square", "sin"), ("quotient", "tan"),
                     ("reciprocal", "sin"), ("product", "cos"), ("square", "tan"), ("reciprocal", "cos"),
                     ("quotient", "cot"), ("product", "sec"), ("square", "cot"))]
        else:
            found = [x["text"] for x in all_items if x.get("kind") == "eq" and "?" not in str(x.get("text", ""))]
            found += [re.sub(r"\*\*2", "²", str(e)).replace("*", " × ").replace("/", " ÷ ").replace("sqrt", "√")
                      .replace("cbrt", "∛") for e, _ in spec.get("checks") or []]
        found = list(dict.fromkeys(str(t).replace("*", "") for t in found if len(canon(t)) <= 22))
        if len(found) >= 3: it["texts"] = found[:6]

def shown_texts(it):
    """हा visual स्वतः काय लिहितो."""
    global TEXT_LOG
    TEXT_LOG = []
    try:
        im = Image.new("RGBA", (W, 1600)); d = ImageDraw.Draw(im)
        for p in BUILDERS[it["kind"]](it)[1]: p["draw"](d, 100)
        out = [canon(s) for s in TEXT_LOG]
    finally:
        TEXT_LOG = None
    k = it["kind"]
    if k == "frac":
        out += [canon(f"{it.get(a)}/{it.get(b)}") for a, b in (("top", "bottom"), ("result_top", "result_bottom"))]
    if k == "table": out += [canon(f"{r[0]}={r[-1]}") for r in it["rows"]]
    return out

def inside(part, whole):
    """पूर्ण तुकडा म्हणून आहे का (11+2 मधला 1+2 नाही)."""
    for m in re.finditer(re.escape(part), whole):
        before, after = whole[m.start()-1:m.start()], whole[m.end():m.end()+1]
        if not before.isalnum() and not after.isalnum(): return True
    return False

def dedupe(scene):
    """specialised visual ने लिहिलेले सूत्र खाली eq/line मध्ये पुन्हा आले असेल तर काढा."""
    drawn, forms, seen, items = [], set(), set(), []
    for it in scene["items"]:
        if it["kind"] in SELF_TEXT: drawn += shown_texts(it)
        if it["kind"] == "hexagon":
            for h in it.get("highlights") or []: forms |= hex_forms(h)
    for it in scene["items"]:
        if it["kind"] in ("eq", "line") and "?" in str(it["text"]):
            if "?" + canon(it["text"]) in seen:
                print("  punarukti kadhli:", it["text"]); continue
            seen.add("?" + canon(it["text"]))
        if it["kind"] in ("eq", "line") and "?" not in str(it["text"]):
            parts = [canon(p) for p in re.split(r"[;]|,(?!\d)", str(it["text"])) if canon(p)]
            def dup(c):
                if c in forms or c in seen: return True
                return len(c) >= 3 and bool(re.search(r"[=×÷+\-:]", c)) and any(inside(c, t) for t in drawn)
            if parts and all(dup(c) for c in parts):
                print("  punarukti kadhli:", it["text"]); continue
            seen.update(parts)
        items.append(it)
    scene["items"] = items

def static_notes(spec):
    """जिथे बराच वेळ पडदा बदलत नाही (सुमारे 4+ सेकंद) त्या scene."""
    notes = []
    for i, s in enumerate(spec["scenes"], 1):
        narr = shorts.tts_prep(s["narration"])
        cues = []
        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k == "cue" or k.endswith("_cue"): cues.append(v)
                    elif k.endswith("_cues") and isinstance(v, list): cues.extend(v)
                    else: walk(v)
            elif isinstance(o, list):
                for x in o: walk(x)
        walk(s["items"])
        marks = sorted({0, len(narr)} | {p for p in (find_cue(narr, c) for c in cues) if p >= 0})
        if any(len(narr[a:b].split()) > 13 for a, b in zip(marks, marks[1:])):
            notes.append({"scene": i, "fix": "screen stays static too long: add cues/highlights every 6-10 words, "
                                             "without repeating any formula"})
    return notes

def validate(spec):
    """चूक असल्यास AssertionError (संदेश Gemini ला दुरुस्तीसाठी परत दिला जातो)."""
    try: _validate(spec)
    except AssertionError: raise
    except Exception as e: raise AssertionError(f"spec chi rachana chukichi: {type(e).__name__}: {e}")

def _check_new(k, it):
    """नवीन item kinds च्या मर्यादा."""
    if k == "hexagon":
        for h in it.get("highlights", []):
            assert h.get("type") in ("reciprocal", "quotient", "product", "square"), "hexagon: type chukicha"
            assert h.get("vertex") in HEX, f"hexagon: vertex {HEX} paiki hava"
            assert h["type"] != "square" or h["vertex"] in HEX_SQUARE, "hexagon square: vertex sin, tan, cot"
    if k == "clock":
        assert 0 <= int(it["hour"]) <= 23 and 0 <= int(it["minute"]) <= 59, "clock: vel chukichi"
        assert it.get("image") in (None, "", "mirror", "water"), "clock image: mirror kiva water"
    if k == "dice":
        need = 6 if it.get("view") == "net" else 3
        assert len(it["faces"]) == need, f"dice: {need} faces have"
        assert all(0 <= int(m["face"]) < need for m in it.get("marks", [])), "dice: face index chukicha"
    if k == "venn":
        n = len(it["sets"])
        assert n in (2, 3), "venn: 2 kiva 3 sets"
        used = set(it.get("regions") or {}) | {h["region"] for h in it.get("highlights", [])}
        assert used <= VENN_KEYS[n], f"venn: region keys {sorted(VENN_KEYS[n])} paiki have"
    if k == "compass":
        assert 1 <= len(it["steps"]) <= 6, "compass: 1-6 steps"
        assert all(s.get("dir") in DIRS and num(s["dist"]) > 0 for s in it["steps"]), "compass: dir/dist chuk"
    if k == "pie":
        total = 360 if it.get("unit") == "degree" else 100
        vals = [num(s["value"]) for s in it["slices"]]
        assert 2 <= len(vals) <= 6 and min(vals) > 0 and sum(vals) <= total + .5, f"pie: 2-6 slices, total <= {total}"
    if k == "tree":
        assert int(it["years"]) in (2, 3), "tree: years 2 kiva 3"
        if it.get("mode") == "probability":
            br = it.get("branches") or ["H", "T"]
            assert len(br) == 2, "tree probability: 2 branches"
            assert all(len(h["path"]) == int(it["years"]) and set(map(int, h["path"])) <= {0, 1}
                       for h in it.get("highlights", [])), "tree: path chukicha"
        else:
            assert num(it.get("principal", 0)) > 0 and num(it.get("rate", 0)) > 0, "tree ci: principal, rate"
    if k == "alligation":
        assert num(it["cheaper"]) < num(it["mean"]) < num(it["dearer"]), "alligation: cheaper < mean < dearer"
    if k in ("neargap", "area"):
        assert all(80 <= num(it[x]) <= 99 and num(it[x]) == int(num(it[x])) for x in "ab"), f"{k}: a, b 80-99 purnank"
    if k == "cuberoot":
        n = num(it["n"])
        assert n == int(n) and 1000 <= n <= 970299 and cube_root(int(n)), "cuberoot: n 2-ankee sankhyecha purna cube"
    if k == "series":
        terms = [str(t) for t in it["terms"]]
        assert 3 <= len(terms) <= 8, "series: 3-8 terms"
        full = [str(it.get("answer") or "?") if t == "?" else t for t in terms]
        for j in it.get("jumps", []):
            i = int(j["from"])
            assert 0 <= i < len(terms) - 1, "series: jump from chukicha"
            assert step_ok(full[i], j["label"], full[i+1]), f"series: {full[i]} {j['label']} != {full[i+1]}"
    if k == "code_map":
        top, bot = list(it["top"]), list(it["bottom"])
        assert 1 <= len(top) == len(bot) <= 9, "code_map: top/bottom sarakhe, max 9"
        for s in it.get("shifts", []):
            i = int(s["index"])
            assert 0 <= i < len(top), "code_map: index chukicha"
            assert step_ok(top[i], s["label"], bot[i]), f"code_map: {top[i]} {s['label']} != {bot[i]}"
    if k == "track":
        mode = it.get("mode") or "opposite"
        assert mode in ("opposite", "same", "boat"), "track: mode chukicha"
        a, b = num(it["a"]["speed"]), num(it["b"]["speed"])
        assert a > 0 and b > 0 and (mode != "boat" or a > b), "track: speed chukicha"

def _validate(spec):
    assert spec.get("maths") is True, "maths lesson nahi"
    assert spec.get("topic") and spec.get("title"), "topic/title nahi"
    sc = spec["scenes"]
    assert 3 <= len(sc) <= 18, "scenes 4-18 have"
    words = sum(len(s["narration"].split()) for s in sc)
    assert 70 <= words <= 420, "narration 90-380 shabd hava"
    need = int((spec.get("min_words") or 0) * (.75 if spec.get("lenient") else .9))
    assert words >= need, (f"explanation too short: {words} narration words, need at least {need}. Teach every point "
                           "of the original with all its examples, each with its own narration and highlight")
    beats = spec.get("source_beats") or []
    if beats:
        covered = {int(b) for s in sc for b in s.get("beats") or []}
        missing = [beats[i] for i in range(len(beats)) if i not in covered]
        allowed = len(beats) // 4 if spec.get("lenient") else 0
        assert len(missing) <= allowed, f"these points of the original are not taught: {missing[:6]} (add them, set scene 'beats')"
    checks = spec.get("checks") or []
    assert checks or spec.get("lesson_type") == "concept", "checks nahit"
    for expr, val in checks:
        got = calc(ast.parse(str(expr).replace("^", "**"), mode="eval").body)
        assert abs(got - float(val)) <= 0.006, f"chukicha hisab: {expr} != {val}"
    fill_scatter(spec)
    for i, s in enumerate(sc):
        assert s["narration"].strip() and s.get("heading") is not None, "scene apurna"
        fix_highlights(s)
        if is_quiz(i, len(sc), s):
            fix_quiz(s)
            assert any("?" in str(it.get("text", "")) if it["kind"] in ("eq", "line") else
                       it["kind"] not in ("comment", "tag", "badge") for it in s["items"]), \
                "viewer's turn scene madhe '= ?' wala eq prashna ani comment hava"
        assert 1 <= len(s["items"]) <= 8, "pratyek scene madhe 1-6 items"
        narr = shorts.tts_prep(s["narration"])
        for it in s["items"]:
            if it.get("kind") == "hexagon":
                it["carry"] = bool(i and any(x.get("kind") == "hexagon" for x in sc[i-1]["items"])
                                   and not any(it.get(c) for c in ("left_cue", "right_cue", "center_cue", "shade_cue")))
        for it in s["items"]:
            k = it.get("kind")
            assert k in REQUIRED, f"ajnat item kind {k}"
            for f in REQUIRED[k]:
                assert it.get(f) not in (None, "", []), f"{k} madhe '{f}' nahi"
            if k == "digits":
                n = str(it["number"])
                assert n.isdigit() and 2 <= len(n) <= 9 and 0 <= int(it.get("split", 0)) < len(n), "digits chukiche"
            if k == "mapping":
                assert len(it["top"]) <= 12 and len(it["bottom"]) <= 12, "mapping motha"
                assert all(0 <= int(l["a"]) < len(it["top"]) and 0 <= int(l["b"]) < len(it["bottom"])
                           for l in it.get("links", [])), "mapping link chukicha"
            if k == "tiles":
                assert 2 <= int(it["side"]) <= 15 and 0 <= int(it.get("extra", 0)) <= 30, "tiles: side 2-15, extra 0-30"
            if k == "ptable":
                assert len(it["cols"]) <= 7 and len(it["rows"]) <= 6, "ptable motha"
                assert all(0 <= int(c["r"]) < len(it["rows"]) and 0 <= int(c["c"]) < len(it["cols"])
                           for c in it.get("cells", [])), "ptable cell baher"
            if k == "hand": assert 1 <= len(it["hands"]) <= 2, "hand: 1 kiva 2"
            if k == "drawing":
                assert 0 < int(it.get("height", 0)) <= 540 and len(it["shapes"]) <= 60, "drawing motha"
                bad = sorted({str(sh.get("t")) for sh in it["shapes"]} - SHAPES)
                assert not bad, f"ajnat shape {bad}; fakt {sorted(SHAPES)} vapra"
            _check_new(k, it)
            if k in ("neargap", "area", "cuberoot"):
                cues, must = {"neargap": (NEAR_CUES, NEAR_MUST), "area": (AREA_CUES, AREA_MUST),
                              "cuberoot": (CUBE_CUES, CUBE_MUST)}[k]
                if it.get("quiz"): must = ("split_cue",)
                assert all(it.get(c) for c in must), f"{k}: {', '.join(must)} have"
                at = []
                for c in cues:
                    if it.get(c):
                        at.append(find_cue(narr, it[c]))
                        assert at[-1] >= 0, f"{k}: {c} '{it[c]}' narration madhe nahi"
                assert at == sorted(at), f"{k}: cues narration chya kramane dya ({', '.join(cues)})"
            for h in (it.get("highlights") or []) + (it.get("marks") or []) if k != "hand" else []:
                if isinstance(h, dict) and h.get("cue"):
                    assert find_cue(narr, h["cue"]) >= 0, f"{k}: cue '{h['cue']}' narration madhe nahi"
        dedupe(s)
        layers(s)                                   # प्रत्यक्ष काढून बघा: render वेळी crash नको
    assert not re.search("[०-९]", json.dumps(spec, ensure_ascii=False)), "Marathi aakde"

# ---------- मजकूर + गणित ----------
def find(name):
    g = glob.glob("/usr/share/fonts/**/" + name, recursive=True)
    if not g: sys.exit("font nahi mila: " + name)
    return g[0]

@functools.lru_cache(None)
def font(size):
    return ImageFont.truetype(find("FreeSansBold.ttf"), max(8, int(size)), layout_engine=ImageFont.Layout.RAQM)

MARK = re.compile(r"√\{[^{}]*\}|∛\{[^{}]*\}|\{[^{}|]*\|[^{}|]*\}|√\d[\d,.]*|∛\d[\d,.]*|\*")

def tokens(s):
    """[(प्रकार, मजकूर, highlight)]"""
    out, pos, hi = [], 0, False
    for m in MARK.finditer(s):
        if m.start() > pos: out.append(("t", s[pos:m.start()], hi))
        g = m.group(); pos = m.end()
        if g == "*": hi = not hi
        elif g[0] in "√∛": out.append(("r" if g[0] == "√" else "c", g[1:].strip("{}"), hi))
        else: out.append(("f", g[1:-1], hi))
    if pos < len(s): out.append(("t", s[pos:], hi))
    return out

def tok_width(k, v, size):
    if k == "t": return font(size).getlength(v)
    if k == "f": return max(font(size*.78).getlength(x) for x in v.split("|")) + size*.3
    return font(size).getlength(v) + size*(.72 if k == "r" else .82)

def text(d, x, y, s, size, color, maxw=600, anchor="mm"):
    """मध्यावर (x, y) मजकूर; जागा कमी असल्यास font लहान. √{..} आणि {a|b} खऱ्या चिन्हांत."""
    if TEXT_LOG is not None: TEXT_LOG.append(str(s))
    toks = tokens(str(s))
    w = sum(tok_width(k, v, size) for k, v, _ in toks)
    if w > maxw:
        size = size * maxw / w
        w = sum(tok_width(k, v, size) for k, v, _ in toks)
    px = x - w/2 if anchor == "mm" else x
    for k, v, hi in toks:
        c = tuple(AMB if hi else color) + (255,)
        tw = tok_width(k, v, size); lw = max(2, int(size*.075))
        if k == "t": d.text((px, y), v, font=font(size), fill=c, anchor="lm")
        elif k == "f":
            a, b = v.split("|")
            d.text((px+tw/2, y-size*.5), a, font=font(size*.78), fill=c, anchor="mm")
            d.line([(px+size*.05, y), (px+tw-size*.05, y)], fill=c, width=lw)
            d.text((px+tw/2, y+size*.52), b, font=font(size*.78), fill=c, anchor="mm")
        else:
            x0 = px + (size*.1 if k == "c" else 0)
            d.line([(x0, y+size*.05), (x0+size*.13, y-size*.02), (x0+size*.3, y+size*.38), (x0+size*.52, y-size*.56),
                    (px+tw, y-size*.56)], fill=c, width=lw, joint="curve")
            if k == "c": d.text((px, y-size*.3), "3", font=font(size*.34), fill=c, anchor="lm")
            d.text((px+size*(.56 if k == "r" else .66), y), v, font=font(size), fill=c, anchor="lm")
        px += tw

def box(d, x0, y0, x1, y1, color, r=20, dash=False, fill=True, a=40):
    if dash:
        if fill: d.rounded_rectangle([x0, y0, x1, y1], r, fill=color + (a,))
        for x in range(int(x0), int(x1), 18):
            for y in (y0, y1): d.line([(x, y), (min(x+10, x1), y)], fill=color + (255,), width=3)
        for y in range(int(y0), int(y1), 18):
            for x in (x0, x1): d.line([(x, y), (x, min(y+10, y1))], fill=color + (255,), width=3)
    else:
        d.rounded_rectangle([x0, y0, x1, y1], r, fill=color + (a,) if fill else None, outline=color + (235,), width=3)

def capsule(d, p0, p1, w, color, fill=PANEL):
    for width, c in ((w, color), (w - 8, fill)):
        d.line([p0, p1], fill=c + (255,), width=int(width))
        for x, y in (p0, p1): d.ellipse([x-width/2, y-width/2, x+width/2, y+width/2], fill=c + (255,))

def bubble(d, x, y, s, r, color, filled=False, size=None):
    d.ellipse([x-r, y-r, x+r, y+r], fill=(color if filled else INK) + (255,), outline=color + (255,), width=3)
    text(d, x, y, s, size or r*1.05, INK if filled else color, 2*r - 4)

def arrow(d, p0, p1, color, width=6, head=18):
    (x0, y0), (x1, y1) = p0, p1
    L = math.hypot(x1-x0, y1-y0) or 1; ux, uy = (x1-x0)/L, (y1-y0)/L
    bx, by = x1-ux*head, y1-uy*head
    d.line([p0, (bx, by)], fill=color + (255,), width=width)
    d.polygon([(x1, y1), (bx-uy*head*.6, by+ux*head*.6), (bx+uy*head*.6, by-ux*head*.6)], fill=color + (255,))

def dotted(d, p0, p1, color, width=6):
    L = math.hypot(p1[0]-p0[0], p1[1]-p0[1]) or 1
    for s in range(0, int(L), 22):
        a, b = s/L, min(L, s+12)/L
        d.line([(p0[0]+(p1[0]-p0[0])*a, p0[1]+(p1[1]-p0[1])*a), (p0[0]+(p1[0]-p0[0])*b, p0[1]+(p1[1]-p0[1])*b)],
               fill=color + (255,), width=width)

# ---------- items ----------
# प्रत्येक builder (उंची, [Part]) देतो. Part.draw(d, y) नैसर्गिक मापात काढतो (रुंदी 60..660, मध्य 360);
# नंतर संपूर्ण scene एकत्र safe zone मध्ये बसवले जाते, त्यामुळे काहीही कापले किंवा एकमेकांवर येत नाही.
def Part(draw, cue=None, **kw):
    return {"draw": draw, "cue": cue, **kw}

def i_line(it, default=44):
    sz = max(24, min(100, float(it.get("size") or default)))
    c = COL.get(it.get("color"), WHITE)
    tall = "|" in str(it["text"])
    h = sz * (2.2 if tall else 1.5)
    return h, [Part(lambda d, y: text(d, 360, y+h/2, it["text"], sz, c), it.get("cue"))]

def i_eq(it):
    """formula: गडद गोल card आणि पातळ cyan कडा."""
    sz = max(24, min(100, float(it.get("size") or 60)))
    c = COL.get(it.get("color"), WHITE)
    h = sz * (2.5 if "|" in str(it["text"]) else 1.8)
    w = min(600, sum(tok_width(k, v, sz) for k, v, _ in tokens(str(it["text"]))) + 64)
    def draw(d, y):
        d.rounded_rectangle([360-w/2, y, 360+w/2, y+h], 22, fill=PANEL+(255,), outline=CARD_EDGE+(255,), width=2)
        text(d, 360, y+h/2, it["text"], sz, c, w-40)
    parts = [Part(draw, it.get("cue"), glow=False, anim="pop")]
    if it.get("color") == "amber" and "?" not in str(it["text"]):        # अंतिम उत्तराखाली रेघ
        parts.append(swoosh(360-w*.32, 360+w*.32, h+14, None, with_prev=True, delay=.35))
        return h + 22, parts
    return h + 4, parts

def worker(d, x, y, c):
    c += (255,)
    d.ellipse([x-12, y-18, x+12, y+6], outline=c, width=3)
    d.pieslice([x-16, y-30, x+16, y+2], 180, 360, fill=c)
    d.rectangle([x-19, y-15, x+19, y-11], fill=c)
    d.arc([x-23, y+9, x+23, y+55], 180, 360, fill=c, width=4)

def i_card(it):
    c = AMB if it.get("highlight") else MINT
    icon = it.get("icon") or "none"
    def base(d, y):
        box(d, 60, y, 660, y+128, c)
        if icon == "both": worker(d, 108, y+62, AMB); worker(d, 156, y+62, MINT)
        elif icon == "person": worker(d, 120, y+62, c)
        text(d, 320 if icon != "none" else 250, y+64, it["label"], 40, WHITE, 230 if icon != "none" else 330)
    uid = ("card", id(it))
    out = [Part(base, it.get("cue")),
           Part(lambda d, y: text(d, 545, y+64, it["value"], 48, c if str(it["value"]).startswith("?") else WHITE, 205),
                it.get("cue"), with_prev=True, slot=uid)]
    if it.get("final"):
        def fin(d, y):
            text(d, 545, y+64, it["final"], 48, c, 205)
            d.line([(455, y+108), (640, y+103)], fill=c+(255,), width=6)
        out.append(Part(fin, it.get("final_cue"), slot=uid))
    return 144, out

def i_digits(it):
    num = str(it["number"]); n, k = len(num), int(it.get("split", 0)); nl = n - k
    gp, gg = 10, 40
    bw = min(92, (600 - (n-1)*gp - (gg if k else 0)) / n); bh = max(108, bw*1.3)
    total = n*bw + (n-1)*gp + ((gg-gp) if k else 0)
    xs, x = [], 360 - total/2
    for i in range(n):
        if k and i == nl: x += gg - gp
        xs.append(x); x += bw + gp
    def cells(idx, y, d):
        for i in idx:
            box(d, xs[i], y, xs[i]+bw, y+bh, MINT if (k and i >= nl) else AMB, 14)
            text(d, xs[i]+bw/2, y+bh/2, num[i], bw*.82, WHITE)
    cover_id = ("cover", id(it))
    def base(d, y):
        cells(range(nl if k else n), y, d)
        if k and it.get("left_label"): text(d, (xs[0]+xs[nl-1]+bw)/2, y+bh+30, it["left_label"], 28, DIM, 220)
        if k and it.get("right_label"): text(d, (xs[nl]+xs[-1]+bw)/2, y+bh+30, it["right_label"], 28, DIM, 280)
    out = [Part(base, it.get("cue"))]
    covered = bool(k and it.get("cover_cue"))
    if k:   # झाकले जाणारे अंक वेगळ्या layer वर: cover पूर्ण झाला की काढूनच टाकतो, त्यामुळे कधीही दिसत नाहीत
        out.append(Part(lambda d, y: cells(range(nl, n), y, d), it.get("cue"), with_prev=True,
                        kill=cover_id if covered else None))
    if it.get("mark_cue"):
        def mark(d, y):
            d.rounded_rectangle([xs[-1], y, xs[-1]+bw, y+bh], 14, fill=INK+(255,), outline=PINK+(255,), width=6)
            text(d, xs[-1]+bw/2, y+bh/2, num[-1], bw*.82, PINK)
        out.append(Part(mark, it["mark_cue"], z=1, kill=cover_id if covered else None))
    if covered:
        def cover(d, y):
            x0, x1 = xs[nl]-9, xs[-1]+bw+9
            d.rounded_rectangle([x0, y-9, x1, y+bh+9], 16, fill=PANEL+(255,))
            box(d, x0, y-9, x1, y+bh+9, VIOLET, 16, dash=True, fill=False)
            text(d, (x0+x1)/2, y+bh/2, it.get("cover_text") or "लपवा", 40, WHITE, x1-x0-12)
        out.append(Part(cover, it["cover_cue"], z=2, anim="wipe", id=cover_id, glow=False))
    return bh + 62, out

def i_mapping(it):
    def xy(y, row, i):
        lst = it["top"] if row == 0 else it["bottom"]
        return 60 + (i + .5) * 600/len(lst), y + (70 if row == 0 else 310)
    rad = min(34, 600/max(len(it["top"]), len(it["bottom"]))*.43)
    def base(d, y):
        for row, lst in ((0, it["top"]), (1, it["bottom"])):
            for i, ch in enumerate(lst):
                x, yy = xy(y, row, i)
                d.ellipse([x-rad, yy-rad, x+rad, yy+rad], fill=INK+(255,), outline=MINT+(255,), width=3)
                text(d, x, yy, ch, rad*1.1, WHITE, 2*rad-6)
        if it.get("top_label"): text(d, 360, y+14, it["top_label"], 28, DIM)
        if it.get("bottom_label"): text(d, 360, y+366, it["bottom_label"], 28, DIM)
    out = [Part(base, it.get("cue"))]
    for l in it.get("links", []):
        def link(d, y, l=l):
            (x1, y1), (x2, y2) = xy(y, 0, int(l["a"])), xy(y, 1, int(l["b"]))
            L = math.hypot(x2-x1, y2-y1) or 1; ux, uy = (x2-x1)/L, (y2-y1)/L
            c = COL.get(l.get("color"), AMB)
            d.line([(x1+ux*rad, y1+uy*rad), (x2-ux*rad, y2-uy*rad)], fill=c+(255,), width=7)
            if c == AMB:                                      # जोडीचे दोन्ही अंक रंगीत
                for (x, yy), ch in (((x1, y1), it["top"][int(l["a"])]), ((x2, y2), it["bottom"][int(l["b"])])):
                    bubble(d, x, yy, ch, rad, AMB, True, rad*1.1)
        out.append(Part(link, l.get("cue"), anim="wipe"))
    return 386, out

def i_numberline(it):
    m = it.get("marker")
    vals = [float(p["v"]) for p in it["points"]] + ([float(m["v"])] if m else [])
    lo, hi = min(vals), max(vals); span = (hi - lo) or 1
    X = lambda v: 90 + 540*(float(v) - lo)/span
    def base(d, y):
        d.line([(66, y+120), (654, y+120)], fill=WHITE+(255,), width=5)
        for p in it["points"]:
            d.line([(X(p["v"]), y+104), (X(p["v"]), y+136)], fill=AMB+(255,), width=6)
            text(d, X(p["v"]), y+172, p.get("label", p["v"]), 40, AMB, 130)
    out = [Part(base, it.get("cue"))]
    if m:
        def mk(d, y):
            x = X(m["v"]); d.ellipse([x-14, y+106, x+14, y+134], fill=PINK+(255,))
            box(d, x-56, y+18, x+56, y+82, PINK, 16); text(d, x, y+50, m.get("label", m["v"]), 44, WHITE, 100)
        out.append(Part(mk, it.get("marker_cue")))
    return 204, out

def i_stopwatch(it):
    def draw(d, y):
        cx, cy, r = 232, y+98, 66
        d.ellipse([cx-r, cy-r, cx+r, cy+r], outline=AMB+(255,), width=9)
        d.rectangle([cx-12, cy-r-22, cx+12, cy-r-4], fill=AMB+(255,))
        d.line([(cx, cy), (cx+36, cy-34)], fill=WHITE+(255,), width=8)
        text(d, 470, cy, it["text"], 66, AMB, 300)
    return 176, [Part(draw, it.get("cue"))]

def i_crossed(it):
    w = min(560, font(48).getlength(str(it["text"])) + 100)
    def base(d, y):
        box(d, 360-w/2, y, 360+w/2, y+100, DIM, 36); text(d, 360, y+50, it["text"], 48, WHITE, w-40)
    def strike(d, y):
        d.line([(360-w/2+14, y+84), (360+w/2-14, y+16)], fill=PINK+(255,), width=10)
    return 120, [Part(base, it.get("cue")), Part(strike, it.get("strike_cue"), anim="wipe")]

def i_tiles(it):
    n, extra = int(it["side"]), int(it.get("extra", 0))
    cell = 370 / n; x0 = 110
    cols = max(2, math.ceil(extra / max(1, n)) + 1) if extra else 0
    def square(d, y):
        for r in range(n):
            for c in range(n):
                d.rounded_rectangle([x0+c*cell+2, y+r*cell+2, x0+(c+1)*cell-2, y+(r+1)*cell-2], max(2, cell*.12),
                                    fill=MINT+(95,), outline=MINT+(255,), width=2)
        by, lx = y+370+22, x0-22
        d.line([(x0, by), (x0+370, by)], fill=WHITE+(255,), width=3)
        d.line([(lx, y), (lx, y+370)], fill=WHITE+(255,), width=3)
        for px in (x0, x0+370): d.line([(px, by-10), (px, by+10)], fill=WHITE+(255,), width=3)
        for py in (y, y+370): d.line([(lx-10, py), (lx+10, py)], fill=WHITE+(255,), width=3)
        text(d, x0+185, by+32, n, 36, WHITE); text(d, lx-30, y+185, n, 36, WHITE, 40)
    out = [Part(square, it.get("cue"))]
    if it.get("center"):
        def center(d, y):
            d.rounded_rectangle([x0+185-70, y+185-45, x0+185+70, y+185+45], 16, fill=INK+(235,))
            text(d, x0+185, y+185, it["center"], 58, WHITE, 126)
        out.append(Part(center, it.get("center_cue") or it.get("cue"), with_prev=not it.get("center_cue"), z=1))
    if extra:
        step = min(cell, 130/cols)
        def left(d, y):
            for i in range(extra):
                px, py = 520 + (i % cols)*step, y + 60 + (i // cols)*step
                d.rounded_rectangle([px+2, py+2, px+step-2, py+step-2], 4, fill=AMB+(255,))
            text(d, 520+cols*step/2, y+28, it.get("extra_label") or f"{extra} उरले", 30, AMB, 150)
        out.append(Part(left, it.get("extra_cue")))
    if it.get("strip_cue"):
        def strip(d, y):
            d.line([(x0, y-8), (x0+378, y-8), (x0+378, y+370)], fill=AMB+(255,), width=14, joint="curve")
            if it.get("strip_label"): text(d, 565, y+310, it["strip_label"], 44, AMB, 130)
        out.append(Part(strip, it["strip_cue"], anim="wipe"))
    return 450, out

def i_cancel(it):
    parts = [str(p) for p in it["parts"]]
    size = 104
    total = sum(font(size).getlength(p) for p in parts)
    if total > 590: size *= 590/total; total = 590
    xs, x = [], 360 - total/2
    for p in parts:
        w = font(size).getlength(p); xs.append((x, w)); x += w
    struck = {int(s["part"]): s for s in it.get("strikes", []) if 0 <= int(s["part"]) < len(parts)}
    out, uid = [], id(it)
    for i, p in enumerate(parts):
        x, w = xs[i]
        out.append(Part(lambda d, y, p=p, x=x: d.text((x, y+80), p, font=font(size), fill=WHITE+(255,), anchor="lm"),
                        it.get("cue"), with_prev=i > 0, slot=("cz", uid, i) if i in struck else None))
    for i, s in struck.items():
        x, w = xs[i]; p = parts[i]
        def st(d, y, x=x, w=w, p=p):
            d.text((x, y+80), p, font=font(size), fill=DIM+(255,), anchor="lm")
            px = x
            for ch in p:
                cw = font(size).getlength(ch)
                if ch.strip(): d.line([(px+2, y+122), (px+cw-2, y+38)], fill=AMB+(255,), width=9)
                px += cw
        out.append(Part(st, s.get("cue"), slot=("cz", uid, i)))
    return 165, out

def i_decimal(it):
    dg = str(it["digits"]).replace(".", ""); n = len(dg)
    step = min(120, 560/max(1, n)); x0 = 360 - step*n/2
    X = lambda i: x0 + step*(i + .5)
    def digits(d, y):
        for i, ch in enumerate(dg): text(d, X(i), y+90, ch, 120, WHITE, step-6)
    uid = ("dec", id(it))
    def point(k, arrow):
        def draw(d, y):
            px = x0 + step*(n-k)
            d.ellipse([px-10, y+130, px+10, y+150], fill=AMB+(255,))
            if arrow:
                d.arc([px, y+115, px+step, y+205], 0, 180, fill=AMB+(255,), width=5)
                d.polygon([(px, y+150), (px-10, y+170), (px+13, y+167)], fill=AMB+(255,))
        return draw
    out = [Part(digits, it.get("cue")), Part(point(0, False), it.get("cue"), with_prev=True, slot=uid)]
    for k, cue in enumerate((it.get("hop_cues") or [])[:n], 1):
        out.append(Part(point(k, True), cue, slot=uid))
    if it.get("result"):
        out.append(Part(lambda d, y: text(d, 360, y+275, "= *" + str(it["result"]) + "*", 82, WHITE), it.get("result_cue")))
    return 325 if it.get("result") else 225, out

def draw_hand(d, hd, cx, y, s):
    """एक cartoon हात. बोटे डावीकडून उजवीकडे; thumb "right" असल्यास आरशासारखा."""
    right = hd.get("thumb") == "right"
    five = lambda v, fill: (list(v or []) + [fill]*5)[:5]
    up = five(hd.get("up"), 1); hl = set(hd.get("highlight") or [])
    lab, boxes, counts = five(hd.get("labels"), ""), five(hd.get("boxes"), ""), five(hd.get("counts"), "")
    X = lambda dx: cx + (-dx if right else dx)*s
    Y = lambda dy: y + dy*s
    # रेखाचित्रातील क्रम (डावा हात): अंगठा, 4 बोटे. उजव्या हातात तो आरशात, म्हणून index उलटा
    fx, tops = [-60, -9, 42, 93], [104, 78, 100, 140]
    slots = [("thumb", None)] + [(j, fx[j]) for j in range(4)]
    if right: slots = slots[::-1]
    col = lambda i: AMB if i in hl else MINT
    d.rounded_rectangle([cx-96*s, Y(240), cx+100*s, Y(400)], 44*s, fill=PANEL+(255,), outline=MINT+(255,), width=5)
    d.line([(cx-45*s, Y(400)), (cx-45*s, Y(440))], fill=MINT+(200,), width=5)
    d.line([(cx+45*s, Y(400)), (cx+45*s, Y(440))], fill=MINT+(200,), width=5)
    lx = []
    for i, (f, dx) in enumerate(slots):
        if f == "thumb":
            base = (X(-84), Y(350))
            tip = (X(-146), Y(268)) if up[i] else (X(-44), Y(322))
            capsule(d, base, tip, 46*s, col(i))
            px, ty = X(-152) if up[i] else X(-112), Y(222) if up[i] else Y(290)
        else:
            top = tops[f] if up[i] else 232
            capsule(d, (X(dx-11), Y(262)), (X(dx-11), Y(top)), 42*s, col(i))
            px, ty = X(dx-11), Y(top - 46)
        lx.append((px, ty))
    for i, (px, ty) in enumerate(lx):
        if str(lab[i]) != "": bubble(d, px, ty, lab[i], 24*s, col(i), filled=i in hl, size=22*s)
        if str(counts[i]) != "": bubble(d, px, ty + 80*s, counts[i], 17*s, AMB, size=22*s)
    if any(str(b) != "" for b in boxes):
        for i, b in enumerate(boxes):
            px = cx + (i-2)*60*s; c = AMB if i in hl else MINT
            box(d, px-26*s, Y(455), px+26*s, Y(507), c, 10, a=70 if i in hl else 25)
            text(d, px, Y(481), b, 30*s, c, 46*s)

def i_hand(it):
    def pic(hands):
        def draw(d, y):
            if len(hands) == 1: draw_hand(d, hands[0], 360, y, 1.0)
            else:
                for hd, cx in zip(hands, (200, 520)): draw_hand(d, hd, cx, y+60, .72)
        return draw
    uid = ("hand", id(it))
    out = [Part(pic(it["hands"]), it.get("cue"), slot=uid)]
    out += [Part(pic(st["hands"]), st.get("cue"), slot=uid) for st in it.get("states", []) if st.get("hands")]
    return 515, out

def tri_geom(y, cx, w, h):
    return (cx, y), (cx - w/2, y+h), (cx + w/2, y+h)

def draw_triangle(d, y, cx, w, h, cev, hor):
    A, B, C = tri_geom(y, cx, w, h); lw = 5 if w > 300 else 3
    d.line([A, B, C, A], fill=MINT+(255,), width=lw, joint="curve")
    for i in range(1, cev+1):
        d.line([A, (B[0] + w*i/(cev+1), y+h)], fill=MINT+(255,), width=lw)
    for j in range(1, hor+1):
        f = j/(hor+1)
        d.line([(cx - w/2*f, y+h*f), (cx + w/2*f, y+h*f)], fill=MINT+(255,), width=lw)

def i_triangle(it):
    figs = it.get("figures")
    if figs:
        figs = figs[:6]
        def many(d, y):
            for i, f in enumerate(figs):
                row, col = divmod(i, 3); inrow = min(3, len(figs) - row*3)
                draw_triangle(d, y + row*210, 360 + (col - (inrow-1)/2)*205, 175, 170,
                              int(f.get("cevians", 0)), int(f.get("horizontals", 0)))
        return 210*math.ceil(len(figs)/3), [Part(many, it.get("cue"))]
    cev, hor = min(8, int(it.get("cevians", 0))), min(5, int(it.get("horizontals", 0)))
    w, h = 470, 390
    out = [Part(lambda d, y: draw_triangle(d, y+10, 360, w, h, cev, hor), it.get("cue"))]
    bx = lambda i: 360 - w/2 + w*i/(cev+1)
    if it.get("shade"):
        a, b = sorted((int(it["shade"][0]), int(it["shade"][-1])))
        a, b = max(0, a), min(cev, b)
        out.append(Part(lambda d, y: d.polygon([(360, y+10), (bx(a), y+10+h), (bx(b+1), y+10+h)], fill=AMB+(95,)),
                        it.get("shade_cue"), z=-1))
    if it.get("base_cue"):
        for i in range(cev+1):
            def seg(d, y, i=i):
                d.line([(bx(i)+5, y+10+h), (bx(i+1)-5, y+10+h)], fill=AMB+(255,), width=10)
                bubble(d, (bx(i)+bx(i+1))/2, y+h+46, str(i+1), min(26, w/(cev+1)*.42), AMB)
            out.append(Part(seg, it["base_cue"], delay=i*.3))
    if it.get("side_cue"):
        for j in range(hor+1):
            def side(d, y, j=j):
                f = (j+1)/(hor+1); px = 360 - w/2*f - 36
                d.line([(360 - w/2*f, y+10+h*f), (360 + w/2*f, y+10+h*f)], fill=AMB+(255,), width=6)
                bubble(d, px, y+10+h*f, str(j+1), 24, MINT)
            out.append(Part(side, it["side_cue"], delay=j*.3))
    return h + 90, out

def i_ptable(it):
    cols, rows = it["cols"], it["rows"]
    lw, rh = 110, 88
    cw = (600 - lw) / len(cols); h = 62 + rh*len(rows)
    def base(d, y):
        box(d, 60, y, 660, y+h, MINT, 18, a=18)
        d.line([(60+lw, y), (60+lw, y+h)], fill=MINT+(140,), width=2)
        for r in range(len(rows)):
            d.line([(60, y+62+r*rh), (660, y+62+r*rh)], fill=MINT+(140,), width=2)
            text(d, 60+lw/2, y+62+r*rh+rh/2, rows[r], 36, MINT, lw-14)
        for c, v in enumerate(cols): text(d, 60+lw+cw*(c+.5), y+32, v, 28, DIM, cw-8)
    out = [Part(base, it.get("cue"), carry=not it.get("cue"))]
    for cell in it.get("cells", []):
        def val(d, y, cell=cell):
            px, py = 60+lw+cw*(int(cell["c"])+.5), y+62+rh*int(cell["r"])+rh/2
            if cell.get("cue"): box(d, px-cw/2+5, py-rh/2+4, px+cw/2-5, py+rh/2-4, AMB, 12, a=35)
            text(d, px, py, cell["v"], 36, WHITE, cw-14)
        out.append(Part(val, cell.get("cue"), carry=not cell.get("cue")))
    return h + 10, out

def i_chips(it):
    labels = it["labels"][:10]; done = int(it.get("done", 0))
    per = 3 if len(labels) <= 6 else 5
    cw = (610 - (per-1)*8)/per
    def chip(i, color, a):
        def draw(d, y):
            r, c = divmod(i, per); x = 55 + c*(cw+8); yy = y + r*68
            d.rounded_rectangle([x, yy, x+cw, yy+58], 29, fill=INK+(255,))
            box(d, x, yy, x+cw, yy+58, color, 29, a=a)
            text(d, x+cw/2, yy+29, labels[i], 27, WHITE if color != DIM else DIM, cw-14)
        return draw
    out = [Part(chip(i, MINT if i < done else DIM, 55 if i < done else 10), carry=True) for i in range(len(labels))]
    out += [Part(chip(int(a["index"]), AMB, 75), a.get("cue"), z=1)
            for a in it.get("add", []) if 0 <= int(a["index"]) < len(labels)]
    return math.ceil(len(labels)/per)*68 + 8, out

def i_steps(it):
    steps = it["steps"][:4]; h = 84 + 78*len(steps)
    def base(d, y):
        box(d, 60, y, 660, y+h, MINT, 24, a=18); text(d, 360, y+42, it.get("title") or "पायऱ्या", 34, DIM)
    out = [Part(base, it.get("cue"))]
    for i, st in enumerate(steps):
        def row(d, y, i=i, st=st):
            yy = y + 118 + i*78
            bubble(d, 108, yy, str(i+1), 24, AMB)
            text(d, 148, yy, st["text"], 36, WHITE, 490, anchor="lm")
        out.append(Part(row, st.get("cue")))
    return h + 10, out

def i_scatter(it):
    texts = [str(t) for t in it.get("texts") or [] if str(t).strip()][:8]
    if texts:                                      # hook: खरी सूत्रे एकेक करून, fade_cue वर फिकी
        cols = 2
        rowh = 108 if any("|" in t for t in texts) else 80
        rnd, out, uid, spots = random.Random(len(texts)), [], id(it), []
        for i, t in enumerate(texts):
            r, c = divmod(i, cols)
            x = 60 + (c + .5)*600/cols + rnd.uniform(-7, 7); dy = r*rowh + rowh/2 + rnd.uniform(-9, 9)
            spots.append((x, dy))
            def f(d, y, t=t, x=x, dy=dy, color=(WHITE, MINT, AMB)[(r + c) % 3]):
                text(d, x, y+dy, t, 46, color, 600/cols - 18)
            out.append(Part(f, it.get("cue"), delay=i*.16, slot=("sc", uid, i)))
        if it.get("fade_cue"):
            for i, t in enumerate(texts):
                r, c = divmod(i, cols)
                def faint(d, y, t=t.replace("*", ""), x=spots[i][0], dy=spots[i][1]):
                    text(d, x, y+dy, t, 46, (66, 80, 96), 600/cols - 18)
                out.append(Part(faint, it["fade_cue"], slot=("sc", uid, i), glow=False))
        return math.ceil(len(texts)/cols)*rowh + 10, out
    rnd = random.Random(int(it.get("count", 60)))
    pts = [(rnd.gauss(360, 110), rnd.gauss(190, 80), rnd.uniform(16, 30), rnd.uniform(0, 1.57))
           for _ in range(min(120, int(it.get("count", 60))))]
    def draw(d, y):
        for x, yy, r, a in pts:
            x, yy = min(640, max(80, x)), y + min(360, max(20, yy))
            q = [(x + r*.7*math.cos(a + k*math.pi/2), yy + r*.7*math.sin(a + k*math.pi/2)) for k in range(4)]
            d.polygon(q, fill=MINT+(70,), outline=MINT+(220,))
    return 390, [Part(draw, it.get("cue"))]

def i_frac(it):
    res = it.get("result_top") is not None and it.get("result_bottom") is not None
    def side(x, a, b, w, ac):
        def draw(d, y):
            text(d, x, y+48, a, 66, WHITE, 2*w)
            d.line([(x-w, y+104), (x+w, y+104)], fill=WHITE+(255,), width=6)
            text(d, x, y+162, b, 66, ac, 2*w)
        return draw
    out = [Part(side(225 if res else 360, it["top"], it["bottom"], 160, AMB), it.get("cue"))]
    if res:
        def r(d, y):
            text(d, 440, y+104, "=", 62, DIM)
            side(575, it["result_top"], it["result_bottom"], 80, AMB)(d, y)
        out.append(Part(r, it.get("result_cue") or it.get("cue"), delay=.6))
    return 214, out

def i_bars(it):
    bars = it["bars"][:3]
    top = max(float(b["value"]) + float((b.get("extra") or {}).get("value", 0)) for b in bars) or 1
    out = []
    for i, b in enumerate(bars):
        def bar(d, y, i=i, b=b):
            yy = y + i*104; x1 = 180 + 470*float(b["value"])/top
            text(d, 112, yy+42, b.get("label", ""), 32, DIM, 120)
            box(d, 180, yy, x1, yy+84, MINT, 14); text(d, (180+x1)/2, yy+42, b.get("text", ""), 36, WHITE, max(40, x1-194))
        out.append(Part(bar, it.get("cue"), delay=i*.35))
        ex = b.get("extra")
        if ex:
            def extra(d, y, i=i, b=b, ex=ex):
                yy = y + i*104; x1 = 180 + 470*float(b["value"])/top; x2 = x1 + 470*float(ex["value"])/top
                box(d, x1+6, yy, x2, yy+84, AMB, 14, dash=True)
                text(d, (x1+x2)/2+3, yy+42, ex.get("text", ""), 28, AMB, max(40, x2-x1-10))
            out.append(Part(extra, it.get("cue"), delay=i*.35+.3, anim="wipe"))
    return len(bars)*104 + 8, out

def i_table(it):
    out = []
    for i, row in enumerate(it["rows"][:9]):
        def r(d, y, i=i, a=row[0], b=row[-1]):
            yy = y + 36 + i*68
            text(d, 225, yy, a, 46, MINT, 230); text(d, 360, yy, "=", 42, DIM); text(d, 495, yy, b, 46, WHITE, 230)
        out.append(Part(r, it.get("cue"), delay=i*.18))
    return len(out)*68 + 10, out

def i_grid(it):
    cols = max(1, min(14, int(it.get("columns") or 10)))
    rows = it.get("rows") or [{"count": 1, "color": "mint"}]
    n = sum(int(r["count"]) for r in rows); step = min(60, 580/cols, 480/max(1, n))
    def draw(d, y):
        x0 = 360 - step*cols/2
        for c in range(cols):
            yy = y
            for r in rows:
                for _ in range(int(r["count"])):
                    d.rounded_rectangle([x0+c*step, yy, x0+c*step+step*.85, yy+step*.85], step*.14,
                                        fill=COL.get(r.get("color"), MINT)+(255,))
                    yy += step
    return n*step + 16, [Part(draw, it.get("cue"))]

def i_answer(it):
    def draw(d, y):
        box(d, 90, y, 630, y+140, AMB, 30); text(d, 360, y+70, it["text"], 70, AMB, 500)
    return 156, [Part(draw, it.get("cue"), anim="pop")]

def i_comment(it):
    def draw(d, y):
        d.rounded_rectangle([110, y, 610, y+104], 30, fill=CTA+(255,))
        d.polygon([(200, y+103), (252, y+103), (192, y+140)], fill=CTA+(255,))
        text(d, 360, y+52, it["text"], 44, INK, 470)
    return 156, [Part(draw, it.get("cue"), glow=False, anim="pop")]

def i_badge(it):
    w = min(600, font(38).getlength(str(it["text"])) + 70)
    def draw(d, y):
        box(d, 360-w/2, y, 360+w/2, y+74, MINT, 37); text(d, 360, y+37, it["text"], 38, MINT, w-36)
    return 90, [Part(draw, it.get("cue"), anim="pop")]

def draw_shape(d, sh, y0):
    c = COL.get(sh.get("color"), MINT)
    a = 70 if sh.get("dim") else 255
    X = lambda x: 60 + float(x)
    Y = lambda y: y0 + float(y)
    t = sh["t"]
    if t in ("circle", "arc", "sector", "segment"):
        r = float(sh["r"]); cx, cy = float(sh["cx"]), float(sh["cy"])
        bb = [X(cx-r), Y(cy-r), X(cx+r), Y(cy+r)]
        if t == "circle": d.ellipse(bb, outline=c+(a,), width=6, fill=c+(30,) if sh.get("fill") else None)
        elif t == "arc": d.arc(bb, float(sh["a0"]), float(sh["a1"]), fill=c+(a,), width=9)
        elif t == "sector": d.pieslice(bb, float(sh["a0"]), float(sh["a1"]), fill=c+(a*90//255,), outline=c+(a,), width=4)
        else: d.chord(bb, float(sh["a0"]), float(sh["a1"]), fill=c+(a*100//255,), outline=c+(a,), width=4)
    elif t == "line":
        d.line([(X(sh["x1"]), Y(sh["y1"])), (X(sh["x2"]), Y(sh["y2"]))], fill=c+(a,), width=6)
    elif t == "poly":
        pts = [(X(p[0]), Y(p[1])) for p in sh["points"]]
        if sh.get("fill"): d.polygon(pts, fill=c+(a*80//255,))
        d.line(pts + pts[:2], fill=c+(a,), width=5, joint="curve")
    elif t == "dot":
        d.ellipse([X(sh["cx"])-11, Y(sh["cy"])-11, X(sh["cx"])+11, Y(sh["cy"])+11], fill=c+(a,))
    elif t == "node":
        bubble(d, X(sh["cx"]), Y(sh["cy"]), sh.get("label", ""), 36, c)
    elif t == "pill":
        w = min(300, font(32).getlength(str(sh["text"])) + 40); x, y = X(sh["x"]), Y(sh["y"])
        d.rounded_rectangle([x-w/2, y-27, x+w/2, y+27], 27, fill=INK+(245,), outline=c+(a,), width=3)
        text(d, x, y, sh["text"], 32, c, w-24)
    elif t == "text":
        text(d, X(sh["x"]), Y(sh["y"]), sh["text"], float(sh.get("size", 32)), c, 560)

def i_drawing(it):
    out = []
    for sh in it["shapes"]:
        cue = sh.get("cue")
        out.append(Part(lambda d, y, sh=sh: draw_shape(d, sh, y), cue, carry=not cue, until=sh.get("until"),
                        z=1 if sh["t"] in ("pill", "text", "node", "dot") else 0,
                        anim="wipe" if sh["t"] == "line" else "pop" if sh["t"] in ("pill", "node", "dot") else "fade"))
    return float(it["height"]) + 20, out

# ---------- विषयानुसार नवीन builders ----------
def i_hexagon(it):
    R = 215
    def P(y, i):
        a = math.radians(180 + 60*i)
        return 360 + R*math.cos(a), y + 250 + R*math.sin(a)
    center = lambda y: (360, y+250)
    sides = {"left_cue": (0, 1, 5), "right_cue": (2, 3, 4)}       # tan, sin, sec | cos, cot, cosec
    def nodes(d, y, ids):
        for i in ids: bubble(d, *P(y, i), HEX[i], 46, MINT, size=32)
    def hub(d, y):
        for i in range(6):
            (x0, y0), (x1, y1) = center(y), P(y, i)
            d.line([(x0 + (x1-x0)*34/R, y0 + (y1-y0)*34/R), (x1 - (x1-x0)*46/R, y1 - (y1-y0)*46/R)],
                   fill=DIM+(200,), width=3)
        bubble(d, *center(y), "1", 34, WHITE, size=38)
    def base(d, y):
        for i in range(6): d.line([P(y, i), P(y, (i+1) % 6)], fill=MINT+(255,), width=5)
        if not it.get("center_cue"): hub(d, y)
        for key, ids in sides.items():
            if not it.get(key): nodes(d, y, ids)
    carry = bool(it.get("carry"))                  # मागच्या scene ची आकृती: सुरुवातीपासून दिसते
    out = [Part(base, it.get("cue"), carry=carry)]
    def shade(d, y):                                          # तीन पायथागोरस त्रिकोण, फिके
        for ids, _ in HEX_SQUARE.values():
            d.polygon([center(y) if j is None else P(y, j) for j in ids], fill=MINT+(48,))
    out.append(Part(shade, it.get("shade_cue") or it.get("cue"), with_prev=not it.get("shade_cue"), z=-1, glow=False,
                    carry=carry))
    for key, ids in sides.items():
        if it.get(key): out.append(Part(lambda d, y, ids=ids: nodes(d, y, ids), it[key], z=1))
    if it.get("center_cue"): out.append(Part(hub, it["center_cue"]))
    if it.get("reciprocal_cue"):
        def rec(d, y):
            for i, c in zip(range(3), (AMB, PINK, VIOLET)):
                (x1, y1), (x2, y2) = P(y, i), P(y, i+3)
                for a, b in (((x1, y1), (x2, y2)), ((x2, y2), (x1, y1))):
                    dx, dy = (b[0]-a[0])/(2*R), (b[1]-a[1])/(2*R)
                    d.line([(a[0]+dx*48, a[1]+dy*48), (b[0]-dx*(R+36), b[1]-dy*(R+36))], fill=c+(255,), width=8)
        out.append(Part(rec, it["reciprocal_cue"], anim="wipe"))
    if it.get("arrows_cue"):
        def arrows(d, y):
            for i in range(6):
                (x1, y1), (x2, y2) = P(y, i), P(y, (i+1) % 6)
                mx, my = (x1+x2)/2 - 360, (y1+y2)/2 - (y+250); L = math.hypot(mx, my) or 1
                ox, oy = mx/L*24, my/L*24
                at = lambda f: (x1+(x2-x1)*f+ox, y1+(y2-y1)*f+oy)
                arrow(d, at(.28), at(.72), AMB, 5, 16)
        out.append(Part(arrows, it["arrows_cue"]))
    # highlights: त्रिकोण बदलत जातो, सूत्रे खाली साठत जातात (3 पर्यंत)
    hs = it.get("highlights") or []
    parsed = [hex_parts(h) for h in hs]
    n, uid = len(parsed), ("hex", id(it))
    keep = 1 < n <= 3
    frac = any("|" in label for _, label in parsed)
    def spot(k):
        if keep and frac: return 360 + (k - (n-1)/2)*204, 564, 40, 194
        if keep: return 360, 538 + k*60, 42, 560
        return 360, 552 if frac else 530, 44, 560
    def formula(k, color):
        x, dy, size, maxw = spot(k)
        return lambda d, y: text(d, x, y+dy, parsed[k][1], size, color, maxw)
    for k, ((ids, label), h) in enumerate(zip(parsed, hs)):
        def hl(d, y, ids=ids):
            pts = [center(y) if j is None else P(y, j) for j in ids]
            d.polygon(pts, fill=AMB+(70,))
            d.line(pts + pts[:2], fill=AMB+(255,), width=7, joint="curve")
            for j in ids:
                if j is None: bubble(d, *center(y), "1", 34, AMB, size=38)
                else: bubble(d, *P(y, j), HEX[j], 46, AMB, filled=True, size=32)
        out.append(Part(hl, h.get("cue"), slot=uid, z=1))
        out.append(Part(formula(k, AMB), h.get("cue"), slot=("hexf", uid, k), z=1))
        if keep and k < n-1:          # पुढचे highlight आले की हे सूत्र पांढरे होऊन राहते
            out.append(Part(formula(k, WHITE), hs[k+1].get("cue"), slot=("hexf", uid, k), z=1))
    if not parsed: height = 500
    elif frac: height = 608
    else: height = 508 + (n if keep else 1)*60
    return height, out

def draw_clock(d, cx, cy, r, ha, ma, numbers=True):
    d.ellipse([cx-r, cy-r, cx+r, cy+r], fill=PANEL+(255,), outline=MINT+(255,), width=7)
    at = lambda a, l: (cx + l*math.sin(math.radians(a)), cy - l*math.cos(math.radians(a)))
    for n in range(1, 13):
        if numbers: text(d, *at(n*30, r*.8), str(n), r*.14, WHITE, r*.26)
        else: d.line([at(n*30, r*.82), at(n*30, r*.92)], fill=WHITE+(255,), width=5)
    d.line([(cx, cy), at(ha, r*.45)], fill=AMB+(255,), width=max(8, int(r*.07)))
    d.line([(cx, cy), at(ma, r*.66)], fill=WHITE+(255,), width=max(5, int(r*.04)))
    d.ellipse([cx-10, cy-10, cx+10, cy+10], fill=PINK+(255,))

def clock_text(total):
    h, m = divmod(total % 720, 60)
    return f"{h or 12}:{m:02d}"

def i_clock(it):
    h, m = int(it["hour"]) % 12, int(it["minute"])
    ha, ma = h*30 + m*.5, m*6
    img = it.get("image") if it.get("image") in ("mirror", "water") else None
    if img == "mirror": cx, cy, r, total = 200, 160, 135, 340
    elif img == "water": cx, cy, r, total = 360, 135, 125, 590
    else: cx, cy, r, total = 360, 235, 225, 540
    def base(d, y):
        draw_clock(d, cx, y+cy, r, ha, ma)
        if img != "water": text(d, cx, y+cy+r+34, clock_text(h*60+m), 36, DIM, 200)
        else: text(d, cx+r+70, y+cy, clock_text(h*60+m), 36, DIM, 120)
    out = [Part(base, it.get("cue"))]
    if it.get("angle_cue"):
        diff = (ma - ha) % 360
        a0, sweep = (ha, diff) if diff <= 180 else (ma, 360 - diff)
        def ang(d, y):
            rr = r*.34
            d.pieslice([cx-rr, y+cy-rr, cx+rr, y+cy+rr], a0-90, a0-90+sweep, fill=PINK+(110,), outline=PINK+(255,), width=4)
            mid = math.radians(a0 + sweep/2)
            bubble(d, cx + r*.53*math.sin(mid), y+cy - r*.53*math.cos(mid), fmt(sweep) + "°", r*.17, PINK, size=r*.13)
        out.append(Part(ang, it["angle_cue"], z=1))
    if img:
        cue = it.get("image_cue")
        def refl(d, y):
            t = h*60 + m
            if img == "mirror":
                dotted(d, (360, y), (360, y+340), PINK)
                draw_clock(d, 520, y+cy, r, (360-ha) % 360, (360-ma) % 360, numbers=False)
                text(d, 520, y+cy+r+34, "आरशात " + clock_text(720-t), 36, AMB, 260)
            else:
                dotted(d, (150, y+285), (570, y+285), PINK)
                draw_clock(d, 360, y+435, r, (180-ha) % 360, (180-ma) % 360, numbers=False)
                text(d, 360, y+575, "पाण्यात " + clock_text(1110-t), 36, AMB, 300)      # 18:30 - वेळ (पुस्तकी नियम)
        out.append(Part(refl, cue))
    return total, out

def i_dice(it):
    faces = [str(f) for f in it["faces"]]
    net = it.get("view") == "net"
    if net:
        s = 140
        cells = [(1, 0), (0, 1), (1, 1), (2, 1), (3, 1), (1, 2)]
        def quad(y, i):
            x, yy = 80 + cells[i][0]*s, y + cells[i][1]*s
            return [(x, yy), (x+s, yy), (x+s, yy+s), (x, yy+s)]
        opposite = {0: 5, 5: 0, 1: 3, 3: 1, 2: 4, 4: 2}
        height = 3*s + 10
    else:
        def quad(y, i):
            top = [(360, y+10), (560, y+110), (360, y+210), (160, y+110)]
            front = [(160, y+110), (360, y+210), (360, y+440), (160, y+340)]
            side = [(360, y+210), (560, y+110), (560, y+340), (360, y+440)]
            return [top, front, side][i]
        height = 460
    def face(d, y, i, color, a):
        q = quad(y, i)
        d.polygon(q, fill=PANEL+(255,))
        d.polygon(q, fill=color+(a,) if a < 255 else color+(255,))
        d.line(q + q[:2], fill=color+(255,), width=5, joint="curve")
        cx, cy = sum(p[0] for p in q)/4, sum(p[1] for p in q)/4
        text(d, cx, cy, faces[i], 62, INK if a == 255 else WHITE, 100)
    def base(d, y):
        for i in range(len(faces)):
            q = quad(y, i); d.polygon(q, fill=PANEL+(255,)); d.line(q + q[:2], fill=MINT+(255,), width=5, joint="curve")
            text(d, sum(p[0] for p in q)/4, sum(p[1] for p in q)/4, faces[i], 62, WHITE, 100)
    out = [Part(base, it.get("cue"))]
    for n, mk in enumerate(it.get("marks", [])):
        i = int(mk["face"]); color = (AMB, PINK, VIOLET)[n % 3]
        def lit(d, y, i=i, color=color):
            face(d, y, i, color, 255)
            if net: face(d, y, opposite[i], color, 255)
        out.append(Part(lit, mk.get("cue"), z=1))
    return height, out

def i_venn(it):
    names = [str(s) for s in it["sets"]][:3]; n = len(names)
    if n == 2:
        circles, r, height = [(270, 230), (450, 230)], 180, 460
    else:
        circles, r, height = [(280, 205), (440, 205), (360, 345)], 150, 560
    cols = (MINT, AMB, PINK)
    letters = "ABC"[:n]
    def runs(key):
        """त्या region मधील आडव्या पट्ट्या (x0, x1, y)."""
        want = set() if key == "outside" else set(key)
        out = []
        for yy in range(40, 500, 3):
            start = None
            for x in range(80, 644, 3):
                inside = {letters[i] for i, (cx, cy) in enumerate(circles) if (x-cx)**2 + (yy-cy)**2 < r*r}
                if inside == want and x < 640:
                    if start is None: start = x
                elif start is not None:
                    out.append((start, x, yy)); start = None
        return out
    def spot(key):
        if key == "outside": return 615, height - 40
        rs = runs(key)
        total = sum(b-a for a, b, _ in rs) or 1
        return (sum((a+b)/2*(b-a) for a, b, _ in rs)/total, sum(yy*(b-a) for a, b, yy in rs)/total)
    regions = it.get("regions") or {}
    spots = {k: spot(k) for k in set(regions) | {h["region"] for h in it.get("highlights", [])}}
    def label(d, y, k, color):
        if str(regions.get(k, "")) != "":
            x, yy = spots[k]; text(d, x, y+yy, regions[k], 40, color, 80)
    def base(d, y):
        for (cx, cy), c in zip(circles, cols):
            d.ellipse([cx-r, y+cy-r, cx+r, y+cy+r], outline=c+(255,), width=6)
        if "outside" in regions: box(d, 70, y+5, 650, y+height-5, DIM, 18, fill=False)
        for i, name in enumerate(names):
            x, yy = circles[i]
            ty = y + (yy - r - 24 if i < 2 else yy + r + 26)
            text(d, x + (-40 if i == 0 else 40 if i == 1 else 0), ty, name, 34, cols[i], 190)
    out = [Part(base, it.get("cue"))]
    for k in regions:
        out.append(Part(lambda d, y, k=k: label(d, y, k, WHITE), it.get("cue"), with_prev=True, z=1))
    uid = ("venn", id(it))
    for h in it.get("highlights", []):
        k = h["region"]; rs = runs(k)
        def hl(d, y, k=k, rs=rs):
            for a, b, yy in rs:
                if k != "outside" or (b > 74 and a < 646 and yy < height - 8):
                    d.rectangle([a, y+yy, b-1, y+yy+2], fill=AMB+(120,))
            label(d, y, k, WHITE)
        out.append(Part(hl, h.get("cue"), slot=uid, z=2))
    return height + 20, out

def i_compass(it):
    steps = it["steps"][:6]; unit = it.get("unit") or ""
    pts = [(0.0, 0.0)]
    for s in steps:
        dx, dy = DIRS[s["dir"]]; L = math.hypot(dx, dy); dist = num(s["dist"])
        pts.append((pts[-1][0] + dx/L*dist, pts[-1][1] + dy/L*dist))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    k = min(360/max(max(xs)-min(xs), 1e-9), 330/max(max(ys)-min(ys), 1e-9))
    mx, my = (max(xs)+min(xs))/2, (max(ys)+min(ys))/2
    Q = lambda y, p: (310 + (p[0]-mx)*k, y + 270 + (p[1]-my)*k)
    def base(d, y):
        cx, cy = 600, y+66
        arrow(d, (cx, cy), (cx, cy-36), PINK, 5, 14)
        for dx, dy in ((0, 1), (1, 0), (-1, 0)): d.line([(cx, cy), (cx+dx*34, cy+dy*34)], fill=DIM+(255,), width=4)
        for s, dx, dy in (("N", 0, -52), ("S", 0, 50), ("E", 48, 0), ("W", -50, 0)):
            text(d, cx+dx, cy+dy, s, 26, WHITE, 30)
        bubble(d, *Q(y, pts[0]), "A", 22, MINT, filled=True)
    out = [Part(base, it.get("cue"))]
    for i, s in enumerate(steps):
        def leg(d, y, i=i, s=s):
            p0, p1 = Q(y, pts[i]), Q(y, pts[i+1])
            L = math.hypot(p1[0]-p0[0], p1[1]-p0[1]) or 1; ux, uy = (p1[0]-p0[0])/L, (p1[1]-p0[1])/L
            arrow(d, (p0[0]+ux*22, p0[1]+uy*22), (p1[0]-ux*6, p1[1]-uy*6), MINT, 7, 20)
            tx, ty = (p0[0]+p1[0])/2 + uy*46, (p0[1]+p1[1])/2 - ux*34
            text(d, tx, ty, s.get("label") or f"{fmt(num(s['dist']))} {unit}".strip(), 30, WHITE, 140)
        out.append(Part(leg, s.get("cue"), anim="fade", z=1))
    def end(d, y): bubble(d, *Q(y, pts[-1]), "B", 22, AMB, filled=True)
    out.append(Part(end, steps[-1].get("cue"), with_prev=True, z=2))
    gap = math.hypot(*pts[-1])
    if it.get("distance_cue") and gap > 1e-6:
        def dist(d, y):
            p0, p1 = Q(y, pts[0]), Q(y, pts[-1])
            dotted(d, p0, p1, AMB)
            x, yy = (p0[0]+p1[0])/2, (p0[1]+p1[1])/2
            s = it.get("distance_label") or f"{fmt(gap)} {unit}".strip()
            box(d, x-78, yy-28, x+78, yy+28, AMB, 24, a=255); text(d, x, yy, s, 32, INK, 144)
        out.append(Part(dist, it["distance_cue"], z=3))
    return 500, out

def i_pie(it):
    total = 360 if it.get("unit") == "degree" else 100
    sign = "°" if total == 360 else "%"
    slices = it["slices"][:6]
    colors = (MINT, AMB, PINK, VIOLET, BLUE, DIM)
    cx, r = 360, 165
    def ring(d, y): d.ellipse([cx-r, y+55, cx+r, y+55+2*r], fill=PANEL+(255,), outline=WHITE+(120,), width=3)
    out = [Part(ring, it.get("cue"), z=-1)]
    a = -90.0
    for i, s in enumerate(slices):
        sweep = 360*num(s["value"])/total
        def part(d, y, i=i, s=s, a0=a, sweep=sweep):
            cy = y + 55 + r
            d.pieslice([cx-r, cy-r, cx+r, cy+r], a0, a0+sweep, fill=colors[i]+(255,), outline=INK+(255,), width=4)
            mid = math.radians(a0 + sweep/2)
            text(d, cx + (r+54)*math.cos(mid), cy + (r+36)*math.sin(mid), fmt(num(s["value"])) + sign, 32, colors[i], 100)
            x, yy = 80 + (i % 2)*300, y + 450 + (i//2)*48
            d.rounded_rectangle([x, yy-16, x+32, yy+16], 6, fill=colors[i]+(255,))
            text(d, x+46, yy, s.get("label", ""), 30, WHITE, 230, anchor="lm")
        out.append(Part(part, s.get("cue") or it.get("cue"), delay=0 if s.get("cue") else i*.3))
        a += sweep
    return 450 + math.ceil(len(slices)/2)*48, out

def i_tree(it):
    years = int(it["years"])
    if it.get("mode") == "probability": return tree_prob(it, years)
    P, rate = num(it["principal"]), num(it["rate"])/100
    # प्रत्येक वर्षाचे व्याज: [(रक्कम, पालक)] ; पालक None = मुद्दल, अन्यथा मागील वर्षातील क्रमांक
    rows = [[(P*rate, None)]]
    for _ in range(1, years):
        rows.append([(P*rate, None)] + [(v*rate, j) for j, (v, _) in enumerate(rows[-1])])
    X = lambda row, j: 170 + 480*(j+.5)/len(rows[row])
    RY = lambda y, row: y + 170 + row*125
    def root(d, y):
        box(d, 220, y, 520, y+76, WHITE, 20); text(d, 370, y+38, "मुद्दल " + fmt(P), 38, WHITE, 280)
    out = [Part(root, it.get("cue"))]
    cues = it.get("year_cues") or []
    for row in range(years):
        def level(d, y, row=row):
            yy = RY(y, row)
            text(d, 110, yy, f"वर्ष {row+1}", 28, DIM, 100)
            for j, (v, parent) in enumerate(rows[row]):
                c = MINT if parent is None else AMB
                top = (370, y+76) if parent is None else (X(row-1, parent), RY(y, row-1)+32)
                d.line([top, (X(row, j), yy-32)], fill=c+(120,), width=3)
                w = min(130, 480/len(rows[row]) - 10)
                d.rounded_rectangle([X(row, j)-w/2, yy-32, X(row, j)+w/2, yy+32], 14, fill=INK+(255,))
                box(d, X(row, j)-w/2, yy-32, X(row, j)+w/2, yy+32, c, 14)
                text(d, X(row, j), yy, "?" if it.get("quiz") else fmt(v), 36, WHITE, w-10)
        out.append(Part(level, cues[row] if row < len(cues) else None, z=row))
    if it.get("total_cue"):
        ci = sum(v for row in rows for v, _ in row)
        def tot(d, y):
            text(d, 360, RY(y, years-1)+92, f"चक्रवाढ व्याज = *{fmt(ci)}*", 44, WHITE, 560)
        out.append(Part(tot, it["total_cue"]))
    return 170 + years*125 + 50, out

def tree_prob(it, depth):
    br = [str(b) for b in (it.get("branches") or ["H", "T"])][:2]
    X = lambda level, j: 60 + 600*(j+.5)/2**level
    LY = lambda y, level: y + 30 + level*(360/depth)
    def node(d, y, level, j, color, filled=False):
        bubble(d, X(level, j), LY(y, level), br[j % 2], 30, color, filled, size=28)
    def base(d, y):
        d.ellipse([348, y+18, 372, y+42], fill=WHITE+(255,))
        for level in range(1, depth+1):
            for j in range(2**level):
                d.line([(X(level-1, j//2), LY(y, level-1)), (X(level, j), LY(y, level))], fill=MINT+(150,), width=4)
        for level in range(1, depth+1):
            for j in range(2**level): node(d, y, level, j, MINT)
    out = [Part(base, it.get("cue"))]
    for h in it.get("highlights", []):
        def path(d, y, h=h):
            j, prev = 0, (360, y+30)
            for level, step in enumerate(h["path"][:depth], 1):
                j = j*2 + int(step)
                d.line([prev, (X(level, j), LY(y, level))], fill=AMB+(255,), width=8)
                prev = (X(level, j), LY(y, level))
            j = 0
            for level, step in enumerate(h["path"][:depth], 1):
                j = j*2 + int(step); node(d, y, level, j, AMB, True)
        out.append(Part(path, h.get("cue"), z=1))
    if it.get("result"):
        out.append(Part(lambda d, y: text(d, 360, y+460, it["result"], 48, AMB, 560), it.get("result_cue")))
    return 500 if it.get("result") else 430, out

def i_alligation(it):
    c, dr, m = num(it["cheaper"]), num(it["dearer"]), num(it["mean"])
    unit = it.get("unit") or ""
    a, b = dr - m, m - c
    ratio = Fraction(round(a*1000), round(b*1000))
    money = lambda v: unit + fmt(v) if unit in ("₹", "$") else f"{fmt(v)} {unit}".strip()
    def node(d, x, yy, s, color, w=170):
        d.rounded_rectangle([x-w/2, yy-44, x+w/2, yy+44], 20, fill=INK+(255,))
        box(d, x-w/2, yy-44, x+w/2, yy+44, color, 20)
        text(d, x, yy, s, 46, WHITE, w-16)
    def base(d, y):
        text(d, 160, y+18, it.get("cheaper_label") or "स्वस्त", 30, DIM, 200)
        text(d, 560, y+18, it.get("dearer_label") or "महाग", 30, DIM, 200)
        node(d, 160, y+84, money(c), MINT); node(d, 560, y+84, money(dr), MINT)
    out = [Part(base, it.get("cue"))]
    out.append(Part(lambda d, y: node(d, 360, y+225, money(m), AMB), it.get("mean_cue"), z=1))
    def cross(d, y):
        for x0, x1 in ((160, 560), (560, 160)):
            d.line([(x0, y+128), (x1, y+322)], fill=WHITE+(130,), width=5)
    cue = it.get("cross_cue") or it.get("mean_cue")
    out.append(Part(cross, cue, anim="wipe"))
    def diffs(d, y):
        if it.get("quiz"):
            node(d, 160, y+366, "?", PINK); node(d, 560, y+366, "?", PINK); return
        node(d, 160, y+366, fmt(a), PINK); node(d, 560, y+366, fmt(b), PINK)
        text(d, 160, y+440, f"{fmt(dr)} − {fmt(m)}", 28, DIM, 200)
        text(d, 560, y+440, f"{fmt(m)} − {fmt(c)}", 28, DIM, 200)
    out.append(Part(diffs, cue, delay=.5, z=1))
    def res(d, y):
        value = "?" if it.get("quiz") else f"{ratio.numerator} : {ratio.denominator}"
        text(d, 360, y+510, f"गुणोत्तर = *{value}*", 50, WHITE, 560)
    out.append(Part(res, it.get("ratio_cue") or cue, delay=0 if it.get("ratio_cue") else 1.0))
    return 545, out

def i_series(it):
    terms = [str(t) for t in it["terms"]][:8]; n = len(terms)
    bw = min(100, (600 - (n-1)*14)/n); step = bw + 14
    x0 = 360 - (n*step - 14)/2
    X = lambda i: x0 + i*step + bw/2
    def cell(d, y, i, s, color, a=40):
        d.rounded_rectangle([X(i)-bw/2, y+130, X(i)+bw/2, y+230], 14, fill=INK+(255,))
        box(d, X(i)-bw/2, y+130, X(i)+bw/2, y+230, color, 14, a=a)
        text(d, X(i), y+180, s, 46, WHITE, bw-8)
    uid = ("series", id(it))
    def base(d, y):
        for i, t in enumerate(terms):
            if t != "?": cell(d, y, i, t, MINT)
    out = [Part(base, it.get("cue"))]
    holes = [i for i, t in enumerate(terms) if t == "?"]
    def q(d, y):
        for i in holes: cell(d, y, i, "?", AMB)
    if holes:
        out.append(Part(q, it.get("cue"), with_prev=True, slot=uid))
    for j in it.get("jumps", []):
        i = int(j["from"])
        def jump(d, y, i=i, j=j):
            d.arc([X(i), y+78, X(i+1), y+170], 180, 360, fill=AMB+(255,), width=6)
            d.polygon([(X(i+1), y+128), (X(i+1)-13, y+108), (X(i+1)+9, y+106)], fill=AMB+(255,))
            text(d, (X(i)+X(i+1))/2, y+46, j["label"], 36, AMB, step+6)
        out.append(Part(jump, j.get("cue"), anim="wipe", z=1))
    if holes and it.get("answer") not in (None, ""):
        def ans(d, y): cell(d, y, holes[0], str(it["answer"]), AMB, a=110)
        out.append(Part(ans, it.get("answer_cue"), slot=uid, z=2))
    return 250, out

def i_code_map(it):
    top, bot = [str(t) for t in it["top"]][:9], [str(t) for t in it["bottom"]][:9]; n = len(top)
    bw = min(110, (600 - (n-1)*12)/n); step = bw + 12
    x0 = 360 - (n*step - 12)/2
    X = lambda i: x0 + i*step + bw/2
    def cell(d, x, yy, s, color):
        d.rounded_rectangle([x-bw/2, yy, x+bw/2, yy+92], 14, fill=INK+(255,))
        box(d, x-bw/2, yy, x+bw/2, yy+92, color, 14)
        if s != "": text(d, x, yy+46, s, 50, WHITE, bw-8)
    quiz = bool(it.get("quiz"))
    shifts = {} if quiz else {int(s["index"]): s for s in it.get("shifts", [])}
    def base(d, y):
        for i in range(n):
            cell(d, X(i), y, top[i], MINT)
            cell(d, X(i), y+240, "?" if quiz else "" if i in shifts else bot[i], AMB if i not in shifts else DIM)
    out = [Part(base, it.get("cue"))]
    for i, s in sorted(shifts.items()):
        def shift(d, y, i=i, s=s):
            arrow(d, (X(i), y+98), (X(i), y+142), AMB, 6, 16)
            text(d, X(i), y+166, s["label"], 34, AMB, step)
            arrow(d, (X(i), y+190), (X(i), y+234), AMB, 6, 16)
            cell(d, X(i), y+240, bot[i], AMB)
        out.append(Part(shift, s.get("cue"), z=1))
    return 345, out

def i_track(it):
    mode = it.get("mode") or "opposite"
    A, B = it["a"], it["b"]
    a, b = num(A["speed"]), num(B["speed"])
    unit = it.get("unit") or ""
    spd = lambda v: f"{fmt(v)} {unit}".strip()
    move = it.get("move_cue") or it.get("cue")
    def vehicle(x, yy, right, label, color):
        def draw(d, y):
            w, top = 150, y + yy
            tip = x + w if right else x
            back = x if right else x + w
            s = 1 if right else -1
            d.polygon([(back, top), (tip-s*32, top), (tip, top+32), (tip-s*32, top+64), (back, top+64)], fill=color+(255,))
            text(d, x+w/2-s*10, top+32, label, 30, INK, w-44)
        return draw
    if mode == "boat":
        v1, v2 = a + b, a - b
        objs = [(70, 56, True, "प्रवाहासोबत", MINT, 340), (500, 196, False, "उलट दिशेने", AMB, -340*v2/v1)]
        info = f"होडी {spd(a)}  •  प्रवाह {spd(b)}"
        result = f"खाली *{spd(v1)}*   वर *{spd(v2)}*"
    else:
        top = max(a, b)
        if mode == "same":
            objs = [(70, 56, True, A.get("label", "A"), MINT, 330*a/top), (180, 196, True, B.get("label", "B"), AMB, 330*b/top)]
            rel, sign = abs(a-b), "−"
        else:
            objs = [(70, 56, True, A.get("label", "A"), MINT, 210*a/top), (500, 196, False, B.get("label", "B"), AMB, -210*b/top)]
            rel, sign = a + b, "+"
        info = ""
        hi, lo = (max(a, b), min(a, b)) if mode == "same" else (a, b)
        result = f"सापेक्ष वेग = {fmt(hi)} {sign} {fmt(lo)} = *{spd(rel)}*"
    def base(d, y):
        for yy in (130, 270):
            d.line([(60, y+yy), (660, y+yy)], fill=WHITE+(255,), width=5)
            for x in range(70, 660, 40): d.line([(x, y+yy+4), (x-12, y+yy+18)], fill=DIM+(255,), width=4)
        if mode == "boat":
            arrow(d, (280, y+172), (440, y+172), BLUE, 8, 24)
            text(d, 360, y+20, info, 30, DIM, 580)
        else:
            text(d, 190, y+20, f"{A.get('label', 'A')}: {spd(a)}", 30, MINT, 270)
            text(d, 530, y+20, f"{B.get('label', 'B')}: {spd(b)}", 30, AMB, 270)
    out = [Part(base, it.get("cue"))]
    for x, yy, right, label, color, dx in objs:
        out.append(Part(vehicle(x, yy, right, label, color), move, shift=dx, secs=2.5, z=1))
    if it.get("relative_cue"):
        out.append(Part(lambda d, y: text(d, 360, y+345, result, 42, WHITE, 580), it["relative_cue"]))
    return 380, out

def i_linkbtn(it):
    def draw(d, y):
        box(d, 180, y, 540, y+74, MINT, 37)
        text(d, 360, y+37, it.get("text") or "Link in Bio", 36, MINT, 320)
    return 90, [Part(draw, it.get("cue"), anim="pop")]

def i_savebtn(it):
    def draw(d, y):
        d.polygon([(112, y+8), (148, y+8), (148, y+70), (130, y+50), (112, y+70)], fill=AMB+(255,))
        text(d, 180, y+40, it.get("text") or "सेव्ह करा • मित्राला पाठवा", 40, WHITE, 450, anchor="lm")
    return 96, [Part(draw, it.get("cue"))]

def i_brandpill(it):
    def draw(d, y):
        box(d, 100, y, 620, y+106, MINT, 53); text(d, 360, y+53, it.get("text") or "Marathi Exam PYQ", 52, MINT, 470)
    return 126, [Part(draw, it.get("cue"))]

def i_subscribe(it):
    def draw(d, y):
        d.rounded_rectangle([170, y+8, 550, y+108], 50, fill=CTA+(255,))
        text(d, 360, y+58, it.get("text") or "Subscribe", 52, INK, 340)
    return 124, [Part(draw, it.get("cue"), anim="pulse")]

# ---------- 100 च्या जवळचे गुणाकार: एकाच पडद्यावर पायरी पायरीने ----------
NEAR_CUES = ("a_cue", "b_cue", "gap_a_cue", "gap_b_cue", "cross_cue", "sub_cue", "first_cue", "mul_cue",
             "last_cue", "carry_cue", "answer_cue")
NEAR_MUST = ("a_cue", "gap_a_cue", "gap_b_cue", "sub_cue", "mul_cue", "answer_cue")
AREA_CUES = ("square_cue", "cut_a_cue", "cut_b_cue", "sum_cue", "corner_cue", "total_cue")
AREA_MUST = ("square_cue", "cut_a_cue", "cut_b_cue", "corner_cue", "total_cue")

def swoosh(x0, x1, dy, cue, **kw):
    """उत्तराखाली काढली जाणारी रेघ."""
    def draw(d, y):
        d.arc([x0, y+dy-22, x1, y+dy+8], 20, 160, fill=AMB+(255,), width=6)
    return Part(draw, cue, anim="wipe", dur=.55, **kw)

def i_neargap(it):
    a, b = int(num(it["a"])), int(num(it["b"]))
    ga, gb = 100 - a, 100 - b
    first, prod = a - gb, ga * gb
    carry, last = divmod(prod, 100)
    uid, out = id(it), []
    cue = {c: it.get(c) for c in NEAR_CUES}
    cue["cross_cue"] = cue["cross_cue"] or cue["sub_cue"]

    def word(x, dy, s, size, color, c, **kw):
        out.append(Part(lambda d, y: text(d, x, y+dy, s, size, color, 560), c, **kw))

    def numbox(x, dy, s, color, c, slot, anim="now", filled=40, ink=None, **kw):
        def draw(d, y):
            d.rounded_rectangle([x-76, y+dy-45, x+76, y+dy+45], 18, fill=PANEL+(255,))
            box(d, x-76, y+dy-45, x+76, y+dy+45, color, 18, a=filled)
            text(d, x, y+dy, s, 58, ink or (color if color == AMB else WHITE), 135)
        out.append(Part(draw, c, slot=f"{slot}{uid}", anim=anim, glow=color == AMB, z=1, **kw))

    def gappill(dy, g, n, color, c, anim="now", **kw):
        def draw(d, y):
            d.rounded_rectangle([420, y+dy-34, 550, y+dy+34], 34, fill=PANEL+(255,))
            box(d, 420, y+dy-34, 550, y+dy+34, color, 34, a=45)
            text(d, 485, y+dy, f"-{g}", 46, color, 110)
        out.append(Part(draw, c, slot=f"g{n}{uid}", anim=anim, glow=color == AMB, z=1, **kw))
        word(485, dy+52, f"100 - {a if n == 'a' else b}", 21, DIM, c, anim="fade", glow=False,
             slot=f"s{n}{uid}")

    word(360, 38, f"{a} × {b}", 66, WHITE, None, carry=True, slot=f"t{uid}")
    word(360, 38, f"{a} × {b} = *{first*100 + prod}*", 66, WHITE, cue["answer_cue"], anim="pop", slot=f"t{uid}")
    for label, c in (("STEP 1 · 100 पासून फरक", cue["a_cue"]), ("STEP 2 · तिरकी वजाबाकी", cue["cross_cue"]),
                     ("STEP 3 · फरक गुणा", cue["mul_cue"])):
        def draw(d, y, label=label):
            box(d, 170, y+88, 550, y+136, MINT, 24); text(d, 360, y+112, label, 27, MINT, 350)
        out.append(Part(draw, c, slot=f"p{uid}", anim="pop", glow=False))
    word(235, 172, "संख्या", 27, DIM, cue["a_cue"], glow=False)
    word(485, 172, "100 पासून फरक", 27, DIM, cue["gap_a_cue"], glow=False)

    ya, yb = 245, 360
    b_cue = cue["b_cue"] or cue["a_cue"]
    numbox(235, ya, str(a), MINT, cue["a_cue"], "a", anim="fly", fly=(285, 38))
    numbox(235, yb, str(b), MINT, b_cue, "b", anim="fly", fly=(435, 38),
           **({} if cue["b_cue"] else {"delay": .25}))
    numbox(235, ya, str(a), AMB, cue["gap_a_cue"], "a")
    numbox(235, ya, str(a), MINT, cue["gap_b_cue"], "a")
    numbox(235, yb, str(b), AMB, cue["gap_b_cue"], "b")
    numbox(235, yb, str(b), DIM, cue["cross_cue"], "b", filled=10, ink=DIM)
    numbox(235, ya, str(a), AMB, cue["cross_cue"], "a")
    numbox(235, ya, str(a), MINT, cue["mul_cue"], "a")
    numbox(235, yb, str(b), MINT, cue["mul_cue"], "b")
    gappill(ya, ga, "a", AMB, cue["gap_a_cue"], anim="pop")
    gappill(yb, gb, "b", AMB, cue["gap_b_cue"], anim="pop")
    gappill(ya, ga, "a", DIM, cue["cross_cue"])
    gappill(ya, ga, "a", AMB, cue["mul_cue"])

    def arrow_draw(d, y):                       # तिरका तुटक बाण: a पासून दुसऱ्याच्या फरकाकडे
        p0, p1 = (318, y+ya+20), (416, y+yb-18)
        dotted(d, p0, p1, AMB, 7)
        ang = math.atan2(p1[1]-p0[1], p1[0]-p0[0])
        d.polygon([p1] + [(p1[0]-24*math.cos(ang+s), p1[1]-24*math.sin(ang+s)) for s in (.5, -.5)], fill=AMB+(255,))
    out.append(Part(arrow_draw, cue["cross_cue"], anim="wipe", dur=.6, z=2))

    def equation(cx, dy, terms, c, result, result_cue):
        """terms: (मजकूर, कुठून उडत येईल | None). उत्तर नंतर उमटते."""
        size = 42
        ws = [font(size).getlength(t) for t, _ in terms] + [font(size).getlength(f"= {result}")]
        x = cx - (sum(ws) + 12*(len(ws)-1)) / 2
        for n, ((t, src), w) in enumerate(zip(terms, ws)):
            kw = {"anim": "fly", "fly": src, "dur": .6} if src else {"anim": "pop"}
            word(x + w/2, dy, t, size, AMB if src else WHITE, c, delay=.3*n, **kw)
            x += w + 12
        word(x + ws[-1]/2, dy, f"= *{result}*", size, WHITE, result_cue or c, anim="pop",
             **({} if result_cue else {"delay": .3*len(terms) + .35}))

    equation(205, 472, [(str(a), (235, ya)), ("−", None), (str(gb), (485, yb))], cue["sub_cue"], first, None)
    equation(515, 472, [(str(ga), (485, ya)), ("×", None), (str(gb), (485, yb))], cue["mul_cue"], prod, None)

    def divider(d, y):
        dotted(d, (360, y+522), (360, y+622), DIM, 4)
    out.append(Part(divider, cue["first_cue"] or cue["sub_cue"], glow=False,
                    **({} if cue["first_cue"] else {"delay": 1.3})))
    word(265, 537, "पहिले digits", 24, DIM, cue["first_cue"] or cue["sub_cue"], glow=False,
         **({} if cue["first_cue"] else {"delay": 1.3}))
    word(265, 593, str(first), 64, WHITE, cue["first_cue"] or cue["sub_cue"], anim="fly", fly=(270, 472), dur=.6,
         slot=f"f{uid}", **({} if cue["first_cue"] else {"delay": 1.3}))
    late = {} if cue["last_cue"] else {"delay": 1.6}
    last_cue = cue["last_cue"] or cue["mul_cue"]
    word(455, 537, "शेवटचे 2", 24, DIM, last_cue, glow=False, **late)
    word(455, 593, f"{last:02d}", 64, AMB, last_cue, anim="fly", fly=(560, 472), dur=.6, **late)
    if carry:
        cc = cue["carry_cue"] or cue["answer_cue"]
        def ball(x, s):
            def draw(d, y): bubble(d, x, y+593, s, 33, AMB, True, 30)
            return draw
        out.append(Part(ball(552, str(carry)), last_cue, anim="pop", slot=f"c{uid}", **late))
        out.append(Part(ball(150, f"+{carry}"), cc, anim="fly", fly=(552, 593), dur=.7, slot=f"c{uid}"))
        word(265, 593, str(first + carry), 64, AMB, cc, anim="pop", slot=f"f{uid}", delay=.65)
    out.append(swoosh(215, 505, 655, cue["answer_cue"], delay=.25))
    return 660, out

def i_area(it):
    """100 × 100 चा tiles वाला square: दोन पट्ट्या कापा, दोनदा कापलेला कोपरा परत जोडा."""
    a, b = int(num(it["a"])), int(num(it["b"]))
    ga, gb = 100 - a, 100 - b
    N, S, X0, Y0, GAP = 18, 20, 165, 48, 16
    na, nb = min(7, max(2, ga)), min(7, max(2, gb))
    cue = {c: it.get(c) for c in AREA_CUES}
    uid, out = id(it), []

    def tiles(cols, rows, color, dx=0, dy=0, alpha=105):
        def draw(d, y):
            for i in cols:
                for j in rows:
                    x0, y0 = X0 + i*S + dx, y + Y0 + j*S + dy
                    d.rounded_rectangle([x0, y0, x0+S-4, y0+S-4], 4, fill=color+(alpha,), outline=color+(235,), width=2)
        return draw

    def word(x, dy, s, size, color, c, **kw):
        out.append(Part(lambda d, y: text(d, x, y+dy, s, size, color, 560), c, **kw))

    def chip(s, c, dx, dy, **kw):
        def draw(d, y):
            w = font(38).getlength(s) + 34
            cx, cy = X0 + dx*S/2, y + Y0 + dy*S/2
            d.rounded_rectangle([cx-w/2, cy-30, cx+w/2, cy+30], 16, fill=INK+(240,))
            text(d, cx, cy, s, 38, WHITE, w-16)
        out.append(Part(draw, c, slot=f"m{uid}", anim="pop", glow=False, z=3, **kw))

    def rule(d, y):                                        # वरचे आणि डावे "100" चे माप
        d.line([(X0, y+34), (X0+N*S-4, y+34)], fill=DIM+(255,), width=3)
        d.line([(X0-16, y+Y0), (X0-16, y+Y0+N*S-4)], fill=DIM+(255,), width=3)
    out.append(Part(rule, cue["square_cue"], glow=False, delay=.5))
    word(X0+N*S/2, 14, "100", 30, DIM, cue["square_cue"], glow=False, delay=.5)
    word(X0-52, Y0+N*S/2, "100", 30, DIM, cue["square_cue"], glow=False, delay=.5)
    every = range(N)
    out.append(Part(tiles(every, every, MINT), cue["square_cue"], slot=f"g{uid}", anim="wipe", dur=1.1, glow=False))
    chip("10000", cue["square_cue"], N, N, delay=1.0)
    out.append(Part(tiles(range(N-na), every, MINT), cue["cut_a_cue"], slot=f"g{uid}", anim="now", glow=False))
    out.append(Part(tiles(range(N-na, N), every, PINK, GAP), cue["cut_a_cue"], anim="fly", slide=(-GAP, 0), dur=.6,
                    glow=False, z=1))
    word(612, Y0+90, f"-{100*ga}", 34, PINK, cue["cut_a_cue"], anim="pop", delay=.45)
    word(X0+(N-na/2)*S+GAP, Y0+N*S+GAP+20, str(ga), 30, PINK, cue["cut_a_cue"], anim="pop", delay=.45)
    out.append(Part(tiles(range(N-na), range(N-nb), MINT), cue["cut_b_cue"], slot=f"g{uid}", anim="now", glow=False))
    out.append(Part(tiles(every, range(N-nb, N), VIOLET, 0, GAP), cue["cut_b_cue"], anim="fly", slide=(0, -GAP),
                    dur=.6, glow=False, z=2))
    word(X0+N*S*.36, Y0+N*S+GAP+20, f"-{100*gb}", 34, VIOLET, cue["cut_b_cue"], anim="pop", delay=.45)
    word(X0-42, Y0+(N-nb/2)*S+GAP, str(gb), 30, VIOLET, cue["cut_b_cue"], anim="pop", delay=.45)
    chip(f"{a} × {b}", cue["cut_b_cue"], N-na, N-nb, delay=.7)
    out.append(Part(tiles(range(N-na, N), range(N-nb, N), AMB, GAP, GAP, 190), cue["corner_cue"], anim="pop", z=4))
    word(612, Y0+(N-nb/2)*S+GAP, f"+{ga*gb}", 36, AMB, cue["corner_cue"], anim="pop", delay=.4)
    word(605, Y0+N*S+GAP+22, "2 वेळा कापला", 22, AMB, cue["corner_cue"], delay=.4, glow=False)
    rest = 10000 - 100*(ga+gb)
    sum_cue = cue["sum_cue"] or cue["corner_cue"]
    word(360, 478, f"10000 − {100*(ga+gb)} = {rest}", 34, DIM, sum_cue, anim="pop",
         **({} if cue["sum_cue"] else {"delay": .8}))
    word(360, 540, f"{rest} + {ga*gb} = *{a*b}*", 52, WHITE, cue["total_cue"], anim="pop")
    out.append(swoosh(360, 540, 590, cue["total_cue"], delay=.3))
    return 596, out

# ---------- cube root: एकाच पडद्यावर पायरी पायरीने ----------
CUBE_CUES = ("split_cue", "last_cue", "pair_cue", "unit_cue", "drop_cue", "line_cue", "high_cue", "low_cue",
             "tens_cue", "answer_cue")
CUBE_MUST = ("split_cue", "last_cue", "pair_cue", "unit_cue", "drop_cue", "line_cue", "tens_cue", "answer_cue")

def cube_root(n):
    r = round(n ** (1 / 3))
    return r if r ** 3 == n else None

def i_cubes(it):
    """1 ते 9 चे cube: cards एकेक करून उमटतात, शेवटचा अंक रंगीत."""
    out = []
    for i in range(9):
        v = str((i+1) ** 3)
        label = f"{i+1}³ = {v[:-1]}*{v[-1]}*"
        def draw(d, y, i=i, label=label):
            x, yy = 160 + (i % 3)*200, y + 55 + (i // 3)*128
            d.rounded_rectangle([x-92, yy-52, x+92, yy+52], 18, fill=PANEL+(255,), outline=CARD_EDGE+(255,), width=3)
            text(d, x, yy, label, 42, WHITE, 165)
        out.append(Part(draw, it.get("cue"), anim="pop", delay=i*.22, glow=False))
    return 366, out

def i_cuberoot(it):
    n = int(num(it["n"])); r = cube_root(n)
    rest, tail = n // 1000, f"{n % 1000:03d}"
    d_last, tens, unit = n % 10, r // 10, r % 10
    quiz = bool(it.get("quiz"))
    uid, out = id(it), []
    cue = {c: it.get(c) for c in CUBE_CUES}

    def word(x, dy, s, size, color, c, **kw):
        out.append(Part(lambda d, y: text(d, x, y+dy, s, size, color, 560), c, **kw))

    def numbox(x, dy, w, s, size, color, c, slot=None, **kw):
        def draw(d, y):
            d.rounded_rectangle([x-w/2, y+dy-40, x+w/2, y+dy+40], 16, fill=PANEL+(255,))
            box(d, x-w/2, y+dy-40, x+w/2, y+dy+40, color, 16, a=45 if color == AMB else 25)
            if s: text(d, x, y+dy, s, size, AMB if color == AMB else WHITE, w-14)
        out.append(Part(draw, c, glow=color == AMB, **({"slot": f"{slot}{uid}"} if slot else {}), **kw))

    def ball(x, dy, v, c, **kw):
        out.append(Part(lambda d, y: bubble(d, x, y+dy, str(v), 34, AMB, False, 40), c, **kw))

    word(360, 42, f"∛{n} = ?" if quiz else f"∛{n}", 72, WHITE, None, carry=True)
    word(250, 116, "बाकी", 24, DIM, cue["split_cue"], glow=False)
    word(440, 116, "शेवटचे 3 digits", 24, DIM, cue["split_cue"], glow=False)
    numbox(250, 172, 100, str(rest), 54, MINT, cue["split_cue"], "l", anim="fly", fly=(310, 42))
    numbox(440, 172, 190, tail, 54, MINT, cue["split_cue"], "r", anim="fly", fly=(410, 42))
    out.append(Part(lambda d, y: dotted(d, (322, y+128), (322, y+216), AMB, 4), cue["split_cue"], glow=False))
    if quiz:
        numbox(360, 318, 150, "?", 80, AMB, cue["split_cue"], delay=.6, anim="pop")
        return 370, out

    font3 = font(54)
    lx = 440 + font3.getlength(tail)/2 - font3.getlength(tail[-1])/2
    out.append(Part(lambda d, y: d.ellipse([lx-27, y+145, lx+27, y+199], outline=AMB+(255,), width=5),
                    cue["last_cue"], anim="pop", z=3))
    word(95, 282, "Step 1", 24, DIM, cue["last_cue"], glow=False)
    ball(230, 282, d_last, cue["last_cue"], anim="fly", fly=(lx, 172), dur=.6, delay=.2)

    def curve(d, y):
        d.arc([266, y+258, 344, y+318], 205, 335, fill=AMB+(255,), width=5)
    out.append(Part(curve, cue["pair_cue"], anim="wipe", dur=.45))
    ball(380, 282, unit, cue["pair_cue"], anim="pop", delay=.3)
    word(530, 282, f"→ {unit}", 48, AMB, cue["pair_cue"], anim="pop", delay=.6)

    word(300, 560, "पहिला", 22, DIM, cue["unit_cue"], glow=False)
    word(388, 560, "शेवटचा", 22, DIM, cue["unit_cue"], glow=False)
    numbox(300, 505, 76, "", 40, MINT, cue["unit_cue"], "p")
    numbox(388, 505, 76, str(unit), 52, AMB, cue["unit_cue"], anim="fly", fly=(540, 282), dur=.6)

    numbox(250, 172, 100, str(rest), 54, AMB, cue["drop_cue"], "l", anim="pop")
    def struck(d, y):
        d.rounded_rectangle([345, y+132, 535, y+212], 16, fill=PANEL+(255,), outline=DIM+(255,), width=2)
        text(d, 440, y+172, tail, 54, DIM, 170)
        d.line([(362, y+200), (518, y+146)], fill=AMB+(255,), width=6)
    out.append(Part(struck, cue["drop_cue"], slot=f"r{uid}", anim="now", z=4, glow=False))

    x0, x1 = 170, 455
    lo, hi = tens ** 3, (tens+1) ** 3
    mx = x0 + (x1-x0) * max(.08, min(.92, (rest-lo) / (hi-lo)))
    def line(d, y):
        d.line([(x0, y+392), (x1, y+392)], fill=WHITE+(255,), width=4)
        for x in (x0, x1): d.line([(x, y+378), (x, y+406)], fill=MINT+(255,), width=5)
    word(95, 392, "Step 2", 24, DIM, cue["line_cue"], glow=False)
    out.append(Part(line, cue["line_cue"], anim="wipe", dur=.5))
    out.append(Part(lambda d, y: d.ellipse([mx-12, y+380, mx+12, y+404], fill=AMB+(255,)), cue["line_cue"],
                    anim="fly", fly=(250, 172), dur=.7, delay=.3, z=2))
    word(mx, 432, str(rest), 34, AMB, cue["line_cue"], delay=.95)
    for x, v, k, c, color in ((x1, hi, tens+1, cue["high_cue"] or cue["low_cue"] or cue["tens_cue"], WHITE),
                              (x0, lo, tens, cue["low_cue"] or cue["tens_cue"], AMB)):
        word(x, 352, str(v), 38, color, c, anim="pop")
        word(x, 434 if abs(x-mx) > 60 else 466, f"{k}³", 24, DIM, c, glow=False)
    word(540, 392, f"→ {tens}", 48, AMB, cue["tens_cue"], anim="pop")
    numbox(300, 505, 76, str(tens), 52, AMB, cue["tens_cue"], "p", anim="fly", fly=(540, 392), dur=.6, delay=.35)

    word(360, 632, f"∛{n} = *{r}*", 62, WHITE, cue["answer_cue"], anim="pop")
    out.append(swoosh(360, 520, 685, cue["answer_cue"], delay=.3))
    return 690, out

BUILDERS = {k: globals()["i_" + k] for k in REQUIRED if k != "tag"}

# ---------- layout ----------
def background():
    ramp = Image.linear_gradient("L").resize((W, H))                     # वर 0, खाली 255
    im = Image.composite(Image.new("RGB", (W, H), BG_BOTTOM), Image.new("RGB", (W, H), BG_TOP), ramp)
    d = ImageDraw.Draw(im)
    for x in range(0, W, 48): d.line([(x, 0), (x, H)], fill=GRID, width=1)
    for y in range(0, H, 48): d.line([(0, y), (W, y)], fill=GRID, width=1)
    return im.convert("RGBA")

def sprite(im, x, y, glow=True):
    """रिकामी जागा कापून (image, x, y); neon glow सह."""
    bb = im.getbbox()
    if not bb: return None
    pad = 18
    out = Image.new("RGBA", (bb[2]-bb[0]+2*pad, bb[3]-bb[1]+2*pad))
    out.paste(im.crop(bb), (pad, pad))
    if glow:
        g = out.filter(ImageFilter.GaussianBlur(7))
        g.putalpha(g.getchannel("A").point(lambda a: int(a*.55)))
        g.alpha_composite(out); out = g
    return out, int(round(x + bb[0] - pad)), int(round(y + bb[1] - pad))

def screen_layer(fn):
    im = Image.new("RGBA", (W, H)); fn(ImageDraw.Draw(im)); return sprite(im, 0, 0)

def pill(d, label, color, y, size=30, h=52):
    w = min(520, font(size).getlength(str(label)) + 56)
    box(d, CX-w/2, y-h/2, CX+w/2, y+h/2, color, h/2)
    text(d, CX, y, label, size, color, w-30)

def layers(scene):
    """scene -> [entry]; entry: sprite (image, x, y) + वेळेची माहिती. k = body चे scale (QA साठी scene वर ठेवतो)."""
    head = str(scene.get("heading", ""))
    big = scene.get("style") == "big" or "?" in head or "√" in head
    hsize = 62 if big else 46
    entries = []
    if head:
        entries.append({"role": "head", "cue": None,
                        "spr": screen_layer(lambda d: text(d, CX, HEAD_Y, head, hsize, AMB, 540))})
    built, y = [], 100.0
    for it in scene["items"]:
        if it["kind"] == "tag":
            c = COL.get(it.get("color"), MINT)
            entries.append({"role": "tag", "cue": it.get("cue"), "slot": "tag",
                            "spr": screen_layer(lambda d: pill(d, it["text"], c, TAG_Y, 24, 42))})
            continue
        h, parts = BUILDERS[it["kind"]](it)
        built.append((y, parts)); y += h + 26
    canvas_h = int(y + 300)
    drawn = []
    for top, parts in built:
        for p in parts:
            im = Image.new("RGBA", (W, canvas_h)); p["draw"](ImageDraw.Draw(im), top); drawn.append((p, im, top))
    boxes = [im.getbbox() for _, im, _ in drawn if im.getbbox()]
    if boxes:
        x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        half = max(360 - x0, x1 - 360, 1)
        bw, bh = BODY[2] - BODY[0], BODY[3] - BODY[1]
        k = min(bw/2/half, bh/max(1, y1 - y0), 1.3)
        scene["_k"] = k
        ox = CX - 360*k
        oy = BODY[1] + (bh - (y1 - y0)*k)*.3 - y0*k
        for p, im, top in drawn:
            bb = im.getbbox()
            if not bb: continue
            crop = im.crop(bb).convert("RGBa")
            crop = crop.resize((max(1, round(crop.width*k)), max(1, round(crop.height*k))), Image.LANCZOS).convert("RGBA")
            spr = sprite(crop, ox + bb[0]*k, oy + bb[1]*k, p.get("glow", True))
            entry = {**{a: b for a, b in p.items() if a != "draw"}, "role": "body", "spr": spr}
            if entry.get("shift"): entry["shift"] *= k
            if entry.get("fly"):                              # कुठून उडत येणार -> पडद्यावरील अंतर
                entry["fly"] = ((entry["fly"][0] - (bb[0]+bb[2])/2)*k, (top + entry["fly"][1] - (bb[1]+bb[3])/2)*k)
            if entry.get("slide"):
                entry["fly"] = (entry["slide"][0]*k, entry["slide"][1]*k)
            entries.append(entry)
    return [e for e in entries if e["spr"]]

# ---------- वेळ ----------
ANIM = .3
ANIM_LEN = {"pop": .42, "fly": .55}

def anim_len(e):
    if e.get("shift"): return e.get("secs", 2.0)
    return e.get("dur") or ANIM_LEN.get(e.get("anim"), ANIM)

def speech_map(pcm, rate, narration):
    """narration मधील अक्षर-स्थान -> वेळ. आवाजातील pause (विरामचिन्हे) वरून जुळवतो."""
    hop = rate // 50
    env = [sum(abs(x) for x in pcm[i:i+hop:4]) / max(1, len(pcm[i:i+hop:4])) for i in range(0, len(pcm), hop)]
    total = len(pcm) / rate
    thr = .08 * sorted(env)[int(len(env)*.95)] if env else 0
    voiced = [i for i, v in enumerate(env) if v > thr]
    start, end = (voiced[0]*.02, (voiced[-1]+1)*.02) if voiced else (0.0, total)
    gaps, run = [], 0
    for i, v in enumerate(env):
        if v <= thr: run += 1
        else:
            if run >= 7 and start < i*.02 < end: gaps.append(i*.02)          # pause संपल्याची वेळ
            run = 0
    n = max(1, len(narration))
    anchors, used = [(0, start)], start
    for m in re.finditer(r"[.?!।,:]\s+", narration):
        pos = m.end()
        p0, t0 = anchors[-1]
        guess = t0 + (end - t0) * (pos - p0) / max(1, n - p0)
        near = [g for g in gaps if g > used + .15 and abs(g - guess) < 1.1]
        if near:
            used = min(near, key=lambda g: abs(g - guess)); anchors.append((pos, used))
    anchors.append((n, end))
    def at(pos):
        for (p0, t0), (p1, t1) in zip(anchors, anchors[1:]):
            if pos <= p1: return t0 + (t1 - t0) * (pos - p0) / max(1, p1 - p0)
        return end
    return at

def estimate_map(narration, dur):
    n = max(1, len(narration))
    return lambda pos: .1 + (dur - .9) * pos / n

def timeline(scene, entries, dur, at_pos=None):
    """प्रत्येक layer कधी दिसावा / जावा: narration मधील cue शब्दांवरून."""
    narr = shorts.tts_prep(scene["narration"])
    at_pos = at_pos or estimate_map(narr, dur)
    def at(cue):
        if not cue: return None
        p = find_cue(narr, cue)
        return at_pos(p) if p >= 0 else None
    last = .1
    for e in entries:
        e["end"] = None
        if e["role"] == "head" or e.get("carry"): e["start"] = -1.0; continue
        c = at(e.get("cue"))
        if e.get("with_prev"): t = last
        elif c is not None: t = max(0.0, c - .12)                      # शब्दाच्या किंचित आधी
        else: t = last + .4
        last = t
        e["start"] = min(t + e.get("delay", 0), dur - .6)
    body = [e for e in entries if e["role"] == "body"]
    if body and min(e["start"] for e in body) > .7:                    # पडदा रिकामा ठेवू नका
        first = min(e["start"] for e in body)
        for e in body:
            if e["start"] - first < .05: e["start"] = .25
    slots = collections.defaultdict(list)
    for e in entries:
        if e.get("slot"): slots[e["slot"]].append(e)
    for group in slots.values():
        group.sort(key=lambda e: e["start"])
        for a, b in zip(group, group[1:]): a["end"] = b["start"]
    done = {e["id"]: e["start"] + ANIM for e in entries if e.get("id")}
    for e in entries:
        if e.get("kill") in done: e["end"] = done[e["kill"]]
        u = at(e.get("until"))
        if u is not None and u > e["start"]: e["end"] = u
    return sorted(entries, key=lambda e: e.get("z", 0))                # z क्रम कायम (stable)

def paint(im, e, t):
    spr, x, y = e["spr"]
    anim = e.get("anim", "fade")
    p = min(1.0, max(0.0, (t - e["start"]) / (anim_len(e) if not e.get("shift") else ANIM)))
    if anim == "now": p = 1.0
    if e.get("shift"):                                        # आडवी हालचाल (train / boat)
        q = min(1.0, max(0.0, (t - e["start"]) / e.get("secs", 2.0)))
        x += int(e["shift"]*q)
    if anim == "pulse":
        s = 1 + .045*math.sin(t*6.5)
        big = spr.resize((round(spr.width*s), round(spr.height*s)), Image.BILINEAR)
        x, y, spr = x - (big.width-spr.width)//2, y - (big.height-spr.height)//2, big
    if p < 1 and anim in ("pop", "fly"):
        q = p - 1
        if anim == "pop":                                     # लहानाचे मोठे, थोडे उसळून
            s = .45 + .55*(1 + 2.9*q**3 + 1.9*q**2)
            big = spr.resize((max(1, round(spr.width*s)), max(1, round(spr.height*s))), Image.BILINEAR)
            x, y, spr = x - (big.width-spr.width)//2, y - (big.height-spr.height)//2, big
            alpha = min(1.0, p*2.5)
        else:                                                 # मूळ जागेवरून उडत येऊन बसते
            dx, dy = e.get("fly") or (0, 40)
            x, y = x + int(dx*-q**3), y + int(dy*-q**3)
            alpha = min(1.0, .35 + p*1.6)
        spr = spr.copy(); spr.putalpha(spr.getchannel("A").point(lambda a: int(a*alpha)))
    elif p < 1:
        if anim == "wipe":                                    # अपारदर्शकच राहतो: खालचे काही दिसत नाही
            spr = spr.crop((0, 0, max(1, int(spr.width*p)), spr.height))
        else:
            spr = spr.copy(); spr.putalpha(spr.getchannel("A").point(lambda a: int(a*p)))
            y += int(16*(1-p))
    im.alpha_composite(spr, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))

def visible(e, t):
    return t >= e["start"] and (e["end"] is None or t < e["end"])

QUIET, FLASH = 3.0, .7          # एवढा वेळ काहीच बदलले नाही तर शेवटचा घटक क्षणभर चमकवा

def nudges(es, dur):
    """[(वेळ, entry)] — स्थिर पडदा टाळण्यासाठी; नवीन मजकूर किंवा सूत्र काहीही जोडत नाही."""
    marks = sorted({0.0, dur} | {max(0.0, e["start"]) for e in es})
    out = []
    for a, b in zip(marks, marks[1:]):
        t = a + 2.4
        while b - a > QUIET and t + FLASH < b:
            live = [e for e in es if e["role"] == "body" and visible(e, t) and e.get("glow", True)
                    and not e.get("shift") and e.get("anim") != "pulse"]
            if live: out.append((t, max(live, key=lambda e: (e["start"], e.get("z", 0)))))
            t += 2.6
    return out

def flash(im, e, strength):
    """घटकाच्या त्याच रंगाची प्रभा क्षणभर वाढते (रंग फिका होत नाही, जागा बदलत नाही)."""
    spr, x, y = e["spr"]
    halo = spr.filter(ImageFilter.GaussianBlur(9))
    halo.putalpha(halo.getchannel("A").point(lambda a: int(min(255, a*1.8)*strength)))
    im.alpha_composite(halo, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))

# ---------- captions ----------
MATHCH = re.compile(r"[0-9³²∛√×÷=<≤>≥→↔%°]")

def caption_layer(s, stars=()):
    """दोन ओळींचा caption: अंक/चिन्हे आणि मुख्य शब्द पिवळे. जास्त मोठा असल्यास font लहान (शब्द गळत नाहीत)."""
    words = re.sub(r"[*{}]", "", str(s).replace("|", "/")).split()
    for size in (44, 40, 36, 32, 28):
        f = font(size); rows, cur, width = [], [], 0
        for w in words:
            n = f.getlength(w + " ")
            if cur and width + n > CAP_W: rows.append((cur, width)); cur, width = [], 0
            cur.append((w, n)); width += n
        rows.append((cur, width))
        if len(rows) <= 2: break
    bare = lambda w: w.strip(".,?!:;|।")
    hi = {w for w in words if MATHCH.search(w) or bare(w) in stars}
    if not hi and words: hi = {max(words, key=len)}
    im = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(im)
    for j, (row, width) in enumerate(rows):
        x = CX - width/2
        for w, n in row:
            d.text((x, CAP_Y + j*(size+14)), w, font=f, fill=(AMB if w in hi else WHITE) + (255,), anchor="lm",
                   stroke_width=3, stroke_fill=(0, 0, 0, 255))
            x += n
    return im

def brand_layer():
    im = Image.new("RGBA", (W, H)); text(ImageDraw.Draw(im), CX, BRAND_Y, "Marathi Exam *PYQ*", 24, MINT); return im

def phrases(t):
    out = []
    for p in re.split(r"(?<=[.?!।,:])\s+", str(t).strip()):
        w = p.split()
        while len(w) > 8: out.append(" ".join(w[:5])); w = w[5:]
        if w: out.append(" ".join(w))
    merged = []
    for p in out:
        if merged and len(p.split()) <= 2 and len(merged[-1].split()) + len(p.split()) <= 8: merged[-1] += " " + p
        else: merged.append(p)
    return merged

def caption_track(scene, at_pos):
    """[(सुरुवातीची वेळ, caption layer)] — timeline सारख्याच घड्याळावर."""
    stars = {w.strip(".,?!:;|।") for part in re.findall(r"\*([^*]+)\*", scene.get("caption", "")) for w in part.split()}
    out, pos = [], 0
    for p in phrases(scene["narration"]) or [scene.get("caption", "")]:
        out.append((0.0 if not out else max(0.0, at_pos(pos)), caption_layer(p, stars)))
        pos += len(shorts.tts_prep(p)) + 1
    return out

def outro(spec):
    items = [{"kind": "eq", "text": spec["recap"], "size": 58, "color": "mint", "cue": "आणखी ट्रिक्स"}] if spec.get("recap") else []
    items += [{"kind": "savebtn", "cue": "व्हिडिओ सेव्ह करा"}, {"kind": "brandpill", "cue": "मित्राला पाठवा"},
              {"kind": "subscribe", "cue": "Subscribe करा"}, {"kind": "linkbtn", "cue": "लिंक पण बघा"}]
    return {"heading": "आणखी ट्रिक्स हव्यात?", "style": "big", "caption": "*Subscribe* करा",
            "narration": "आणखी ट्रिक्स हव्यात? व्हिडिओ सेव्ह करा आणि मित्राला पाठवा. रोज नवीन ट्रिकसाठी Subscribe करा. "
                         "प्रोफाईलमधील लिंक पण बघा.", "items": items}

def final_frame(scene, bg):
    """scene ची शेवटची स्थिती (सर्व काही दिसत असताना) — QA साठी."""
    es = timeline(scene, layers(scene), 30.0)
    im = bg.copy()
    for e in es:
        if e["end"] is None: paint(im, {**e, "anim": "fade"}, 999)
    im.alpha_composite(brand_layer())
    if CAPTIONS: im.alpha_composite(caption_layer(scene.get("caption", "")))
    return im.convert("RGB")

# ---------- QA ----------
def jpeg(im):
    b = io.BytesIO(); im.resize((405, 720), Image.LANCZOS).save(b, "JPEG", quality=85)
    return {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b.getvalue()).decode()}}

QA_PROMPT = """You are a strict maths teacher reviewing a Marathi maths YouTube Short before it is published.
You see the final frame of each scene of the REMAKE and its narration. Check:
1. Every number, step, diagram and answer is mathematically correct and narration matches the screen.
2. Readable on a phone: no overlapping or cut-off content, no tiny text, drawings look like what they claim to be.
3. All digits are 0-9. A person icon appears ONLY on cards about people.
4. A beginner could learn the method from it. Marathi is natural (no Hindi).
5. SYNC (strict): read each scene's items and cues. Every highlight / mark / formula must be exactly what the narration
   says at that cue phrase. A highlight or formula in a scene that only introduces or draws the diagram is a "blocker".
6. The same formula / ratio / result written twice in a scene (by the visual and again as eq/line) is a "blocker".
7. Viewer's turn scene: only the question and the comment box. Any highlight, formula, hint or answer that gives it away
   (screen or narration) is a "blocker".
8. The hook shows real content, not decorative shapes.
There are deliberately NO subtitles; an empty lower area is correct, never a problem.
Give every problem a "type": "wrong" (false maths or fact on screen or in narration), "unreadable" (overlapping, cut off,
too small), "leak" (viewer's turn answer visible), "sync", "repeat", "missing" (a visual or example is absent) or "style".
Mark a problem "blocker" only if a viewer would learn something wrong or cannot read/understand the scene;
everything else is "minor".
"""
FID_PROMPT = """9. The first video above is the ORIGINAL (reference for teaching quality only). Important teaching visuals
   must be present and properly drawn (not squeezed into plain text), with a comparable hook and ending. New numbers
   and new wording are REQUIRED, never a problem. A missing key visual is a "blocker"; name the item kind to use.
   Count the points and examples the original teaches for each rule: fewer in the remake, or a weaker explanation of
   how a step works, is a "blocker" (name exactly what is missing). Colours and branding differ on purpose.
"""
RICH = {"cuberoot", "cubes", "neargap", "area", "digits", "mapping", "numberline", "stopwatch", "crossed", "drawing", "bars", "grid", "table", "frac",
        "tiles", "cancel", "decimal", "hand", "triangle", "ptable", "chips",
        "hexagon", "clock", "dice", "venn", "compass", "pie", "tree", "alligation", "series", "code_map", "track"}

def kinds(spec):
    return {it["kind"] for sc in spec["scenes"] for it in sc["items"]}

def qa(spec, bg, uri=None):
    parts = [{"file_data": {"mime_type": "video/mp4", "file_uri": uri}}, {"text": "ORIGINAL VIDEO (above)."}] if uri else []
    for i, sc in enumerate(spec["scenes"], 1):
        parts += [{"text": f"Remake scene {i} narration: {sc['narration']}\nItems with cues: "
                           + json.dumps(sc["items"], ensure_ascii=False)}, jpeg(final_frame(sc, bg))]
    parts.append({"text": QA_PROMPT + (FID_PROMPT if uri else "") + "\nReturn JSON: "
                  '{"problems": [{"scene": 1, "severity": "blocker|minor", "type": "wrong|unreadable|leak|sync|repeat|missing|style", '
                  '"fix": "concrete fix"}]}'})
    return ask(parts, want=("problems",))

def clean(spec):
    return {**spec, "scenes": [{k: v for k, v in s.items() if not k.startswith("_")} for s in spec["scenes"]]}

def fix_spec(spec, problems, extra=()):
    return ask(list(extra) + [{"text": "Fix ALL these problems in this lesson spec and return the full corrected spec "
                "JSON in the same schema.\nPROBLEMS: " + json.dumps(problems, ensure_ascii=False) + "\nSPEC: "
                + json.dumps(clean(spec), ensure_ascii=False) + "\n" + SCHEMA}])

KEEP = ("voice", "topic", "min_words", "source_beats", "lenient")       # दुरुस्तीनंतरही हे तसेच

def valid_spec(spec, extra=(), tries=2):
    """validate; चूक असल्यास तीच चूक सांगून Gemini कडून दुरुस्ती."""
    for attempt in range(tries + 1):
        try: validate(spec); return spec
        except AssertionError as e:
            print("  spec chuk:", e)
            if attempt == tries and not spec.get("lenient") and spec.get("maths") is True:
                try:                      # फक्त लांबी / मुद्दे थोडे कमी असतील तर video अडवू नका
                    spec["lenient"] = True; validate(spec); return spec
                except AssertionError: pass
            if attempt == tries or spec.get("maths") is not True: raise
            kept = {k: spec[k] for k in KEEP if k in spec}
            spec = {**fix_spec(spec, [str(e)], extra), **kept}

def restore_question(old, new):
    """दुरुस्ती करताना शेवटचा '= ?' प्रश्न हरवला तर आधीचा परत ठेवा."""
    asks = lambda s: [it for it in s["items"] if it.get("kind") in ("eq", "line") and "?" in str(it.get("text", ""))]
    try:
        a, b = old["scenes"][-1], new["scenes"][-1]
        if asks(a) and not asks(b) and any(it.get("kind") == "comment" for it in b["items"]):
            q = dict(asks(a)[0]); q.pop("cue", None)
            b["items"].insert(0, q)
    except (KeyError, IndexError, TypeError): pass
    return new

HARD = {"wrong", "unreadable", "leak"}       # फक्त यामुळे video थांबतो; बाकी सुधारायचा प्रयत्न, पण अडत नाही

def quality_gate(spec, bg, uri=None, ref=None):
    keep = {k: spec[k] for k in KEEP if k in spec}      # दुरुस्तीनंतरही आवाज/topic तोच
    best, hard = None, []                               # best = तपासलेला, गंभीर चूक नसलेला spec
    for attempt in range(3):
        try:
            v = qa(spec, bg, uri)
        except (Unavailable, ValueError):
            if best: return best
            raise
        found = [p if isinstance(p, dict) else {"severity": "blocker", "fix": str(p)} for p in v.get("problems") or []]
        blockers = [p for p in found if p.get("severity") != "minor"]
        blockers += [{"scene": i, "type": "unreadable" if s.get("_k", 1) < .45 else "style",
                      "fix": "too crowded, text becomes tiny: split into two scenes"}
                     for i, s in enumerate(spec["scenes"], 1) if s.get("_k", 1) < .62]
        if ref:
            blockers += [{"type": "missing", "fix": f"use the item kind '{k}' like the reference lesson"}
                         for k in sorted((kinds(ref) & RICH) - kinds(spec))]
        hard = [p for p in blockers if str(p.get("type") or "wrong") in HARD]
        if not blockers: return {**spec, **keep}
        print("  QA samasya:", blockers[:5])
        if not hard:
            best = {**spec, **keep}
            if attempt: return best                     # एक सुधारणा झाली; quota वाचवा
        if attempt == 2: break
        # स्थिर पडदा: फक्त दुरुस्ती होतच असेल तेव्हा सोबत पाठवा
        fixes = blockers + static_notes(spec)
        try:
            spec = valid_spec({**restore_question(spec, fix_spec(spec, fixes)), **keep})
        except (AssertionError, Unavailable, ValueError) as e:
            print("  durusti chalali nahi:", str(e)[:160])
            if best: return best
            if isinstance(e, Unavailable): raise
    if best: return best
    raise AssertionError("QA pass zala nahi: " + json.dumps(hard[:3], ensure_ascii=False))

# ---------- awaaz ----------
def speech_stats(path):
    """मूळ video मधील बोलण्याचा वेग (syllable/sec) आणि बोलण्याचे प्रमाण — आवाजावरून मोजतो."""
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    a = array("h"); a.frombytes(raw[:len(raw)//2*2])
    env = [sum(abs(x) for x in a[i:i+80]) / 80 for i in range(0, len(a)-80, 80)]
    sm = [sum(env[max(0, i-2):i+3]) / 5 for i in range(len(env))]
    if len(sm) < 500: return None
    top = sorted(sm)[int(len(sm)*0.95)]
    voiced = sum(1 for v in sm if v > 0.12*top) / 100
    peaks, last = 0, -99
    for i in range(3, len(sm)-3):
        if sm[i] > 0.28*top and sm[i] == max(sm[i-3:i+4]) and i-last >= 12 and min(sm[max(0, i-12):i]) < 0.8*sm[i]:
            peaks += 1; last = i
    if voiced < 5: return None
    return {"rate": round(peaks/voiced, 2), "voiced": round(voiced / (len(sm)/100), 2)}

def tempo_for(voice):
    """energetic news anchor गती: कधीही संथ नाही. मूळ video जास्त वेगवान असेल तर थोडा आणखी वेग."""
    if os.environ.get("VOICE_TEMPO"): return float(os.environ["VOICE_TEMPO"])
    r = float((voice or {}).get("rate") or 0)
    return round(min(1.25, max(1.15, r / 5.33)), 2)

def style_text(voice):
    return ("You are an energetic Marathi TV news anchor presenting a maths exam trick in a YouTube Short. Sound "
            "excited, bright and confident from the very first word: punchy delivery, strong stress on numbers and key "
            "words, lively rising and falling pitch, brisk pace, only very short pauses. Never sound sleepy, flat or "
            "like a slow classroom reading. Everything below is in simple everyday Marathi: read EVERY word with "
            "Marathi pronunciation and Marathi intonation, never Hindi. Do not add or change anything:\n\n")

# ---------- video ----------
def build(spec, cfg, out):
    scenes = spec["scenes"] + [outro(spec)]
    voice = spec.get("voice") or {}
    shorts.GEMINI_TEMPO, shorts.STYLE = tempo_for(voice), style_text(voice)
    tail = round(min(1.0, 0.45 + max(0.0, 0.64 - float(voice.get('voiced') or 0.64)) * 4), 2)
    print(f"  awaaz: tempo {shorts.GEMINI_TEMPO}, energy {voice.get('energy')}, rate {voice.get('rate')}, pause {tail}s")
    segs = [{"text": shorts.end_dot(shorts.tts_prep(s["narration"]))} for s in scenes]
    slices, how = shorts.make_voice(segs, cfg, "tmp")
    bg, pcm, rate = background(), array("h"), shorts.RATE
    bg.alpha_composite(brand_layer())
    p = subprocess.Popen(["ffmpeg","-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}",
        "-r",str(FPS),"-i","-","-c:v","libx264","-preset","medium","-crf","19","-tune","animation",
        "-pix_fmt","yuv420p","tmp/silent.mp4"], stdin=subprocess.PIPE)
    for n, (scene, vo) in enumerate(zip(scenes, slices)):
        v = array("h"); v.frombytes(vo)
        extra = 1.2 if n == len(scenes) - 1 else 0                    # शेवटी Subscribe थोडा वेळ दिसू दे
        frames = math.ceil((len(v)/rate + tail + extra) * FPS)
        dur = frames / FPS
        narr = shorts.tts_prep(scene["narration"])
        at_pos = speech_map(v, rate, narr)
        es = timeline(scene, layers(scene), dur, at_pos)
        caps = caption_track(scene, at_pos) if CAPTIONS else [(0.0, None)]
        cache, cache_key = None, None
        glints = nudges(es, dur)
        for i in range(frames):
            t = i / FPS
            show = [e for e in es if visible(e, t)]
            cap = [c for st, c in caps if st <= t][-1]
            moving = any(t < e["start"] + anim_len(e) + 1/FPS or e.get("anim") == "pulse" for e in show)
            lit = {id(e): math.sin(math.pi*(t - t0)/FLASH) for t0, e in glints if t0 <= t < t0 + FLASH}
            moving = moving or bool(lit)
            k = (tuple(id(e) for e in show), id(cap))
            if moving or k != cache_key:
                im = bg.copy()
                for e in show:
                    paint(im, e, t)
                    if id(e) in lit: flash(im, e, .8*lit[id(e)])
                if cap: im.alpha_composite(cap)
                cache, cache_key = im.convert("RGB").tobytes(), None if moving else k
            p.stdin.write(cache)
        pcm += v + array("h", [0]) * max(0, int(dur*rate) - len(v))
    p.stdin.close()
    assert p.wait() == 0
    with wave.open("tmp/voice.wav", "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm.tobytes())
    shorts.sh(["ffmpeg","-y","-i","tmp/silent.mp4","-i","tmp/voice.wav","-c:v","copy","-af",shorts.AUDIO_FX,
               "-c:a","aac","-b:a","192k","-shortest","-movflags","+faststart",out])
    assert shorts.duration(out) <= 178, "video 3 minutes peksha motha"
    print(f"video: {out} ({shorts.duration(out):.1f}s), awaaz: {how}")

# ---------- काय बनवायचे ----------
def fail(failed, k, e):
    failed[k] = failed.get(k, 0) + 1
    shorts.save(FAILED, failed)
    print(f"  {k}: nahi jamle ({failed[k]}): {e}")

def keep_pending(sha, spec):
    data = shorts.load(PENDING, {})
    if spec is None: data.pop(sha, None)
    else: data[sha] = clean(spec)
    os.makedirs("data", exist_ok=True)
    shorts.save(PENDING, data)

def from_video(path, bg, sha):
    spec = shorts.load(PENDING, {}).get(sha)
    if spec:
        try: validate(spec)
        except AssertionError: spec = None
    if spec and spec.get("reviewed"):
        print("  adhi tayar kelela spec vaparto"); return spec
    uri = gemini_file(path)
    if not spec:
        ref = [{"file_data": {"mime_type": "video/mp4", "file_uri": uri}}]
        seconds = shorts.duration(path)
        need = int(min(260, max(70, (seconds - 10) * 1.7)))      # मूळ video च्या लांबीप्रमाणे (outro वगळून)
        spec = ask(ref + [{"text": VIDEO_PROMPT + f"\nThe original is {seconds:.0f} seconds long: write at least {need} "
                           f"(ideally {int(need*1.2)}) narration words."}])
        spec["min_words"] = need
        spec = valid_spec(spec, extra=ref)
        spec["voice"] = {"energy": spec.get("energy", "friendly"), **(speech_stats(path) or {})}
        keep_pending(sha, spec)
    print("  mool awaaz:", spec["voice"])
    spec = {**quality_gate(spec, bg, uri=uri), "reviewed": True}
    keep_pending(sha, spec)
    return spec

def book_items():
    return [it for ch in shorts.load(BOOK, {"chapters": []})["chapters"] for it in ch["items"]]

def classify(items, topics, cache):
    todo = [it for it in items if str(it["id"]) not in cache][:40]
    if not todo: return False
    lines = "\n".join(f"{it['id']} | {str(it['q'])[:160]} | {' / '.join(map(str, it['options']))[:110]}" for it in todo)
    res = ask([{"text": "Known maths lesson topics: " + json.dumps(topics) + "\nFor each question give the single best "
                "matching topic from that list, or \"none\" if it fits none or needs a figure.\n"
                'Return JSON {"labels": {"<id>": "<topic or none>"}}.\n' + lines}],
              want=("labels",), lite_ok=True).get("labels", {})
    for it in todo:
        t = res.get(str(it["id"]), "none")
        cache[str(it["id"])] = t if t in topics else "none"
    return True

def pick_book(log, failed, styles):
    items, topics = book_items(), sorted({s["topic"] for s in styles})
    cache, done = shorts.load(TOPICS, {}), {e["key"] for e in log}
    ok = lambda it: ("book:" + str(it["id"])) not in done and failed.get("book:" + str(it["id"]), 0) < 1
    cands = {}
    for _ in range(5):
        cands = {t: [it for it in items if cache.get(str(it["id"])) == t and ok(it)] for t in topics}
        if any(cands.values()) or not classify(items, topics, cache): break
    shorts.save(TOPICS, cache)
    used = collections.Counter(e.get("topic") for e in log if e["source"] == "book")
    have = [t for t in topics if cands.get(t)]
    if have:
        t = min(have, key=lambda t: (used[t], t))
        return cands[t][:4], t, [s for s in styles if s["topic"] == t][-1]
    print("  koni sawal kontyahi topic madhe basla nahi, sarvat shevtchi style vaparto")
    return [it for it in items if ok(it)][:4], styles[-1]["topic"], styles[-1]

def next_lesson(log, failed):
    bg = background()
    done = {e["key"] for e in log} | {e.get("sha") for e in log}
    for f in sorted(glob.glob(SPECS)):
        spec = shorts.load(f, {})
        k = spec.get("source_video") or "spec:" + os.path.basename(f)   # त्याच video चा पुन्हा clone नको
        if k in done or failed.get(k, 0) >= 3: continue
        print("Tayar spec:", f)
        try:
            validate(spec)
            spec.setdefault("voice", {"energy": "energetic"})
            return spec, {"source": "spec", "key": k, "topic": spec["topic"]}
        except Exception as e: fail(failed, k, e)
    tried = 0
    for a in release_videos():
        if tried >= 2: raise Unavailable("2 videos fail; quota vachavnyasathi pudhchya run la")
        k = a["name"]
        if k in done or failed.get(k, 0) >= 3: continue
        path = "tmp/source." + k.rsplit(".", 1)[-1].lower()
        with open(path, "wb") as f: f.write(gh(a["url"], accept="application/octet-stream").content)
        sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
        if sha in done:
            print(k, ": hi video aadhich zali aahe, skip"); continue
        print("Release video:", k)
        try:
            spec = from_video(path, bg, sha)
            return spec, {"source": "release", "key": k, "sha": sha, "topic": spec["topic"]}
        except Unavailable: raise
        except Exception as e:
            tried += 1; keep_pending(sha, None); fail(failed, k, e)
    print("Release madhe navin video nahi, pustakatun prashna gheto")
    styles = shorts.load(STYLES, [])
    if not styles: sys.exit("Style library rikami aahe: adhi Release madhil videos tayar karayche aahet")
    cands, topic, style = pick_book(log, failed, styles)
    for it in cands:
        k = "book:" + str(it["id"])
        try:
            spec = ask([{"text": book_prompt(it, style)}])
            spec = valid_spec(spec)
            assert spec.get("answer_option") == it["answer"], "uttar pustakashi julat nahi"
            spec["voice"] = style["spec"].get("voice") or {}
            spec["topic"] = topic
            return quality_gate(spec, bg, ref=style["spec"]), {"source": "book", "key": k, "topic": topic}
        except Unavailable: raise
        except Exception as e: fail(failed, k, e)
    sys.exit("Aaj sathi yogya video/prashna milala nahi")

def main():
    log, failed = shorts.load(LOG, []), shorts.load(FAILED, {})
    date, dry = shorts.target_date(), os.environ.get("DRY_RUN") == "true"
    if not dry and any(e["date"] == date for e in log):
        print(date, "cha video aadhich upload zala aahe"); return
    os.makedirs("tmp", exist_ok=True); os.makedirs("out", exist_ok=True)
    try:
        spec, info = next_lesson(log, failed)
    except Unavailable as e:
        sys.exit("Gemini uplabdh nahi (quota/network), udya punha: " + str(e)[:200])
    out = f"out/{date}.mp4"
    json.dump(clean(spec), open(f"out/{date}-spec.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    build(spec, shorts.load("site/shorts.json", {}), out)
    if dry:
        print("DRY_RUN: upload kela nahi"); return
    url = shorts.load("data/blog_state.json", {}).get("posts", {}).get("ssc-chsl-mathreason", {}).get("url", "")
    vid = shorts.upload(shorts.access_token(), out, f"{spec['title']} | गणित ट्रिक #Shorts",
                        f"{spec['title']}\n\n📚 मोफत PYQ प्रश्नसंच 👉 {url}\n\n#SSC #MarathiExamPyq #MathsTrick #Shorts",
                        shorts.publish_at(date, SLOT_IST))
    log.append({"date": date, "video": vid, **info})
    shorts.save(LOG, log)
    if info.get("sha"): keep_pending(info["sha"], None)
    if info["source"] == "release":                       # ही style कायम लक्षात राहते
        styles = shorts.load(STYLES, [])
        styles.append({"source": info["key"], "topic": spec["topic"], "spec": clean(spec)})
        shorts.save(STYLES, styles)
    print("upload ho gaya:", vid)

if __name__ == "__main__":
    main()