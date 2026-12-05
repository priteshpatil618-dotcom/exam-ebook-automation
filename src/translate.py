import json, os, re, time
import requests, yaml

KEY = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEAD = set()

TR_PROMPT = """You translate SSC exam MCQs into simple, correct MARATHI (मराठी) written in Devanagari script.
IMPORTANT: the output must be Marathi, NOT Hindi and NOT English. If your output still contains Hindi words like है, हैं, में, को, और, कौन, किस, था, थी, नहीं, it is WRONG.
Hindi to Marathi guide: कौन→कोण, कौन सा/सी→कोणता/कोणती, किस→कोणत्या, किसने→कोणी, में→मध्ये, है/हैं→आहे/आहेत, था/थी→होता/होती, और→आणि, नहीं→नाही, का/की/के→चा/ची/चे, को→ला, निम्नलिखित→खालीलपैकी, सही→बरोबर, गलत→चुकीचे, केवल→फक्त, सभी→सर्व, कोई→कोणताही, कब→केव्हा, कहाँ→कुठे, कितने→किती.
Example: "भारत की राजधानी कौन सी है?" becomes "भारताची राजधानी कोणती आहे?".
For each item translate the question, the 4 options and the explanation.
Rules:
1. Never change the meaning, numbers, dates, years, formulas, symbols, fractions, or the order of the options. Keep negations (नहीं, not, except, सिवाय) exactly.
2. Write every digit exactly as in the source, with ASCII digits 0-9. Never convert digits to Marathi numerals. Never turn a number word into a digit or a digit into a word. Write ordinals with the digit and a Marathi ending (4 था, 14 व्या, 8 वी, 86 वे) and never leave th, st, nd or rd in the text.
3. If a text has both a Hindi part and an English part (for example "Sitar/सितार"), translate the Hindi part. Use the English part only when there is no Hindi part. If they disagree, follow the Hindi part.
4. Translate English options too. Write names of people, places, books, schemes and organisations in Marathi (Devanagari). Do NOT leave English words in the options. Keep only well known capital-letter abbreviations such as LIC, GST, IIT, ISRO.
5. Return exactly 4 options in the same order. Do not add (a), (b), 1., 2. in front of options.
6. Keep list numbers and line breaks that are inside the question text (like 1. 2. 3. statements). Keep blanks as ______.
7. Translate the explanation to Marathi in at most 2 short sentences. The explanation must be Marathi only, with no Hindi words. Return an empty string if the source explanation is empty.
8. Do not answer the question, do not add information, do not create new questions.
9. Translate the MEANING into natural Marathi, never word by word. Do not translate a Hindi word by its look-alike Marathi word. Examples: नौका दौड़ = नौका शर्यत (दौड़ is a race, never दौरा); भारत छोड़ो आंदोलन = भारत छोडो आंदोलन (छोड़ो is never सोडा); आवर्तकाल = आवर्तकाळ (not वेळ मर्यादा); "A से अधिक" = "Aपेक्षा जास्त" (not "Aनुसार"); जगत पिता (not जगात पिता).
10. Use Maharashtra textbook spelling: कॅनडा, फ्रान्स, बॅडमिंटन, ऑस्ट्रेलिया, अमेरिका, लिव्हरपूल, अर्थसंकल्प, कोणी (never कोनी), उंच, शिखर. Spell foreign names by their real pronunciation (for example Lake Erie = इरी सरोवर, Taungya = टांग्या शेती).
11. Keep who/what exactly as in the source: do not swap subject and object, and keep the tense natural (past events in past tense).
12. Say "कलम" (singular) for one article, for example "कलम 352". Never mix Latin letters inside a Marathi word.
Return only a JSON array of objects with id, q, options, explanation.

Items:
"""

