import hashlib, json, re, time
import yaml
from translate import (HINDI_EXP, DIG, ORDLAT, nums, norm, dev_ratio, hindi_hits,
                       latin_words, bad_script, call, parse, load, save)

LEFT = r"(?<![\u0900-\u097F])"
RIGHT = r"(?![\u0900-\u097F])"

SUBJECT = {
    "history": "इतिहास", "ancient history": "इतिहास", "modern history": "इतिहास",
    "world history": "इतिहास", "art and culture": "कला व संस्कृती",
    "geography": "भूगोल व पर्यावरण", "environment": "भूगोल व पर्यावरण",
    "polity": "राज्यशास्त्र", "law": "राज्यशास्त्र",
    "economics": "अर्थशास्त्र", "economy": "अर्थशास्त्र",
    "science": "विज्ञान व तंत्रज्ञान", "physics": "विज्ञान व तंत्रज्ञान",
    "chemistry": "विज्ञान व तंत्रज्ञान", "biology": "विज्ञान व तंत्रज्ञान",
    "science & tech": "विज्ञान व तंत्रज्ञान", "computer": "विज्ञान व तंत्रज्ञान",
    "sports": "क्रीडा", "current affairs": "चालू घडामोडी",
    "static gk": "सामान्य ज्ञान", "gk": "सामान्य ज्ञान",
    "general knowledge": "सामान्य ज्ञान",
}
ORDER = ["इतिहास", "कला व संस्कृती", "भूगोल व पर्यावरण", "राज्यशास्त्र",
         "अर्थशास्त्र", "विज्ञान व तंत्रज्ञान", "क्रीडा", "सामान्य ज्ञान",
         "चालू घडामोडी"]

EXP_PROMPT = """For each MCQ below write ONE short explanation sentence in simple Marathi (Devanagari), maximum 25 words, saying why the marked correct option is right.
Rules: use only facts that are already in the question, the options or the source explanation. Do NOT add any new date, number, name or fact. No Hindi words, no English words. If a source explanation (Hindi) is given, translate its meaning into natural Marathi. Write digits as 0-9 only.
Return only a JSON array of objects with id and explanation.

Items:
"""

EXP_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {"id": {"type": "STRING"}, "explanation": {"type": "STRING"}},
        "required": ["id", "explanation"],
    },
}

GLOSS_PROMPT = """Below are Marathi exam MCQs for students of SSC exams. Find very formal, bookish or Sanskrit-heavy Marathi words that an average student may not understand easily, and give a simple everyday word for each.
Rules:
1. Copy the hard word EXACTLY as it is written in the text (same spelling, same ending). Give only one word or a short two-word phrase.
2. The simple word must mean the same thing, in everyday Marathi, or a very common English word written in Devanagari (for example: अर्धचालक -> सेमीकंडक्टर). Devanagari only.
3. Do NOT touch names of people, places, books, laws, schemes, organisations, numbers, years, abbreviations, or words that are already simple.
4. Never give a simple word that gives away or repeats the correct answer. correct_option is given only so that you can avoid this.
5. At most 2 pairs for the question, 1 pair for each option, 2 pairs for the explanation. If a text has no hard word, give nothing for it.
Return only a JSON array of objects with id and pairs. Each pair has where (one of q, o1, o2, o3, o4, e), hard and simple.

Items:
"""

GLOSS_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "id": {"type": "STRING"},
            "pairs": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "where": {"type": "STRING"},
                        "hard": {"type": "STRING"},
                        "simple": {"type": "STRING"},
                    },
                    "required": ["where", "hard", "simple"],
                },
            },
        },
        "required": ["id", "pairs"],
    },
}


def gsub(text, pairs):
    for old, new, mode in pairs:
        pat = LEFT + re.escape(old) + (RIGHT if mode == "w" else "")
        text = re.sub(pat, new, text)
    return text


def subject_of(topic):
    return SUBJECT.get((topic or "").strip().lower(), "सामान्य ज्ञान")


def needs_exp(exp):
    return ((not exp) or dev_ratio(exp) < 0.4 or hindi_hits(exp, HINDI_EXP) > 0
            or bad_script(exp) or bool(ORDLAT.search(exp)))


