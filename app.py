from __future__ import annotations
import hashlib, importlib, inspect, json, os, re, subprocess, time
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components
import atomic_engine
import graph_view

st.set_page_config(page_title="Preparation Agent — Context Memory Lab", layout="wide")
DB_PATH = "./graph.rl"
LOG_PATH = Path("./memory_events.jsonl")
PROPOSALS_PATH = Path("./type_proposals.jsonl")
TAXONOMY_PATH = Path("./taxonomy_approved.json")
COMMIT_RULES_VERSION = "commit-r1"  # bump when the commit logic (_commit_extraction) changes
CSS_PATH = Path(__file__).with_name("styles.css")  # next to this file, whatever the working directory
os.environ["PATH"] = f"{Path.home() / '.local/bin'}:{os.environ.get('PATH', '')}"

if CSS_PATH.exists():
    st.markdown(f"<style>{CSS_PATH.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)
else:
    st.warning(f"styles.css not found next to {Path(__file__).name}: the page is shown unstyled.")


def _cypher(q: str, p: dict | None = None) -> str:
    """Write the values into the statement (this relate build has no parameter flag).
    One pass over the $names: a value is never scanned again, and $s can never clobber $sal."""
    if not p:
        return q

    def lit(v):
        if v is None:
            return "null"
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return str(v)
        return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"

    return re.sub(r"\$(\w+)", lambda m: lit(p[m.group(1)]) if m.group(1) in p else m.group(0), q)


def db_query(q: str, p: dict | None = None) -> list[dict]:
    r = subprocess.run(["./relate", "query", "--database", DB_PATH, "--format", "json", _cypher(q, p)], capture_output=True, text=True)
    st.session_state["db_last_error"] = "" if r.returncode == 0 else (r.stderr or r.stdout or "relate failed").strip()[:300]
    if r.returncode != 0 or not r.stdout.strip():
        return []
    try:
        d = json.loads(r.stdout)
        return d if isinstance(d, list) else next((d[k] for k in ("rows", "results", "data") if isinstance(d.get(k), list)), [])
    except Exception:
        return []


def db_exec(q: str, p: dict | None = None) -> tuple[bool, str]:
    r = subprocess.run(["./relate", "query", "--database", DB_PATH, _cypher(q, p)], capture_output=True, text=True)
    out = (r.stderr or r.stdout or "").strip()
    low = out.lower()
    has_err = (r.returncode != 0) or ("syntax error" in low) or ("error:" in low) or ("failed" in low)
    return (not has_err), out


LEGACY_LABELS = {"User", "Entity", "Person", "Organization", "Place", "Event", "Domain", "Concept", "Project", "Role", "Mention", "Communication", "Meeting", "Workshop"}  # only used if the taxonomy file is missing
_TAX_CACHE: dict = {"mtime": None, "tax": {}}


def _taxonomy() -> dict:
    """taxonomy_approved.json, re-read when the file changes; {} if it is missing or unreadable."""
    try:
        mt = TAXONOMY_PATH.stat().st_mtime
        if _TAX_CACHE["mtime"] != mt:
            _TAX_CACHE.update(tax=json.loads(TAXONOMY_PATH.read_text(encoding="utf-8")), mtime=mt)
        return _TAX_CACHE["tax"]
    except Exception:
        return {}


def _taxonomy_version() -> str:
    return str(_taxonomy().get("version") or "no-taxonomy")


# An event counts as current only if BOTH the taxonomy and the commit rules are unchanged since it was processed.
SCHEMA_VERSION = f"{_taxonomy_version()} | {COMMIT_RULES_VERSION}"


def _tax_name_index() -> dict:
    tax, idx = _taxonomy(), {}
    for coll in (tax.get("dimensions"), tax.get("types"), tax.get("annotation_dimensions"), tax.get("reserved_subjects")):
        for name, spec in (coll or {}).items():
            idx[name.lower()] = name
            for alias in spec.get("aliases", []):
                idx[str(alias).lower()] = name
    return idx


def _ancestry(label: str) -> list[str]:
    types, out, cur = _taxonomy().get("types", {}), [], label
    while cur and cur not in out:
        out.append(cur)
        cur = (types.get(cur) or {}).get("parent")
    return out


def _type_status(name: str) -> str:
    """approved or draft. draft_grouping entries stay draft until the JSON says status: approved."""
    spec = _taxonomy().get("types", {}).get(name) or {}
    return spec.get("status") or ("draft" if spec.get("origin") == "draft_grouping" else "approved")


def _resolve_label(raw_type, name: str) -> dict:
    """Map the engine's type onto a label the graph may hold -> {label, extra, proposed}.
    Never raises; anything that cannot be placed becomes Mention, and unknown names become proposals."""
    out = {"label": "Mention", "extra": {}, "proposed": None}
    raw = re.sub(r"[^0-9A-Za-z_]", "", str(raw_type or ""))
    if not raw or raw.lower() in ("unknown", "unclassified", "mention", "none", "null"):
        return out
    if raw == "User":
        out["label"] = "User"
        return out
    tax = _taxonomy()
    if not tax:
        if raw in LEGACY_LABELS:
            out["label"] = raw
        else:
            out["proposed"] = raw
        return out
    types, dims = tax.get("types", {}), tax.get("dimensions", {})
    canon = _tax_name_index().get(raw.lower())
    reserved = tax.get("reserved_subjects") or {}
    if canon in reserved:
        canon = reserved[canon].get("instance_of") or canon
    if canon in (tax.get("annotation_dimensions") or {}):
        out["extra"]["_dimension_hint"] = canon  # Attribute / Role / Domain are annotations, never node types
        return out
    if canon in dims:
        out["label"] = canon
        return out
    if canon in types:
        spec = types[canon]
        if spec.get("abstract") or _type_status(canon) == "draft":
            base = canon  # store under the nearest approved concrete ancestor, remember the engine's reading
            while base in types and (types[base].get("abstract") or _type_status(base) == "draft"):
                base = types[base].get("parent")
            out["label"] = base if (base in types or base in dims) else "Mention"
            out["extra"]["_group" if spec.get("abstract") else "_draft_type"] = canon
            return out
        out["label"] = canon
        return out
    out["proposed"] = raw
    return out


def _compatible(existing_label: str, new_label: str) -> bool:
    """Same node? Same label, Mention with anything, or one label above the other in the taxonomy."""
    if existing_label == new_label or "Mention" in (existing_label, new_label):
        return True
    return existing_label in _ancestry(new_label) or new_label in _ancestry(existing_label)


def _is_upgrade(existing_label: str, new_label: str) -> bool:
    """True if new_label is strictly more specific. Upgrade only, never downgrade."""
    if existing_label == new_label:
        return False
    if existing_label == "Mention":
        return new_label != "Mention"
    return existing_label in _ancestry(new_label)


def _canonical_relation(rel: str) -> str:
    """The taxonomy's own spelling of a relation name (case and underscores ignored); unknown names unchanged."""
    key = rel.replace("_", "").lower()
    return next((r for r in (_taxonomy().get("relations") or {}) if r.replace("_", "").lower() == key), rel)


def _record_proposals(proposals: list[dict], source_text: str):
    if not proposals:
        return
    existing = []
    if PROPOSALS_PATH.exists():
        for ln in PROPOSALS_PATH.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                try:
                    existing.append(json.loads(ln))
                except Exception:
                    pass
    seen = {p.get("proposed_type") for p in existing if p.get("proposed_type")}
    for p in proposals:
        pt = p.get("proposed_type") or p.get("name")
        if pt and pt not in seen:
            seen.add(pt)
            existing.append({
                "proposed_type": pt,
                "parent_dimension": p.get("parent_dimension", "Entity"),
                "definition": p.get("definition", ""),
                "reason": p.get("reason", ""),
                "evidence": p.get("evidence") or source_text,
                "status": "pending",
                "ts": time.time(),
            })
    PROPOSALS_PATH.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in existing) + "\n", encoding="utf-8")


