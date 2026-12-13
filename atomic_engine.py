import json, re, urllib.request

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "ministral-3:8b"
META_WORDS = {"date", "time", "location", "place", "event", "item", "note", "info", "details", "concept", "domain"}

def _atom(w: str) -> str:
    w = re.sub(r"[^A-Za-zÀ-ÿ0-9\u4e00-\u9fa5]", "", str(w or "")).strip()
    if len(w) < 2 and w.isascii():
        return ""
    if w.lower() in META_WORDS:
        return ""
    return w[0].upper() + w[1:] if w[0].isalpha() else w

def ai_extract_atoms(items: list[str], existing_atoms: list[str]) -> list[dict]:
    clean_items = [re.sub(r"https?://\S+", "", t).strip()[:150] for t in items if t.strip()]
    joined = "\n".join(f"{i+1}. {t}" for i, t in enumerate(clean_items))
    prompt = (
        "AI Native Ontology Engine. Extract ONLY meaningful SINGLE-WORD atomic concepts (1 word per node, NO compound words, NEVER use generic schema words like 'Date', 'Time', 'Location', 'Event' as nodes!).\n"
        "Example: 'le 10 Dec 2026, RDV avec conseillère APEC à 3H30 à 15ème Paris' -> "
        "links: [Me -> Career (Domain), Career -> APEC (Concept), APEC -> RDV (Concept), RDV -> Conseillère (Person), RDV -> Paris (Location)], "
        "props: {\"date\": \"10 Dec 2026\", \"time\": \"15:30\", \"place\": \"15ème, Paris\"}.\n"
        f"Reuse existing nodes if semantically shared: {', '.join(existing_atoms[:40])}\n"
        f"Items:\n{joined}\n"
        'Return ONLY JSON: {"records": [{"detail": "...", "date": "...", "time": "...", "place": "...", "reasoning": "...", "links": [{"src": "Me", "src_type": "User", "rel": "Explores", "dst": "Career", "dst_type": "Domain"}]}]}'
    )
    req = urllib.request.Request(OLLAMA_URL, data=json.dumps({"model": MODEL, "prompt": prompt, "stream": False, "format": "json", "options": {"num_predict": 900}}).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.loads(json.loads(r.read().decode()).get("response", "{}"))
    except Exception:
        return []
    out = []
    for rec in data.get("records", []):
        clean_links = []
        for lk in rec.get("links", []):
            s, d = _atom(lk.get("src", "")), _atom(lk.get("dst", ""))
            rel = _atom(lk.get("rel", "Relates")) or "Relates"
            if s and d and s != d:
                clean_links.append({"src": s, "src_type": lk.get("src_type", "Concept"), "rel": rel, "dst": d, "dst_type": lk.get("dst_type", "Concept")})
        meta = " | ".join(f"{k}: {rec[k]}" for k in ("date", "time", "place") if rec.get(k))
        full_det = f"{rec.get('detail','').strip()} ({meta})" if meta else str(rec.get("detail", "")).strip()
        out.append({"detail": full_det, "reasoning": str(rec.get("reasoning", "")).strip(), "links": clean_links})
    return out
