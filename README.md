# 🧠 Preparation Agent — Context Memory Lab *(WIP)*

> **AI-Native Atomic Knowledge Graph & Multimodal Context Memory Engine**  
> Built for the **Neo4j Hackathon** | Powered by Local LLMs (`ministral-3:8b`), `faster-whisper`, Cypher Graph Engine (`relate`), and a Custom Force-Directed Canvas Renderer.  
> *(Note: Ontology modeling and graph engine refinements are currently in progress.)*

---

## 🎯 Overview & Problem Statement

Traditional personal memory assistants rely on flat vector RAG or rigid schemas, which struggle to connect fragmented daily context across languages and modalities.

**Preparation Agent — Context Memory Lab** explores a **local-first, AI-native ontology engine**. Instead of storing isolated notes or verbose compound entities, it distills multilingual voice, text, and calendar events into **Single-Word Atomic Concepts** (`User`, `Domain`, `Concept`, `Location`, `Person`) and dynamically weaves multi-directional Cypher relationships between them.

---

## ✨ Key Features

- **⚛️ Single-Word Atomic Ontology Engine (`atomic_engine.py`)**  
  Enforces strict atomic abstraction—extracting clean, reusable 1-word nodes while storing temporal/spatial specifics (`date`, `time`, `place`) as rich node instances rather than polluting the graph schema.
- **🎙️ Multilingual Voice-to-Graph Capture (`app.py` & `siri_ingest.py`)**  
  Integrated local `faster-whisper` (`large-v3-turbo`) supporting seamless **Chinese / French / English code-switching**, auto-committing spoken thoughts into Cypher triples upon recording stop, plus CLI support for Siri Shortcuts.
- **📅 Calendar (`.ics`) Batch Ingestion**  
  Parses standard `.ics` calendar exports and incrementally resolves entities against existing graph atoms to prevent duplicate nodes.
- **⚙️ Live Agent Decision Pipeline**  
  Real-time 4-stage execution trace in the UI showing: *(1) Multimodal Capture → (2) Existing Atom Lookup & Resolution → (3) LLM Ontology Reasoning → (4) Executed Cypher Commits*.
- **🕸️ Custom Interactive Force-Directed Graph (`graph_view.py`)**  
  Zero-dependency HTML5 Canvas physics engine with curved multi-edge bundling, collision-aware edge labels, node type filtering, fullscreen mode, and a side-panel inspector for node memory instances.

---

## 🏗️ Architecture & Project Structure

```text
├── app.py              # Main Streamlit UI, ASR pipeline, Cypher execution & decision trace
├── atomic_engine.py    # Ollama LLM prompt engineering & single-word atomic entity sanitization
├── graph_view.py       # Custom HTML5 Canvas force-directed graph visualizer & inspector
├── siri_ingest.py      # CLI entry point for external voice/shortcut ingestion
├── relate              # Local Cypher-compatible graph database CLI binary
├── graph.rl            # Persistent local graph database storage
└── requirements.txt    # Python dependencies
```
