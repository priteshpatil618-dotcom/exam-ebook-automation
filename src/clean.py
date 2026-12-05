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

LET = "abcd"
PFX = re.compile(r"^\s*\(?([a-dA-D])\s*\)\s*")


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


def call(prompt, models):
    last = ""
    for model in models:
        for attempt in range(2):
            body = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseSchema": SCHEMA,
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
        for it in raw:
            it["options"] = strip_prefix(it["options"])
        items = dedupe(raw)
        ver = load(f"data/verified_{key}.json", {})
        todo = [it for it in items if it["id"] not in ver]
        print(f"[{key}] raw {len(raw)} -> duplicate hatane ke baad {len(items)} | jaanch baaki {len(todo)}")

        fails = 0
        while todo and used < max_batches and not stop:
            batch, todo = todo[:20], todo[20:]
            payload = [{"id": it["id"], "q": it["q"], "options": it["options"]}
                       for it in batch]
            try:
                res = parse(call(PROMPT + json.dumps(payload, ensure_ascii=False), models))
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

        clean, review = [], []
        for it in items:
            v = ver.get(it["id"])
            if v and v["status"] == "ok":
                clean.append(it)
            elif v:
                review.append({**it, "why": v})
        save(f"data/clean_{key}.json", clean)
        save(f"data/review_{key}.json", review)
        pending = len([it for it in items if it["id"] not in ver])
        print(f"[{key}] pass: {len(clean)} | review: {len(review)} | jaanch baaki: {pending}")


if __name__ == "__main__":
    main()
