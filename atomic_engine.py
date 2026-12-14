"""atomic_engine.py - phase 1: recognition and organisation.

One input in, a structured proposal out. The engine does NOT write to the database and does not
decide what the taxonomy allows: it reads taxonomy_approved.json, asks the model to work in separate
steps, then checks and organises the answer. Nothing the model says is dropped silently: whatever is
rejected or rerouted is listed in result["raw"]["engine_notes"].

Five problems, kept apart (each has its own step in the prompt and its own code below):
  Recognition              what is mentioned (items)
  Semantic classification  what role each item plays in THIS sentence (type, alternatives)
  Relationship recognition who/what is connected to what, with role and time context
  Structural organisation  main subject / component / detail; attribute vs node vs domain tag
  Persistence material     evidence quote, explicit-vs-inferred, raw model judgement are all returned,
                           so a wrong classification can be seen and corrected instead of fixed in place

Result of extract_atomic_graph():
  nodes          [{name, type, raw_type, layer, salience, confidence, attributes, evidence, inference,
                   grounded, alt_types, + old-style ontology_type / semantic_layer / instance_note}]
  edges          [{source, relation, target, salience, role, temporal, evidence, inference, grounded}]
  type_proposals [{proposed_type, kind, evidence, reason}]
  reasoning, raw (model JSON + engine_notes), error (only when extraction failed)
"""
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
TAXONOMY_PATH = os.environ.get("TAXONOMY_PATH") or str(Path(__file__).with_name("taxonomy_approved.json"))

USER_NODE = "Me"
USER_WORDS = {"me", "i", "myself", "user", "我", "我自己", "je", "moi", "moimême"}
ARTICLES = r"(?:the|a|an|le|la|les|l'|l’|un|une|des|du|de la)"
UNKNOWN = "Unknown"
MAX_EXISTING_IN_PROMPT = 60


# --------------------------------------------------------------------------- taxonomy (read-only)

_tax_cache = {"path": None, "mtime": None, "tax": None}


def load_taxonomy(path: str | None = None) -> dict:
    path = path or TAXONOMY_PATH
    mtime = os.path.getmtime(path)
    if _tax_cache["path"] == path and _tax_cache["mtime"] == mtime:
        return _tax_cache["tax"]
    with open(path, "r", encoding="utf-8") as f:
        tax = json.load(f)
    tax.setdefault("dimensions", {})
    tax.setdefault("types", {})
    tax.setdefault("annotation_dimensions", {})
    tax.setdefault("reserved_subjects", {})
    tax.setdefault("relations", {})
    name_index = {}
    for coll in (tax["dimensions"], tax["types"], tax["annotation_dimensions"], tax["reserved_subjects"]):
        for name, spec in coll.items():
            name_index[name.lower()] = name
            for alias in spec.get("aliases", []):
                name_index[str(alias).lower()] = name
    tax["_name_index"] = name_index
    tax["_rel_index"] = {k.replace("_", "").lower(): k for k in tax["relations"]}
    _tax_cache.update(path=path, mtime=mtime, tax=tax)
    return tax


def _dimension_of(tax: dict, name: str) -> str | None:
    cur, seen = name, set()
    while cur and cur not in seen:
        seen.add(cur)
        if cur in tax["dimensions"]:
            return cur
        cur = (tax["types"].get(cur) or {}).get("parent")
    return None


def _type_status(tax: dict, name: str) -> str:
    spec = tax["types"].get(name) or {}
    return spec.get("status") or ("draft" if spec.get("origin") == "draft_grouping" else "approved")


def _taxonomy_block(tax: dict) -> str:
    lines = []
    for dim, dspec in tax["dimensions"].items():
        lines.append(f"{dim.upper()} - {dspec.get('definition', '')}")
        for name, spec in tax["types"].items():
            if spec.get("abstract") or _dimension_of(tax, name) != dim:
                continue
            note = " (draft type)" if _type_status(tax, name) == "draft" else ""
            ex = ", ".join(spec.get("examples", [])[:3])
            lines.append(
                f"  - {name}{note}: {spec.get('definition', '')} "
                f"Boundary: {spec.get('boundary', '-')}" + (f" e.g. {ex}." if ex else "")
            )
    return "\n".join(lines)


