import json, os, re, time
import yaml
from translate import (HINDI_EXP, nums, dev_ratio, hindi_hits, call, parse,
                       load, save)

LEFT = r"(?<![\u0900-\u097F])"
RIGHT = r"(?![\u0900-\u097F])"

EXP_PROMPT = """For each MCQ below write ONE short explanation sentence in simple Marathi (Devanagari), maximum 25 words, saying why the marked correct option is right.
Rules: use only facts that are already in the question, the options or the old explanation. Do NOT add any new date, number, name or fact. No Hindi words, no English words. If the old explanation is given in Hindi, translate its meaning into Marathi.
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


def gsub(text, pairs):
    for old, new, mode in pairs:
        pat = LEFT + re.escape(old) + (RIGHT if mode == "w" else "")
        text = re.sub(pat, new, text)
    return text


def needs_exp(exp):
    return (not exp) or dev_ratio(exp) < 0.4 or hindi_hits(exp, HINDI_EXP) > 0


def valid_exp(it, old, new):
    new = (new or "").strip()
    if not new or len(new) > 220:
        return False
    if dev_ratio(new) < 0.5 or hindi_hits(new, HINDI_EXP) > 0:
        return False
    if re.search(r"[A-Za-z]{3,}", new):
        return False
    allowed = nums(it["q"], *it["options"], old)
    return nums(new) <= allowed


def main():
    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    models = cfg["translate_models"]
    fx = load("data/fixes.json", {})
    excl = set(fx.get("exclude", []))
    q_set = fx.get("q_set", {})
    e_set = fx.get("explanation_set", {})
    rep = fx.get("replace", {})
    gl = [(a, b, m) for a, b, m in fx.get("global_replace", [])]
    cache = load("data/explain_cache.json", {"ok": {}, "fail": {}})
    max_calls = cfg.get("max_fix_calls", 20)
    calls = 0
    seen_ids = set()

    for book in cfg["books"]:
        key = book["key"]
        report = []
        out = []
        for d in load(f"data/marathi_{key}.json", []):
            seen_ids.add(d["id"])
            if d["id"] in excl:
                continue
            it = dict(d)
            it["options"] = list(d["options"])
            it["explanation"] = d.get("explanation", "") or ""

            for old, new in rep.get(it["id"], []):
                hit = False
                if old in it["q"]:
                    it["q"] = it["q"].replace(old, new)
                    hit = True
                for i, o in enumerate(it["options"]):
                    if old in o:
                        it["options"][i] = o.replace(old, new)
                        hit = True
                if old in it["explanation"]:
                    it["explanation"] = it["explanation"].replace(old, new)
                    hit = True
                if not hit:
                    report.append(f"{it['id']}: '{old}' nahi mila")

            if it["id"] in q_set:
                it["q"] = q_set[it["id"]]
            if it["id"] in e_set:
                it["explanation"] = e_set[it["id"]]

            it["q"] = gsub(it["q"], gl)
            it["options"] = [gsub(o, gl) for o in it["options"]]
            it["explanation"] = gsub(it["explanation"], gl)
            out.append(it)

        todo = []
        for it in out:
            if it["id"] in e_set:
                continue
            if needs_exp(it["explanation"]):
                old = it["explanation"]
                c = cache["ok"].get(it["id"])
                if c and valid_exp(it, old, c):
                    it["explanation"] = c
                elif cache["fail"].get(it["id"], 0) < 3:
                    todo.append((it, old))

        print(f"[{key}] final {len(out)} | explanation banwani hai {len(todo)}")
        errs = 0
        while todo and calls < max_calls and errs < 2:
            batch, todo = todo[:15], todo[15:]
            payload = [{"id": it["id"], "q": it["q"], "options": it["options"],
                        "correct_option": it["options"][it["answer"] - 1],
                        "old_explanation": old} for it, old in batch]
            try:
                res = parse(call(EXP_PROMPT + json.dumps(payload, ensure_ascii=False),
                                 models, EXP_SCHEMA))
            except Exception as e:
                errs += 1
                print(f"[{key}] explain fail: {str(e)[:150]}")
                continue
            calls += 1
            by = {r["id"]: r for r in res if isinstance(r, dict) and "id" in r}
            for it, old in batch:
                r = by.get(it["id"])
                new = (r or {}).get("explanation", "")
                if valid_exp(it, old, new):
                    it["explanation"] = new.strip()
                    cache["ok"][it["id"]] = it["explanation"]
                else:
                    cache["fail"][it["id"]] = cache["fail"].get(it["id"], 0) + 1
            save("data/explain_cache.json", cache)
            time.sleep(5)

        for it in out:
            if needs_exp(it["explanation"]):
                it["explanation"] = ""

        save(f"data/final_{key}.json", out)
        empty = sum(1 for it in out if not it["explanation"])
        save(f"data/final_report_{key}.json", report)
        print(f"[{key}] final: {len(out)} | khali explanation: {empty} | fixes nahi mile: {len(report)}")

    all_keys = set(rep) | set(q_set) | set(e_set) | excl
    missing = sorted(all_keys - seen_ids)
    if missing:
        print("Ye ID marathi files me nahi mile:", ", ".join(missing))


if __name__ == "__main__":
    main()
