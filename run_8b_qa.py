#!/usr/bin/env python3
"""
Automated Underlying-Data QA Runner for 8B Boundary Validation (TC-01 -> TC-02 -> TC-03).
Directly inspects ./relate (--database ./graph.rl) internal node IDs, labels, properties,
relationship directions, and cross-event attribute isolation without relying on screenshots alone.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import atomic_engine

DB_PATH = "./graph.rl"


def _cypher(q: str, p: dict | None = None) -> str:
    for k, v in (p or {}).items():
        if isinstance(v, (int, float)):
            q = q.replace(f"${k}", str(v))
        else:
            q = q.replace(f"${k}", "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'")
    return q


def db_query(q: str, p: dict | None = None) -> list[dict]:
    r = subprocess.run(
        ["./relate", "query", "--database", DB_PATH, "--format", "json", _cypher(q, p)],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0 or not r.stdout.strip():
        return []
    try:
        d = json.loads(r.stdout)
        return d if isinstance(d, list) else next((d[k] for k in ("rows", "results", "data") if isinstance(d.get(k), list)), [])
    except Exception:
        return []


def db_exec(q: str, p: dict | None = None) -> tuple[bool, str]:
    r = subprocess.run(
        ["./relate", "query", "--database", DB_PATH, _cypher(q, p)],
        capture_output=True,
        text=True,
    )
    out = (r.stderr or r.stdout or "").strip()
    low = out.lower()
    has_err = (r.returncode != 0) or ("syntax error" in low) or ("error:" in low) or ("failed" in low)
    return (not has_err), out


def snapshot_graph() -> tuple[list[dict], list[dict]]:
    nodes = db_query(
        "MATCH (n) WHERE NOT n:Document AND NOT n:SchemaVersion "
        "RETURN id(n) AS nid, labels(n) AS lbl, n.name AS name, n.layer AS layer, "
        "n.salience AS salience, n.conf AS conf, n.props AS props, n.instances AS inst"
    )
    edges = db_query(
        "MATCH (a)-[r]->(b) WHERE NOT a:Document AND NOT b:Document "
        "RETURN id(a) AS sid, a.name AS s, labels(a) AS slbl, type(r) AS rel, "
        "id(b) AS tid, b.name AS t, labels(b) AS tlbl"
    )
    return nodes, edges


def run_step(tc_id: str, text: str):
    existing = snapshot_graph()[0]
    ext = atomic_engine.extract_atomic_graph(text, existing, source_type=tc_id, provider="ollama")
    lbl_map = {r["name"]: (r["lbl"][0] if isinstance(r.get("lbl"), list) and r["lbl"] else "Entity") for r in existing if r.get("name")}
    for n in ext.get("nodes", []):
        nm = n["name"]
        lbl = lbl_map.get(nm) or re.sub(r"[^0-9A-Za-z_]", "", str(n.get("ontology_type") or "Entity")) or "Entity"
        lbl_map[nm] = lbl
        attrs = n.get("properties") or n.get("attributes") or {}
        db_exec(f"MERGE (x:{lbl} {{name:$nm}})", {"nm": nm})
        db_exec(
            f"MATCH (x:{lbl} {{name:$nm}}) SET x.salience=$sal, x.layer=$layer, x.conf=$conf, x.props=$props",
            {
                "nm": nm,
                "sal": n.get("salience", "secondary"),
                "layer": n.get("semantic_layer", "Entity"),
                "conf": float(n.get("confidence", 0.95)),
                "props": json.dumps(attrs, ensure_ascii=False),
            },
        )
        tag = f"[{tc_id}]"
        db_exec(
            f"MATCH (x:{lbl} {{name:$nm}}) WHERE NOT coalesce(x.instances,'') CONTAINS $tag "
            f"SET x.instances = coalesce(x.instances,'') + $det",
            {"nm": nm, "tag": tag, "det": f"• {text} {tag}\n"},
        )
    for e in ext.get("edges", []):
        s, t = e["source"], e["target"]
        sl, tl = lbl_map.get(s, "Entity"), lbl_map.get(t, "Entity")
        rel = re.sub(r"[^0-9A-Za-z_]", "", str(e.get("relation") or "relates")) or "relates"
        if not db_query(f"MATCH (a:{sl} {{name:$s}})-[r:{rel}]->(b:{tl} {{name:$d}}) RETURN type(r) AS rt", {"s": s, "d": t}):
            db_exec(f"MATCH (a:{sl} {{name:$s}}), (b:{tl} {{name:$d}}) CREATE (a)-[r:{rel}]->(b) RETURN type(r)", {"s": s, "d": t})
    return ext


def check(cond: bool, label: str, detail: str, results: list[tuple[str, bool, str]]):
    results.append((label, bool(cond), detail))


def main():
    if not Path("./relate").exists():
        print("ERROR: ./relate binary not found in current directory.")
        sys.exit(1)

    report = ["# 8B Boundary Validation — Automated Underlying-Data Evidence Report\n"]

    # 0. Precondition Reset & Clean Initial Snapshot
    db_exec("MATCH (n) DETACH DELETE n;")
    n0, e0 = snapshot_graph()
    report.append(f"## 0. Clean Initial State\n- Nodes: `{len(n0)}`, Edges: `{len(e0)}`\n")

    # ── TC-01 ────────────────────────────────────────────────────────────────
    tc1_in = "First career counselling meeting with Camille, a senior counsellor at APEC, in Paris on December 10 at 15:30."
    ext1 = run_step("TC-01", tc1_in)
    n1, e1 = snapshot_graph()
    by_name1 = {n["name"]: n for n in n1}
    r1 = []

    cam1 = by_name1.get("Camille")
    par1 = by_name1.get("Paris")
    apec1 = by_name1.get("APEC")
    mtg1 = by_name1.get("Meeting")
    coun1 = by_name1.get("Counsellor")
    car1 = by_name1.get("Career")

    check(cam1 and "Person" in (cam1.get("lbl") or []), "TC-01.1 Camille is Person", f"node={cam1}", r1)
    role_edge = next((e for e in e1 if e["s"] == "Camille" and e["t"] == "Counsellor"), None)
    check(coun1 is not None and role_edge is not None, "TC-01.2 Counsellor attached to Camille", f"edge={role_edge}", r1)
    check(apec1 and "Organization" in (apec1.get("lbl") or []), "TC-01.3 APEC is Organization", f"node={apec1}", r1)
    check(par1 and "Place" in (par1.get("lbl") or []), "TC-01.4 Paris is Place", f"node={par1}", r1)
    check(mtg1 and "Event" in (mtg1.get("lbl") or []), "TC-01.5 Meeting is Event", f"node={mtg1}", r1)
    mtg1_props = str((mtg1 or {}).get("props") or "")
    has_attrs = any(x in mtg1_props.lower() for x in ("december", "15:30", "first"))
    no_attr_nodes = not any(k in by_name1 for k in ("Date", "Time", "December", "First"))
    check(has_attrs and no_attr_nodes, "TC-01.6 Temporal/ordinal stored as Event attributes (not nodes)", f"Meeting.props={mtg1_props}", r1)
    check(car1 and "Domain" in (car1.get("lbl") or []), "TC-01.7 Career induced as Domain", f"node={car1}", r1)

    report.append("## 1. TC-01 Underlying Data & Checks\n")
    for lbl, ok, det in r1:
        report.append(f"- [{'PASS' if ok else 'FAIL'}] **{lbl}** — `{det}`")
    report.append("\n```json\n" + json.dumps({"nodes": n1, "edges": e1}, indent=2, ensure_ascii=False) + "\n```\n")

    # ── TC-02 ────────────────────────────────────────────────────────────────
    tc2_in = "Next week I have a second workshop in Paris with Camille to review my project."
    ext2 = run_step("TC-02", tc2_in)
    n2, e2 = snapshot_graph()
    by_name2 = {n["name"]: n for n in n2}
    r2 = []

    cam2 = by_name2.get("Camille")
    par2 = by_name2.get("Paris")
    ws2 = by_name2.get("Workshop")
    mtg2 = by_name2.get("Meeting")

    cam_dups = [n for n in n2 if n["name"].lower() == "camille"]
    par_dups = [n for n in n2 if n["name"].lower() == "paris"]
    check(cam1 and cam2 and cam1["nid"] == cam2["nid"] and len(cam_dups) == 1, "TC-02.1 Camille exact internal ID reused (no duplicates)", f"TC01_id={cam1['nid'] if cam1 else None}, TC02_id={cam2['nid'] if cam2 else None}, count={len(cam_dups)}", r2)
    check(par1 and par2 and par1["nid"] == par2["nid"] and len(par_dups) == 1, "TC-02.2 Paris exact internal ID reused (no duplicates)", f"TC01_id={par1['nid'] if par1 else None}, TC02_id={par2['nid'] if par2 else None}, count={len(par_dups)}", r2)
    check(ws2 and mtg2 and ws2["nid"] != mtg2["nid"], "TC-02.3 Workshop distinct Event from Meeting", f"Meeting_id={mtg2['nid'] if mtg2 else None}, Workshop_id={ws2['nid'] if ws2 else None}", r2)
    ws2_props = str((ws2 or {}).get("props") or "")
    no_leak = not any(x in ws2_props.lower() for x in ("december 10", "15:30", "first"))
    check(no_leak, "TC-02.4 No TC-01 attribute leakage into Workshop", f"Workshop.props={ws2_props}", r2)
    has_proj = "Project" in by_name2 or "project" in ws2_props.lower()
    check(has_proj, "TC-02.5 Project review captured", f"Project_node={'Project' in by_name2}, Workshop.props={ws2_props}", r2)

    report.append("## 2. TC-02 Underlying Data & Checks\n")
    for lbl, ok, det in r2:
        report.append(f"- [{'PASS' if ok else 'FAIL'}] **{lbl}** — `{det}`")
    report.append("\n```json\n" + json.dumps({"nodes": n2, "edges": e2}, indent=2, ensure_ascii=False) + "\n```\n")

    # ── TC-03 ────────────────────────────────────────────────────────────────
    tc3_in = "My mother called from Lyon about booking train tickets for the family reunion."
    ext3 = run_step("TC-03", tc3_in)
    n3, e3 = snapshot_graph()
    by_name3 = {n["name"]: n for n in n3}
    r3 = []

    mom3 = by_name3.get("Mother")
    lyon3 = by_name3.get("Lyon")
    dom3 = next((n for n in n3 if "Domain" in (n.get("lbl") or []) and n["name"] != "Career"), None)
    car3 = by_name3.get("Career")

    check(mom3 and "Person" in (mom3.get("lbl") or []), "TC-03.1 Mother is Person", f"node={mom3}", r3)
    check(lyon3 and "Place" in (lyon3.get("lbl") or []), "TC-03.2 Lyon is Place", f"node={lyon3}", r3)
    check(dom3 is not None, "TC-03.3 Dynamic non-Career Domain induced (e.g. Family)", f"induced_domain={dom3}", r3)
    mom_to_career = any(e["s"] in ("Mother", "Call", "Reunion", "Booking") and e["t"] == "Career" for e in e3)
    check(not mom_to_career and car3 is not None, "TC-03.4 Cross-domain isolation (Family not absorbed into Career)", f"Career_preserved={car3 is not None}, leaked_to_career={mom_to_career}", r3)

    report.append("## 3. TC-03 Underlying Data & Checks\n")
    for lbl, ok, det in r3:
        report.append(f"- [{'PASS' if ok else 'FAIL'}] **{lbl}** — `{det}`")
    report.append("\n```json\n" + json.dumps({"nodes": n3, "edges": e3}, indent=2, ensure_ascii=False) + "\n```\n")

    all_checks = r1 + r2 + r3
    passed = sum(1 for _, ok, _ in all_checks if ok)
    report.insert(1, f"**Summary: {passed}/{len(all_checks)} underlying database assertions passed.**\n")

    out_path = Path("qa_evidence_report.md")
    out_path.write_text("\n".join(report), encoding="utf-8")
    print(f"\n✅ QA Evidence Report saved to {out_path.resolve()} ({passed}/{len(all_checks)} passed)")
    for lbl, ok, det in all_checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {lbl}: {det}")


if __name__ == "__main__":
    main()
