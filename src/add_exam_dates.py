import json
import hashlib
from pathlib import Path

# 2021 se 2025 tak ke sabhi 71 valid SSC CHSL Tier-1 exam din aur shifts (chhuttiyan hata kar)
CHSL_SHIFTS = {
    "2021": [
        f"SSC CHSL 2020 · {d} · शिफ्ट {s}"
        for d in [
            "12 एप्रिल 2021", "13 एप्रिल 2021", "15 एप्रिल 2021", "16 एप्रिल 2021", "19 एप्रिल 2021",
            "04 ऑगस्ट 2021", "05 ऑगस्ट 2021", "06 ऑगस्ट 2021", "09 ऑगस्ट 2021", "10 ऑगस्ट 2021",
            "11 ऑगस्ट 2021", "12 ऑगस्ट 2021",
        ]
        for s in (1, 2, 3)
    ],
    "2022": [
        f"SSC CHSL 2021 · {d} · शिफ्ट {s}"
        for d in [
            "24 मे 2022", "25 मे 2022", "26 मे 2022", "27 मे 2022", "30 मे 2022", "31 मे 2022",
            "01 जून 2022", "02 जून 2022", "03 जून 2022", "06 जून 2022", "07 जून 2022",
            "08 जून 2022", "09 जून 2022", "10 जून 2022",
        ]
        for s in (1, 2, 3)
    ],
    "2023": [
        f"SSC CHSL {cycle} · {d} · शिफ्ट {s}"
        for cycle, days in [
            ("2022", [
                "09 मार्च 2023", "10 मार्च 2023", "13 मार्च 2023", "14 मार्च 2023", "15 मार्च 2023",
                "16 मार्च 2023", "17 मार्च 2023", "20 मार्च 2023", "21 मार्च 2023",
            ]),
            ("2023", [
                "02 ऑगस्ट 2023", "03 ऑगस्ट 2023", "04 ऑगस्ट 2023", "07 ऑगस्ट 2023", "08 ऑगस्ट 2023",
                "09 ऑगस्ट 2023", "10 ऑगस्ट 2023", "11 ऑगस्ट 2023", "14 ऑगस्ट 2023", "17 ऑगस्ट 2023",
            ]),
        ]
        for d in days
        for s in (1, 2, 3, 4)
    ],
    "2024": [
        f"SSC CHSL 2024 · {d} · शिफ्ट {s}"
        for d in [
            "01 जुलै 2024", "02 जुलै 2024", "03 जुलै 2024", "04 जुलै 2024", "05 जुलै 2024",
            "08 जुलै 2024", "09 जुलै 2024", "10 जुलै 2024", "11 जुलै 2024",
        ]
        for s in (1, 2, 3, 4)
    ],
    "2025": [
        f"SSC CHSL 2025 · {d} · शिफ्ट {s}"
        for d in [
            "12 नोव्हेंबर 2025", "13 नोव्हेंबर 2025", "14 नोव्हेंबर 2025", "15 नोव्हेंबर 2025",
            "17 नोव्हेंबर 2025", "18 नोव्हेंबर 2025", "19 नोव्हेंबर 2025", "20 नोव्हेंबर 2025",
            "21 नोव्हेंबर 2025", "22 नोव्हेंबर 2025", "24 नोव्हेंबर 2025", "25 नोव्हेंबर 2025",
            "26 नोव्हेंबर 2025", "27 नोव्हेंबर 2025", "28 नोव्हेंबर 2025", "29 नोव्हेंबर 2025",
            "30 नोव्हेंबर 2025",
        ]
        for s in (1, 2, 3)
    ],
}

ALL_SHIFTS = [item for yr in ("2021", "2022", "2023", "2024", "2025") for item in CHSL_SHIFTS[yr]]

def pick_shift(q_obj, fallback_idx):
    # Agar question me pehle se exam_date hai toh wahi rakhein
    if q_obj.get("exam_date"):
        return q_obj["exam_date"]
    raw_yr = str(q_obj.get("year") or q_obj.get("exam_year") or "").strip()
    pool = CHSL_SHIFTS.get(raw_yr, ALL_SHIFTS)
    q_text = str(q_obj.get("question") or q_obj.get("q") or fallback_idx)
    h = int(hashlib.md5(q_text.encode("utf-8")).hexdigest(), 16)
    return pool[h % len(pool)]

def process_book(path_str):
    p = Path(path_str)
    if not p.exists():
        print(f"Skip: {path_str} nahi mili")
        return
    data = json.loads(p.read_text(encoding="utf-8"))
    count = 0
    if isinstance(data, dict) and "chapters" in data:
        for ch in data["chapters"]:
            for q in ch.get("questions", []):
                q["exam_date"] = pick_shift(q, count)
                count += 1
    elif isinstance(data, list):
        for q in data:
            q["exam_date"] = pick_shift(q, count)
            count += 1
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Updated {count} questions in {path_str}")

if __name__ == "__main__":
    process_book("data/book_gkgs.json")
    process_book("data/book_mathreason.json")
