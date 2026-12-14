#!/usr/bin/env python3
from __future__ import annotations
import json
import os
import re
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
os.chdir(BASE_DIR)
os.environ["PATH"] = f"{Path.home() / '.local/bin'}:{os.environ.get('PATH', '')}"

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


def _load_existing_nodes() -> list[dict]:
    rows = db_query(
        "MATCH (n) RETURN labels(n) AS lbl, n.name AS name, n.salience AS salience, "
        "n.layer AS layer, n.conf AS conf, n.props AS props, n.instances AS inst"
    )
    return [
        r for r in rows
        if r.get("name") and not any(x in (r.get("lbl") or []) for x in ("Document", "SchemaVersion"))
    ]


def capture_voice_memory(note: str, provider: str = "", api_key: str = "", ollama_model: str = "") -> dict:
    existing = _load_existing_nodes()
    ext = atomic_engine.extract_atomic_graph(
        note,
        existing,
        source_type="Siri / CLI Ingest",
        provider=provider or os.environ.get("LLM_PROVIDER", "ollama"),
        api_key=api_key,
        ollama_model=ollama_model,
    )

    lbl_map = {}
    for row in existing:
        nm = row.get("name")
        lr = row.get("lbl")
        if nm:
            lbl_map[nm] = lr[0] if isinstance(lr, list) and lr else (lr or "Entity")

    created_or_updated = []
    for n in ext.get("nodes", []):
        nm = n["name"]
        lbl = lbl_map.get(nm) or re.sub(r"[^0-9A-Za-z_]", "", str(n.get("ontology_type") or "Entity")) or "Entity"
        lbl_map[nm] = lbl
        sal = n.get("salience", "secondary")
        layer = n.get("semantic_layer", "Entity")
        conf = float(n.get("confidence", 0.95))
        attrs = n.get("properties") or n.get("attributes") or {}
        props_str = json.dumps(attrs, ensure_ascii=False)
        inst_note = n.get("instance_note") or note

        db_exec(f"MERGE (x:{lbl} {{name:$nm}})", {"nm": nm})
        db_exec(
            f"MATCH (x:{lbl} {{name:$nm}}) SET x.salience=$sal, x.layer=$layer, x.conf=$conf, x.props=$props",
            {"nm": nm, "sal": sal, "layer": layer, "conf": conf, "props": props_str},
        )
        if inst_note:
            db_exec(
                f"MATCH (x:{lbl} {{name:$nm}}) SET x.instances = coalesce(x.instances,'') + $det",
                {"nm": nm, "det": f"• {inst_note}\n"},
            )
        created_or_updated.append(f"{nm} ({lbl} · {layer} · {sal})")

    edge_count = 0
    for e in ext.get("edges", []):
        s, t = e["source"], e["target"]
        sl = lbl_map.get(s, "Entity")
        tl = lbl_map.get(t, "Entity")
        rel = re.sub(r"[^0-9A-Za-z_]", "", str(e.get("relation") or "Relates")) or "Relates"
        exists = db_query(
            f"MATCH (a:{sl} {{name:$s}})-[r:{rel}]->(b:{tl} {{name:$d}}) RETURN type(r) AS rel_type",
            {"s": s, "d": t},
        )
        if exists:
            ok = True
        else:
            ok, _ = db_exec(
                f"MATCH (a:{sl} {{name:$s}}), (b:{tl} {{name:$d}}) CREATE (a)-[r:{rel}]->(b) RETURN type(r)",
                {"s": s, "d": t},
            )
            if not ok:
                ok, _ = db_exec(
                    f"MATCH (a), (b) WHERE a.name = $s AND b.name = $d CREATE (a)-[r:{rel}]->(b) RETURN type(r)",
                    {"s": s, "d": t},
                )
        if ok:
            edge_count += 1

    return {
        "input": note,
        "provider": ext.get("provider", "ollama"),
        "nodes": created_or_updated,
        "edges_committed": edge_count,
        "reasoning": ext.get("reasoning", ""),
    }


def main():
    text = " ".join(sys.argv[1:]).strip() if len(sys.argv) > 1 else sys.stdin.read().strip()
    if not text:
        print("Usage: python3 siri_ingest.py \"<note or Siri dictation>\"", file=sys.stderr)
        sys.exit(1)
    res = capture_voice_memory(text)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