def _event_id(text: str, source_mode: str) -> str:
    norm = re.sub(r"\s+", " ", (text or "").strip())
    return hashlib.sha256(f"{source_mode}::{norm}".encode("utf-8")).hexdigest()[:16]


def _load_memory_events() -> list[dict]:
    events = {}
    if LOG_PATH.exists():
        for line in LOG_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                eid = rec.get("id") or rec.get("event_id")
                txt = rec.get("text")
                if eid and txt:
                    events[eid] = {
                        "id": eid,
                        "text": txt,
                        "source": rec.get("source") or rec.get("source_type") or "Text Input",
                        "schema_ver": rec.get("schema_ver") or "",
                        "ts": rec.get("ts") or 0,
                    }
            except Exception:
                pass
    doc_rows = db_query("MATCH (d:Document) RETURN d.id AS id, d.text AS text, d.source AS source, d.schema_ver AS schema_ver, d.ts AS ts")
    for r in doc_rows:
        eid = r.get("id")
        txt = r.get("text")
        if eid and txt and eid not in events:
            events[eid] = {
                "id": eid,
                "text": txt,
                "source": r.get("source") or "Text Input",
                "schema_ver": r.get("schema_ver") or "",
                "ts": r.get("ts") or 0,
            }
    return sorted(events.values(), key=lambda x: x.get("ts", 0))


