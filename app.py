from __future__ import annotations
import importlib, json, os, re, subprocess
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components
import atomic_engine
import graph_view

st.set_page_config(page_title="Preparation Agent — Context Memory Lab", layout="wide")
DB_PATH = "./graph.rl"
os.environ["PATH"] = f"{Path.home() / '.local/bin'}:{os.environ.get('PATH', '')}"

PALETTE = {"User": "#ffffff", "Domain": "#38bdf8", "Concept": "#a7f3d0", "Location": "#fde68a", "Person": "#f472b6"}

st.markdown("""
<style>
.block-container { padding-top: 3.4rem !important; padding-bottom: 1.5rem; max-width: 100% !important; }
div[data-testid='stSelectbox'] > div > div, div[data-testid='stTextInput'] > div > div > input, div[data-testid='stFormSubmitButton'] > button, div[data-testid='stAudioInput'] > div { height: 44px !important; min-height: 44px !important; box-sizing: border-box !important; }
div[data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; gap: 0.6rem !important; }
div[data-testid="column"] { min-width: 160px !important; }
.pipe-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; margin: 10px 0 14px 0; }
.pipe-card { border-radius: 10px; padding: 12px 14px; color: #f8fafc; font-size: 12.5px; line-height: 1.5; border: 1px solid rgba(255,255,255,0.12); }
.pipe-title { font-weight: 700; font-size: 13px; margin-bottom: 5px; color: #ffffff; }
.pipe-badge { display: inline-block; padding: 2px 7px; margin: 2px 3px 2px 0; border-radius: 5px; background: rgba(255,255,255,0.14); font-family: monospace; font-size: 11px; }
div[data-testid="stForm"] { border: 1px solid #cbd5e1 !important; border-radius: 10px !important; padding: 1px !important; background: #ffffff !important; }
div[data-testid="stForm"] div[data-testid="stHorizontalBlock"] { display: flex !important; flex-wrap: nowrap !important; align-items: stretch !important; gap: 1px !important; width: 100% !important; margin: 0 !important; }
div[data-testid="stForm"] div[data-testid="stHorizontalBlock"] > div:first-child { flex: 1 1 auto !important; min-width: 0 !important; display: flex !important; align-items: center !important; }
div[data-testid="stForm"] div[data-testid="stHorizontalBlock"] > div:last-child { flex: 0 0 auto !important; width: auto !important; min-width: 0 !important; display: flex !important; align-items: stretch !important; }
div[data-testid="stForm"] div[data-testid="stTextInput"], div[data-testid="stForm"] div[data-testid="stTextInput"] > div, div[data-testid="stForm"] div[data-testid="stTextInput"] > div > div, div[data-testid="stForm"] input { border: none !important; box-shadow: none !important; background: transparent !important; height: 100% !important; min-height: 34px !important; }
div[data-testid="stForm"] div[data-testid="stFormSubmitButton"] { display: flex !important; align-items: stretch !important; width: auto !important; }
div[data-testid="stForm"] div[data-testid="stFormSubmitButton"] > button { height: auto !important; min-height: 34px !important; border-radius: 8px !important; padding: 0 16px !important; margin: 0 !important; white-space: nowrap !important; font-weight: 600 !important; }
div[data-testid="stForm"] * { margin-top: 0 !important; margin-bottom: 0 !important; }
div[data-testid="stForm"] div[data-testid="column"], div[data-testid="stForm"] div[data-testid="stVerticalBlock"] { padding: 0 !important; gap: 0 !important; }
</style>
""", unsafe_allow_html=True)


def _cypher(q: str, p: dict | None = None) -> str:
    for k, v in (p or {}).items():
        q = q.replace(f"${k}", "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'")
    return q

