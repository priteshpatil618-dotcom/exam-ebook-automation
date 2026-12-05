import json, os, re, time
import requests, yaml

KEY = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEAD = set()

TR_PROMPT = """You translate SSC exam MCQs into simple, correct Marathi written in Devanagari script.
For each item translate the question, the 4 options and the explanation.
Rules:
1. Never change the meaning, numbers, dates, years, formulas, symbols, fractions, or the order of the options.
2. Write every digit exactly as in the source, with ASCII digits 0-9. Never convert digits to Marathi numerals. Never turn a number word into a digit or a digit into a word.
3. If a text has both a Hindi part and an English part (for example "Sitar/सितार"), translate the Hindi part. Use the English part only when there is no Hindi part. If they disagree, follow the Hindi part.
4. Write names of people, places, books, schemes and organisations in their standard Marathi (Devanagari) form. Keep common abbreviations such as LIC, GST, IIT, ISRO in capital Latin letters.
5. Return exactly 4 options in the same order. Do not add (a), (b), 1., 2. in front of options.
6. Keep list numbers and line breaks that are inside the question text (like 1. 2. 3. statements). Keep blanks as ______.
7. Translate the explanation to Marathi in at most 2 short sentences. Return an empty string if the source explanation is empty.
8. Do not answer the question, do not add information, do not create new questions.
Return only a JSON array of objects with id, q, options, explanation.

Items:
"""

VF_PROMPT = """You check Marathi translations of SSC exam MCQs against the source (Hindi and/or English).
For EACH item return ok = true only if ALL of these are true:
- the Marathi question has exactly the same meaning as the source question;
- every Marathi option has the same meaning as the source option at the SAME position (1 to 4);
- no number, date, name or symbol was changed, added or dropped;
- the Marathi is natural and understandable.
Otherwise ok = false and issue = a reason in at most 12 words.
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
    return set(re.findall(r"\d+(?:\.\d+)?", t))


def syms(*texts):
    return {c for t in texts for c in t if c in SYM}


def dev_ratio(s):
    letters = [c for c in s if c.isalpha()]
    if not letters:
        return 1.0
    return sum(1 for c in letters if DEV.match(c)) / len(letters)


def check(it, out):
    q = (out.get("q") or "").strip()
    opts = out.get("options")
    if not q or not isinstance(opts, list) or len(opts) != 4:
        return "format galat"
    opts = [str(o).strip() for o in opts]
    if any(not o for o in opts):
        return "option khali"
    if len({norm(o) for o in opts}) < 4:
        return "options repeat"
    if dev_ratio(q) < 0.4:
        return "sawal Devanagari me nahi"
    if ODD.search(q + " ".join(opts)):
        return "ajeeb akshar"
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
    return dev_ratio(exp) >= 0.4 and nums(src_exp) == nums(exp)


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
    size = cfg.get("translate_batch", 10)
    max_calls = cfg.get("max_translate_calls_per_run", 80)
    verify = cfg.get("translate_verify", True)
    calls = 0
    stop = False

    for book in cfg["books"]:
        key = book["key"]
        clean = load(f"data/clean_{key}.json", [])
        clean_ids = {it["id"] for it in clean}
        done = [d for d in load(f"data/marathi_{key}.json", []) if d["id"] in clean_ids]
        failed = load(f"data/mr_failed_{key}.json", {})
        have = {d["id"] for d in done}
        todo = [it for it in clean if it["id"] not in have
                and failed.get(it["id"], {}).get("tries", 0) < 2]
        print(f"[{key}] clean {len(clean)} | Marathi taiyaar {len(done)} | ab karna hai {len(todo)}")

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
                    exp = (out.get("explanation") or "").strip()
                    if not check_exp(it.get("explanation", ""), exp):
                        exp = ""
                    done.append({
                        "id": it["id"], "video": it.get("video", ""),
                        "topic": it.get("topic", ""),
                        "q": out["q"], "options": out["options"],
                        "answer": it["answer"], "explanation": exp,
                    })
                    failed.pop(it["id"], None)

            save(f"data/marathi_{key}.json", done)
            save(f"data/mr_failed_{key}.json", failed)
            time.sleep(5)

        save(f"data/marathi_{key}.json", done)
        save(f"data/mr_failed_{key}.json", failed)
        src = {it["id"]: it for it in clean}
        rev = [{"id": i, "why": e["why"], "q": src[i]["q"], "options": src[i]["options"]}
               for i, e in failed.items() if e["tries"] >= 2 and i in src]
        save(f"data/translate_review_{key}.json", rev)
        have = {d["id"] for d in done}
        left = len([it for it in clean if it["id"] not in have
                    and failed.get(it["id"], {}).get("tries", 0) < 2])
        print(f"[{key}] Marathi taiyaar: {len(done)} / 1000 | review: {len(rev)} | baaki: {left}")


if __name__ == "__main__":
    main()