def _relations_block(tax: dict) -> str:
    lines = []
    for key, spec in tax["relations"].items():
        src = "|".join(spec.get("source") or []) or "any"
        tgt = "|".join(spec.get("target") or []) or "any"
        lines.append(f"  - {key}: {src} -> {tgt}. {spec.get('definition', '')}")
    return "\n".join(lines)


SYSTEM_TEMPLATE = """You turn one note written by the user into structured memory. The speaker is the user; the user is always called "Me".
Work through the five steps below IN ORDER and keep them separate. Recognising a word is not the same as understanding its role.

STEP 1 - RECOGNISE. List every distinct thing the text mentions that has an identity or meaning of its own: people, organizations, places, objects, events or activities, projects, and abstract matters (a topic, purpose, goal, preference, constraint). Each one is an "item" with a short "id" (i1, i2, ...).
  - Keep the text's own words and language. Do NOT translate. Keep the full name ("Pottery Workshop", not "Pottery").
  - The same thing mentioned twice is ONE item. Two different things with the same name are TWO items (different ids).
  - Never list the speaker as an item; use "Me" in relations.

STEP 2 - CLASSIFY each item by the role it plays in THIS sentence, not by the word alone ("Paris" is a Place in "a meeting in Paris" but only part of the subject in "the Paris project").
  - "type" must be exactly one name from the TYPE LIST below. If the text supports only the broad kind, answer with the dimension (Entity, Event or Concept). If you cannot tell, answer "Unknown". Do not stretch a type to fit.
  - If the text clearly names something that fits no listed type, use the closest dimension and put your suggested new type name in "proposed_type".
  - If more than one listed type is plausible, give the best one in "type" and the others in "alternatives".
  - "evidence": the shortest exact quote copied from the input that justifies the item. "inference": "explicit" if the text says it, "inferred" if you concluded it.

STEP 3 - ANNOTATE. These are NOT items:
  - Attribute: dates, times, durations, amounts, ordinals, statuses, occupations and descriptive wording go into the "attributes" of the item they describe, e.g. {{"Date": "December 10", "Occupation": "counsellor"}}.
  - Domain: broad life areas the whole note relates to (Career, Family, Finance, Health, ...) go in "domains".
  - Role: what someone does in one particular situation (participant, organizer, ...) belongs to the relation, in its "role" field. A role is never an item.

STEP 4 - RELATE. Add a relation only when the text states it or clearly implies it.
  - "source" and "target" are item ids, "Me", or the exact name of an EXISTING NODE.
  - "relation" must be one of the RELATION LIST names. Use another name only if none fits.
  - Do not invent relations to avoid unconnected items. Several relations between the same two items are allowed if the text says so.
  - Give "evidence" and "inference" as in step 2. Add "role" and "temporal" (past / current / future) only if the text says them.

STEP 5 - ORGANISE. "salience": "primary" for what the note is mainly about, "secondary" for supporting items, "detail" for minor ones. Components of a larger activity are linked with part_of.

TYPE LIST (choose from these; abstract groups are not allowed):
{types}

RELATION LIST (source -> target):
{relations}

Answer with STRICT JSON only:
{{
  "reasoning": "one short sentence",
  "items": [{{"id": "i1", "name": "Pottery Workshop", "type": "Workshop", "alternatives": ["LearningActivity"], "proposed_type": "", "salience": "primary", "confidence": 0.9, "evidence": "pottery workshop", "inference": "explicit", "attributes": {{"Date": "December 10"}}}}],
  "domains": [{{"name": "Personal", "evidence": "pottery"}}],
  "relations": [{{"source": "Me", "relation": "participates_in", "target": "i1", "role": "participant", "temporal": "future", "salience": "primary", "evidence": "I am going to a pottery workshop", "inference": "explicit"}}]
}}"""


# --------------------------------------------------------------------------- model providers

