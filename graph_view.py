import json
import re

BASE_PALETTE = {
    "User": "#ffffff",
    "Domain": "#38bdf8",
    "Event": "#34d399",
    "Person": "#f472b6",
    "Organization": "#fb923c",
    "Place": "#fde68a",
    "Role": "#c084fc",
    "Project": "#60a5fa",
}

DYNAMIC_COLORS = ["#2dd4bf", "#f87171", "#a3e635", "#e879f9", "#fbbf24", "#818cf8"]

MODIFIER_PREFIXES = {
    "senior", "junior", "lead", "chief", "assistant", "associate", "principal",
    "first", "second", "third", "next", "last", "previous", "new", "old", "main"
}


def _color_for_type(lbl: str) -> str:
    if lbl in BASE_PALETTE:
        return BASE_PALETTE[lbl]
    idx = sum(ord(c) for c in lbl) % len(DYNAMIC_COLORS)
    return DYNAMIC_COLORS[idx]


def _display_atom(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    tokens = [t for t in re.split(r"[\s_\-/]+", s) if t]
    stop = {"le", "la", "les", "the", "a", "an", "de", "du", "des", "l"}
    filtered = [t for t in tokens if t.lower() not in stop] or tokens
    if len(filtered) > 1 and filtered[0].lower() in MODIFIER_PREFIXES:
        chosen = filtered[1]
    else:
        chosen = filtered[0]
    camel = re.findall(r"[A-ZÀ-Ý][a-zà-ÿ0-9]+|[A-Z]{2,}|[\u4e00-\u9fff]+", chosen)
    if len(camel) > 1 and not chosen.isupper():
        chosen = camel[1] if camel[0].lower() in MODIFIER_PREFIXES else camel[0]
    cleaned = re.sub(r"[^0-9A-Za-zÀ-ÿ\u4e00-\u9fff]", "", chosen)
    return cleaned or s


def render_graph_html(nodes: list[dict], edges: list[dict]) -> str:
    vn, imap, raw_to_clean = [], {}, {}
    for n in nodes:
        lr = n.get("lbl")
        raw_nm = n.get("name") or ""
        if not raw_nm:
            continue
        lbl = "User" if raw_nm == "Me" else (lr[0] if isinstance(lr, list) and lr else (lr or "Entity"))
        nm = "Me" if raw_nm == "Me" else _display_atom(raw_nm)
        raw_to_clean[raw_nm] = nm
        sal = str(n.get("salience") or ("primary" if lbl in ("User", "Domain", "Event", "Project") else "secondary")).lower()
        if sal not in ("primary", "secondary", "detail"):
            sal = "secondary"
        if lbl == "User":
            sal = "primary"
        layer = n.get("layer") or ("User" if lbl == "User" else ("Domain" if lbl == "Domain" else ("Role" if lbl == "Role" else "Entity")))
        try:
            conf = float(n.get("conf") if n.get("conf") is not None else 0.95)
        except Exception:
            conf = 0.95
        props_raw = n.get("props")
        try:
            props = json.loads(props_raw) if isinstance(props_raw, str) and props_raw.strip() else (props_raw if isinstance(props_raw, dict) else {})
        except Exception:
            props = {}
        if raw_nm != nm and "RawAtom" not in props:
            props["RawAtom"] = raw_nm

        if nm in imap:
            existing = vn[imap[nm]]
            if n.get("inst") and n["inst"] not in existing["inst"]:
                existing["inst"] = (existing["inst"] + "\n" + n["inst"]).strip()
            existing["props"].update(props)
            continue

        imap[nm] = len(vn)
        vn.append({
            "id": 100 + len(vn),
            "name": nm,
            "lbl": lbl,
            "layer": layer,
            "sal": sal,
            "conf": round(conf, 2),
            "props": props,
            "inst": n.get("inst") or "",
            "col": _color_for_type(lbl),
        })

    ve, seen_pairs = [], set()
    for e in edges:
        s_clean = raw_to_clean.get(e.get("s"), _display_atom(e.get("s") or ""))
        t_clean = raw_to_clean.get(e.get("t"), _display_atom(e.get("t") or ""))
        if s_clean in imap and t_clean in imap and s_clean != t_clean:
            si, ti = imap[s_clean], imap[t_clean]
            pk = (min(si, ti), max(si, ti))
            if pk in seen_pairs:
                continue
            seen_pairs.add(pk)
            ve.append({
                "s": si,
                "t": ti,
                "r": e.get("r", ""),
                "sal": str(e.get("salience") or vn[ti]["sal"]).lower(),
            })

    tpl = """<style>
  #w:fullscreen, #w:-webkit-full-screen {
    width: 100vw !important;
    height: 100vh !important;
    min-height: 100vh !important;
    border-radius: 0 !important;
    border: none !important;
  }
  #w:fullscreen #side, #w:-webkit-full-screen #side {
    width: 340px !important;
    min-width: 340px !important;
    max-width: 340px !important;
    font-size: 14px !important;
  }
</style>
<div id='w' style='--bg:#121316;--panel:#181a20;--border:#2a2d37;--text:#f3f4f6;--muted:#9ca3af;display:flex;flex-wrap:nowrap;width:100%;height:34rem;min-height:34rem;box-sizing:border-box;background:var(--bg);border-radius:12px;overflow:hidden;font-family:-apple-system,BlinkMacSystemFont,sans-serif;border:1px solid var(--border);'>
  <div id='stage' style='position:relative;flex:1 1 auto;min-width:0;height:100%;box-sizing:border-box;overflow:hidden;'>
    <canvas id='cv' style='width:100%;height:100%;display:block;cursor:grab;'></canvas>
    <div id='toast' style='position:absolute;bottom:14px;left:14px;background:rgba(30,33,41,0.92);border:1px solid var(--border);color:#d1d5db;font-size:12px;padding:6px 12px;border-radius:8px;backdrop-filter:blur(6px);pointer-events:none;'>Click or hover any node/arrow to inspect · Drag to pin</div>
    <div id='ctrl-bar' style='position:absolute;bottom:14px;right:14px;display:flex;flex-direction:row;align-items:center;gap:8px;z-index:20;'>
      <button id='zin' title='Zoom in' style='background:rgba(30,33,41,0.94);border:1px solid var(--border);color:var(--text);cursor:pointer;font-size:16px;font-weight:700;height:34px;min-width:34px;padding:0 10px;border-radius:8px;display:flex;align-items:center;justify-content:center;'>+</button>
      <button id='zout' title='Zoom out' style='background:rgba(30,33,41,0.94);border:1px solid var(--border);color:var(--text);cursor:pointer;font-size:16px;font-weight:700;height:34px;min-width:34px;padding:0 10px;border-radius:8px;display:flex;align-items:center;justify-content:center;'>−</button>
      <button id='zfit' title='Fit screen (100%)' style='background:rgba(30,33,41,0.94);border:1px solid var(--border);color:var(--text);cursor:pointer;font-size:12px;font-weight:600;height:34px;padding:0 12px;border-radius:8px;display:flex;align-items:center;justify-content:center;white-space:nowrap;'>100%</button>
      <button id='zfull' title='Toggle fullscreen' style='background:rgba(30,33,41,0.94);border:1px solid var(--border);color:var(--text);cursor:pointer;font-size:14px;height:34px;min-width:34px;padding:0 10px;border-radius:8px;display:flex;align-items:center;justify-content:center;'>⛶</button>
    </div>
  </div>
  <div id='side' style='flex:0 0 300px;width:300px;min-width:300px;max-width:300px;height:100%;background:var(--panel);border-left:1px solid var(--border);padding:16px;color:var(--text);box-sizing:border-box;overflow-y:auto;font-size:13px;line-height:1.45;'></div>
</div>
<script>
  const ns=__NS__, es=__ES__, wrap=document.getElementById('w'), cv=document.getElementById('cv'), ctx=cv.getContext('2d'), side=document.getElementById('side'), toast=document.getElementById('toast');
  const deg=new Array(ns.length).fill(0); es.forEach(e=>{deg[e.s]++;deg[e.t]++;});

  const N = Math.max(1, ns.length);
  const densityScale = Math.max(1.0, Math.sqrt(N / 7));

  function getRank(n){
    if(n.lbl==='User' || n.name==='Me') return 0;
    if(n.lbl==='Domain' || n.layer==='Domain') return 1;
    if(n.sal==='primary' || n.lbl==='Event' || n.lbl==='Project') return 2;
    if(n.sal==='detail' || n.lbl==='Role') return 4;
    return 3;
  }

  const BASE_R = 92;
  const DECAY = 0.74;
  ns.forEach((n,i)=>{
    n.rank = getRank(n);
    n.r = Math.round(BASE_R * Math.pow(DECAY, n.rank));
    n.ring = n.rank === 0 ? 0 : (140 + n.rank * 145) * densityScale;
    n.pinned = (n.rank === 0);
    if(n.rank === 0){ n.x=0; n.y=0; n.vx=0; n.vy=0; return; }
    const a = i * 2.399963;
    n.x = Math.cos(a) * n.ring;
    n.y = Math.sin(a) * n.ring;
    n.vx = 0; n.vy = 0;
  });

  (function settleInitialLayout(){
    let a = 1.0;
    for(let step=0; step<180; step++){
      for(let i=0;i<ns.length;i++){
        for(let j=i+1;j<ns.length;j++){
          let dx=ns[j].x-ns[i].x, dy=ns[j].y-ns[i].y, d=Math.max(1,Math.hypot(dx,dy));
          let minD = ns[i].r + ns[j].r + 75 * densityScale;
          let f = (12000/(d*d))*a + (d<minD ? (minD-d)*0.48 : 0);
          let ox=(dx/d)*f, oy=(dy/d)*f;
          if(!ns[i].pinned){ns[i].vx-=ox;ns[i].vy-=oy;}
          if(!ns[j].pinned){ns[j].vx+=ox;ns[j].vy+=oy;}
        }
        if(!ns[i].pinned){
          const curD = Math.max(1, Math.hypot(ns[i].x, ns[i].y));
          const radialF = (ns[i].ring - curD) * 0.06 * Math.max(a, 0.25);
          ns[i].vx += (ns[i].x / curD) * radialF;
          ns[i].vy += (ns[i].y / curD) * radialF;
        }
      }
      es.forEach(e=>{
        const u=ns[e.s], v=ns[e.t];
        const targetD = u.r + v.r + 130 * densityScale;
        let dx=v.x-u.x, dy=v.y-u.y, d=Math.max(1,Math.hypot(dx,dy)), f=(d-targetD)*0.035*Math.max(a,0.2);
        if(!u.pinned){u.vx+=(dx/d)*f;u.vy+=(dy/d)*f;}
        if(!v.pinned){v.vx-=(dx/d)*f;v.vy-=(dy/d)*f;}
      });
      ns.forEach(n=>{
        if(n.pinned){n.vx=0;n.vy=0;return;}
        n.vx*=0.70; n.vy*=0.70; n.x+=n.vx; n.y+=n.vy;
      });
      a *= 0.965;
    }
  })();

  let cam={x:0,y:0,k:0.5}, targetCam={x:0,y:0,k:0.5}, animCam=false;
  let dragN=null, pan=false, ps={x:0,y:0}, sel=null, hov=null, hovEdge=null, filterLbl=null, filterSal=null;

  function renderOverview(){
    const byLbl={}, bySal={primary:0,secondary:0,detail:0}, byRel={};
    ns.forEach(n=>{byLbl[n.lbl]=(byLbl[n.lbl]||0)+1; bySal[n.sal]=(bySal[n.sal]||0)+1;});
    es.forEach(e=>byRel[e.r]=(byRel[e.r]||0)+1);
    const lTags=Object.entries(byLbl).map(([k,v])=>`<span data-lbl='${k}' style='cursor:pointer;display:inline-block;margin:2px;padding:3px 9px;border-radius:999px;background:${(ns.find(x=>x.lbl===k)||{}).col||"#a7f3d0"};color:#0f172a;font-weight:700;font-size:11px;outline:${filterLbl===k?"2px solid #fff":"none"};'>${k} (${v})</span>`).join('');
    const sTags=['primary','secondary','detail'].map(s=>`<span data-sal='${s}' style='cursor:pointer;display:inline-block;margin:2px;padding:3px 9px;border-radius:6px;background:${filterSal===s?"#38bdf8":"#262932"};color:${filterSal===s?"#0f172a":"#e5e7eb"};font-weight:700;font-size:11px;'>${s[0].toUpperCase()+s.slice(1)} (${bySal[s]||0})</span>`).join('');
    const rTags=Object.entries(byRel).map(([k,v])=>`<span style='display:inline-block;margin:2px;padding:2px 7px;border-radius:5px;background:#262932;color:#e5e7eb;font-size:10.5px;font-family:monospace;'>${k} (${v})</span>`).join('');
    side.innerHTML=`<div style='font-weight:700;font-size:15px;margin-bottom:10px;'>Results overview</div>
      <div style='font-size:11.5px;color:var(--muted);margin-bottom:4px;'>Semantic types (${ns.length}) — click to filter</div>
      <div id='lbox' style='margin-bottom:12px;'>${lTags||'No nodes yet'}</div>
      <div style='font-size:11.5px;color:var(--muted);margin-bottom:4px;'>Salience weight — click to filter</div>
      <div id='sbox' style='margin-bottom:12px;'>${sTags}</div>
      <div style='font-size:11.5px;color:var(--muted);margin-bottom:4px;'>Relationships (${es.length})</div>
      <div>${rTags||'No edges yet'}</div>`;
    document.querySelectorAll('#lbox span').forEach(el=>el.onclick=()=>{filterLbl = filterLbl===el.dataset.lbl ? null : el.dataset.lbl; renderOverview();});
    document.querySelectorAll('#sbox span').forEach(el=>el.onclick=()=>{filterSal = filterSal===el.dataset.sal ? null : el.dataset.sal; renderOverview();});
  }

  function renderDetail(n){
    const nl = String.fromCharCode(10);
    const propEntries = Object.entries(n.props || {});
    const propRows = propEntries.map(([k,v])=>`<tr style='border-bottom:1px solid #22252e;'><td style='padding:5px 0;color:var(--muted);font-family:monospace;font-size:11.5px;'>${k}</td><td style='padding:5px 0;font-weight:600;font-size:12px;'>${v}</td></tr>`).join('');
    const rels = es.filter(e=>ns[e.s]===n || ns[e.t]===n).map(e=>{
      const dir = ns[e.s]===n ? `→ ${ns[e.t].name}` : `← ${ns[e.s].name}`;
      return `<div style='padding:4px 8px;background:#121316;border-radius:5px;margin-top:4px;font-size:11.5px;font-family:monospace;'><span style='color:#93c5fd;'>${e.r}</span> <span style='color:#e5e7eb;'>${dir}</span></div>`;
    }).join('');
    const rows = (n.inst||'').split(nl).map(s=>s.trim()).filter(Boolean).map(x=>`<div style='padding:6px 8px;background:#121316;border-radius:6px;margin-top:5px;font-size:11.5px;line-height:1.4;color:#e5e7eb;'>${x}</div>`).join('');
    side.innerHTML=`<div style='font-weight:700;font-size:15px;margin-bottom:8px;'>Node details</div>
      <div style='display:flex;flex-wrap:wrap;gap:5px;margin-bottom:10px;'>
        <span style='padding:3px 10px;border-radius:999px;background:${n.col};color:#0f172a;font-weight:700;font-size:11.5px;'>${n.lbl}</span>
        <span style='padding:3px 9px;border-radius:6px;background:#262932;color:#38bdf8;font-weight:700;font-size:11px;'>H${n.rank+1} · ${n.sal}</span>
        <span style='padding:3px 8px;border-radius:6px;background:#262932;color:#a7f3d0;font-size:11px;'>conf ${Math.round((n.conf||0.95)*100)}%</span>
      </div>
      <table style='width:100%;border-collapse:collapse;font-size:12px;'>
        <tr style='border-bottom:1px solid var(--border);color:var(--muted);'><th style='text-align:left;padding:4px 0;'>Schema Key</th><th style='text-align:left;padding:4px 0;'>Value</th></tr>
        <tr style='border-bottom:1px solid #22252e;'><td style='padding:5px 0;color:var(--muted);'>atom</td><td style='padding:5px 0;font-weight:700;font-size:13px;'>"${n.name}"</td></tr>
        <tr style='border-bottom:1px solid #22252e;'><td style='padding:5px 0;color:var(--muted);'>layer</td><td style='padding:5px 0;'>${n.layer}</td></tr>
        <tr><td style='padding:5px 0;color:var(--muted);'>connections</td><td style='padding:5px 0;'>${deg[ns.indexOf(n)]||0}</td></tr>
      </table>
      <div style='margin-top:11px;font-size:11.5px;font-weight:700;color:#93c5fd;'>Attributes (Attribute → Value)</div>
      ${propRows ? `<table style='width:100%;border-collapse:collapse;margin-top:3px;'>${propRows}</table>` : "<div style='font-size:11.5px;color:#6b7280;margin-top:3px;'>No extra attributes</div>"}
      <div style='margin-top:11px;font-size:11.5px;font-weight:700;color:#93c5fd;'>Relations</div>
      ${rels || "<div style='font-size:11.5px;color:#6b7280;margin-top:3px;'>None</div>"}
      <div style='margin-top:11px;font-size:11.5px;font-weight:700;color:#93c5fd;'>Memory Instances</div>
      ${rows||"<div style='font-size:11.5px;color:#6b7280;margin-top:3px;'>Root User anchor</div>"}`;
  }
  renderOverview();

  function fitAll(smooth){
    if(!ns.length) return;
    let minX=Infinity, maxX=-Infinity, minY=Infinity, maxY=-Infinity;
    ns.forEach(n=>{
      minX=Math.min(minX, n.x - n.r - 45);
      maxX=Math.max(maxX, n.x + n.r + 45);
      minY=Math.min(minY, n.y - n.r - 45);
      maxY=Math.max(maxY, n.y + n.r + 45);
    });
    const W=cv.clientWidth||800, H=cv.clientHeight||520;
    const spanX=Math.max(240, maxX-minX), spanY=Math.max(240, maxY-minY);
    const k = Math.min(1.15, Math.max(0.20, Math.min((W*0.90)/spanX, (H*0.88)/spanY)));
    targetCam = {x:(minX+maxX)/2, y:(minY+maxY)/2, k};
    if(smooth){ animCam=true; } else { cam={...targetCam}; animCam=false; }
  }

  function resize(){
    const W=cv.clientWidth||800, H=cv.clientHeight||520, dpr=window.devicePixelRatio||1;
    cv.width=W*dpr; cv.height=H*dpr; ctx.setTransform(dpr,0,0,dpr,0,0);
  }
  let initialized = false;
  new ResizeObserver(()=>{ resize(); if(!initialized){ fitAll(false); initialized=true; } }).observe(cv);
  resize();
  fitAll(false);

  function toScreen(wx, wy, W, H){
    return { x: (wx - cam.x) * cam.k + W / 2, y: (wy - cam.y) * cam.k + H / 2 };
  }

  function rotatedAABB(cx, cy, w, h, angle){
    const c = Math.abs(Math.cos(angle)), s = Math.abs(Math.sin(angle));
    const hw = (w * c + h * s) * 0.5 + 4;
    const hh = (w * s + h * c) * 0.5 + 4;
    return { x1: cx - hw, y1: cy - hh, x2: cx + hw, y2: cy + hh };
  }

  function rectsOverlap(a, b){
    return !(a.x2 < b.x1 || a.x1 > b.x2 || a.y2 < b.y1 || a.y1 > b.y2);
  }

  function circleHitsRect(cx, cy, cr, rect){
    const nearX = Math.max(rect.x1, Math.min(cx, rect.x2));
    const nearY = Math.max(rect.y1, Math.min(cy, rect.y2));
    return Math.hypot(cx - nearX, cy - nearY) < (cr + 8);
  }

  function drawContainerResponsiveText(n, screenR, isFocused, depthAlpha){
    if(screenR < 7) return;
    const weight = n.rank === 0 ? '900' : (n.rank === 1 ? '800' : (n.rank === 2 ? '700' : '600'));
    let fs = screenR * 0.46 * (isFocused ? 1.06 : 1.0);
    const maxSafeW = Math.max(12, screenR * 2 * 0.72);
    ctx.font = `${weight} ${fs.toFixed(1)}px -apple-system,BlinkMacSystemFont,sans-serif`;
    const measuredW = ctx.measureText(n.name).width;
    if(measuredW > maxSafeW && measuredW > 0){
      fs = fs * (maxSafeW / measuredW);
    }
    fs = Math.max(7.5, fs);
    ctx.font = `${weight} ${fs.toFixed(1)}px -apple-system,BlinkMacSystemFont,sans-serif`;
    ctx.fillStyle = '#0f172a';
    ctx.globalAlpha = depthAlpha;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(n.name, 0, 0);
  }

  function draw(){
    if(animCam){
      cam.x += (targetCam.x - cam.x)*0.18;
      cam.y += (targetCam.y - cam.y)*0.18;
      cam.k += (targetCam.k - cam.k)*0.18;
      if(Math.hypot(targetCam.x-cam.x, targetCam.y-cam.y)<0.5 && Math.abs(targetCam.k-cam.k)<0.005){
        cam={...targetCam}; animCam=false;
      }
    }

    const W=cv.clientWidth||800, H=cv.clientHeight||520;
    ctx.clearRect(0,0,W,H);

    // 1. World space: subtle hierarchy rings, Neo4j-style crisp arrows, and flat modern node circles
    ctx.save();
    ctx.translate(W/2,H/2);
    ctx.scale(cam.k,cam.k);
    ctx.translate(-cam.x,-cam.y);

    [1, 2, 3, 4].forEach(rk=>{
      const r = (140 + rk * 145) * densityScale;
      ctx.save();
      ctx.beginPath();
      ctx.arc(0, 0, r, 0, Math.PI*2);
      ctx.strokeStyle = rk===1 ? 'rgba(56,189,248,0.10)' : 'rgba(255,255,255,0.035)';
      ctx.lineWidth = 1.0 / cam.k;
      ctx.setLineDash([7 / cam.k, 7 / cam.k]);
      ctx.stroke();
      ctx.restore();
    });

    const activeNode = hov || sel;
    const screenEdges = [];

    es.forEach((e, idx)=>{
      const a=ns[e.s], b=ns[e.t];
      const act = (hovEdge === idx) || (activeNode && (activeNode===a || activeNode===b));
      const edgeAlpha = activeNode ? (act ? 0.96 : 0.22) : (e.sal==='primary' ? 0.68 : (e.sal==='detail' ? 0.30 : 0.48));
      ctx.globalAlpha = edgeAlpha;

      const dx=b.x-a.x, dy=b.y-a.y, d=Math.max(1,Math.hypot(dx,dy)), ang=Math.atan2(dy,dx);
      const baseW = (e.sal==='primary' ? 2.0 : (e.sal==='detail' ? 0.9 : 1.3));
      const lw = (act ? baseW + 0.9 : baseW) / Math.pow(cam.k, 0.35);
      const headLen = (act ? 12 : 9.5) / Math.pow(cam.k, 0.35);

      const sx = a.x + Math.cos(ang)*(a.r + 1);
      const sy = a.y + Math.sin(ang)*(a.r + 1);
      // Tip stops right at target circle edge; shaft stops cleanly at triangle base (no square protrusion!)
      const tipX = b.x - Math.cos(ang)*(b.r + 1);
      const tipY = b.y - Math.sin(ang)*(b.r + 1);
      const shaftEndX = tipX - Math.cos(ang)*(headLen * 0.88);
      const shaftEndY = tipY - Math.sin(ang)*(headLen * 0.88);

      ctx.save();
      ctx.lineCap = 'butt';
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.lineTo(shaftEndX, shaftEndY);
      ctx.strokeStyle = act ? '#93c5fd' : '#64748b';
      ctx.lineWidth = lw;
      ctx.stroke();

      ctx.beginPath();
      ctx.moveTo(tipX, tipY);
      ctx.lineTo(tipX - headLen*Math.cos(ang-0.38), tipY - headLen*Math.sin(ang-0.38));
      ctx.lineTo(tipX - headLen*Math.cos(ang+0.38), tipY - headLen*Math.sin(ang+0.38));
      ctx.closePath();
      ctx.fillStyle = act ? '#93c5fd' : '#94a3b8';
      ctx.fill();
      ctx.restore();

      if(e.r){
        const sa = toScreen(sx, sy, W, H);
        const sb = toScreen(shaftEndX, shaftEndY, W, H);
        const slen = Math.hypot(sb.x - sa.x, sb.y - sa.y);
        screenEdges.push({ idx, e, sa, sb, slen, act: !!act, prio: (act ? 2000 : 0) + (e.sal==='primary' ? 300 : 0) + slen });
      }
    });

    const screenNodes = [];
    ns.forEach(n=>{
      const isFocused = (sel===n || hov===n);
      const nbr = !activeNode || isFocused || es.some(e=>(ns[e.s]===activeNode&&ns[e.t]===n)||(ns[e.t]===activeNode&&ns[e.s]===n));
      const lblMatch = !filterLbl || n.lbl===filterLbl;
      const salMatch = !filterSal || n.sal===filterSal;
      const baseDepthAlpha = n.rank <= 1 ? 1.0 : (n.rank === 2 ? 0.94 : (n.rank === 3 ? 0.86 : 0.76));
      const nodeAlpha = (nbr && lblMatch && salMatch) ? (isFocused ? 1.0 : baseDepthAlpha) : 0.38;
      ctx.globalAlpha = nodeAlpha;

      const sp = toScreen(n.x, n.y, W, H);
      const sr = n.r * cam.k;
      screenNodes.push({ n, x: sp.x, y: sp.y, r: sr, alpha: nodeAlpha, isFocused });

      if(n.rank===0){
        ctx.beginPath();
        ctx.arc(n.x, n.y, n.r + 14, 0, Math.PI*2);
        ctx.fillStyle = 'rgba(255,255,255,0.06)';
        ctx.fill();
      }
      if(isFocused){
        ctx.beginPath();
        ctx.arc(n.x, n.y, n.r + 9, 0, Math.PI*2);
        ctx.fillStyle = 'rgba(255,255,255,0.14)';
        ctx.fill();
      }
      ctx.beginPath();
      ctx.arc(n.x, n.y, n.r, 0, Math.PI*2);
      ctx.fillStyle = n.col;
      ctx.fill();
      if(isFocused){
        ctx.lineWidth = 2.5 / Math.pow(cam.k, 0.35);
        ctx.strokeStyle = 'rgba(255,255,255,0.85)';
        ctx.stroke();
      }
    });
    ctx.restore();

    // 2. Responsive container-fitted node labels in screen space
    screenNodes.forEach(sn=>{
      ctx.save();
      ctx.translate(sn.x, sn.y);
      drawContainerResponsiveText(sn.n, sn.r, sn.isFocused, sn.alpha);
      ctx.restore();
    });

    // 3. Neo4j-style Borderless Edge Labels (1er plan, pure canvas background cutout, zero ugly boxes!):
    //    - Strict importance hierarchy at ALL zoom levels:
    //        * Overview (cam.k < 0.72): clean canvas (labels appear on hover/select only)
    //        * Medium zoom (cam.k >= 0.72): Primary edges emerge first
    //        * Deep zoom (cam.k >= 1.05): Secondary edges emerge
    //        * Close-up (cam.k >= 1.45): Detail edges emerge
    const placedBoxes = [];
    const candidateT = [0.50, 0.38, 0.62, 0.28, 0.72, 0.20, 0.80];
    screenEdges.sort((a,b)=>b.prio - a.prio);

    screenEdges.forEach(item=>{
      const { e, sa, sb, slen, act } = item;
      if(activeNode && !act) return;
      if(!act){
        if(cam.k < 0.72) return;
        if(e.sal === 'secondary' && cam.k < 1.05) return;
        if(e.sal === 'detail' && cam.k < 1.45) return;
        if(slen < 95) return;
      }

      const midX = (sa.x + sb.x) * 0.5, midY = (sa.y + sb.y) * 0.5;
      const distCenter = Math.hypot(midX - W*0.5, midY - H*0.5);
      const maxR = Math.hypot(W*0.60, H*0.60);
      const perspective = act ? 1.0 : Math.max(0.45, 1.0 - (distCenter / maxR) * 0.55);

      const salFactor = e.sal==='primary' ? 1.18 : (e.sal==='detail' ? 0.84 : 1.0);
      const fs = Math.min(20, Math.max(10.5, 12.5 * Math.pow(cam.k / 0.75, 0.55) * salFactor * (act ? 1.08 : 1.0)));

      ctx.font = `${act ? '700' : '600'} ${fs.toFixed(1)}px -apple-system,BlinkMacSystemFont,sans-serif`;
      const tw = ctx.measureText(e.r).width;
      const padX = Math.max(5, fs * 0.38), padY = Math.max(2, fs * 0.18);
      const bw = tw + padX * 2, bh = fs + padY * 2;
      if(bw > slen - 14 && !act) return;

      let sAng = Math.atan2(sb.y - sa.y, sb.x - sa.x);
      if(sAng > Math.PI/2 || sAng < -Math.PI/2) sAng += Math.PI;

      let chosenPos = null;
      for(const t of candidateT){
        const px = sa.x + (sb.x - sa.x) * t;
        const py = sa.y + (sb.y - sa.y) * t;
        if(px < 24 || px > W - 24 || py < 18 || py > H - 18) continue;
        const box = rotatedAABB(px, py, bw, bh, sAng);
        const hitsCircle = screenNodes.some(sn => sn.alpha > 0.25 && circleHitsRect(sn.x, sn.y, sn.r, box));
        if(hitsCircle) continue;
        const hitsLabel = placedBoxes.some(pb => rectsOverlap(box, pb));
        if(hitsLabel) continue;
        chosenPos = { px, py, box };
        break;
      }

      if(!chosenPos) return;
      placedBoxes.push(chosenPos.box);

      ctx.save();
      ctx.translate(chosenPos.px, chosenPos.py);
      ctx.rotate(sAng);

      // Pure background knockout (#121316) so the arrow line breaks cleanly around the letters — zero boxes/borders!
      ctx.globalAlpha = 1.0;
      ctx.fillStyle = '#121316';
      ctx.fillRect(-bw*0.5, -bh*0.5, bw, bh);

      ctx.globalAlpha = act ? 1.0 : Math.min(0.95, 0.45 + perspective * 0.50);
      ctx.fillStyle = act ? '#f8fafc' : (e.sal==='primary' ? '#e2e8f0' : '#94a3b8');
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(e.r, 0, 0);
      ctx.restore();
    });

    ctx.globalAlpha = 1.0;
    requestAnimationFrame(draw);
  }
  requestAnimationFrame(draw);

  function toW(sx,sy){return{x:(sx-(cv.clientWidth||800)/2)/cam.k+cam.x, y:(sy-(cv.clientHeight||520)/2)/cam.k+cam.y};}
  function distToSegment(px, py, x1, y1, x2, y2){
    const l2 = (x2-x1)**2 + (y2-y1)**2;
    if(l2 === 0) return Math.hypot(px-x1, py-y1);
    let t = ((px-x1)*(x2-x1) + (py-y1)*(y2-y1)) / l2;
    t = Math.max(0, Math.min(1, t));
    return Math.hypot(px - (x1 + t*(x2-x1)), py - (y1 + t*(y2-y1)));
  }

  cv.onwheel=ev=>{
    ev.preventDefault();
    animCam=false;
    const r=cv.getBoundingClientRect();
    const mx=ev.clientX-r.left, my=ev.clientY-r.top;
    const before=toW(mx,my);
    const factor = ev.deltaY>0 ? 0.88 : 1.14;
    cam.k = Math.min(3.5, Math.max(0.16, cam.k * factor));
    cam.x = before.x - (mx - (cv.clientWidth||800)/2)/cam.k;
    cam.y = before.y - (my - (cv.clientHeight||520)/2)/cam.k;
  };
  document.getElementById('zin').onclick=()=>{animCam=false;cam.k=Math.min(3.5,cam.k*1.25);};
  document.getElementById('zout').onclick=()=>{animCam=false;cam.k=Math.max(0.16,cam.k*0.80);};
  document.getElementById('zfit').onclick=()=>{fitAll(true);toast.textContent='Fit screen (100%)';};
  document.getElementById('zfull').onclick=()=>{
    if(!document.fullscreenElement){
      (wrap.requestFullscreen || wrap.webkitRequestFullscreen).call(wrap);
      toast.textContent='Fullscreen mode (press Esc to exit)';
    } else {
      (document.exitFullscreen || document.webkitExitFullscreen).call(document);
    }
  };
  document.addEventListener('fullscreenchange', ()=>{ setTimeout(()=>{ resize(); fitAll(true); }, 80); });

  cv.onmousedown=ev=>{
    const r=cv.getBoundingClientRect(),w=toW(ev.clientX-r.left,ev.clientY-r.top);
    const hit=ns.slice().reverse().find(n=>Math.hypot(n.x-w.x,n.y-w.y)<=n.r);
    if(hit){
      dragN=hit;
      sel=hit;
      renderDetail(hit);
      cv.style.cursor='grabbing';
    } else {
      sel=null;
      renderOverview();
      pan=true;
      ps={x:ev.clientX,y:ev.clientY};
      cv.style.cursor='grabbing';
    }
  };
  window.onmousemove=ev=>{
    const r=cv.getBoundingClientRect(),w=toW(ev.clientX-r.left,ev.clientY-r.top);
    if(dragN){
      dragN.x=w.x;
      dragN.y=w.y;
      dragN.pinned=true;
    } else if(pan){
      animCam=false;
      cam.x-=(ev.clientX-ps.x)/cam.k; cam.y-=(ev.clientY-ps.y)/cam.k; ps={x:ev.clientX,y:ev.clientY};
    } else {
      hov=ns.slice().reverse().find(n=>Math.hypot(n.x-w.x,n.y-w.y)<=n.r)||null;
      hovEdge = null;
      if(!hov){
        let bestD = 10 / cam.k;
        es.forEach((e, idx)=>{
          const a=ns[e.s], b=ns[e.t];
          const d = distToSegment(w.x, w.y, a.x, a.y, b.x, b.y);
          if(d < bestD){ bestD = d; hovEdge = idx; }
        });
      }
      cv.style.cursor=(hov || hovEdge!==null)?'pointer':'grab';
    }
  };
  window.onmouseup=()=>{dragN=null;pan=false;cv.style.cursor='grab';};
</script>"""
    return tpl.replace("__NS__", json.dumps(vn)).replace("__ES__", json.dumps(ve))


def render_graph(nodes: list[dict], edges: list[dict], height: int = 620):
    import streamlit.components.v1 as components
    html_str = render_graph_html(nodes, edges)
    return components.html(html_str, height=height, scrolling=False)