def _persist_memory_event(rec: dict):
    all_ev = {e["id"]: e for e in _load_memory_events()}
    all_ev[rec["id"]] = rec
    ordered = sorted(all_ev.values(), key=lambda x: x.get("ts", 0))
    LOG_PATH.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in ordered) + "\n", encoding="utf-8")
    db_exec(
        "MERGE (d:Document {id:$id}) SET d.text=$text, d.source=$src, d.schema_ver=$sv, d.ts=$ts",
        {"id": rec["id"], "text": rec["text"], "src": rec["source"], "sv": rec["schema_ver"], "ts": rec["ts"]},
    )


@st.cache_resource
def get_asr():
    from faster_whisper import WhisperModel
    return WhisperModel("large-v3-turbo", device="cpu", compute_type="int8")


def transcribe(wav: bytes, lang: str) -> str:
    import io, wave, numpy as np
    with wave.open(io.BytesIO(wav), "rb") as wf:
        sr, ch, raw = wf.getframerate(), wf.getnchannels(), wf.readframes(wf.getnframes())
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1)
    if sr != 16000:
        arr = np.interp(np.linspace(0, len(arr) - 1, int(len(arr) * 16000 / sr)), np.arange(len(arr)), arr).astype(np.float32)
    segs, _ = get_asr().transcribe(arr, language=None if lang == "auto" else lang, initial_prompt="中英法混说：Paris, APEC, rendez-vous, Camille Levy, interview, ticket, train.")
    return "".join(s.text for s in segs).strip()


def _get_existing_nodes() -> list[dict]:
    rows = db_query(
        "MATCH (n) WHERE NOT n:Document AND NOT n:SchemaVersion "
        "RETURN labels(n) AS lbl, n.name AS name, n.salience AS salience, "
        "n.layer AS layer, n.conf AS conf, n.props AS props, n.instances AS inst"
    )
    return [r for r in rows if r.get("name")]


def _get_engine_cfg() -> tuple[str, str, str]:
    sel_opt = st.session_state.get("unified_model_select", "")
    if sel_opt.startswith("Gemini"):
        return "gemini", st.session_state.get("gemini_key_applied", os.environ.get("GEMINI_API_KEY", "")), ""
    if sel_opt.startswith("OpenAI"):
        return "openai", st.session_state.get("openai_key_applied", os.environ.get("OPENAI_API_KEY", "")), ""
    ollama_m = sel_opt.split("·", 1)[1].split("(")[0].strip() if "·" in sel_opt else ""
    return "ollama", "", ollama_m


def _call_extractor(text: str, existing: list[dict], source_type: str, provider: str, api_key: str, ollama_m: str) -> dict:
    fn = atomic_engine.extract_atomic_graph
    sig = inspect.signature(fn)
    kw = {
        "text": text,
        "existing_nodes": existing,
        "source_type": source_type,
        "provider": provider,
        "api_key": api_key,
        "ollama_model": ollama_m,
        "model_name": ollama_m,
    }
    if "tax" in sig.parameters and hasattr(atomic_engine, "load_taxonomy"):
        kw["tax"] = atomic_engine.load_taxonomy(str(TAXONOMY_PATH))
    filtered = {k: v for k, v in kw.items() if k in sig.parameters}
    return fn(**filtered)


