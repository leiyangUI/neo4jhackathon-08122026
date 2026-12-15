#!/usr/bin/env python3
"""Phase 1 check: recognition, classification, relations, structure.

Tests ONLY the engine (atomic_engine.extract_atomic_graph). No Streamlit, no database writes, so a
failure here is about the model, the prompt or the taxonomy - never about stored data.

  python test_phase1.py --model ministral-3:8b                      # cold: empty graph
  python test_phase1.py --model ministral-3:8b --existing ./graph.rl  # warm: your real nodes in the prompt
  python test_phase1.py --model ministral-3:8b --compare --existing ./graph.rl   # both, show the differences
  python test_phase1.py --only 2,5 --repeat 3                       # chosen cases, 3 runs each (stability)
  python test_phase1.py --provider gemini                           # key from GEMINI_API_KEY

Writes phase1_report.json next to this file (send it back if something fails).
"""
import argparse
import json
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(c for c in s if not unicodedata.combining(c)).casefold()


def has(name, needle) -> bool:
    return bool(re.search(norm(needle), norm(name)))


# ------------------------------------------------------------------ cases
# nodes: (name regex, [acceptable types])   rels: (source regex or "Me", [acceptable relations], target regex)
# Where the taxonomy itself overlaps (Workshop/LearningActivity, Subject/Celebration ...) several types are accepted.
CASES = [
    {"id": 1, "title": "Workshop, person, place, date",
     "text": "I have a pottery workshop with Camille in Lyon on December 10.",
     "nodes": [("workshop", ["Workshop", "LearningActivity"]), ("camille", ["Person"]), ("lyon", ["Place"])],
     "rels": [("Me", ["participates_in"], "workshop"), ("camille", ["participates_in"], "workshop"), ("workshop", ["takes_place_at"], "lyon")],
     "attrs": [("workshop", "december")], "forbid_nodes": ["december", "^dec"]},
    {"id": 2, "title": "Family call (your screenshot case)",
     "text": "My mother called from Lyon about booking train tickets for the family reunion.",
     "nodes": [("mother", ["Person"]), ("lyon", ["Place"]), ("call", ["Communication"]), ("booking|ticket", ["Task"]), ("reunion", ["Celebration", "Event", "Subject"])],
     "rels": [("Me", ["has_family_relationship"], "mother"), ("mother", ["participates_in"], "call"), ("call", ["originates_from"], "lyon"), ("call", ["concerns"], "booking|ticket|reunion")],
     "forbid_nodes": ["^me's", "^me "]},
    {"id": 3, "title": "Role stays an attribute, meeting in a place",
     "text": "Camille, a senior counsellor at APEC, will meet me in Paris tomorrow to discuss my career plan.",
     "nodes": [("camille", ["Person"]), ("apec", ["Organization"]), ("paris", ["Place"]), ("meet", ["Meeting", "Appointment"]), ("plan", ["Plan", "Goal", "Project", "Subject", "Topic"])],
     "rels": [("camille", ["works_at"], "apec"), ("Me", ["participates_in"], "meet"), ("meet", ["takes_place_at"], "paris")],
     "attrs": [("camille", "counsel")], "forbid_nodes": ["tomorrow", "counsel"]},
    {"id": 4, "title": "French input stays French",
     "text": "Réunion avec Sophie chez Airbus à Toulouse le 15 janvier.",
     "nodes": [("reunion", ["Meeting", "Appointment"]), ("sophie", ["Person"]), ("airbus", ["Organization"]), ("toulouse", ["Place"])],
     "rels": [("sophie", ["participates_in"], "reunion"), ("reunion", ["takes_place_at"], "toulouse")],
     "forbid_nodes": ["janvier", "^15", "^meeting"]},
    {"id": 5, "title": "Chinese input stays Chinese",
     "text": "明天下午在巴黎和Camille开会，讨论APEC的项目。",
     "nodes": [("开会|会议", ["Meeting", "Appointment"]), ("camille", ["Person"]), ("巴黎", ["Place"])],
     "rels": [("Me", ["participates_in"], "开会|会议"), ("开会|会议", ["takes_place_at"], "巴黎")],
     "forbid_nodes": ["paris", "明天", "下午"]},
    {"id": 6, "title": "Third person: nothing about the speaker may appear",
     "text": "Camille works at APEC.",
     "nodes": [("camille", ["Person"]), ("apec", ["Organization"])],
     "rels": [("camille", ["works_at"], "apec")], "no_me_edges": True, "max_nodes": 2},
    {"id": 7, "title": "Abstract: a preference, nothing invented",
     "text": "I prefer to avoid evening meetings.",
     "nodes": [("evening|meeting|avoid", ["Preference", "Constraint"])],
     "rels": [], "forbid_types": ["Person", "Place", "Organization"], "max_edges": 2},
    {"id": 8, "title": "Appointment: date and time are attributes, not nodes",
     "text": "Dentist appointment on March 3 at 10:00.",
     "nodes": [("dentist|appointment", ["Appointment"])],
     "rels": [], "attrs": [("dentist|appointment", "march")], "forbid_nodes": ["march", "10:00", "^3$"], "max_nodes": 3},
    {"id": 9, "title": "Stress: same name, two different things",
     "text": "Lyon is my cousin, and next week I am travelling to Lyon.",
     "split": ("lyon", ["Person", "Place"]), "nodes": [], "rels": []},
]