VF_PROMPT = """You check Marathi translations of SSC exam MCQs against the source (Hindi and/or English).
For EACH item return ok = true if the Marathi is real Marathi (not Hindi, not English) AND:
- the Marathi question has the same meaning as the source, including any negation (not, except, नहीं, सिवाय);
- every Marathi option has the same meaning as the source option at the SAME position (1 to 4);
- no number, date, name or symbol was changed, added or dropped;
- no word was wrongly translated by a look-alike word (for example race turned into tour, or leave turned into soda).
Ignore small style differences, singular/plural, spelling variants and unit abbreviations.
Return ok = false and issue (at most 12 words) only for real problems: untranslated text, wrong meaning, wrong or missing negation, wrong number or name, or unnatural broken Marathi.
Return only a JSON array of objects with id, ok, issue.

Items:
"""

TR_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "id": {"type": "STRING"},
            "q": {"type": "STRING"},
            "options": {"type": "ARRAY", "items": {"type": "STRING"}},
            "explanation": {"type": "STRING"},
        },
        "required": ["id", "q", "options"],
    },
}

VF_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "id": {"type": "STRING"},
            "ok": {"type": "BOOLEAN"},
            "issue": {"type": "STRING"},
        },
        "required": ["id", "ok"],
    },
}

DEV = re.compile(r"[\u0900-\u097F]")
DIG = str.maketrans("०१२३४५६७८९", "0123456789")
SYM = set("+×÷=<>^√°%π∞²³")
ODD = re.compile(r"[^\u0000-\u024F\u0370-\u03FF\u0900-\u097F\u2000-\u206F\u2190-\u22FF\u20A0-\u20CF]")
ORD = re.compile(r"\b(\d+)\s?(?:st|nd|rd|th)\b", re.I)
ORDLAT = re.compile(r"\d\s?(?:st|nd|rd|th)\b", re.I)
BAD_SEQ = re.compile(
    r"[\u0904-\u0914][\u093E-\u0944\u0946-\u0948\u094A-\u094C]"
    r"|[\u093E-\u094C]\u094D"
    r"|\u094D[\u093E-\u094C]"
    r"|[\u093E-\u0944\u0946-\u0948\u094A-\u094C]{2}"
)
HINDI = {"है", "हैं", "में", "को", "और", "कौन", "किस", "किसने", "किसका",
         "किसकी", "किसके", "कौनसा", "कौनसी", "था", "थी", "थे", "नहीं",
         "केवल", "सभी", "कोई", "दोनों", "इनमें", "किया", "हुआ", "हुई"}
HINDI_EXP = HINDI | {"कहते", "कहलाता", "कहलाती", "कहा", "वाला", "वाली", "वाले",
                     "लिए", "यह", "वह", "उसे", "इसे", "तक", "सबसे", "बनाया",
                     "लगभग", "इसका", "इसकी", "इसके", "उसका", "उसकी", "उसके",
                     "थीं", "गई", "गए", "रहा", "रही", "रहे"}


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def norm(s):
    return re.sub(r"[\s\.,;:!?\-–—_/\\()\[\]'\"“”‘’|]+", "", s.lower())


def nums(*texts):
    t = " ".join(texts).translate(DIG)
    t = ORD.sub(r"\1", t)
    return set(re.findall(r"\d+(?:\.\d+)?", t))


def syms(*texts):
    return {c for t in texts for c in t if c in SYM}


def dev_ratio(s):
    letters = [c for c in s if c.isalpha()]
    if not letters:
        return 1.0
    return sum(1 for c in letters if DEV.match(c)) / len(letters)


def hindi_hits(text, words=HINDI):
    return sum(1 for w in re.findall(r"[\u0900-\u097F]+", text) if w in words)


def latin_words(text):
    return [w for w in re.findall(r"[A-Za-z]{3,}", text) if not w.isupper()]


def bad_script(text):
    if BAD_SEQ.search(text):
        return True
    for tok in re.split(r"[^\w\u0900-\u097F]+", text):
        if re.search(r"[\u0900-\u097F]", tok) and re.search(r"[A-Za-z]", tok):
            return True
    return False