def _commit_extraction(text: str, ext: dict, existing: list[dict], event_id: str, read_error: str = "") -> tuple[int, list[str], list[str], list[str], list[str]]:
    errors: list[str] = []
    if read_error:
        errors.append(f"Could not read the existing graph ({read_error}); the event stays pending")
    if ext.get("error"):
        errors.append(f"Extraction: {ext['error']}")
    _record_proposals(ext.get("type_proposals", []), text)

    existing_labels: dict[str, list[str]] = {}
    for row in existing:
        nm, lr = row.get("name"), row.get("lbl")
        lab = lr[0] if isinstance(lr, list) and lr else (lr or "Mention")
        if nm and lab not in existing_labels.setdefault(nm, []):
            existing_labels[nm].append(lab)
    if "Me" not in existing_labels:  # the speaker: engines refer to it in edges but no longer emit it as a node
        ok, msg = db_exec("MERGE (x:User {name:'Me'}) SET x.layer='User', x.salience='primary', x.conf=1.0")
        if ok:
            existing_labels["Me"] = ["User"]
        else:
            errors.append(f"Node Me: {msg}")

    labels_by_name: dict[str, set] = {}  # every label used for a name in THIS input
    matched_atoms, created_atoms = [], []
    for n in ext.get("nodes", []):
        nm = n["name"]
        res = _resolve_label(n.get("ontology_type") or n.get("type"), nm)
        if res["proposed"]:
            _record_proposals([{
                "proposed_type": res["proposed"],
                "parent_dimension": n.get("semantic_layer") or n.get("layer") or "Entity",
                "reason": f"Unregistered type on '{nm}'",
                "evidence": n.get("evidence") or "",
            }], text)
        new_lbl = res["label"]
        cands = existing_labels.get(nm, [])
        match = next((c for c in cands if _compatible(c, new_lbl)), None)  # same name, different kind = different node
        lbl = match or new_lbl
        extra = dict(res["extra"])
        if match and _is_upgrade(match, new_lbl):
            ok, _msg = db_exec(f"MATCH (x:{match} {{name:$nm}}) REMOVE x:{match} SET x:{new_lbl}", {"nm": nm})
            if ok and db_query(f"MATCH (x:{new_lbl} {{name:$nm}}) RETURN x.name AS name", {"nm": nm}):
                existing_labels[nm] = [new_lbl if c == match else c for c in cands]
                lbl = new_lbl
            else:  # the database cannot relabel: keep the old label, remember the better reading
                extra["resolved_type"] = new_lbl
        labels_by_name.setdefault(nm, set()).add(lbl)
        if lbl not in existing_labels.setdefault(nm, []):
            existing_labels[nm].append(lbl)

        sal = n.get("salience", "secondary")
        layer = n.get("semantic_layer") or n.get("layer") or n.get("dimension") or ("User" if nm == "Me" else "Entity")
        conf = float(n.get("confidence", 0.9))
        attrs = dict(n.get("properties") or n.get("attributes") or {})
        attrs.update(extra)
        props_str = json.dumps(attrs, ensure_ascii=False)
        inst_note = n.get("instance_note") or n.get("evidence") or text

        if match or n.get("reused"):
            if nm not in matched_atoms:
                matched_atoms.append(nm)
        elif nm not in created_atoms:
            created_atoms.append(nm)

        bits = []  # provenance: what the engine quoted, explicit or inferred, other readings
        if n.get("evidence"):
            bits.append(f"“{n['evidence']}”")
        if n.get("inference"):
            bits.append(str(n["inference"]) + ("" if n.get("grounded", True) else ", quote not found in input"))
        if n.get("alt_types"):
            bits.append("alt: " + "/".join(n["alt_types"]))
        if n.get("raw_type") and str(n["raw_type"]) != str(n.get("type") or ""):
            bits.append(f"model said: {n['raw_type']}")
        tag = f"[{event_id}]"
        det = f"• {inst_note} {tag}" + (("\n   ↳ " + " · ".join(bits)) if bits else "") + "\n"

        steps = [
            db_exec(f"MERGE (x:{lbl} {{name:$nm}})", {"nm": nm}),
            db_exec(
                f"MATCH (x:{lbl} {{name:$nm}}) SET x.salience=$sal, x.layer=$layer, x.conf=$conf, x.props=$props",
                {"nm": nm, "sal": sal, "layer": layer, "conf": conf, "props": props_str},
            ),
            db_exec(
                f"MATCH (x:{lbl} {{name:$nm}}) WHERE NOT coalesce(x.instances,'') CONTAINS $tag "
                f"SET x.instances = coalesce(x.instances,'') + $det",
                {"nm": nm, "tag": tag, "det": det},
            ),
        ]
        for ok, msg in steps:
            if not ok:
                errors.append(f"Node {nm}: {msg}")

    def endpoint(name: str) -> tuple[str, str]:
        labs = labels_by_name.get(name) or set(existing_labels.get(name, []))
        if not labs:
            return "", f"endpoint '{name}' not found"
        if len(labs) > 1:
            return "", f"endpoint '{name}' is ambiguous ({sorted(labs)})"
        return next(iter(labs)), ""

    committed_edges = []
    for e in ext.get("edges", []):
        s, d = e["source"], e["target"]
        rel = _canonical_relation(re.sub(r"[^0-9A-Za-z_]", "", str(e.get("relation") or "related_to")) or "related_to")
        st_l, why_s = endpoint(s)
        dt_l, why_d = endpoint(d)
        if not (st_l and dt_l):
            errors.append(f"{s}-[:{rel}]->{d}: {why_s or why_d}, edge skipped")
            continue
        if not db_query(f"MATCH (a:{st_l} {{name:$s}}), (b:{dt_l} {{name:$d}}) RETURN a.name AS a", {"s": s, "d": d}):
            errors.append(f"{s}-[:{rel}]->{d}: an endpoint is not in the graph, edge skipped")
            continue
        exists = db_query(
            f"MATCH (a:{st_l} {{name:$s}})-[r:{rel}]->(b:{dt_l} {{name:$d}}) RETURN type(r) AS rel_type",
            {"s": s, "d": d},
        )
        if exists:
            ok, msg = True, ""
        else:
            ok, msg = db_exec(
                f"MATCH (a:{st_l} {{name:$s}}), (b:{dt_l} {{name:$d}}) CREATE (a)-[r:{rel}]->(b) RETURN type(r)",
                {"s": s, "d": d},
            )
            if not ok:
                ok, msg = db_exec(
                    f"MATCH (a), (b) WHERE a.name = $s AND b.name = $d CREATE (a)-[r:{rel}]->(b) RETURN type(r)",
                    {"s": s, "d": d},
                )
        if ok:
            committed_edges.append(f"({s}:{st_l})-[:{rel}]->({d}:{dt_l})")
        else:
            errors.append(f"{s}-[:{rel}]->{d}: {msg}")

    return len(committed_edges), matched_atoms, created_atoms, committed_edges, errors