def valid_exp(it, src, new):
    new = (new or "").strip().translate(DIG)
    if not new or len(new) > 240:
        return False
    if dev_ratio(new) < 0.5 or hindi_hits(new, HINDI_EXP) > 0:
        return False
    if latin_words(new) or bad_script(new) or ORDLAT.search(new):
        return False
    return nums(new) <= nums(it["q"], *it["options"], src)


def sig(it):
    raw = json.dumps([it["q"], it["options"], it["explanation"]], ensure_ascii=False)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:10]


def clean_pairs(it, pairs):
    texts = {"q": it["q"], "e": it["explanation"]}
    for i, o in enumerate(it["options"], 1):
        texts[f"o{i}"] = o
    correct = norm(it["options"][it["answer"] - 1])
    limit = {"q": 2, "e": 2, "o1": 1, "o2": 1, "o3": 1, "o4": 1}
    used = {k: 0 for k in limit}
    good = []
    for p in pairs or []:
        w = p.get("where")
        h = (p.get("hard") or "").strip()
        s = (p.get("simple") or "").strip()
        if w not in texts or not h or not s or used[w] >= limit[w]:
            continue
        t = texts[w]
        if not re.search(LEFT + re.escape(h) + RIGHT, t):
            continue
        if not (2 <= len(s) <= 30):
            continue
        if re.search(r"[A-Za-z0-9()\[\]]", s) or bad_script(s) or hindi_hits(s) > 0:
            continue
        if norm(s) == norm(h) or norm(s) in norm(t):
            continue
        if w in ("q", "e") and len(norm(s)) >= 3 and (norm(s) in correct or correct in norm(s)):
            continue
        good.append({"where": w, "hard": h, "simple": s})
        used[w] += 1
    return good


def apply(text, where, pairs):
    for p in pairs:
        if p["where"] != where:
            continue
        rep = f'{p["hard"]} ({p["simple"]})'
        text = re.sub(LEFT + re.escape(p["hard"]) + RIGHT, lambda m: rep, text, count=1)
    return text