def lang_ok(q, opts):
    if hindi_hits(q) >= 1:
        return "sawal Hindi me hai"
    if sum(hindi_hits(o) for o in opts) >= 2:
        return "options Hindi me hain"
    if latin_words(q):
        return "sawal me English shabd"
    if sum(1 for o in opts if latin_words(o)) >= 1:
        return "options me English shabd"
    return None


def check(it, out):
    q = (out.get("q") or "").strip().translate(DIG)
    opts = out.get("options")
    if not q or not isinstance(opts, list) or len(opts) != 4:
        return "format galat"
    opts = [str(o).strip().translate(DIG) for o in opts]
    if any(not o for o in opts):
        return "option khali"
    if len({norm(o) for o in opts}) < 4:
        return "options repeat"
    if dev_ratio(q) < 0.4:
        return "sawal Devanagari me nahi"
    joined = q + " " + " ".join(opts)
    if ODD.search(joined):
        return "ajeeb akshar"
    if bad_script(joined):
        return "akshar/script galat"
    if ORDLAT.search(joined):
        return "th/st bacha hai"
    why = lang_ok(q, opts)
    if why:
        return why
    s_txt = [it["q"]] + list(it["options"])
    o_txt = [q] + opts
    if nums(*s_txt) != nums(*o_txt):
        return "numbers badle"
    if syms(*s_txt) != syms(*o_txt):
        return "symbols badle"
    out["q"], out["options"] = q, opts
    return None


def check_exp(src_exp, exp):
    if not exp:
        return True
    exp = exp.translate(DIG)
    return (dev_ratio(exp) >= 0.4 and nums(src_exp) == nums(exp)
            and hindi_hits(exp, HINDI_EXP) == 0 and not bad_script(exp)
            and not ORDLAT.search(exp))


def norm_exp(src_exp, exp):
    exp = (exp or "").strip().translate(DIG)
    return exp if check_exp(src_exp, exp) else ""


def call(prompt, models, schema):
    last = ""
    for model in models:
        if model in DEAD:
            continue
        for attempt in range(2):
            body = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseSchema": schema,
                    "maxOutputTokens": 16000,
                    "temperature": 0,
                },
            }
            try:
                r = requests.post(f"{BASE}/{model}:generateContent",
                                  headers={"x-goog-api-key": KEY},
                                  json=body, timeout=300)
            except requests.RequestException as e:
                last = f"{model} network error: {e}"
                print(last)
                time.sleep(20)
                continue
            if r.status_code == 200:
                try:
                    parts = r.json()["candidates"][0]["content"]["parts"]
                    return "".join(p.get("text", "") for p in parts)
                except (KeyError, IndexError):
                    last = f"{model} empty response"
                    print(last)
                    break
            last = f"{model} HTTP {r.status_code}: {r.text[:200]}"
            print(last)
            if r.status_code in (403, 404):
                DEAD.add(model)
                break
            if r.status_code in (429, 500, 503):
                if attempt == 0:
                    time.sleep(20)
                    continue
                if r.status_code == 429:
                    DEAD.add(model)
            break
    raise RuntimeError(last)


def parse(text):
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        i = text.rfind("},")
        if i == -1:
            raise
        return json.loads(text[:i + 1] + "]")


def mark(failed, id_, why):
    e = failed.setdefault(id_, {"tries": 0})
    e["tries"] += 1
    e["why"] = why