def save_atomic(text: str, source_mode: str = "Text Input", force_reindex: bool = False) -> dict:
    importlib.reload(atomic_engine)
    clean_text = (text or "").strip()
    eid = _event_id(clean_text, source_mode)
    existing_events = {e["id"]: e for e in _load_memory_events()}
    existing = _get_existing_nodes()
    read_err = st.session_state.get("db_last_error", "")  # set by that very query

    if not force_reindex and eid in existing_events and existing_events[eid].get("schema_ver") == SCHEMA_VERSION:
        return {
            "mode": source_mode,
            "input": clean_text,
            "existing_count": len(existing),
            "matched": [f"Cached [{eid}]"],
            "created": [],
            "reasoning": f"Incremental Event Cache Hit [{eid}] — already indexed under {SCHEMA_VERSION}.",
            "edges_log": [],
            "count": 0,
            "raw_recs": {"cached": True, "event_id": eid, "schema_version": SCHEMA_VERSION},
        }

    provider, api_key, ollama_m = _get_engine_cfg()
    ext = _call_extractor(clean_text, existing, source_mode, provider, api_key, ollama_m)
    cnt, matched, created, edges_log, errors = _commit_extraction(clean_text, ext, existing, eid, read_err)

    rec = {
        "id": eid,
        "text": clean_text,
        "source": source_mode,
        "schema_ver": SCHEMA_VERSION if (not ext.get("error") and not errors) else "pending",
        "ts": existing_events.get(eid, {}).get("ts") or time.time(),
    }
    _persist_memory_event(rec)

    reasoning = ext.get("reasoning", "AI Native atomic cross-linking")
    if errors:
        reasoning += f" | ⚠️ {errors}"
    return {
        "mode": source_mode,
        "input": clean_text,
        "existing_count": len(existing),
        "matched": matched,
        "created": created,
        "reasoning": reasoning,
        "edges_log": edges_log,
        "count": cnt,
        "raw_recs": ext.get("raw", {}),
    }


def _engine_unavailable() -> str:
    provider, api_key, _ = _get_engine_cfg()
    if provider == "ollama" and not atomic_engine.list_ollama_models():
        return "Ollama is offline"
    if provider in ("gemini", "openai") and not api_key:
        return f"no {provider} API key"
    return ""


def migrate_stale_events(full_rebuild: bool = False) -> tuple[int, int]:
    importlib.reload(atomic_engine)
    events = _load_memory_events()
    if not events:
        return 0, 0
    reason = _engine_unavailable()
    if reason:  # without an engine a rebuild would delete the graph and rebuild nothing
        st.warning(f"Migration skipped: {reason}. The graph was not touched.")
        return 0, 0
    if full_rebuild:
        db_exec("MATCH (n) WHERE NOT n:Document DETACH DELETE n;")
        for ev in events:
            ev["schema_ver"] = "pending"
            _persist_memory_event(ev)

    stale = [e for e in events if full_rebuild or e.get("schema_ver") != SCHEMA_VERSION]
    skipped = len(events) - len(stale)
    if not stale:
        return 0, skipped

    provider, api_key, ollama_m = _get_engine_cfg()
    migrated = 0
    for ev in stale:
        existing = _get_existing_nodes()
        read_err = st.session_state.get("db_last_error", "")
        ext = _call_extractor(ev["text"], existing, ev.get("source", "Text Input"), provider, api_key, ollama_m)
        _, _, _, _, errors = _commit_extraction(ev["text"], ext, existing, ev["id"], read_err)
        if not ext.get("error") and not errors:
            ev["schema_ver"] = SCHEMA_VERSION
            _persist_memory_event(ev)
            migrated += 1
    return migrated, skipped