def list_ollama_models() -> list[str]:
    try:
        req = urllib.request.Request(f"{OLLAMA_URL}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return [m.get("name") for m in data.get("models", []) if m.get("name")]
    except Exception:
        return []


def check_ollama_status() -> tuple[bool, list[str]]:
    models = list_ollama_models()
    return bool(models), models


def _http_json(url: str, body: dict, headers: dict | None = None, timeout: int = 300) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **(headers or {})}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _call_ollama(system: str, prompt: str, model_name: str = "") -> tuple[str, str]:
    models = list_ollama_models()
    chosen = model_name if (model_name and model_name in models) else (models[0] if models else (model_name or "ministral-3:8b"))
    options = {"temperature": 0, "num_predict": 2048, "num_ctx": 8192}
    try:
        res = _http_json(f"{OLLAMA_URL}/api/chat", {
            "model": chosen, "stream": False, "format": "json", "keep_alive": "15m", "options": options,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        })
        return (res.get("message") or {}).get("content", ""), f"Ollama ({chosen})"
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        res = _http_json(f"{OLLAMA_URL}/api/generate", {
            "model": chosen, "stream": False, "format": "json", "keep_alive": "15m", "options": options,
            "prompt": f"{system}\n\n{prompt}",
        })
        return res.get("response", ""), f"Ollama ({chosen})"


def _call_gemini(system: str, prompt: str, api_key: str, model_name: str = "") -> tuple[str, str]:
    key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
    if not key:
        raise RuntimeError("Missing Gemini API Key")
    model = model_name or DEFAULT_GEMINI_MODEL
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=key)
        resp = client.models.generate_content(
            model=model, contents=prompt,
            config=types.GenerateContentConfig(system_instruction=system, response_mime_type="application/json", temperature=0),
        )
        return resp.text or "", f"Gemini ({model})"
    except ImportError:
        data = _http_json(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
            {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"parts": [{"text": prompt}]}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0}},
            timeout=90,
        )
        return data["candidates"][0]["content"]["parts"][0]["text"], f"Gemini ({model})"