def main():
    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    models = cfg["translate_models"]
    size = cfg.get("translate_batch", 6)
    max_calls = cfg.get("max_translate_calls_per_run", 80)
    max_tries = cfg.get("max_translate_tries", 5)
    verify = cfg.get("translate_verify", True)
    calls = 0
    stop = False

    for book in cfg["books"]:
        key = book["key"]
        clean = load(f"data/clean_{key}.json", [])
        src = {it["id"]: it for it in clean}
        failed = load(f"data/mr_failed_{key}.json", {})

        done, removed = [], 0
        for d in load(f"data/marathi_{key}.json", []):
            it = src.get(d["id"])
            if not it:
                continue
            d2 = dict(d)
            why = check(it, d2)
            if why:
                mark(failed, d["id"], "purana: " + why)
                removed += 1
            else:
                d["q"], d["options"] = d2["q"], d2["options"]
                d["explanation"] = norm_exp(it.get("explanation", ""),
                                            d.get("explanation", ""))
                done.append(d)
        have = {d["id"] for d in done}

        def pending():
            return [it for it in clean if it["id"] not in have
                    and failed.get(it["id"], {}).get("tries", 0) < max_tries]

        todo = pending()
        print(f"[{key}] clean {len(clean)} | Marathi taiyaar {len(done)} | naye check me hate {removed} | ab karna hai {len(todo)}")

        errs = 0
        while todo and calls < max_calls and not stop:
            batch, todo = todo[:size], todo[size:]
            payload = [{"id": it["id"], "q": it["q"], "options": it["options"],
                        "explanation": it.get("explanation", "")} for it in batch]
            try:
                res = parse(call(TR_PROMPT + json.dumps(payload, ensure_ascii=False),
                                 models, TR_SCHEMA))
            except Exception as e:
                errs += 1
                print(f"[{key}] translate fail: {str(e)[:150]}")
                if errs >= 2:
                    stop = True
                continue
            calls += 1
            errs = 0
            by = {r["id"]: r for r in res if isinstance(r, dict) and "id" in r}

            cand = []
            for it in batch:
                out = by.get(it["id"])
                why = check(it, out) if out else "translation nahi mili"
                if why:
                    mark(failed, it["id"], why)
                else:
                    cand.append((it, out))

            ok_ids = {it["id"] for it, _ in cand}
            if cand and verify:
                vp = [{"id": it["id"], "source_q": it["q"], "source_options": it["options"],
                       "marathi_q": out["q"], "marathi_options": out["options"]}
                      for it, out in cand]
                try:
                    vres = parse(call(VF_PROMPT + json.dumps(vp, ensure_ascii=False),
                                      models, VF_SCHEMA))
                    calls += 1
                    vby = {r["id"]: r for r in vres if isinstance(r, dict) and "id" in r}
                    ok_ids = set()
                    for it, out in cand:
                        v = vby.get(it["id"])
                        if v and v.get("ok") is True:
                            ok_ids.add(it["id"])
                        else:
                            mark(failed, it["id"],
                                 "arth: " + (v.get("issue", "") if v else "jaanch nahi hui"))
                except Exception as e:
                    errs += 1
                    print(f"[{key}] verify fail: {str(e)[:150]}")
                    if errs >= 2:
                        stop = True
                    ok_ids = set()

            for it, out in cand:
                if it["id"] in ok_ids:
                    exp = norm_exp(it.get("explanation", ""), out.get("explanation", ""))
                    done.append({
                        "id": it["id"], "video": it.get("video", ""),
                        "topic": it.get("topic", ""),
                        "q": out["q"], "options": out["options"],
                        "answer": it["answer"], "explanation": exp,
                    })
                    have.add(it["id"])
                    failed.pop(it["id"], None)

            save(f"data/marathi_{key}.json", done)
            save(f"data/mr_failed_{key}.json", failed)
            time.sleep(5)

        save(f"data/marathi_{key}.json", done)
        save(f"data/mr_failed_{key}.json", failed)
        rev = [{"id": i, "why": e["why"], "tries": e["tries"],
                "q": src[i]["q"], "options": src[i]["options"]}
               for i, e in failed.items() if i in src and i not in have]
        save(f"data/translate_review_{key}.json", rev)
        print(f"[{key}] Marathi taiyaar: {len(done)} / 1000 | review: {len(rev)} | baaki: {len(pending())}")


if __name__ == "__main__":
    main()