# ------------------------------------------------------------------ evaluation
SYMMETRIC = {"has_family_relationship"}  # either direction is a correct reading


def _label(x):
    lbl = x.get("lbl")
    return lbl[0] if isinstance(lbl, list) and lbl else (lbl or None)


def _chain(tax: dict, t: str) -> list:
    out = []
    while t and t not in out:
        out.append(t)
        t = (tax["types"].get(t) or {}).get("parent")
    return out


def _endpoint_ok(tax: dict, rel: str, side: str, tname) -> bool:
    allowed = (tax["relations"].get(rel) or {}).get(side) or []
    if not allowed or tname in (None, "Unknown", "Mention"):
        return True  # unrestricted, or the type is not known well enough to judge
    return any(c in allowed for c in _chain(tax, tname))


def evaluate(case: dict, res: dict, relation_keys: set, existing=None, tax=None) -> list[dict]:
    """-> [{cat, label, ok, detail}]  cat in Recognition / Classification / Relations / Structure / Hygiene.
    `existing` = nodes that were already in the graph (warm run): reusing one without listing it again is correct."""
    existing = existing or []
    out = []
    add = lambda cat, label, ok, detail="": out.append({"cat": cat, "label": label, "ok": bool(ok), "detail": detail})
    nodes, edges = res.get("nodes", []), res.get("edges", [])
    if res.get("error"):
        add("Hygiene", "engine returned no error", False, str(res["error"])[:200])
        return out

    pool = list(nodes) + [{"name": x["name"], "type": _label(x) or "Mention", "reused": True} for x in existing]
    for needle, types in case.get("nodes", []):
        found = [n for n in pool if has(n["name"], needle)]
        add("Recognition", f"item /{needle}/ recognised", found, "" if found else f"nodes: {[n['name'] for n in nodes]}")
        if found:
            good = [n for n in found if n["type"] in types]
            add("Classification", f"/{needle}/ is {'|'.join(types)}", good, "" if good else "got " + ", ".join(f"{n['name']}:{n['type']}" for n in found))

    for src, rels, tgt in case.get("rels", []):
        def end(e_name, pat):
            return e_name == "Me" if pat == "Me" else has(e_name, pat)
        cand = [e for e in edges if end(e["source"], src) and end(e["target"], tgt)]
        if any(r in SYMMETRIC for r in rels):
            cand += [e for e in edges if end(e["source"], tgt) and end(e["target"], src)]
        good = [e for e in cand if e["relation"] in rels]
        detail = "" if good else ("got " + ", ".join(e["relation"] for e in cand) if cand else "no edge between them")
        add("Relations", f"{src} -[{'|'.join(rels)}]-> {tgt}", good, detail)

    for needle, sub in case.get("attrs", []):
        hit = [n for n in nodes if has(n["name"], needle) and any(norm(sub) in norm(v) for v in n.get("attributes", {}).values())]
        if not hit and not any(has(n["name"], needle) for n in nodes) and any(has(x["name"], needle) for x in existing):
            hit = [True]  # the node already exists in the graph; its attributes are not this run's business
        add("Structure", f"/{needle}/ carries '{sub}' as an attribute", hit, "" if hit else "attributes: " + json.dumps({n['name']: n.get('attributes') for n in nodes if has(n['name'], needle)}, ensure_ascii=False))

    if case.get("split"):
        needle, types = case["split"]
        got = {n["type"] for n in nodes if norm(n["name"]) == norm(needle)}
        add("Structure", f"two different '{needle}' nodes ({'+'.join(types)})", set(types) <= got, f"types found: {sorted(got)}")

    for pat in case.get("forbid_nodes", []):
        bad = [n["name"] for n in nodes if has(n["name"], pat)]
        add("Hygiene", f"no node named /{pat}/", not bad, f"found {bad}")
    for t in case.get("forbid_types", []):
        bad = [n["name"] for n in nodes if n["type"] == t]
        add("Hygiene", f"no {t} node invented", not bad, f"found {bad}")
    if case.get("no_me_edges"):
        bad = [e for e in edges if "Me" in (e["source"], e["target"])]
        add("Hygiene", "no edge to the speaker", not bad, f"found {[(e['source'], e['relation'], e['target']) for e in bad]}")
    if "max_nodes" in case:
        add("Hygiene", f"at most {case['max_nodes']} nodes", len(nodes) <= case["max_nodes"], f"{len(nodes)}: {[n['name'] for n in nodes]}")
    if "max_edges" in case:
        add("Hygiene", f"at most {case['max_edges']} edges", len(edges) <= case["max_edges"], f"{len(edges)}")

    # every case
    bad = [n["name"] for n in nodes if n["name"] in ("Me", "I") or re.fullmatch(r"[\d:/.\- ]+", n["name"])]
    add("Hygiene", "no node for the speaker or a bare number", not bad, f"found {bad}")
    unk = sorted({e["relation"] for e in edges if e["relation"] not in relation_keys})
    add("Hygiene", "every relation is in the taxonomy", not unk, f"not in taxonomy: {unk}")
    ends = {n["name"] for n in nodes} | {x["name"] for x in existing} | {"Me"}
    dangling = [e for e in edges if e["source"] not in ends or e["target"] not in ends]
    add("Hygiene", "no edge points outside the recognised items", not dangling, f"{len(dangling)} dangling")
    if tax:
        tmap = {n["name"]: n["type"] for n in nodes}
        tmap.update({x["name"]: _label(x) for x in existing if x["name"] not in tmap})
        tmap["Me"] = "Person"
        viol = []
        for e in edges:
            if e["relation"] not in tax["relations"]:
                continue
            for side, who in (("source", e["source"]), ("target", e["target"])):
                if not _endpoint_ok(tax, e["relation"], side, tmap.get(who)):
                    viol.append(f"{e['source']}({tmap.get(e['source'])}) -[{e['relation']}]-> {e['target']}({tmap.get(e['target'])})")
                    break
        add("Hygiene", "relation endpoint types match the taxonomy", not viol, f"would be downgraded to RELATED_TO: {viol}")
    ung = [n["name"] for n in nodes if not n.get("grounded", True)] + [f"{e['source']}->{e['target']}" for e in edges if not e.get("grounded", True)]
    add("Hygiene", "every quote is really in the input", not ung, f"quote not found for {ung}")
    return out


