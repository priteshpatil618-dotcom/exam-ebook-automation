import json, os, re
from collections import defaultdict
import yaml

ORDER = ["इतिहास", "कला व संस्कृती", "भूगोल व पर्यावरण", "राज्यशास्त्र",
         "अर्थशास्त्र", "विज्ञान व तंत्रज्ञान", "क्रीडा", "सामान्य ज्ञान",
         "चालू घडामोडी"]
KEEP = ["id", "video", "subject", "q", "options", "answer", "explanation",
        "q_e", "options_e", "explanation_e"]
BR = re.compile(r"(\S+) \(([^()]+)\)")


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
    return re.sub(r"[\s\.,;:!?\-–—_/\\()\[\]'\"“”‘’|]+", "", (s or "").lower())


def grams(s):
    return {s[i:i + 3] for i in range(len(s) - 2)} if len(s) > 2 else {s}


def sim(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def order_key(x):
    s = x.get("subject", "सामान्य ज्ञान")
    return ORDER.index(s) if s in ORDER else len(ORDER)


def clean_br(en, orig, allow):
    removed = [0]

    def rep(m):
        whole, hard = m.group(0), m.group(1)
        if whole in orig:
            return whole
        core = hard.strip("'\"“”‘’,.?;:–")
        nxt = m.string[m.end():m.end() + 2]
        if hard.startswith("(") or core not in allow or nxt == " (":
            removed[0] += 1
            return hard
        return whole

    return BR.sub(rep, en), removed[0]


def build_book(key, name, rules):
    allow = set(rules.get("gloss_allow", []))
    excl = set(rules.get("book_exclude", []))
    final_path = f"data/final_{key}.json"
    book_path = f"data/book_{key}.json"
    report_path = "data/book_report.json" if key == "gkgs" else f"data/book_report_{key}.json"

    # Agar book pehle se 1000 sawalon ke saath bani hai to skip karein
    if os.path.isfile(book_path):
        existing = load(book_path, {})
        if existing.get("count") == 1000:
            print(f"[{key}] book pehle se taiyaar hai (1000 sawal), skip")
            return

    if not os.path.isfile(final_path):
        print(f"[{key}] {final_path} nahi mili, skip")
        return

    items = [it for it in load(final_path, []) if it["id"] not in excl]
    default_sub = "गणित व बुद्धिमत्ता" if "math" in key.lower() or "reason" in key.lower() else "सामान्य ज्ञान"
    for it in items:
        it.setdefault("subject", default_sub)
        it["_q"] = grams(norm(it["q"]))
        it["_o"] = [norm(o) for o in it["options"]]
        it["_c"] = it["_o"][it["answer"] - 1]

    groups = defaultdict(list)
    kept, removed = [], []
    for it in items:
        twin = None
        for k in groups[it["_c"]]:
            s = sim(it["_q"], k["_q"])
            shared = len(set(it["_o"]) & set(k["_o"]))
            if s >= 0.5 or (shared >= 3 and s >= 0.3):
                twin = (k, s)
                break
        if twin:
            removed.append({"removed": it["id"], "kept": twin[0]["id"],
                            "sim": round(twin[1], 2),
                            "q_removed": it["q"], "q_kept": twin[0]["q"]})
        else:
            groups[it["_c"]].append(it)
            kept.append(it)

    print(f"[{key}] final {len(items)} | duplicate hate {len(removed)} | bache {len(kept)}")
    if len(kept) < 1000:
        save(report_path, {"duplicates_removed": removed, "trimmed": []})
        print(f"[{key}] 1000 se kam ({len(kept)}). Book nahi banayi. Aur sawal chahiye: {1000 - len(kept)}")
        return

    kept.sort(key=order_key)
    trimmed = []
    while len(kept) > 1000:
        count = {}
        for it in kept:
            count[it["subject"]] = count.get(it["subject"], 0) + 1
        big = max(count, key=count.get)
        for i in range(len(kept) - 1, -1, -1):
            if kept[i]["subject"] == big:
                trimmed.append(kept[i]["id"])
                del kept[i]
                break

    gone = 0
    for it in kept:
        it["q_e"], k = clean_br(it.get("q_e") or it["q"], it["q"], allow)
        gone += k
        oe = it.get("options_e") or it["options"]
        new = []
        for o, orig in zip(oe, it["options"]):
            t, k = clean_br(o, orig, allow)
            new.append(t)
            gone += k
        it["options_e"] = new
        it["explanation_e"], k = clean_br(it.get("explanation_e") or it["explanation"],
                                          it["explanation"], allow)
        gone += k

    chapters = []
    for c in range(20):
        part = kept[c * 50:(c + 1) * 50]
        subs = []
        for x in part:
            if x["subject"] not in subs:
                subs.append(x["subject"])
        chapters.append({
            "no": c + 1,
            "title": f"प्रकरण {c + 1}: " + " · ".join(subs),
            "items": [{k: x.get(k) for k in KEEP} for x in part],
        })

    save(book_path, {"exam": name, "count": 1000, "chapters": chapters})
    save(report_path, {"duplicates_removed": removed, "trimmed": trimmed,
                       "brackets_removed": gone})
    print(f"[{key}] Book taiyaar: 1000 sawal, 20 chapters | kaate gaye: {len(trimmed)} | bracket hate: {gone}")


def main():
    rules = load("data/book_rules.json", {})
    cfg = {}
    if os.path.isfile("config.yaml"):
        with open("config.yaml", encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}

    books = cfg.get("books", [])
    if not books:
        build_book("gkgs", "SSC CHSL GK/GS", rules)
        return

    for b in books:
        key = b.get("key")
        name = b.get("name", key)
        if key:
            build_book(key, name, rules)


if __name__ == "__main__":
    main()
