import json, os, re, time, hashlib
import requests, yaml

KEY = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta/models"

PROMPT = """You are extracting MCQs from an Indian government exam previous-year-question video (SSC CHSL). Watch and listen to the whole video.
Rules:
1. Extract ONLY real exam MCQs that have 4 options. Ignore greetings, jokes, advice, advertisements and theory that is not part of a question.
2. Keep the question and options in the ORIGINAL language exactly as given. Do not translate, rephrase or invent anything.
3. Keep every number, date, unit, fraction and symbol exactly. Write fractions like 3/4, powers like x^2, roots with the sign √, degrees with °.
4. "answer" is the number (1 to 4) of the correct option as given in the solution. If the correct answer is not clear, skip that question.
5. "explanation" is a short explanation (maximum 2 sentences, in Hindi) based on what the teacher said. Use an empty string if there is none.
6. "topic" is a short topic name such as History, Algebra, Coding-Decoding.
7. Skip questions that depend on a figure or diagram that cannot be written as text.
8. The video shows each question in Hindi and English together. That is ONE question. Output it once, using the Hindi text if present. Never output the English version again as a separate question.
9. Extract EVERY question that is clearly visible on screen at any moment, even if the teacher only reads it quickly or solves it on the board. Do not stop early. Cover the video from the first minute to the last.
Return only a JSON array."""

SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "question": {"type": "STRING"},
            "options": {"type": "ARRAY", "items": {"type": "STRING"}},
            "answer": {"type": "INTEGER"},
            "explanation": {"type": "STRING"},
            "topic": {"type": "STRING"},
        },
        "required": ["question", "options", "answer"],
    },
}


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def call(video_url, models, resolution):
    last = ""
    for model in models:
        for attempt in range(2):
            body = {
                "contents": [{"parts": [
                    {"file_data": {"file_uri": video_url}},
                    {"text": PROMPT},
                ]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseSchema": SCHEMA,
                    "maxOutputTokens": 32000,
                    "temperature": 0.1,
                    "mediaResolution": resolution,
                },
            }
            try:
                r = requests.post(f"{BASE}/{model}:generateContent",
                                  headers={"x-goog-api-key": KEY},
                                  json=body, timeout=900)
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
                    last = f"{model} empty response: {r.text[:200]}"
                    print(last)
                    break
            last = f"{model} HTTP {r.status_code}: {r.text[:300]}"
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


def norm(q):
    return re.sub(r"[\W_]+", "", q.lower())


def valid(it):
    opts = it.get("options")
    return (
        isinstance(it.get("question"), str) and len(it["question"].strip()) >= 8
        and isinstance(opts, list) and len(opts) == 4
        and all(isinstance(o, str) and o.strip() for o in opts)
        and isinstance(it.get("answer"), int) and 1 <= it["answer"] <= 4
    )


def interleave(pending, books):
    queues = [[v for v in pending if v["book"] == b["key"]] for b in books]
    out = []
    while any(queues):
        for q in queues:
            if q:
                out.append(q.pop(0))
    return out


def main():
    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    book_cfg = {b["key"]: b for b in cfg["books"]}
    pending = load("data/pending_videos.json", [])
    processed = load("data/processed_videos.json", [])
    failed = load("data/failed_videos.json", {})
    review = load("data/review.json", [])
    state = load("data/state.json", {})
    state.setdefault("books", {})

    pending = interleave(pending, cfg["books"])
    budget = cfg["max_minutes_per_run"]
    used = 0
    bad_streak = 0
    remaining = []

    for idx, v in enumerate(pending):
        book = v["book"]
        raw_path = f"data/raw_{book}.json"
        raw = load(raw_path, [])
        mins = v.get("minutes", 60)
        res = book_cfg[book].get("media_resolution", "MEDIA_RESOLUTION_LOW")

        if bad_streak >= 2 or (used > 0 and used + mins > budget) \
                or len(raw) >= cfg["extract_until"]:
            remaining.append(v)
            continue
        if failed.get(v["id"], 0) >= 3:
            processed.append(v["id"])
            print(f"[{book}] 3 baar fail, chhod diya: {v['title']}")
            continue

        print(f"[{book}] shuru: {v['title']} ({mins} min, {res})")
        try:
            items = parse(call(v["url"], cfg["gemini_models"], res))
        except Exception as e:
            failed[v["id"]] = failed.get(v["id"], 0) + 1
            bad_streak += 1
            remaining.append(v)
            print(f"[{book}] fail: {str(e)[:200]}")
            save("data/failed_videos.json", failed)
            continue

        bad_streak = 0
        seen = {x["id"] for x in raw}
        added = 0
        for it in items:
            if not valid(it):
                review.append({"video": v["id"], "book": book, "item": it})
                continue
            qid = hashlib.md5(norm(it["question"]).encode("utf-8")).hexdigest()[:12]
            if qid in seen:
                continue
            seen.add(qid)
            raw.append({
                "id": qid, "video": v["id"], "book": book,
                "q": it["question"].strip(),
                "options": [o.strip() for o in it["options"]],
                "answer": it["answer"],
                "explanation": (it.get("explanation") or "").strip(),
                "topic": (it.get("topic") or "").strip(),
            })
            added += 1

        used += mins
        processed.append(v["id"])
        print(f"[{book}] {len(items)} sawal mile, {added} naye jude | total {len(raw)}")

        state["books"].setdefault(book, {})["question_count"] = len(raw)
        save(raw_path, raw)
        save("data/review.json", review)
        save("data/processed_videos.json", processed)
        save("data/pending_videos.json", remaining + pending[idx + 1:])
        save("data/failed_videos.json", failed)
        save("data/state.json", state)

    save("data/pending_videos.json", remaining)
    save("data/processed_videos.json", processed)
    save("data/failed_videos.json", failed)
    save("data/review.json", review)
    save("data/state.json", state)
    print(f"Run khatam. Is run me {used} minute ke video process hue.")


if __name__ == "__main__":
    main()