# ------------------------------------------------------------------ running
def load_existing(db: str) -> list[dict]:
    q = "MATCH (n) WHERE NOT n:Document AND NOT n:SchemaVersion RETURN labels(n) AS lbl, n.name AS name"
    r = subprocess.run(["./relate", "query", "--database", db, "--format", "json", q], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"relate failed: {(r.stderr or r.stdout).strip()[:300]}")
    d = json.loads(r.stdout) if r.stdout.strip() else []
    if isinstance(d, dict):
        d = next((d[k] for k in ("rows", "results", "data") if isinstance(d.get(k), list)), [])
    return [x for x in d if x.get("name")]


def brief(res: dict) -> dict:
    return {
        "error": res.get("error"),
        "nodes": [{k: n.get(k) for k in ("name", "type", "raw_type", "alt_types", "salience", "inference", "grounded", "attributes", "evidence")} for n in res.get("nodes", [])],
        "edges": [{k: e.get(k) for k in ("source", "relation", "target", "role", "temporal", "inference", "grounded", "evidence")} for e in res.get("edges", [])],
        "proposals": res.get("type_proposals", []),
        "notes": (res.get("raw") or {}).get("engine_notes"),
    }


def show(res: dict):
    for n in res.get("nodes", []):
        alt = f" (alt {','.join(n['alt_types'])})" if n.get("alt_types") else ""
        print(f"      • {n['name']}: {n['type']}{alt}  [{n.get('salience')}, {n.get('inference')}]" + (f"  attrs={n['attributes']}" if n.get("attributes") else ""))
    for e in res.get("edges", []):
        extra = (f"  role={e['role']}" if e.get("role") else "") + ("  (inferred)" if e.get("inference") == "inferred" else "")
        print(f"      → {e['source']} -[{e['relation']}]-> {e['target']}{extra}")