def import_ics(f) -> dict:
    raw = f.getvalue().decode("utf-8", errors="ignore")
    unfolded = re.sub(r"\r?\n[ \t]", "", raw)
    evs, cur = [], {}
    for line in unfolded.splitlines():
        line = line.strip()
        if line == "BEGIN:VEVENT":
            cur = {}
        elif line.startswith("SUMMARY"):
            cur["s"] = line.split(":", 1)[1].strip()
        elif line.startswith("DTSTART"):
            cur["t"] = line.split(":", 1)[1].strip()[:13]
        elif line.startswith("LOCATION"):
            cur["l"] = line.split(":", 1)[1].strip().replace("\\,", ",")
        elif line == "END:VEVENT" and cur.get("s"):
            evs.append(cur)
            cur = {}
    items = [f"Calendar event: {e['s']} | {e.get('t','')} | {e.get('l','')}" for e in evs[:15]]
    cnt, all_matched, all_created, all_edges, all_recs = 0, [], [], [], []
    bar = st.progress(0, text="AI analyzing...")
    for idx, item_txt in enumerate(items):
        tr = save_atomic(item_txt, source_mode="Calendar (.ics)")
        cnt += tr.get("count", 0)
        all_matched.extend([x for x in tr.get("matched", []) if x not in all_matched])
        all_created.extend([x for x in tr.get("created", []) if x not in all_created])
        all_edges.extend(tr.get("edges_log", []))
        all_recs.append(tr.get("raw_recs", {}))
        bar.progress(min(1.0, (idx + 1) / max(1, len(items))))
    bar.empty()
    return {
        "mode": "Calendar (.ics) Batch Import",
        "input": f"Archive: {f.name} ({len(items)}/{len(evs)} events analyzed)",
        "existing_count": len(all_matched),
        "matched": all_matched,
        "created": all_created,
        "reasoning": "AI dynamically abstracted single-word atomic concepts & cross-links across calendar batch.",
        "edges_log": all_edges,
        "count": cnt,
        "raw_recs": all_recs,
    }


def render_decision_pipeline(tr: dict):
    st.markdown("#### ⚙️ Agent Decision Pipeline (Live Execution Trace)")
    matched_html = "".join(f"<span class='pipe-badge'>♻️ {m}</span>" for m in tr.get("matched", [])) or "None (cold start)"
    created_html = "".join(f"<span class='pipe-badge'>✨ {c}</span>" for c in tr.get("created", [])) or "None"
    edges_html = "".join(f"<span class='pipe-badge'>{e}</span>" for e in tr.get("edges_log", [])[:6]) or "0 edges committed"
    st.markdown(
        f"<div class='pipe-grid'>"
        f"<div class='pipe-card' style='background:#1e293b'><div class='pipe-title'>1. Capture & Input ({tr.get('mode','Text')})</div>{tr.get('input','')}</div>"
        f"<div class='pipe-card' style='background:#0f172a'><div class='pipe-title'>2. Memory Lookup & Entity Resolution</div>Scanned <b>{tr.get('existing_count',0)}</b> existing atoms<br>Reused: {matched_html}<br>New: {created_html}</div>"
        f"<div class='pipe-card' style='background:#1e1b4b'><div class='pipe-title'>3. Ontology Decision & Reasoning</div>{tr.get('reasoning','')}</div>"
        f"<div class='pipe-card' style='background:#064e3b'><div class='pipe-title'>4. Cypher Graph Commit ({tr.get('count',0)} links)</div>{edges_html}</div>"
        f"</div>",
        unsafe_allow_html=True,
    )
    with st.expander("🔍 Inspect Raw AI Decision JSON & Executed Cypher Trace", expanded=False):
        st.json(tr.get("raw_recs", []))


