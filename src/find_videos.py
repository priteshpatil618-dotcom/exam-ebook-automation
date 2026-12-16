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


def channel_info(handle):
    h = handle.lstrip("@").strip()
    d = get("channels", part="id,contentDetails", forHandle=h)
    items = d.get("items") or []
    if not items:
        return None, None
    cid = items[0]["id"]
    uploads = items[0].get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
    return cid, uploads


def duration_min(iso):
    if not iso or not iso.startswith("PT"):
        return 0.0
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", iso)
    if not m:
        return 0.0
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 60 + mi + s / 60


def low(words):
    return [w.lower() for w in words]


def match_title(title, must, hint, bad, words):
    t = title.lower()
    if not any(w in t for w in must):
        return False
    if not any(w in t for w in hint):
        return False
    if any(w in t for w in bad):
        return False
    if not any(w in t for w in words):
        return False
    return True


def fetch_channel_sequence(handle, cid, uploads_pid, queries, must, hint, bad, words, known):
    """Ek channel se sequence-wise (Class 1, 2, 3... / chronological) matching videos nikalta hai."""
    seq = []
    seen = set()

    # 1. Uploads playlist se sequence me scan karein (sasta aur exact chronological order)
    if uploads_pid:
        page_token = None
        for _ in range(10):  # max 500 recent uploads per channel
            params = {"part": "snippet", "playlistId": uploads_pid, "maxResults": 50}
            if page_token:
                params["pageToken"] = page_token
            try:
                d = get("playlistItems", **params)
            except Exception as e:
                print(f"  [{handle}] playlist warning: {e}")
                break
            for it in d.get("items", []):
                sn = it.get("snippet", {})
                vid = sn.get("resourceId", {}).get("videoId")
                title = sn.get("title", "")
                pub = sn.get("publishedAt", "")
                if not vid or vid in known or vid in seen:
                    continue
                if match_title(title, must, hint, bad, words):
                    seen.add(vid)
                    seq.append({"id": vid, "title": title, "channel": handle, "publishedAt": pub})
            page_token = d.get("nextPageToken")
            if not page_token:
                break

    # 2. Agar uploads me kam videos mile to channel search se baaki nikalen
    if len(seq) < 25:
        for q in queries:
            try:
                d = get("search", part="snippet", channelId=cid, q=q,
                        type="video", maxResults=50, order="relevance")
            except Exception as e:
                print(f"  [{handle}] search warning: {e}")
                continue
            for it in d.get("items", []):
                vid = it["id"]["videoId"]
                sn = it["snippet"]
                title = sn["title"]
                pub = sn.get("publishedAt", "")
                if vid in known or vid in seen:
                    continue
                if match_title(title, must, hint, bad, words):
                    seen.add(vid)
                    seq.append({"id": vid, "title": title, "channel": handle, "publishedAt": pub})

    # Purane se naye sequence me sort karein (taaki Class 1 -> Class 2 -> Class 3 order bana rahe)
    seq.sort(key=lambda x: x.get("publishedAt", ""))
    return seq


def main():
    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    processed = set(load("data/processed_videos.json", []))
    failed = set(load("data/failed_videos.json", []))
    pending = load("data/pending_videos.json", [])
    known = processed | failed | {v["id"] for v in pending}

    must = low(cfg["title_must_contain_any"])
    hint = low(cfg["title_hint_any"])
    bad = low(cfg["title_exclude_any"])

    channels = []
    for ch in cfg["channels"]:
        h = ch["handle"]
        try:
            cid, upid = channel_info(h)
            if cid:
                channels.append((h, cid, upid))
            else:
                print(f"Channel nahi mila (skip): {h}")
        except Exception as e:
            print(f"Channel lookup error ({h}): {e}")

    for book in cfg["books"]:
        key = book["key"]
        words = low(book["title_any"])
        have = sum(1 for v in pending if v.get("book") == key)
        room = cfg["max_pending_per_book"] - have
        if room <= 0:
            print(f"[{key}] pending already full ({have})")
            continue

        added = 0
        # One-by-one channel se sequence-wise videos lein
        for handle, cid, upid in channels:
            if added >= room:
                break
            cands = fetch_channel_sequence(
                handle, cid, upid, book["queries"], must, hint, bad, words, known
            )
            if not cands:
                continue

            # Duration filter lagayein (sequence order ko bina bigade)
            valid = []
            for i in range(0, len(cands), 50):
                batch = cands[i:i + 50]
                d = get("videos", part="contentDetails", id=",".join(v["id"] for v in batch))
                dur_map = {
                    it["id"]: round(duration_min(it["contentDetails"].get("duration", "")), 1)
                    for it in d.get("items", [])
                }
                for v in batch:
                    mins = dur_map.get(v["id"], 0)
                    if cfg["min_duration_min"] <= mins <= cfg["max_duration_min"]:
                        valid.append({
                            "id": v["id"],
                            "title": v["title"],
                            "book": key,
                            "channel": handle,
                            "minutes": mins,
                            "url": f"https://www.youtube.com/watch?v={v['id']}",
                        })

            take = valid[: room - added]
            for v in take:
                pending.append(v)
                known.add(v["id"])
            added += len(take)
            if take:
                print(f"[{key}] @{handle} se sequence me {len(take)} videos liye")

        print(f"[{key}] kul naye video: {added} | is book ke pending: {have + added}")

    save("data/pending_videos.json", pending)


if __name__ == "__main__":
    main()
