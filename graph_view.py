import json

PALETTE = {"User": "#ffffff", "Domain": "#38bdf8", "Concept": "#a7f3d0", "Location": "#fde68a", "Person": "#f472b6"}

def render_graph_html(nodes: list[dict], edges: list[dict]) -> str:
    vn, imap = [], {}
    for n in nodes:
        lr = n.get("lbl")
        lbl = lr[0] if isinstance(lr, list) and lr else (lr or "Concept")
        nm = n.get("name") or ""
        if not nm or nm in imap:
            continue
        imap[nm] = len(vn)
        vn.append({
            "id": 100 + len(vn),
            "name": nm,
            "lbl": lbl,
            "inst": n.get("inst") or "",
            "col": PALETTE.get(lbl, "#a7f3d0")
        })
    ve = [
        {"s": imap[e["s"]], "t": imap[e["t"]], "r": e.get("r", "")}
        for e in edges
        if e.get("s") in imap and e.get("t") in imap
    ]
    tpl = """<div id='w' style='--bg:#121316;--panel:#181a20;--border:#2a2d37;--text:#f3f4f6;--muted:#9ca3af;display:flex;flex-wrap:wrap;width:100%;height:34rem;min-height:34rem;box-sizing:border-box;background:var(--bg);border-radius:12px;overflow:hidden;font-family:-apple-system,BlinkMacSystemFont,sans-serif;border:1px solid var(--border);'>
  <div style='position:relative;flex:1 1 560px;height:100%;min-height:0;box-sizing:border-box;'>
    <canvas id='cv' style='width:100%;height:100%;min-height:0;box-sizing:border-box;display:block;cursor:grab;'></canvas>
    <div id='toast' style='position:absolute;bottom:14px;left:14px;background:rgba(30,33,41,0.88);color:#d1d5db;font-size:11.5px;padding:5px 11px;border-radius:8px;'>Zoom in or hover/click a node to reveal edge labels</div>
    <div id='ctrl-bar' style='position:absolute;bottom:14px;right:14px;display:flex;flex-direction:row;align-items:center;gap:8px;'>
      <button id='zin' title='Zoom in' style='width:34px;height:34px;border-radius:8px;background:rgba(24,26,32,0.92);border:1px solid var(--border);color:var(--text);cursor:pointer;font-size:16px;display:flex;align-items:center;justify-content:center;transition:background 0.15s;' onmouseover="this.style.background='#262932'" onmouseout="this.style.background='rgba(24,26,32,0.92)'">+</button>
      <button id='zout' title='Zoom out' style='width:34px;height:34px;border-radius:8px;background:rgba(24,26,32,0.92);border:1px solid var(--border);color:var(--text);cursor:pointer;font-size:16px;display:flex;align-items:center;justify-content:center;transition:background 0.15s;' onmouseover="this.style.background='#262932'" onmouseout="this.style.background='rgba(24,26,32,0.92)'">−</button>
      <button id='zfit' title='Fit screen (100%)' style='height:34px;padding:0 11px;border-radius:8px;background:rgba(24,26,32,0.92);border:1px solid var(--border);color:var(--text);cursor:pointer;font-size:11.5px;font-weight:600;display:flex;align-items:center;justify-content:center;transition:background 0.15s;' onmouseover="this.style.background='#262932'" onmouseout="this.style.background='rgba(24,26,32,0.92)'">100%</button>
      <button id='zfull' title='Toggle fullscreen' style='width:34px;height:34px;border-radius:8px;background:rgba(24,26,32,0.92);border:1px solid var(--border);color:var(--text);cursor:pointer;font-size:14px;display:flex;align-items:center;justify-content:center;transition:background 0.15s;' onmouseover="this.style.background='#262932'" onmouseout="this.style.background='rgba(24,26,32,0.92)'">⛶</button>
    </div>
  </div>
  <div id='side' style='flex:0 1 280px;min-width:240px;height:100%;background:var(--panel);border-left:1px solid var(--border);padding:16px;color:var(--text);box-sizing:border-box;overflow-y:auto;'></div>
</div>
<script>
  const wEl=document.getElementById('w'), ns=__NS__, es=__ES__, cv=document.getElementById('cv'), ctx=cv.getContext('2d'), side=document.getElementById('side'), toast=document.getElementById('toast');
  const deg=new Array(ns.length).fill(0); es.forEach(e=>{deg[e.s]++;deg[e.t]++;});
  ns.forEach((n,i)=>{
    n.r = n.name==='Me' ? 32 : Math.max(24, Math.min(34, 15 + n.name.length * 1.4));
    const a=i*2.399963, rad=n.name==='Me'?0:190 + Math.sqrt(i)*75;
    n.x=Math.cos(a)*rad; n.y=Math.sin(a)*rad; n.vx=0; n.vy=0;
  });
  let cam={x:0,y:0,k:ns.length<=15?0.62:0.45}, dragN=null, pan=false, ps={x:0,y:0}, sel=null, hov=null, alpha=1.0, filterLbl=null;

  function renderOverview(){
    const byLbl={}, byRel={};
    ns.forEach(n=>byLbl[n.lbl]=(byLbl[n.lbl]||0)+1);
    es.forEach(e=>byRel[e.r]=(byRel[e.r]||0)+1);
    const lTags=Object.entries(byLbl).map(([k,v])=>`<span data-lbl='${k}' style='cursor:pointer;display:inline-block;margin:2px;padding:3px 10px;border-radius:999px;background:${(ns.find(x=>x.lbl===k)||{}).col||"#a7f3d0"};color:#0f172a;font-weight:700;font-size:11.5px;outline:${filterLbl===k?"2px solid #fff":"none"};'>${k} (${v})</span>`).join('');
    const rTags=Object.entries(byRel).map(([k,v])=>`<span style='display:inline-block;margin:2px;padding:3px 8px;border-radius:5px;background:#262932;color:#e5e7eb;font-size:11px;font-family:monospace;'>${k} (${v})</span>`).join('');
    side.innerHTML=`<div style='font-weight:700;font-size:15px;margin-bottom:12px;'>Results overview</div><div style='font-size:12px;color:var(--muted);margin-bottom:5px;'>Nodes (${ns.length}) — click tag to filter</div><div id='lbox' style='margin-bottom:14px;'>${lTags||'No nodes yet'}</div><div style='font-size:12px;color:var(--muted);margin-bottom:5px;'>Relationships (${es.length})</div><div>${rTags||'No edges yet'}</div>`;
    document.querySelectorAll('#lbox span').forEach(el=>el.onclick=()=>{filterLbl = filterLbl===el.dataset.lbl ? null : el.dataset.lbl; renderOverview();});
  }

  function renderDetail(n){
    const nl = String.fromCharCode(10);
    const rows = (n.inst||'').split(nl).map(s=>s.trim()).filter(Boolean).map(x=>`<div style='padding:6px 8px;background:#121316;border-radius:6px;margin-top:5px;font-size:11.5px;line-height:1.4;color:#e5e7eb;'>${x}</div>`).join('');
    side.innerHTML=`<div style='font-weight:700;font-size:15px;margin-bottom:10px;'>Node details</div><span style='display:inline-block;padding:3px 11px;border-radius:999px;background:${n.col};color:#0f172a;font-weight:700;font-size:11.5px;'>${n.lbl}</span><table style='width:100%;border-collapse:collapse;margin-top:12px;font-size:12.5px;'><tr style='border-bottom:1px solid var(--border);color:var(--muted);'><th style='text-align:left;padding:5px 0;'>Key</th><th style='text-align:left;padding:5px 0;'>Value</th></tr><tr style='border-bottom:1px solid #22252e;'><td style='padding:6px 0;color:var(--muted);'>id</td><td style='padding:6px 0;font-family:monospace;'>${n.id}</td></tr><tr style='border-bottom:1px solid #22252e;'><td style='padding:6px 0;color:var(--muted);'>name</td><td style='padding:6px 0;font-weight:700;'>"${n.name}"</td></tr><tr><td style='padding:6px 0;color:var(--muted);'>degree</td><td style='padding:6px 0;'>${deg[ns.indexOf(n)]||0} connections</td></tr></table><div style='margin-top:12px;font-size:12px;color:var(--muted);'>Memory Instances</div>${rows||"<div style='font-size:11.5px;color:#6b7280;margin-top:4px;'>Core atomic concept node</div>"}`;
  }
  renderOverview();

  function resize(){const W=cv.clientWidth||800,H=cv.clientHeight||520,dpr=window.devicePixelRatio||1;cv.width=W*dpr;cv.height=H*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);}
  new ResizeObserver(resize).observe(cv); resize();

  function fitAll(smooth){
    if(!ns.length){cam={x:0,y:0,k:0.75};return;}
    let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity;
    ns.forEach(n=>{minX=Math.min(minX,n.x-n.r-45);maxX=Math.max(maxX,n.x+n.r+45);minY=Math.min(minY,n.y-n.r-45);maxY=Math.max(maxY,n.y+n.r+45);});
    const W=cv.clientWidth||800, H=cv.clientHeight||520;
    const kx=W/Math.max(200,maxX-minX), ky=H/Math.max(200,maxY-minY);
    const tk=Math.min(1.05,Math.max(0.25,Math.min(kx,ky)*0.9));
    const tx=(minX+maxX)/2, ty=(minY+maxY)/2;
    if(smooth){cam.x+=(tx-cam.x)*0.18;cam.y+=(ty-cam.y)*0.18;cam.k+=(tk-cam.k)*0.18;}
    else{cam={x:tx,y:ty,k:tk};}
  }

  function ptSegDist(px,py,ax,ay,bx,by){
    const dx=bx-ax, dy=by-ay, l2=dx*dx+dy*dy;
    if(l2===0) return Math.hypot(px-ax,py-ay);
    const t=Math.max(0.15,Math.min(0.85,((px-ax)*dx+(py-ay)*dy)/l2));
    return Math.hypot(px-(ax+t*dx),py-(ay+t*dy));
  }

  let autoFitted=false;
  function tick(){
    if(alpha>0.01 || dragN){
      for(let i=0;i<ns.length;i++){
        for(let j=i+1;j<ns.length;j++){
          let dx=ns[j].x-ns[i].x, dy=ns[j].y-ns[i].y, d=Math.max(1,Math.hypot(dx,dy)), minD=ns[i].r+ns[j].r+95;
          let f=(9800/(d*d))*alpha + (d<minD?(minD-d)*0.45:0);
          let ox=(dx/d)*f, oy=(dy/d)*f;
          if(ns[i]!==dragN){ns[i].vx-=ox;ns[i].vy-=oy;}
          if(ns[j]!==dragN){ns[j].vx+=ox;ns[j].vy+=oy;}
        }
        if(ns[i]!==dragN){ns[i].vx-=ns[i].x*0.007*alpha; ns[i].vy-=ns[i].y*0.007*alpha;}
      }
      es.forEach(e=>{
        const a=ns[e.s], b=ns[e.t], targetD=a.r+b.r+165;
        let dx=b.x-a.x, dy=b.y-a.y, d=Math.max(1,Math.hypot(dx,dy)), f=(d-targetD)*0.036*Math.max(alpha,0.22);
        if(a!==dragN){a.vx+=(dx/d)*f;a.vy+=(dy/d)*f;}
        if(b!==dragN){b.vx-=(dx/d)*f;b.vy-=(dy/d)*f;}
        ns.forEach((n,idx)=>{
          if(idx===e.s || idx===e.t || n===dragN) return;
          const dist=ptSegDist(n.x,n.y,a.x,a.y,b.x,b.y), safe=n.r+44;
          if(dist<safe){
            const mx=(a.x+b.x)/2, my=(a.y+b.y)/2, vx=n.x-mx, vy=n.y-my, vd=Math.max(1,Math.hypot(vx,vy));
            n.vx+=(vx/vd)*(safe-dist)*0.32; n.vy+=(vy/vd)*(safe-dist)*0.32;
          }
        });
      });
      ns.forEach(n=>{if(n===dragN){n.vx=0;n.vy=0;return;}n.vx*=0.74;n.vy*=0.74;n.x+=n.vx;n.y+=n.vy;});
      if(!dragN){
        alpha*=0.955;
        if(!autoFitted && alpha<0.25) fitAll(true);
        if(alpha<=0.01 && !autoFitted){fitAll(false);autoFitted=true;}
      }
    }
  }

  function drawEdgeText(text, x, y, rot, active){
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(rot);
    ctx.font = active ? '600 10.5px -apple-system,BlinkMacSystemFont,sans-serif' : '500 9.5px -apple-system,BlinkMacSystemFont,sans-serif';
    const w = ctx.measureText(text).width + 8, h = 13;
    ctx.fillStyle = '#121316';
    ctx.fillRect(-w/2, -h/2, w, h);
    ctx.fillStyle = active ? '#e2e8f0' : '#94a3b8';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, 0, 0.5);
    ctx.restore();
  }

  function rectsOverlap(a, b){
    return !(a.x + a.w/2 < b.x - b.w/2 || a.x - a.w/2 > b.x + b.w/2 || a.y + a.h/2 < b.y - b.h/2 || a.y - a.h/2 > b.y + b.h/2);
  }

  function draw(){
    tick();
    const W=cv.clientWidth||800, H=cv.clientHeight||520;
    ctx.clearRect(0,0,W,H);
    ctx.save(); ctx.translate(W/2,H/2); ctx.scale(cam.k,cam.k); ctx.translate(-cam.x,-cam.y);

    const pairMap = {};
    es.forEach((e, idx)=>{
      const k = e.s < e.t ? `${e.s}_${e.t}` : `${e.t}_${e.s}`;
      (pairMap[k] = pairMap[k] || []).push(idx);
    });

    const zoomFade = Math.max(0, Math.min(1, (cam.k - 0.72) / 0.35));
    const focusNode = sel || hov;
    const labelJobs = [];

    es.forEach((e, idx)=>{
      const a=ns[e.s], b=ns[e.t], act=focusNode&&(focusNode===a||focusNode===b);
      const k = e.s < e.t ? `${e.s}_${e.t}` : `${e.t}_${e.s}`;
      const group = pairMap[k], pos = group.indexOf(idx), count = group.length;
      const dirSign = e.s < e.t ? 1 : -1;
      const curveOffset = count > 1 ? (pos - (count - 1) / 2) * 46 * dirSign : 0;

      const dx = b.x - a.x, dy = b.y - a.y, dist = Math.max(1, Math.hypot(dx, dy));
      const nx = -dy / dist, ny = dx / dist;
      const cpx = (a.x + b.x) / 2 + nx * curveOffset;
      const cpy = (a.y + b.y) / 2 + ny * curveOffset;

      ctx.globalAlpha = (focusNode && !act) ? 0.12 : 0.75;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      if(curveOffset === 0) ctx.lineTo(b.x, b.y);
      else ctx.quadraticCurveTo(cpx, cpy, b.x, b.y);
      ctx.strokeStyle = act ? '#94a3b8' : '#525866';
      ctx.lineWidth = act ? 1.8 : 1.1;
      ctx.stroke();

      const endAng = curveOffset === 0 ? Math.atan2(dy, dx) : Math.atan2(b.y - cpy, b.x - cpx);
      const ax = b.x - Math.cos(endAng) * (b.r + 2), ay = b.y - Math.sin(endAng) * (b.r + 2);
      ctx.beginPath();
      ctx.moveTo(ax, ay);
      ctx.lineTo(ax - 7 * Math.cos(endAng - 0.35), ay - 7 * Math.sin(endAng - 0.35));
      ctx.lineTo(ax - 7 * Math.cos(endAng + 0.35), ay - 7 * Math.sin(endAng + 0.35));
      ctx.closePath();
      ctx.fillStyle = act ? '#94a3b8' : '#64748b';
      ctx.fill();

      const visAlpha = act ? 1.0 : (focusNode ? 0 : zoomFade);
      const screenLen = dist * cam.k;
      if(visAlpha > 0.05 && (act || screenLen > 75)){
        const tShift = (count === 1) ? (0.5 + ((idx % 3) - 1) * 0.09) : 0.5;
        const lx = (1 - tShift)*(1 - tShift)*a.x + 2*(1 - tShift)*tShift*cpx + tShift*tShift*b.x;
        const ly = (1 - tShift)*(1 - tShift)*a.y + 2*(1 - tShift)*tShift*cpy + tShift*tShift*b.y;
        let rot = Math.atan2(dy, dx);
        if(rot > Math.PI/2 || rot < -Math.PI/2) rot += Math.PI;
        labelJobs.push({text: e.r, x: lx, y: ly, rot: rot, act: act, alpha: visAlpha, w: e.r.length * 6.5 + 10, h: 16});
      }
    });

    const placed = [];
    labelJobs.sort((a,b)=>(b.act?1:0)-(a.act?1:0)).forEach(j=>{
      if(!j.act && placed.some(p=>rectsOverlap(p, j))) return;
      placed.push(j);
      ctx.globalAlpha = j.alpha;
      drawEdgeText(j.text, j.x, j.y, j.rot, j.act);
    });

    ns.forEach(n=>{
      const isSel=(sel===n||hov===n);
      const nbr=!focusNode||isSel||es.some(e=>(ns[e.s]===focusNode&&ns[e.t]===n)||(ns[e.t]===focusNode&&ns[e.s]===n));
      const lblMatch=!filterLbl || n.lbl===filterLbl;
      ctx.globalAlpha = (nbr && lblMatch) ? 1.0 : 0.16;
      if(isSel){ctx.beginPath();ctx.arc(n.x,n.y,n.r+5,0,Math.PI*2);ctx.fillStyle='rgba(255,255,255,0.12)';ctx.fill();}
      ctx.beginPath(); ctx.arc(n.x,n.y,n.r,0,Math.PI*2);
      ctx.fillStyle=n.col; ctx.fill();
      ctx.fillStyle='#0f172a'; ctx.font='700 11px -apple-system,BlinkMacSystemFont,sans-serif'; ctx.textAlign='center'; ctx.textBaseline='middle';
      if(n.name.length > 8 && n.name.length <= 14){
        const mid=Math.ceil(n.name.length/2);
        ctx.fillText(n.name.slice(0,mid),n.x,n.y-6);
        ctx.fillText(n.name.slice(mid),n.x,n.y+6);
      } else { ctx.fillText(n.name,n.x,n.y); }
    });
    ctx.globalAlpha=1.0; ctx.restore();
    requestAnimationFrame(draw);
  }
  requestAnimationFrame(draw);

  function toW(sx,sy){return{x:(sx-(cv.clientWidth||800)/2)/cam.k+cam.x, y:(sy-(cv.clientHeight||520)/2)/cam.k+cam.y};}
  cv.onwheel=ev=>{ev.preventDefault();cam.k=Math.min(3.5,Math.max(0.2,cam.k*(ev.deltaY>0?0.9:1.1)));};
  document.getElementById('zin').onclick=()=>{cam.k=Math.min(3.5,cam.k*1.25);};
  document.getElementById('zout').onclick=()=>{cam.k=Math.max(0.2,cam.k*0.8);};
  document.getElementById('zfit').onclick=()=>{fitAll(false);toast.textContent='Fit screen (100%)';};
  document.getElementById('zfull').onclick=()=>{
    if(!document.fullscreenElement){
      (wEl.requestFullscreen||wEl.webkitRequestFullscreen).call(wEl);
    }else{
      (document.exitFullscreen||document.webkitExitFullscreen).call(document);
    }
  };
  document.addEventListener('fullscreenchange',()=>{setTimeout(()=>fitAll(false),80);});
  cv.ondblclick=ev=>{const r=cv.getBoundingClientRect(),w=toW(ev.clientX-r.left,ev.clientY-r.top);const hit=ns.slice().reverse().find(n=>Math.hypot(n.x-w.x,n.y-w.y)<=n.r);if(hit){alpha=0.8;toast.textContent='Nothing to add: every neighbour is drawn';}};
  cv.onmousedown=ev=>{const r=cv.getBoundingClientRect(),w=toW(ev.clientX-r.left,ev.clientY-r.top);const hit=ns.slice().reverse().find(n=>Math.hypot(n.x-w.x,n.y-w.y)<=n.r);if(hit){dragN=hit;sel=hit;alpha=0.45;renderDetail(hit);cv.style.cursor='grabbing';}else{sel=null;renderOverview();pan=true;ps={x:ev.clientX,y:ev.clientY};cv.style.cursor='grabbing';}};
  window.onmousemove=ev=>{const r=cv.getBoundingClientRect(),w=toW(ev.clientX-r.left,ev.clientY-r.top);if(dragN){dragN.x=w.x;dragN.y=w.y;}else if(pan){cam.x-=(ev.clientX-ps.x)/cam.k;cam.y-=(ev.clientY-ps.y)/cam.k;ps={x:ev.clientX,y:ev.clientY};}else{hov=ns.slice().reverse().find(n=>Math.hypot(n.x-w.x,n.y-w.y)<=n.r)||null;cv.style.cursor=hov?'pointer':'grab';}};
  window.onmouseup=()=>{dragN=null;pan=false;cv.style.cursor='grab';};
</script>"""
    return tpl.replace("__NS__", json.dumps(vn)).replace("__ES__", json.dumps(ve))