def main():
    importlib.reload(atomic_engine)
    importlib.reload(graph_view)
    st.session_state.setdefault("uk", 0)
    st.session_state.setdefault("show_imp", False)

    if st.session_state.get("auto_migrated_ver") != SCHEMA_VERSION:
        st.session_state["auto_migrated_ver"] = SCHEMA_VERSION
        all_logged = _load_memory_events()
        stale_logged = [e for e in all_logged if e.get("schema_ver") != SCHEMA_VERSION]
        if stale_logged:
            with st.spinner(f"Incremental Schema Migration ({SCHEMA_VERSION}): updating {len(stale_logged)} stale event(s)..."):
                migrate_stale_events(full_rebuild=False)  # incremental: re-commit stale events, delete nothing

    ollama_models = atomic_engine.list_ollama_models()
    model_options = [f"Ollama · {m} (Local Free)" for m in ollama_models] if ollama_models else ["Ollama · Local (Offline)"]
    model_options += ["Gemini · gemini-2.5-flash (Cloud)", "OpenAI · gpt-4o-mini (Cloud)"]

    c1, c2, c3, c4, c5 = st.columns([2.2, 1.5, 0.9, 0.8, 0.9], vertical_alignment="center")
    c1.markdown("### Preparation Agent — Context Memory Lab")
    c1.caption("Single-Word Atomic Concepts • Multi-Directional Cross-Links • Click Any Node for Full Instances")
    selected_model = c2.selectbox("Engine", model_options, key="unified_model_select", label_visibility="collapsed")
    if c3.button("🔌 Import Sources", use_container_width=True):
        st.session_state["show_imp"] = not st.session_state.get("show_imp", False)
        st.rerun()
    if c4.button("🔄 Rebuild", use_container_width=True, help="Rebuild graph from immutable raw event log under current schema"):
        with st.spinner("Rebuilding graph from saved raw event log..."):
            migrate_stale_events(full_rebuild=True)
        st.rerun()
    if c5.button("🗑️ Reset Memory", use_container_width=True):
        db_exec("MATCH (n) DETACH DELETE n;")
        if LOG_PATH.exists():
            LOG_PATH.unlink()
        st.session_state.pop("tr", None)
        st.rerun()

    logged_events = _load_memory_events()
    if selected_model.startswith("Ollama"):
        if ollama_models:
            active_m = selected_model.split("·", 1)[1].split("(")[0].strip()
            st.caption(f"🟢 **Ollama Online** (`{active_m}` · Local Free)  |  Schema `{SCHEMA_VERSION}` · Event Log: **{len(logged_events)}** saved")
        else:
            st.caption("🔴 **Ollama Offline** — start Ollama locally (`ollama serve`) or switch to Gemini / OpenAI")
    elif selected_model.startswith("Gemini"):
        applied_g = st.session_state.get("gemini_key_applied", os.environ.get("GEMINI_API_KEY", ""))
        st.caption(f"🟢 **Gemini Cloud Ready** (`gemini-2.5-flash` · API Key Applied)" if applied_g else "🟡 **Gemini Selected** — paste your Gemini API Key below and click **Apply Key**")
        gk1, gk2, gk3 = st.columns([4.0, 0.8, 0.8], vertical_alignment="center")
        g_in = gk1.text_input("Gemini API Key", value=applied_g, type="password", placeholder="Paste AIza... Gemini API Key", label_visibility="collapsed", key="gemini_key_input")
        if gk2.button("Apply Key", key="apply_gemini_btn", type="primary", use_container_width=True):
            st.session_state["gemini_key_applied"] = g_in.strip()
            os.environ["GEMINI_API_KEY"] = g_in.strip()
            st.rerun()
        if gk3.button("Clear", key="clear_gemini_btn", use_container_width=True):
            st.session_state["gemini_key_applied"] = ""
            os.environ.pop("GEMINI_API_KEY", None)
            st.rerun()
    elif selected_model.startswith("OpenAI"):
        applied_o = st.session_state.get("openai_key_applied", os.environ.get("OPENAI_API_KEY", ""))
        st.caption(f"🟢 **OpenAI Cloud Ready** (`gpt-4o-mini` · API Key Applied)" if applied_o else "🟡 **OpenAI Selected** — paste your OpenAI API Key below and click **Apply Key**")
        ok1, ok2, ok3 = st.columns([4.0, 0.8, 0.8], vertical_alignment="center")
        o_in = ok1.text_input("OpenAI API Key", value=applied_o, type="password", placeholder="Paste sk-... OpenAI API Key", label_visibility="collapsed", key="openai_key_input")
        if ok2.button("Apply Key", key="apply_openai_btn", type="primary", use_container_width=True):
            st.session_state["openai_key_applied"] = o_in.strip()
            os.environ["OPENAI_API_KEY"] = o_in.strip()
            st.rerun()
        if ok3.button("Clear", key="clear_openai_btn", use_container_width=True):
            st.session_state["openai_key_applied"] = ""
            os.environ.pop("OPENAI_API_KEY", None)
            st.rerun()

    if st.session_state.get("show_imp"):
        with st.container(border=True):
            ic1, ic2, ic3 = st.columns([4.0, 1.0, 0.4], vertical_alignment="center")
            f = ic1.file_uploader("Upload .ics", type=["ics"], key=f"u_{st.session_state['uk']}", label_visibility="collapsed")
            if ic2.button("Sync & Close", type="primary", disabled=(f is None), use_container_width=True):
                st.session_state["tr"] = import_ics(f)
                st.session_state["uk"] += 1
                st.session_state["show_imp"] = False
                st.rerun()
            if ic3.button("✕", use_container_width=True):
                st.session_state["show_imp"] = False
                st.rerun()

    with st.container(border=True):
        st.caption("🎙️ Multimodal Capture — Auto-Saves on Voice Stop, or Type & Click Save to Graph")
        a1, a2, a3 = st.columns([1.2, 1.4, 3.8], vertical_alignment="center")
        lc = a1.selectbox("Lang", ["Auto Detect", "Chinese (zh)", "French (fr)", "English (en)"], label_visibility="collapsed")
        code_l = "auto" if lc == "Auto Detect" else lc.split("(")[1].rstrip(")")
        aud = a2.audio_input("Mic", label_visibility="collapsed")
        with a3.form("f", clear_on_submit=True, border=False):
            i1, i2 = st.columns([4.5, 1.1], vertical_alignment="center")
            txt = i1.text_input("U", placeholder="Share a plan, trip, interview, or note to remember...", label_visibility="collapsed")
            sub = i2.form_submit_button("Save to Graph", type="primary", use_container_width=True)

    if aud and st.session_state.get("ah") != hash(aud.getvalue()):
        st.session_state["ah"] = hash(aud.getvalue())
        sp = transcribe(aud.getvalue(), code_l)
        if sp:
            st.session_state["tr"] = save_atomic(sp, source_mode=f"Voice ASR ({code_l})")
            st.rerun()
    if sub and txt.strip():
        st.session_state["tr"] = save_atomic(txt, source_mode="Text Input")
        st.rerun()

    if "tr" in st.session_state:
        render_decision_pipeline(st.session_state["tr"])
    else:
        st.info("💡 **Agent Decision Pipeline Ready**: Enter any text, speak via mic, or import an `.ics` file above to inspect how the agent resolves existing atoms, reasons about ontology types, and commits Cypher links.")

    ns = _get_existing_nodes()
    raw_es = db_query("MATCH (a)-[r]->(b) WHERE NOT a:Document AND NOT b:Document AND NOT a:SchemaVersion AND NOT b:SchemaVersion RETURN a.name AS s, type(r) AS rel, b.name AS t")
    es = [{"s": e["s"], "r": e.get("rel") or e.get("r") or "", "t": e["t"]} for e in raw_es if e.get("s") and e.get("t")]

    present_types = []
    for n in ns:
        lr = n.get("lbl")
        lbl = "User" if n.get("name") == "Me" else (lr[0] if isinstance(lr, list) and lr else (lr or "Mention"))
        if lbl not in present_types:
            present_types.append(lbl)
    if not present_types:
        present_types = ["User", "Domain", "Person", "Organization", "Place", "Event", "Role"]

    legend_pills = "".join(
        f"<span style='display:inline-flex;align-items:center;gap:5px;padding:3px 10px;border-radius:999px;"
        f"background:#f8fafc;border:1px solid #cbd5e1;font-size:12px;color:#0f172a;font-weight:600'>"
        f"<span style='width:9px;height:9px;border-radius:50%;background:{graph_view._color_for_type(t)};display:inline-block'></span>{t}</span>"
        for t in present_types
    )
    st.markdown(f"<div style='display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:4px 0 8px 0'><span style='font-size:12px;color:#64748b;font-weight:600'>Show All:</span>{legend_pills}</div>", unsafe_allow_html=True)

    components.html(graph_view.render_graph_html(ns, es), height=565)
    with st.expander("📋 Inspect Hierarchical Memory Table"):
        st.dataframe(es, use_container_width=True)


if __name__ == "__main__":
    main()
