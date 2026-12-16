import datetime, json, os, yaml


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def ist_today_str():
    ist = datetime.datetime.utcnow() + datetime.timedelta(hours=5, minutes=30)
    return ist.strftime("%Y-%m-%d")


def is_book_complete(path):
    if not os.path.isfile(path):
        return False
    try:
        d = json.load(open(path, encoding="utf-8"))
        return d.get("count") == 1000
    except Exception:
        return False


def main():
    exams = load_json("site/exams.json", [])
    if not exams:
        print("site/exams.json khali hai")
        return

    today = ist_today_str()
    active_idx = 0
    for idx, ex in enumerate(exams):
        start = ex.get("active_from", "2000-01-01")
        end = ex.get("active_until", "2099-12-31")
        if start <= today <= end:
            active_idx = idx
            break
    else:
        # Agar saari dates beet gayi hon to aakhiri ready exam chunein
        for idx in range(len(exams) - 1, -1, -1):
            if any(is_book_complete(b["data"]) for b in exams[idx].get("books", [])):
                active_idx = idx
                break

    active_ex = exams[active_idx]

    # 1. Decide which exam's E-books should be built right now (current active, ya phir upcoming!)
    build_ex = active_ex
    for idx in range(active_idx, len(exams)):
        ex = exams[idx]
        if not all(is_book_complete(b["data"]) for b in ex.get("books", [])):
            build_ex = ex
            break

    # Update config.yaml for build_ex (sirf pending/incomplete books ko include karein)
    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}

    new_books = []
    for idx_b, b in enumerate(build_ex.get("books", [])):
        if is_book_complete(b["data"]):
            continue
        is_gk = "gk" in b["key"].lower()
        new_books.append({
            "key": b["key"],
            "name": b["post_title"].replace(" PYQ", ""),
            "media_resolution": "MEDIA_RESOLUTION_LOW" if is_gk else "MEDIA_RESOLUTION_MEDIUM",
            "title_any": b.get("title_any", ["gk", "gs"] if is_gk else ["math", "reasoning"]),
            "queries": b.get("queries", [f"{build_ex['name']} PYQ"]),
        })

    if not new_books:
        b0 = build_ex["books"][0]
        is_gk = "gk" in b0["key"].lower()
        new_books.append({
            "key": b0["key"],
            "name": b0["post_title"].replace(" PYQ", ""),
            "media_resolution": "MEDIA_RESOLUTION_LOW" if is_gk else "MEDIA_RESOLUTION_MEDIUM",
            "title_any": b0.get("title_any", ["gk", "gs"]),
            "queries": b0.get("queries", [f"{build_ex['name']} PYQ"]),
        })

    cfg["exam_key"] = build_ex["slug"].replace("ssc-", "").replace("rrb-", "")
    cfg["exam_name"] = build_ex["name"]
    cfg["title_must_contain_any"] = build_ex.get("must_any", [cfg["exam_key"]])
    cfg["books"] = new_books

    with open("config.yaml", "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)

    # Prune completed book keys from pending_videos.json taaki nayi exam ke videos turant extract hon
    pending = load_json("data/pending_videos.json", [])
    if pending:
        active_build_keys = {b["key"] for b in new_books}
        filtered = [v for v in pending if v.get("book") in active_build_keys]
        if len(filtered) != len(pending):
            save_json("data/pending_videos.json", filtered)

    # 2. Update site/shorts.json for active_ex (with automatic fallback to ready books)
    shorts_cfg = load_json("site/shorts.json", {})
    all_books_map = {}
    ready_keys = []
    for ex in exams:
        for b in ex.get("books", []):
            k = b["key"]
            all_books_map[k] = {
                "state_key": f"{ex['slug']}-{k}" if not k.startswith(ex["slug"]) else k,
                "data": b["data"],
                "title": ex["name"],
                "sub": b["name"],
                "label": f"{ex['name']} · {b['label']}",
            }
            if is_book_complete(b["data"]):
                ready_keys.append(k)

    active_ready = [b["key"] for b in active_ex.get("books", []) if is_book_complete(b["data"])]
    if not active_ready:
        active_ready = ready_keys[-2:] if ready_keys else [b["key"] for b in active_ex.get("books", [])]

    morning_book = active_ready[0] if active_ready else "gkgs"
    evening_book = active_ready[1] if len(active_ready) > 1 else morning_book

    shorts_cfg["fallback_book"] = morning_book
    shorts_cfg["books"] = all_books_map
    shorts_cfg["slots"] = [
        {"name": "morning", "ist": "08:30", "book": morning_book},
        {"name": "evening", "ist": "17:30", "book": evening_book},
    ]
    save_json("site/shorts.json", shorts_cfg)

    print(f"Active Shorts Exam: {active_ex['name']} ({morning_book}, {evening_book})")
    print(f"Building E-Book Exam: {build_ex['name']} ({[b['key'] for b in new_books]})")


if __name__ == "__main__":
    main()
