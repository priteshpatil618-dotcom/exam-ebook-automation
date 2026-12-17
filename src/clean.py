import json, os, re, time
import requests, yaml

KEY = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta/models"

PROMPT = """You are checking SSC CHSL exam MCQs. For EACH question below, independently decide the correct option. You are given no hint.
Today's date is 5 December 2026.
For every question return:
- id: the same id.
- answer: the number (1 to 4) of the correct option. Use 0 if you are not sure or if no option is correct.
- time_sensitive: true if the correct answer depends on the date (words like present, current, new, latest, recently, this year, or news events from 2019 to 2022 whose answer may have changed since). false for permanent facts.
- broken: true if the question or options are garbled, mix unrelated text, repeat an option, or the correct answer is missing from the options.
- note: at most 12 words explaining a broken flag or why you disagree; otherwise an empty string.
Return only a JSON array.

Questions:
"""

PROMPT2 = """Below are MCQs. Each has options and a short explanation written by a teacher.
For EACH question decide which option the EXPLANATION says is correct. Ignore your own knowledge and follow the explanation only.
Return for each: id, and answer = option number (1 to 4), or 0 if the explanation does not clearly point to exactly one option.
Return only a JSON array.

Questions:
"""

SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "id": {"type": "STRING"},
            "answer": {"type": "INTEGER"},
            "time_sensitive": {"type": "BOOLEAN"},
            "broken": {"type": "BOOLEAN"},
            "note": {"type": "STRING"},
        },
        "required": ["id", "answer", "time_sensitive", "broken"],
    },
}

SCHEMA2 = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {"id": {"type": "STRING"}, "answer": {"type": "INTEGER"}},
        "required": ["id", "answer"],
    },
}

LET = "abcd"
PFX = re.compile(r"^\s*\(?([a-dA-D])\s*\)\s*")
LEAD_NUM = re.compile(r"^\s*\d{1,3}\s*[\.\)]\s*")
OPT_LINE = re.compile(r"^\s*\(?[a-dA-D]\)")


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


def has_dev(s):
    return bool(re.search(r"[\u0900-\u097F]", s))


def strip_prefix(opts):
    out = []
    for i, o in enumerate(opts):
        m = PFX.match(o)
        if m and m.group(1).lower() == LET[i]:
            o = o[m.end():]
        out.append(o.strip())
    return out


def clean_q(q):
    out = []
    for line in q.split("\n"):
        line = line.strip()
        if OPT_LINE.match(line):
            break
        if line:
            out.append(line)
    return LEAD_NUM.sub("", "\n".join(out)).strip()


def glitchy(s):
    for ch in s:
        if ch.isalpha():
            o = ord(ch)
            ok = (0x0900 <= o <= 0x097F) or ch.isascii() \
                or (0x00C0 <= o <= 0x024F) or (0x0370 <= o <= 0x03FF)
            if not ok:
                return True
    for w in re.split(r"[\s/,\.\-–()]+", s):
        if re.search(r"[\u0900-\u097F]", w) and re.search(r"[A-Za-z]", w):
            return True
    return False


def rule_flag(it):
    if len(norm(it["q"])) < 6:
        return "sawal khali ya bahut chhota"
    if any(not norm(o) for o in it["options"]):
        return "option khali"
    if len({norm(o) for o in it["options"]}) < 4:
        return "options repeat"
    if glitchy(it["q"]) or any(glitchy(o) for o in it["options"]):
        return "akshar garbled"
    return None


def okey(it):
    k = "|".join(norm(o) for o in it["options"]) + f"#{it['answer']}"
    if all(len(norm(o)) <= 4 for o in it["options"]):
        k += "|" + norm(it["q"])
    return k


def dedupe(items):
    groups, order = {}, []
    for it in items:
        k = okey(it)
        if k not in groups:
            groups[k] = it
            order.append(k)
        elif has_dev(it["q"]) and not has_dev(groups[k]["q"]):
            groups[k] = it
    return [groups[k] for k in order]


def call(prompt, models, schema):
    last = ""
    for model in models:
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
            if r.status_code in (429, 500, 503):
                time.sleep(20 * (attempt + 1))
                continue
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