def main(argv=None, extract=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="ollama")
    ap.add_argument("--model", default="")
    ap.add_argument("--existing", help="a relate database whose nodes are given to the model as context (warm run)")
    ap.add_argument("--compare", action="store_true", help="run cold AND warm and show the differences (needs --existing)")
    ap.add_argument("--only", default="", help="case ids, e.g. 2,5")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--quiet", action="store_true", help="hide the extracted graph, show only failures")
    a = ap.parse_args(argv)

    import atomic_engine
    extract = extract or atomic_engine.extract_atomic_graph
    tax = atomic_engine.load_taxonomy()
    rel_keys = set(tax["relations"])
    cases = [c for c in CASES if not a.only or str(c["id"]) in a.only.split(",")]
    existing = load_existing(a.existing) if a.existing else []
    modes = [("cold", [])] + ([("warm", existing)] if a.existing else [])
    if a.existing and not a.compare:
        modes = [("warm", existing)]
    print(f"model={a.model or '(first available)'} provider={a.provider} taxonomy={atomic_engine.load_taxonomy().get('version')} "
          f"existing nodes={len(existing)} repeat={a.repeat}")
    if existing:
        print("existing nodes given to the model: " + ", ".join(f"{x['name']}:{_label(x)}" for x in existing[:40]) + (" ..." if len(existing) > 40 else ""))
    print()

    report, tally = [], {}
    for case in cases:
        print(f"[{case['id']}] {case['title']}\n    {case['text']}")
        per_mode = {}
        for mode, ex in modes:
            runs = []
            for _ in range(a.repeat):
                t0 = time.time()
                res = extract(case["text"], ex, source="phase1 test", provider=a.provider, model_name=a.model)
                checks = evaluate(case, res, rel_keys, ex, tax)
                runs.append({"seconds": round(time.time() - t0, 1), "result": brief(res), "checks": checks})
            per_mode[mode] = runs
            agg = {}
            for r in runs:
                for c in r["checks"]:
                    agg.setdefault((c["cat"], c["label"]), []).append(c)
            ok_n = sum(all(x["ok"] for x in v) for v in agg.values())
            print(f"  {mode}: {ok_n}/{len(agg)} checks pass" + (f"  ({runs[0]['seconds']}s/run)" if runs else ""))
            if not a.quiet and runs:
                show({"nodes": runs[0]["result"]["nodes"], "edges": runs[0]["result"]["edges"]})
            for (cat, label), v in agg.items():
                passed = sum(x["ok"] for x in v)
                t = tally.setdefault((mode, cat), [0, 0]); t[0] += passed; t[1] += len(v)
                if passed < len(v):
                    detail = next((x["detail"] for x in v if not x["ok"] and x["detail"]), "")
                    print(f"      ✗ {cat}: {label}  [{passed}/{len(v)}]  {detail}")
        if a.compare and "warm" in per_mode:
            c, w = per_mode["cold"][0]["result"], per_mode["warm"][0]["result"]
            ns = lambda r: {(n["name"], n["type"]) for n in r["nodes"]}
            es = lambda r: {(e["source"], e["relation"], e["target"]) for e in r["edges"]}
            if ns(c) == ns(w) and es(c) == es(w):
                print("  cold vs warm: identical")
            else:
                print("  cold vs warm DIFFER (the existing graph changes what the model returns):")
                for x in sorted(ns(c) ^ ns(w)): print(f"      node {'only cold' if x in ns(c) else 'only warm'}: {x}")
                for x in sorted(es(c) ^ es(w)): print(f"      edge {'only cold' if x in es(c) else 'only warm'}: {x}")
        report.append({"case": case["id"], "text": case["text"], "modes": per_mode})
        print()

    print("SUMMARY (checks passed / checks run)")
    for (mode, cat), (p, n) in sorted(tally.items()):
        print(f"  {mode:5} {cat:15} {p:>3}/{n:<3}  {100 * p // max(n, 1)}%")
    (HERE / "phase1_report.json").write_text(json.dumps({"model": a.model, "provider": a.provider, "report": report}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nfull results: phase1_report.json")


if __name__ == "__main__":
    main()