def main():
    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    models = cfg["translate_models"]
    fx = load("data/fixes.json", {})
    excl = set(fx.get("exclude", []))
    q_set = fx.get("q_set", {})
    e_set = fx.get("explanation_set", {})
    rep = fx.get("replace", {})
    gl = [tuple(x) for x in fx.get("global_replace", [])]
    exp_cache = load("data/explain_cache.json", {"ok": {}, "fail": {}})
    gloss_cache = load("data/gloss_cache.json", {})
    max_exp = cfg.get("max_fix_calls", 30)
    max_gloss = cfg.get("max_gloss_calls", 40)
    calls_exp = 0
    calls_gloss = 0
    seen_ids = set()

    for book in cfg["books"]:
        key = book["key"]
        clean = load(f"data/clean_{key}.json", [])
        srcmap = {c["id"]: c for c in clean}
        report, out = [], []

        for d in load(f"data/marathi_{key}.json", []):
            seen_ids.add(d["id"])
            if d["id"] in excl:
                continue
            it = dict(d)
            it["options"] = list(d["options"])
            it["explanation"] = d.get("explanation", "") or ""

            pairs = rep.get(it["id"], [])
            if pairs:
                hits = 0
                for old, new in pairs:
                    if old in it["q"]:
                        it["q"] = it["q"].replace(old, new)
                        hits += 1
                    for i, o in enumerate(it["options"]):
                        if old in o:
                            it["options"][i] = o.replace(old, new)
                            hits += 1
                    if old in it["explanation"]:
                        it["explanation"] = it["explanation"].replace(old, new)
                        hits += 1
                if not hits:
                    report.append(f"{it['id']}: replace ka koi shabd nahi mila")

            if it["id"] in q_set:
                it["q"] = q_set[it["id"]]
            if it["id"] in e_set:
                it["explanation"] = e_set[it["id"]]

            it["q"] = gsub(it["q"], gl).translate(DIG)
            it["options"] = [gsub(o, gl).translate(DIG) for o in it["options"]]
            it["explanation"] = gsub(it["explanation"], gl).translate(DIG)
            it["subject"] = subject_of(it.get("topic"))
            out.append(it)

        todo = []
        for it in out:
            if it["id"] in e_set:
                continue
            if needs_exp(it["explanation"]):
                src = (srcmap.get(it["id"]) or {}).get("explanation", "") or ""
                c = exp_cache["ok"].get(it["id"])
                if c and valid_exp(it, src, c):
                    it["explanation"] = c
                elif exp_cache["fail"].get(it["id"], 0) < 3:
                    todo.append((it, src))

        print(f"[{key}] final {len(out)} | explanation banwani hai {len(todo)}")
        errs = 0
        while todo and calls_exp < max_exp and errs < 2:
            batch, todo = todo[:15], todo[15:]
            payload = [{"id": it["id"], "q": it["q"], "options": it["options"],
                        "correct_option": it["options"][it["answer"] - 1],
                        "source_explanation": src} for it, src in batch]
            try:
                res = parse(call(EXP_PROMPT + json.dumps(payload, ensure_ascii=False),
                                 models, EXP_SCHEMA))
            except Exception as e:
                errs += 1
                print(f"[{key}] explain fail: {str(e)[:150]}")
                continue
            calls_exp += 1
            by = {r["id"]: r for r in res if isinstance(r, dict) and "id" in r}
            for it, src in batch:
                new = ((by.get(it["id"]) or {}).get("explanation", "") or "").strip()
                if valid_exp(it, src, new):
                    it["explanation"] = new.translate(DIG)
                    exp_cache["ok"][it["id"]] = it["explanation"]
                else:
                    exp_cache["fail"][it["id"]] = exp_cache["fail"].get(it["id"], 0) + 1
            save("data/explain_cache.json", exp_cache)
            time.sleep(5)

        for it in out:
            if needs_exp(it["explanation"]):
                it["explanation"] = ""

        need = [it for it in out if gloss_cache.get(it["id"], {}).get("sig") != sig(it)]
        print(f"[{key}] bracket-jaanch baaki {len(need)}")
        errs = 0
        while need and calls_gloss < max_gloss and errs < 2:
            batch, need = need[:10], need[10:]
            payload = [{"id": it["id"], "q": it["q"], "options": it["options"],
                        "correct_option": it["options"][it["answer"] - 1],
                        "explanation": it["explanation"]} for it in batch]
            try:
                res = parse(call(GLOSS_PROMPT + json.dumps(payload, ensure_ascii=False),
                                 models, GLOSS_SCHEMA))
            except Exception as e:
                errs += 1
                print(f"[{key}] gloss fail: {str(e)[:150]}")
                continue
            calls_gloss += 1
            by = {r["id"]: r for r in res if isinstance(r, dict) and "id" in r}
            for it in batch:
                r = by.get(it["id"])
                if r is None:
                    continue
                gloss_cache[it["id"]] = {"sig": sig(it),
                                         "pairs": clean_pairs(it, r.get("pairs"))}
            save("data/gloss_cache.json", gloss_cache)
            time.sleep(5)

        glossed = 0
        for it in out:
            c = gloss_cache.get(it["id"], {})
            pr = c.get("pairs", []) if c.get("sig") == sig(it) else []
            it["q_e"] = apply(it["q"], "q", pr)
            it["options_e"] = [apply(o, f"o{i}", pr) for i, o in enumerate(it["options"], 1)]
            it["explanation_e"] = apply(it["explanation"], "e", pr)
            if pr:
                glossed += 1

        out.sort(key=lambda x: ORDER.index(x["subject"]) if x["subject"] in ORDER else len(ORDER))
        save(f"data/final_{key}.json", out)
        save(f"data/final_report_{key}.json", report)
        empty = sum(1 for it in out if not it["explanation"])
        print(f"[{key}] final: {len(out)} | khali explanation: {empty} | bracket-wale sawal: {glossed} | fixes nahi mile: {len(report)}")

    all_keys = set(rep) | set(q_set) | set(e_set) | excl
    missing = sorted(all_keys - seen_ids)
    if missing:
        print("Ye ID marathi files me nahi mile:", ", ".join(missing))


if __name__ == "__main__":
    main()
