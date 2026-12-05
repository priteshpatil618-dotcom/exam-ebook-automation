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

def main():
    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    processed = set(load("data/processed_videos.json", []))
    pending = load("data/pending_videos.json", [])
    known = processed | {v["id"] for v in pending}

    must = [w.lower() for w in cfg["title_must_contain_any"]]
    hint = [w.lower() for w in cfg["title_hint_any"]]
    found = {}

    for ch in cfg["channels"]:
        cid = channel_id(ch["handle"])
        for q in cfg["queries"]:
            d = get("search", part="snippet", channelId=cid, q=q,
                    type="video", maxResults=50, order="relevance")
            for it in d.get("items", []):
                vid = it["id"]["videoId"]
                title = it["snippet"]["title"]
                t = title.lower()
                if vid in known or vid in found:
                    continue
                if any(w in t for w in must) and any(w in t for w in hint):
                    found[vid] = {"id": vid, "title": title,
                                  "url": f"https://www.youtube.com/watch?v={vid}"}

    ids = list(found)
    for i in range(0, len(ids), 50):
        d = get("videos", part="contentDetails", id=",".join(ids[i:i+50]))
        for it in d["items"]:
            found[it["id"]]["minutes"] = round(duration_min(it["contentDetails"]["duration"]), 1)

    new = [v for v in found.values() if v.get("minutes", 0) >= cfg["min_duration_min"]]
    new.sort(key=lambda v: v["minutes"], reverse=True)
    pending = (pending + new)[: cfg["max_pending"]]
    save("data/pending_videos.json", pending)
    print(f"Naye video mile: {len(new)} | Total pending: {len(pending)}")

if __name__ == "__main__":
    main()
