import json, os, re
import requests, yaml

API = "https://www.googleapis.com/youtube/v3"
KEY = os.environ["YT_API_KEY"]

def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default

def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def get(endpoint, **params):
    params["key"] = KEY
    r = requests.get(f"{API}/{endpoint}", params=params, timeout=30)
    r.raise_for_status()
    return r.json()

def channel_id(handle):
    d = get("channels", part="id", forHandle=handle)
    return d["items"][0]["id"]

def duration_min(iso):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso)
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 60 + mi + s / 60

def low(words):
    return [w.lower() for w in words]

def main():
    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    processed = set(load("data/processed_videos.json", []))
    pending = load("data/pending_videos.json", [])
    known = processed | {v["id"] for v in pending}

    must = low(cfg["title_must_contain_any"])
    hint = low(cfg["title_hint_any"])
    bad = low(cfg["title_exclude_any"])
    cids = [channel_id(ch["handle"]) for ch in cfg["channels"]]

    for book in cfg["books"]:
        key = book["key"]
        words = low(book["title_any"])
        have = sum(1 for v in pending if v.get("book") == key)
        room = cfg["max_pending_per_book"] - have
        if room <= 0:
            print(f"[{key}] pending already full ({have})")
            continue

        found = {}
        for cid in cids:
            for q in book["queries"]:
                d = get("search", part="snippet", channelId=cid, q=q,
                        type="video", maxResults=50, order="relevance")
                for it in d.get("items", []):
                    vid = it["id"]["videoId"]
                    title = it["snippet"]["title"]
                    t = title.lower()
                    if vid in known or vid in found:
                        continue
                    if not any(w in t for w in must):
                        continue
                    if not any(w in t for w in hint):
                        continue
                    if any(w in t for w in bad):
                        continue
                    if not any(w in t for w in words):
                        continue
                    found[vid] = {"id": vid, "title": title, "book": key,
                                  "url": f"https://www.youtube.com/watch?v={vid}"}

        ids = list(found)
        for i in range(0, len(ids), 50):
            d = get("videos", part="contentDetails", id=",".join(ids[i:i+50]))
            for it in d["items"]:
                found[it["id"]]["minutes"] = round(
                    duration_min(it["contentDetails"]["duration"]), 1)

        new = [v for v in found.values()
               if cfg["min_duration_min"] <= v.get("minutes", 0) <= cfg["max_duration_min"]]
        new.sort(key=lambda v: v["minutes"], reverse=True)
        new = new[:room]
        pending += new
        known |= {v["id"] for v in new}
        print(f"[{key}] naye video: {len(new)} | is book ke pending: {have + len(new)}")

    save("data/pending_videos.json", pending)

if __name__ == "__main__":
    main()