def db_query(q: str, p: dict | None = None) -> list[dict]:
    r = subprocess.run(["./relate", "query", "--database", DB_PATH, "--format", "json", _cypher(q, p)], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        return []
    try:
        d = json.loads(r.stdout)
        return d if isinstance(d, list) else next((d[k] for k in ("rows", "results", "data") if isinstance(d.get(k), list)), [])
    except Exception:
        return []

def db_exec(q: str, p: dict | None = None):
    subprocess.run(["./relate", "query", "--database", DB_PATH, _cypher(q, p)], capture_output=True, text=True)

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

def _commit_records(recs: list[dict], existing_set: set[str]) -> tuple[int, list[str], list[str], list[str]]:
    cnt = 0
    matched_atoms, created_atoms, committed_edges = [], [], []
    for rec in recs:
        det = rec.get("detail", "")
        for lk in rec.get("links", []):
            s, d = lk["src"], lk["dst"]
            st_l = lk.get("src_type", "Concept").capitalize()
            dt_l = lk.get("dst_type", "Concept").capitalize()
            if st_l not in PALETTE:
                st_l = "Concept"
            if dt_l not in PALETTE:
                dt_l = "Concept"
            rel = lk.get("rel", "Relates")
            for atom in (s, d):
                if atom in existing_set:
                    if atom not in matched_atoms:
                        matched_atoms.append(atom)
                else:
                    existing_set.add(atom)
                    if atom not in created_atoms:
                        created_atoms.append(atom)
            db_exec(f"MERGE (a:{st_l} {{name:$s}})", {"s": s})
            db_exec(f"MERGE (b:{dt_l} {{name:$d}})", {"d": d})
            if det:
                db_exec(f"MATCH (b:{dt_l} {{name:$d}}) SET b.instances = coalesce(b.instances,'') + $det", {"d": d, "det": f"• {det}\n"})
            db_exec(f"MATCH (a:{st_l} {{name:$s}}), (b:{dt_l} {{name:$d}}) MERGE (a)-[:{rel}]->(b)", {"s": s, "d": d})
            committed_edges.append(f"({s}:{st_l})-[:{rel}]->({d}:{dt_l})")
            cnt += 1
    return cnt, matched_atoms, created_atoms, committed_edges

def save_atomic(text: str, source_mode: str = "Text Input") -> dict:
    importlib.reload(atomic_engine)
    existing = [r.get("name") for r in db_query("MATCH (n) WHERE NOT n:Document AND NOT n:SchemaVersion RETURN DISTINCT n.name AS name") if r.get("name")]
    existing_set = set(existing)
    recs = atomic_engine.ai_extract_atoms([text], existing)
    cnt, matched, created, edges_log = _commit_records(recs, existing_set)
    reasoning = recs[0].get("reasoning", "AI Native atomic cross-linking") if recs else "No valid atomic triple extracted (check Ollama / JSON output)"
    return {
        "mode": source_mode,
        "input": text,
        "existing_count": len(existing),
        "matched": matched,
        "created": created,
        "reasoning": reasoning,
        "edges_log": edges_log,
        "count": cnt,
        "raw_recs": recs,
    }

def import_ics(f) -> dict:
    importlib.reload(atomic_engine)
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
    items = [f"{e['s']} | {e.get('t','')} | {e.get('l','')}" for e in evs[:15]]
    cnt, all_matched, all_created, all_edges, all_recs = 0, [], [], [], []
    bar = st.progress(0, text="AI analyzing...")
    for i in range(0, len(items), 5):
        existing = [r.get("name") for r in db_query("MATCH (n) WHERE NOT n:Document AND NOT n:SchemaVersion RETURN DISTINCT n.name AS name") if r.get("name")]
        recs = atomic_engine.ai_extract_atoms(items[i:i+5], existing)
        c, m, cr, el = _commit_records(recs, set(existing))
        cnt += c
        all_matched.extend([x for x in m if x not in all_matched])
        all_created.extend([x for x in cr if x not in all_created])
        all_edges.extend(el)
        all_recs.extend(recs)
        bar.progress(min(1.0, (i + 5) / max(1, len(items))))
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
    matched_html = "".join(f"<span class='pipe-badge'>♻️ {m}</span>" for m in tr.get("matched", [])) or "<span style='color:#94a3b8;'>None (cold start)</span>"
    created_html = "".join(f"<span class='pipe-badge'>✨ {c}</span>" for c in tr.get("created", [])) or "<span style='color:#94a3b8;'>None</span>"
    edges_html = "".join(f"<div style='font-family:monospace;font-size:11px;margin-top:2px;'>{e}</div>" for e in tr.get("edges_log", [])[:6]) or "<div style='color:#fca5a5;'>0 edges committed</div>"
    st.markdown(
        f"<div class='pipe-grid'>"
        f"<div class='pipe-card' style='background:#1e293b;'><div class='pipe-title'>1. Capture & Input ({tr.get('mode','Text')})</div><div>{tr.get('input','')}</div></div>"
        f"<div class='pipe-card' style='background:#172554;'><div class='pipe-title'>2. Memory Lookup & Entity Resolution</div><div>Scanned <b>{tr.get('existing_count',0)}</b> existing atoms</div><div style='margin-top:4px;'>Reused: {matched_html}</div><div style='margin-top:3px;'>New: {created_html}</div></div>"
        f"<div class='pipe-card' style='background:#064e3b;'><div class='pipe-title'>3. Ontology Decision & Reasoning</div><div>{tr.get('reasoning','')}</div></div>"
        f"<div class='pipe-card' style='background:#3b0764;'><div class='pipe-title'>4. Cypher Graph Commit ({tr.get('count',0)} links)</div>{edges_html}</div>"
        f"</div>",
        unsafe_allow_html=True,
    )
    with st.expander("🔍 Inspect Raw AI Decision JSON & Executed Cypher Trace", expanded=False):
        st.json(tr.get("raw_recs", []))

def main():
    importlib.reload(graph_view)
    st.session_state.setdefault("uk", 0)
    st.session_state.setdefault("show_imp", False)
    c1, c2, c3 = st.columns([4.6, 1.2, 1.2], vertical_alignment="center")
    c1.markdown("### Preparation Agent — Context Memory Lab")
    c1.caption("Single-Word Atomic Concepts • Multi-Directional Cross-Links • Click Any Node for Full Instances")
    if c2.button("🔌 Import Sources", use_container_width=True):
        st.session_state["show_imp"] = not st.session_state["show_imp"]
        st.rerun()
    if c3.button("🗑️ Reset Memory", use_container_width=True):
        db_exec("MATCH (n) DETACH DELETE n;")
        st.session_state.pop("tr", None)
        st.rerun()

    if st.session_state.get("show_imp"):
        with st.container(border=True):
            ic1, ic2, ic3 = st.columns([4.5, 1.3, 0.7], vertical_alignment="center")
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
        a1, a2, a3 = st.columns([1.3, 2.3, 4.4], vertical_alignment="center")
        lc = a1.selectbox("Lang", ["Auto Detect", "Chinese (zh)", "French (fr)", "English (en)"], label_visibility="collapsed")
        code_l = "auto" if lc == "Auto Detect" else lc.split("(")[1].rstrip(")")
        aud = a2.audio_input("Mic", label_visibility="collapsed")
        with a3.form("f", clear_on_submit=True, border=False):
            i1, i2 = st.columns([4.0, 1.4], vertical_alignment="center")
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

    st.markdown("<div style='display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:6px 0 8px 0;font-size:12px;'><span style='color:#9ca3af;'>Show All:</span><span style='background:#ffffff;color:#0f172a;padding:2px 9px;border-radius:999px;font-weight:700;'>User (Me)</span><span style='background:#38bdf8;color:#0f172a;padding:2px 9px;border-radius:999px;font-weight:700;'>Domain</span><span style='background:#a7f3d0;color:#0f172a;padding:2px 9px;border-radius:999px;font-weight:700;'>Concept (Single Atom)</span><span style='background:#fde68a;color:#0f172a;padding:2px 9px;border-radius:999px;font-weight:700;'>Location</span><span style='background:#f472b6;color:#0f172a;padding:2px 9px;border-radius:999px;font-weight:700;'>Person</span></div>", unsafe_allow_html=True)
    ns = db_query("MATCH (n) WHERE NOT n:Document AND NOT n:SchemaVersion RETURN labels(n) AS lbl, n.name AS name, n.instances AS inst")
    es = db_query("MATCH (a)-[r]->(b) WHERE NOT a:Document AND NOT b:Document AND NOT a:SchemaVersion AND NOT b:SchemaVersion RETURN a.name AS s, type(r) AS r, b.name AS t")
    components.html(graph_view.render_graph_html(ns, es), height=565)
    with st.expander("📋 Inspect Hierarchical Memory Table"):
        st.dataframe(es, use_container_width=True)

if __name__ == "__main__":
    main()