def _call_openai(system: str, prompt: str, api_key: str, model_name: str = "") -> tuple[str, str]:
    key = (api_key or os.environ.get("OPENAI_API_KEY", "")).strip()
    if not key:
        raise RuntimeError("Missing OpenAI API Key")
    model = model_name or DEFAULT_OPENAI_MODEL
    data = _http_json(
        "https://api.openai.com/v1/chat/completions",
        {"model": model, "temperature": 0, "response_format": {"type": "json_object"},
         "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]},
        headers={"Authorization": f"Bearer {key}"}, timeout=90,
    )
    return data["choices"][0]["message"]["content"], f"OpenAI ({model})"


def _call_model(provider: str, system: str, prompt: str, model_name: str, api_key: str) -> tuple[str, str]:
    if provider == "gemini":
        return _call_gemini(system, prompt, api_key, model_name)
    if provider == "openai":
        return _call_openai(system, prompt, api_key, model_name)
    return _call_ollama(system, prompt, model_name)


def _parse_json(text: str) -> dict | None:
    """The model's JSON object, or None if there is none. An unreadable answer is an error, not an empty graph."""
    raw = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", raw, flags=re.DOTALL)
    if m:
        raw = m.group(1)
    else:
        s, e = raw.find("{"), raw.rfind("}")
        if s != -1 and e > s:
            raw = raw[s:e + 1]
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


# --------------------------------------------------------------------------- normalisation helpers

def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _clean_name(raw) -> str:
    s = _norm_ws(raw).strip("\"'“”‘’「」『』()[]")
    s = re.sub(rf"^{ARTICLES}\s+", "", s, flags=re.IGNORECASE)
    return s.strip()


def _is_user(raw) -> bool:
    return re.sub(r"[\s.'’]", "", str(raw or "")).lower() in USER_WORDS


def _grounded(evidence: str, text: str) -> bool:
    """Is the quoted evidence really in the input? (case and spacing ignored)"""
    ev = _norm_ws(evidence).lower().strip(" .。!?")
    return bool(ev) and ev in _norm_ws(text).lower()


def _clean_rel_name(raw) -> str:
    return re.sub(r"[^0-9A-Za-z_]", "", re.sub(r"[\s\-]+", "_", str(raw or "").strip()))


def _as_float(v, default: float) -> float:
    try:
        return min(1.0, max(0.0, float(v)))
    except Exception:
        return default


def _clean_attrs(raw) -> dict:
    out = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            key = _norm_ws(k)
            if isinstance(v, (list, tuple)):
                v = ", ".join(_norm_ws(x) for x in v if _norm_ws(x))
            elif isinstance(v, dict):
                v = json.dumps(v, ensure_ascii=False)
            val = _norm_ws(v)
            if key and val:
                out[key] = val
    return out


def _resolve_type(tax: dict, raw_type) -> dict:
    """Map the model's type onto the taxonomy. Returns {type, kind, proposed}.
    kind: type | dimension | annotation | unknown | proposed"""
    safe = re.sub(r"[^0-9A-Za-z_]", "", str(raw_type or ""))
    if not safe or safe.lower() in ("unknown", "unclassified", "none", "null"):
        return {"type": UNKNOWN, "kind": "unknown", "proposed": None}
    name = tax["_name_index"].get(safe.lower())
    if name in tax["reserved_subjects"]:
        name = tax["reserved_subjects"][name]["instance_of"]
    if name in tax["annotation_dimensions"]:
        return {"type": name, "kind": "annotation", "proposed": None}
    if name in tax["dimensions"]:
        return {"type": name, "kind": "dimension", "proposed": None}
    if name in tax["types"]:
        return {"type": name, "kind": "type", "proposed": None}
    return {"type": UNKNOWN, "kind": "proposed", "proposed": safe}


# --------------------------------------------------------------------------- main entry

def _existing_block(existing_nodes, text: str) -> tuple[dict, str]:
    existing_map, rows = {}, []
    low = text.lower()
    for row in existing_nodes or []:
        nm = row.get("name")
        if not nm or nm == USER_NODE:
            continue
        lr = row.get("lbl")
        lbl = lr[0] if isinstance(lr, list) and lr else (lr or "Mention")
        if lbl == "User":
            continue
        existing_map.setdefault(nm.lower(), {"name": nm, "type": lbl})
        rows.append((0 if nm.lower() in low else 1, nm, lbl))
    rows.sort(key=lambda r: r[0])  # nodes named in the input first
    shown = rows[:MAX_EXISTING_IN_PROMPT]
    block = "\n".join(f"- {nm} (type={lbl})" for _, nm, lbl in shown) or "(none yet)"
    return existing_map, block


def extract_atomic_graph(
    text: str,
    existing_nodes: list[dict] | None = None,
    source: str = "Text Input",
    provider: str = "ollama",
    model_name: str = "",
    api_key: str = "",
    source_type: str | None = None,   # old name for `source`
    ollama_model: str = "",           # old name for `model_name`
) -> dict:
    source = source_type or source
    model_name = model_name or ollama_model

    def failed(msg: str, extra: dict | None = None) -> dict:
        return {"nodes": [], "edges": [], "type_proposals": [], "reasoning": f"[{provider}] Extraction error: {msg}",
                "raw": {"error": msg, **(extra or {})}, "error": msg}

    try:
        tax = load_taxonomy()
    except Exception as exc:
        return failed(f"taxonomy could not be loaded from {TAXONOMY_PATH}: {exc}")

    existing_map, existing_block = _existing_block(existing_nodes, text)
    system = SYSTEM_TEMPLATE.format(types=_taxonomy_block(tax), relations=_relations_block(tax))
    prompt = (
        f"EXISTING NODES (reuse the exact name when the input means the same thing):\n{existing_block}\n\n"
        f"INPUT CHANNEL: {source}\nINPUT:\n{text}\n\nReturn the JSON now."
    )

    raw, engine_tag, last_answer = None, provider, ""
    try:
        for attempt in range(2):
            answer, engine_tag = _call_model(
                provider, system,
                prompt if attempt == 0 else prompt + "\n\nYour previous answer was not valid JSON. Return ONLY the JSON object.",
                model_name, api_key,
            )
            last_answer = answer
            raw = _parse_json(answer)
            if raw is not None:
                break
    except Exception as exc:
        return failed(str(exc))
    if raw is None:
        return failed("the model did not return readable JSON", {"model_output": last_answer[:600]})

    notes = {"rejected_items": [], "rejected_edges": [], "rerouted": [], "ungrounded": [],
             "domains": [], "taxonomy_version": tax.get("version"), "engine": engine_tag}
    proposals, seen_prop = [], set()

    def propose(name, kind, evidence, reason):
        key = (kind, str(name).lower())
        if name and key not in seen_prop:
            seen_prop.add(key)
            proposals.append({"proposed_type": name, "kind": kind, "evidence": evidence or "", "reason": reason})

    # ---- steps 1-3: items -------------------------------------------------------------------
    items_raw = raw.get("items") or raw.get("entities") or raw.get("nodes") or []
    if isinstance(items_raw, dict):
        items_raw = list(items_raw.values())

    nodes: list[dict] = []
    by_id: dict[str, str] = {}      # model id -> node name
    node_by_key: dict[tuple, dict] = {}

    for it in items_raw:
        if not isinstance(it, dict):
            continue
        iid = _norm_ws(it.get("id"))
        name = _clean_name(it.get("name") or it.get("entity"))
        if not name:
            notes["rejected_items"].append({"item": it, "reason": "empty name"})
            continue
        if _is_user(name):
            if iid:
                by_id[iid] = USER_NODE
            notes["rerouted"].append({"item": name, "reason": "the speaker is the user node 'Me', not an item"})
            continue

        rt = _resolve_type(tax, it.get("type") or it.get("ontology_type"))
        evidence = _norm_ws(it.get("evidence"))
        if rt["kind"] == "annotation":
            # Attribute / Role / Domain are never nodes
            if rt["type"] == "Domain":
                notes["domains"].append({"name": name, "evidence": evidence})
            notes["rerouted"].append({"item": name, "reason": f"'{rt['type']}' is an annotation dimension, not a node type"})
            continue

        ex = existing_map.get(name.lower())
        canon = ex["name"] if ex else name

        grounded = _grounded(evidence, text)
        inference = "inferred" if str(it.get("inference") or "").lower() == "inferred" else "explicit"
        conf = _as_float(it.get("confidence"), 0.8)
        if not grounded:
            inference, conf = "inferred", min(conf, 0.6)   # quote not in the input: cannot be called explicit
            notes["ungrounded"].append({"item": canon, "evidence": evidence})

        if rt["kind"] == "proposed":
            propose(rt["proposed"], "type", evidence or canon, "type returned by the model is not in the approved taxonomy")
        mp = _clean_name(it.get("proposed_type"))
        if mp and mp.lower() not in tax["_name_index"]:
            propose(re.sub(r"[^0-9A-Za-z_]", "", mp), "type", evidence or canon,
                    "model suggests a new type for something that fits no listed type")

        sal = str(it.get("salience") or "secondary").lower()
        if sal not in ("primary", "secondary", "detail"):
            sal = "secondary"
        alts = []
        for a in it.get("alternatives") or []:
            r = _resolve_type(tax, a)
            if r["kind"] in ("type", "dimension") and r["type"] != rt["type"] and r["type"] not in alts:
                alts.append(r["type"])

        dim = _dimension_of(tax, rt["type"]) if rt["kind"] in ("type", "dimension") else None
        node = {
            "name": canon,
            "type": rt["type"] if rt["kind"] != "proposed" else UNKNOWN,
            "raw_type": _norm_ws(it.get("type") or it.get("ontology_type")),
            "layer": dim or "Unresolved",
            "salience": sal,
            "confidence": conf,
            "attributes": _clean_attrs(it.get("attributes") or it.get("properties")),
            "evidence": evidence,
            "inference": inference,
            "grounded": grounded,
            "alt_types": alts,
        }
        # the same thing recognised twice in one answer -> one node (same name, same type)
        key = (canon.lower(), node["type"])
        if key in node_by_key:
            prev = node_by_key[key]
            for k, v in node["attributes"].items():
                prev["attributes"].setdefault(k, v)
            if iid:
                by_id[iid] = canon
            continue
        node_by_key[key] = node
        nodes.append(node)
        if iid:
            by_id[iid] = canon

    # ---- step 3: domains -> a tag on the record's main nodes, never a node ----------------------
    dom_raw = raw.get("domains") or raw.get("domain") or []
    if isinstance(dom_raw, (dict, str)):
        dom_raw = [dom_raw]
    for d in dom_raw:
        nm = _clean_name(d.get("name") if isinstance(d, dict) else d)
        if nm and not any(x["name"].lower() == nm.lower() for x in notes["domains"]):
            notes["domains"].append({"name": nm, "evidence": _norm_ws(d.get("evidence")) if isinstance(d, dict) else ""})
    if notes["domains"]:
        tag = ", ".join(d["name"] for d in notes["domains"])
        for n in nodes:
            if n["layer"] == "Event" or n["type"] in ("Project", "Event"):
                n["attributes"].setdefault("Domain", tag)

    # ---- step 4: relations -------------------------------------------------------------------
    names_lower = {n["name"].lower(): n["name"] for n in nodes}

    def endpoint(ref):
        r = _norm_ws(ref)
        if not r:
            return None
        if _is_user(r):
            return USER_NODE
        if r in by_id:
            return by_id[r]
        if r.lower() in names_lower:
            return names_lower[r.lower()]
        ex = existing_map.get(_clean_name(r).lower())
        return ex["name"] if ex else None

    edges, seen_edges = [], set()
    rel_raw = raw.get("relations") or raw.get("edges") or []
    if isinstance(rel_raw, dict):
        rel_raw = list(rel_raw.values())
    for ed in rel_raw:
        if not isinstance(ed, dict):
            continue
        s_ref = ed.get("source") or ed.get("from")
        t_ref = ed.get("target") or ed.get("to")
        s, t = endpoint(s_ref), endpoint(t_ref)
        if not s or not t:
            notes["rejected_edges"].append({"edge": ed, "reason": f"endpoint not recognised ({s_ref!r} -> {t_ref!r})"})
            continue
        if s == t:
            notes["rejected_edges"].append({"edge": ed, "reason": "source and target are the same node"})
            continue
        rel = _clean_rel_name(ed.get("relation") or ed.get("type"))
        if not rel:
            notes["rejected_edges"].append({"edge": ed, "reason": "no relation name"})
            continue
        canon_rel = tax["_rel_index"].get(rel.replace("_", "").lower())
        evidence = _norm_ws(ed.get("evidence"))
        grounded = _grounded(evidence, text)
        inference = "inferred" if str(ed.get("inference") or "").lower() == "inferred" or not grounded else "explicit"
        if not grounded:
            notes["ungrounded"].append({"edge": f"{s} -[{canon_rel or rel}]-> {t}", "evidence": evidence})
        key = (s, canon_rel or rel, t)
        if key in seen_edges:
            continue
        seen_edges.add(key)
        sal = str(ed.get("salience") or "secondary").lower()
        edges.append({
            "source": s, "relation": canon_rel or rel, "target": t,
            "salience": sal if sal in ("primary", "secondary", "detail") else "secondary",
            "role": _norm_ws(ed.get("role")), "temporal": _norm_ws(ed.get("temporal")).lower(),
            "evidence": evidence, "inference": inference, "grounded": grounded,
        })

    # ---- output; old-style fields kept so siri_ingest.py / run_8b_qa.py still work ------------------
    for n in nodes:
        n["ontology_type"] = n["type"]
        n["semantic_layer"] = n["layer"]
        n["instance_note"] = text
    raw_out = dict(raw)
    raw_out["engine_notes"] = notes
    return {
        "nodes": nodes,
        "edges": edges,
        "type_proposals": proposals,
        "reasoning": f"[{engine_tag}] {_norm_ws(raw.get('reasoning')) or 'extraction completed'}",
        "provider": provider,
        "raw": raw_out,
    }


OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")

def get_ollama_models() -> list[str]:
    return list_ollama_models()

def get_gemini_models(api_key: str = "") -> list[str]:
    return ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"]

def get_openai_models(api_key: str = "") -> list[str]:
    return ["gpt-4o-mini", "gpt-4o", "o3-mini"]

def extract_atomic_knowledge(*args, **kwargs):
    import inspect
    if "model" in kwargs and "model_name" not in kwargs:
        kwargs["model_name"] = kwargs.pop("model")
    if "taxonomy_path" in kwargs:
        tp = kwargs.pop("taxonomy_path")
        if "tax" not in kwargs:
            kwargs["tax"] = load_taxonomy(tp)
    sig = inspect.signature(extract_atomic_graph)
    if "existing_nodes" in sig.parameters:
        kwargs.setdefault("existing_nodes", [])
    if "tax" in sig.parameters:
        kwargs.setdefault("tax", load_taxonomy())
    filtered = {k: v for k, v in kwargs.items() if k in sig.parameters}
    return extract_atomic_graph(*args, **filtered)