def main():
    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    models = cfg["gemini_models"]
    max_batches = cfg.get("max_verify_batches_per_run", 40)
    used = 0
    stop = False

    for book in cfg["books"]:
        key = book["key"]
        raw = load(f"data/raw_{key}.json", [])
        items = []
        for r in raw:
            it = dict(r)
            it["q"] = clean_q(r["q"])
            it["options"] = strip_prefix(r["options"])
            exp = (r.get("explanation") or "").strip()
            it["explanation"] = "" if glitchy(exp) else exp
            items.append(it)
        items = dedupe(items)

        ver = load(f"data/verified_{key}.json", {})
        todo = [it for it in items
                if it["id"] not in ver and not rule_flag(it)]
        print(f"[{key}] raw {len(raw)} -> saaf aur duplicate hatane ke baad {len(items)} | pehli jaanch baaki {len(todo)}")

        fails = 0
        while todo and used < max_batches and not stop:
            batch, todo = todo[:20], todo[20:]
            payload = [{"id": it["id"], "q": it["q"], "options": it["options"]}
                       for it in batch]
            try:
                res = parse(call(PROMPT + json.dumps(payload, ensure_ascii=False),
                                 models, SCHEMA))
            except Exception as e:
                fails += 1
                print(f"[{key}] batch fail: {str(e)[:150]}")
                if fails >= 2:
                    stop = True
                continue
            used += 1
            by = {r["id"]: r for r in res if isinstance(r, dict) and "id" in r}
            for it in batch:
                r = by.get(it["id"])
                if not r:
                    continue
                my = r.get("answer", 0)
                if r.get("broken"):
                    status = "broken"
                elif r.get("time_sensitive"):
                    status = "time"
                elif my in (1, 2, 3, 4) and my != it["answer"]:
                    status = "mismatch"
                else:
                    status = "ok"
                ver[it["id"]] = {"status": status, "model_answer": my,
                                 "video_answer": it["answer"],
                                 "note": r.get("note", "")}
            save(f"data/verified_{key}.json", ver)
            time.sleep(6)

        need = []
        for it in items:
            v = ver.get(it["id"])
            if v and v["status"] == "mismatch" and "exp_answer" not in v \
                    and not rule_flag(it):
                if it["explanation"]:
                    need.append(it)
                else:
                    v["exp_answer"] = 0
        print(f"[{key}] mismatch ki doosri jaanch baaki {len(need)}")
        fails = 0
        while need and used < max_batches and not stop:
            batch, need = need[:20], need[20:]
            payload = [{"id": it["id"], "options": it["options"],
                        "explanation": it["explanation"]} for it in batch]
            try:
                res = parse(call(PROMPT2 + json.dumps(payload, ensure_ascii=False),
                                 models, SCHEMA2))
            except Exception as e:
                fails += 1
                print(f"[{key}] batch2 fail: {str(e)[:150]}")
                if fails >= 2:
                    stop = True
                continue
            used += 1
            by = {r["id"]: r for r in res if isinstance(r, dict) and "id" in r}
            for it in batch:
                r = by.get(it["id"])
                if r:
                    ver[it["id"]]["exp_answer"] = r.get("answer", 0)
            save(f"data/verified_{key}.json", ver)
            time.sleep(6)

        clean, review, fixed, ruled = [], [], 0, 0
        for it in items:
            why = rule_flag(it)
            if why:
                review.append({**it, "why": {"status": "rule", "note": why}})
                ruled += 1
                continue
            v = ver.get(it["id"])
            if not v:
                continue
            ma = v.get("model_answer", 0)
            if v["status"] == "ok":
                clean.append(it)
            elif v["status"] == "mismatch" and ma in (1, 2, 3, 4) \
                    and v.get("exp_answer") == ma:
                clean.append({**it, "answer": ma, "fixed": True})
                fixed += 1
            elif v["status"] == "mismatch" and it["answer"] in (1, 2, 3, 4) \
                    and v.get("exp_answer") == it["answer"]:
                clean.append(it)
            else:
                review.append({**it, "why": v})
        save(f"data/clean_{key}.json", clean)
        save(f"data/review_{key}.json", review)
        left = len([it for it in items
                    if it["id"] not in ver and not rule_flag(it)])
        print(f"[{key}] pass: {len(clean)} (answer sudhre: {fixed}) | review: {len(review)} (rule se: {ruled}) | jaanch baaki: {left}")


if __name__ == "__main__":
    main()
