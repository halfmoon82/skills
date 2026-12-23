#!/usr/bin/env python3
"""render_metro.py — 由结构化 JSON 渲染自然地铁拓扑图（离线单文件 HTML，纯标准库）。

用法：
  python3 render_metro.py spec.json -o runtime-metro.html

规格字段见 references/spec-format.md。生成的 HTML 无任何外部资源依赖。
"""
import argparse
import json
import math
from xml.sax.saxutils import escape, quoteattr

STATUS_COLOR = {"partial": "#d97706", "unreachable": "#dc2626", "stub": "#b91c1c", "ok": None}


def scolor(status, fallback):
    return STATUS_COLOR.get(status) or fallback


def rounded_path(pts, r=11.0):
    pts = [[float(x), float(y)] for x, y in pts]
    if len(pts) < 2:
        return ""
    d = f"M {pts[0][0]:g},{pts[0][1]:g}"
    for i in range(1, len(pts) - 1):
        ax, ay = pts[i - 1]
        bx, by = pts[i]
        cx, cy = pts[i + 1]
        v1x, v1y = bx - ax, by - ay
        v2x, v2y = cx - bx, cy - by
        l1, l2 = math.hypot(v1x, v1y), math.hypot(v2x, v2y)
        if l1 == 0 or l2 == 0:
            continue
        rr = min(r, l1 * 0.45, l2 * 0.45)
        p1x, p1y = bx - v1x / l1 * rr, by - v1y / l1 * rr
        p2x, p2y = bx + v2x / l2 * rr, by + v2y / l2 * rr
        d += f" L {p1x:.1f},{p1y:.1f} Q {bx:g},{by:g} {p2x:.1f},{p2y:.1f}"
    d += f" L {pts[-1][0]:g},{pts[-1][1]:g}"
    return d


def halo_text(x, y, text, size=10.4, weight=700, fill="#1b2430", anchor="middle"):
    common = f'x="{x:g}" y="{y:g}" text-anchor={quoteattr(anchor)} dominant-baseline="middle" font-size="{size:g}" font-weight="{weight}"'
    t1 = f'<text {common} fill="none" stroke="#f7fafc" stroke-width="4.6" stroke-linejoin="round">{escape(str(text))}</text>'
    t2 = f'<text {common} fill={quoteattr(fill)}>{escape(str(text))}</text>'
    return t1 + t2


def longest_seg_mid(pts):
    best = None
    best_l = -1
    for a, b in zip(pts[:-1], pts[1:]):
        l = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
        if l > best_l:
            best_l = l
            best = (a, b)
    a, b = best
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def build_html(spec):
    title = spec.get("title") or "运行时自然地铁图"
    subtitle = spec.get("subtitle") or "按共享数据交换枢纽与真实事件流向绘制的拓扑图"
    lines = spec.get("lines") or []
    hubs = spec.get("hubs") or []
    stations = spec.get("stations") or []
    tracks = spec.get("tracks") or []
    breaks = spec.get("breaks") or []
    W, H = int(spec.get("width", 1760)), int(spec.get("height", 1200))

    lmap = {l["id"]: l for l in lines}

    # track svg parts & gate positions
    svg_tracks_bottom, svg_tracks_top, svg_gates, svg_trains_meta = [], [], [], []
    for t in tracks:
        tid = t["id"]
        kind = t.get("kind", "solid")
        pid = "p-" + tid
        d = rounded_path(t["pts"])
        base_col = lmap[t["line"]]["color"]
        if kind == "solid":
            svg_tracks_top.append(
                f'<path id="{pid}" d="{d}" class="track-base" data-tid="{tid}" stroke="{base_col}" stroke-width="4.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
                f'<path d="{d}" class="track-flow" data-tid="{tid}" stroke="#ffffff" stroke-width="2" stroke-dasharray="10 42" fill="none" opacity="0.6"/>'
            )
            svg_trains_meta.append({"path": pid, "color": base_col, "lines": [t["line"]], "speed": 0.075, "phase": 0.1 * (len(svg_trains_meta) % 7)})
        elif kind == "dashed":
            svg_tracks_bottom.append(
                f'<path id="{pid}" d="{d}" class="track-dash" data-tid="{tid}" stroke="{base_col}" stroke-width="2.6" stroke-dasharray="7 6" fill="none" stroke-linecap="round" opacity="0.85"/>'
            )
        elif kind == "fake":
            svg_tracks_bottom.append(
                f'<path id="{pid}" d="{d}" class="track-dash" data-tid="{tid}" stroke="#d97706" stroke-width="3" stroke-dasharray="9 6" fill="none" stroke-linecap="round" opacity="0.9"/>'
            )
            svg_trains_meta.append({"path": pid, "color": "#d97706", "lines": [t["line"]], "speed": 0.055, "phase": 0.35})
        else:  # broken
            svg_tracks_bottom.append(
                f'<path id="{pid}" d="{d}" class="track-base" data-tid="{tid}" stroke="#ef4444" stroke-width="3" stroke-dasharray="6 6" fill="none" stroke-linecap="round" opacity="0.8"/>'
            )
        # label on track
        label = t.get("label")
        if label:
            if t.get("lx") is not None and t.get("ly") is not None:
                lx, ly = t["lx"], t["ly"]
            else:
                mx, my = longest_seg_mid(t["pts"])
                lx, ly = mx, my - 18
            col = {"broken": "#dc2626", "fake": "#b45309"}.get(kind, base_col)
            svg_tracks_top.append(
                f'<g class="lbl-g" data-lines="{t["line"]}">' + halo_text(lx, ly, label, size=10.0, fill=col) + "</g>"
            )
        # break gate markers
        if kind == "broken":
            gpos = t.get("gate") or list(longest_seg_mid(t["pts"]))
            t["_gate"] = gpos
            svg_gates.append(
                f'<g class="st-g" data-gid="gate-{tid}" data-lines="{t["line"]}" style="cursor:pointer">'
                f'<circle cx="{gpos[0]:g}" cy="{gpos[1]:g}" r="7.5" fill="#dc2626" stroke="#fff" stroke-width="2"/>'
                f'<text x="{gpos[0]:g}" y="{gpos[1] + 0.5:g}" text-anchor="middle" dominant-baseline="middle" font-size="10.5" font-weight="800" fill="#fff" pointer-events="none">✕</text></g>'
            )

    # hubs
    svg_hubs, svg_hub_labels = [], []
    for h in hubs:
        hid = h["id"]
        lines_h = h.get("lines") or []
        lattr = ",".join(lines_h)
        col0 = lmap[lines_h[0]]["color"] if lines_h else "#334155"
        sc = scolor(h.get("status", "ok"), "#334155")
        shape = h.get("shape", "ring")
        x, y = h.get("x", 0), h.get("y", 0)
        svg_hubs.append(f'<g class="st-g" data-hid="{hid}" data-lines="{lattr}" style="cursor:pointer">')
        if shape == "perm":
            svg_hubs.append(f'<circle cx="{x}" cy="{y}" r="13" fill="#fff" stroke="#1b2430" stroke-width="3"/>')
            svg_hubs.append(f'<circle cx="{x}" cy="{y}" r="6" fill="{sc if sc != "#334155" else col0}" stroke="#fff" stroke-width="1.6" pointer-events="none"/>')
        elif shape == "capsule":
            y1, y2 = h["y1"], h["y2"]
            hh = (y2 - y1) + 22
            ym = (y1 + y2) / 2
            svg_hubs.append(f'<rect x="{x - 10}" y="{y1 - 11}" width="20" height="{hh:g}" rx="10" fill="#fff" stroke="#334155" stroke-width="2.8"/>')
            svg_hubs.append(f'<circle cx="{x}" cy="{ym:g}" r="4" fill="{sc if sc != "#334155" else col0}" pointer-events="none"/>')
            y = ym
        else:
            svg_hubs.append(f'<circle cx="{x}" cy="{y}" r="9.5" fill="#fff" stroke="{sc}" stroke-width="2.6"/>')
            svg_hubs.append(f'<circle cx="{x}" cy="{y}" r="3.6" fill="{sc}" pointer-events="none"/>')
        svg_hubs.append("</g>")
        lx = h.get("lx", x)
        ly = h.get("ly", (h.get("y2", y) + 34) if shape == "capsule" else y + 30)
        anc = h.get("anchor", "middle")
        tcol = "#b91c1c" if h.get("status") in ("unreachable", "stub") else "#1b2430"
        svg_hub_labels.append(f'<g class="lbl-g" data-lines="{lattr}">' + halo_text(lx, ly, h["name"], size=11, weight=800, fill=tcol, anchor=anc) + halo_text(lx, ly + 16, h.get("sub", ""), size=9.4, weight=600, fill=sc if sc != "#334155" else "#647184", anchor=anc) + "</g>")

    # stations
    svg_st, svg_st_labels = [], []
    for s in stations:
        sid, lid = s["id"], s["line"]
        base_col = lmap[lid]["color"]
        sc = scolor(s.get("status", "ok"), base_col)
        shape = s.get("shape", "ring")
        x, y = s["x"], s["y"]
        svg_st.append(f'<g class="st-g" data-sid="{sid}" data-lines="{lid}" style="cursor:pointer">')
        if shape == "missing":
            svg_st.append(f'<rect x="{x - 8}" y="{y - 8}" width="16" height="16" rx="3" fill="#fee2e2" stroke="#dc2626" stroke-width="2.4"/>')
            svg_st.append(f'<text x="{x}" y="{y + 0.5}" text-anchor="middle" dominant-baseline="middle" font-size="11" font-weight="800" fill="#dc2626" pointer-events="none">✕</text>')
        elif shape == "stub":
            svg_st.append(f'<rect x="{x - 7}" y="{y - 7}" width="14" height="14" rx="2" fill="#fee2e2" stroke="#b91c1c" stroke-width="2.2" transform="rotate(45 {x} {y})"/>')
        else:
            svg_st.append(f'<circle cx="{x}" cy="{y}" r="5.6" fill="#fff" stroke="{sc}" stroke-width="2.6"/>')
            svg_st.append(f'<circle cx="{x}" cy="{y}" r="2" fill="{sc}" pointer-events="none"/>')
            if shape == "terminal":
                svg_st.append(f'<line x1="{x + 10}" y1="{y - 7}" x2="{x + 10}" y2="{y + 7}" stroke="{sc}" stroke-width="2.8" stroke-linecap="round"/>')
        svg_st.append("</g>")
        lx, ly, anc = s.get("lx", x), s.get("ly", y - 18), s.get("anchor", "middle")
        dist = math.hypot(lx - x, ly - y)
        leader = ""
        if dist > 38:
            ratio = (dist - 16) / dist
            leader = f'<line x1="{x}" y1="{y}" x2="{x + (lx - x) * ratio:.1f}" y2="{y + (ly - y) * ratio:.1f}" stroke="#cbd5e1" stroke-width="1.1" pointer-events="none"/>'
        tcol = "#b91c1c" if s.get("status") in ("unreachable", "stub") else "#1b2430"
        sub_t = halo_text(lx, ly + 15, s["sub"], size=9, weight=600, fill=sc if s.get("status") != "ok" else "#647184", anchor=anc) if s.get("sub") else ""
        svg_st_labels.append(leader + f'<g class="lbl-g" data-lines="{lid}">' + halo_text(lx, ly, s["title"], size=10.4, weight=700, fill=tcol, anchor=anc) + sub_t + "</g>")

    # line badges optional on track start
    svg_badges = []
    for l in lines:
        if l.get("badge"):
            bx, by = l["badge"]
            svg_badges.append(
                f'<g class="lbl-g" style="cursor:pointer" data-badge="{l["id"]}" data-lines="{l["id"]}">'
                f'<rect x="{bx - 22}" y="{by - 10}" width="44" height="20" rx="10" fill="{l["color"]}"/>'
                f'<text x="{bx}" y="{by}" text-anchor="middle" dominant-baseline="middle" font-size="9.8" font-weight="750" fill="#fff" pointer-events="none">{escape(l.get("num", l["name"][:3]))}</text></g>'
            )

    # trains markup
    svg_trains = "".join(
        f'<g class="train-dot" data-idx="{i}" opacity="1"><circle r="6.5" fill="{tr["color"]}" opacity="0.18"/><circle r="3.7" fill="{tr["color"]}" stroke="#fff" stroke-width="1.4"/></g>'
        for i, tr in enumerate(svg_trains_meta)
    )

    # station lookup map for break target resolution
    st_map = {s["id"]: s for s in stations}

    data_json = json.dumps({
        "lines": lines, "hubs": hubs, "stations": stations, "tracks": tracks, "breaks": breaks, "trains": svg_trains_meta,
    }, ensure_ascii=False).replace("</", "\\u003c/")

    ordered_tracks_bottom = "\n".join(svg_tracks_bottom)
    ordered_tracks_top = "\n".join(svg_tracks_top)
    hubs_svg = "\n".join(svg_hubs)
    hubs_lbl_svg = "\n".join(svg_hub_labels)
    st_svg = "\n".join(svg_st)
    st_lbl_svg = "\n".join(svg_st_labels) + "\n" + "\n".join(svg_badges)
    gates_svg = "\n".join(svg_gates)

    template = r'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  :root{--bg:#f5f7fa;--soft:#f8fafc;--card:#fff;--line:#e2e8f0;--ink:#1b2430;--ink2:#536171;--ink3:#8995a5;--red:#dc2626}
  *{box-sizing:border-box}
  html,body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif}
  .wrap{max-width:1900px;margin:0 auto;padding:20px 24px 34px}
  header{display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap;align-items:flex-end;margin-bottom:14px}
  h1{font-size:23px;margin:0 0 6px;letter-spacing:-.3px}
  .sub{font-size:12.5px;color:var(--ink2);line-height:1.65;max-width:900px}
  .top-actions{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
  .seg{display:inline-flex;background:#e8eef6;border-radius:999px;padding:3px;gap:2px;border:1px solid #cbd5e1}
  .seg button{border:0;background:transparent;font:inherit;font-size:12px;font-weight:650;padding:7px 13px;border-radius:999px;cursor:pointer;color:var(--ink2)}
  .seg button.active{background:#1b2430;color:#fff}
  .btn{font:inherit;font-size:12px;padding:7px 12px;border-radius:8px;border:1px solid #cbd5e1;background:#fff;cursor:pointer}
  .btn.on{background:#dc2626;border-color:#dc2626;color:#fff}
  .legend{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:12px}
  @media(max-width:1000px){.legend{grid-template-columns:1fr 1fr}}
  .lg{background:#fff;border:1px solid var(--line);border-radius:11px;padding:9px 12px;font-size:11.5px;color:var(--ink2);line-height:1.5}
  .lg b{color:var(--ink)}
  .pills{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px}
  .pill{font:inherit;font-size:11.5px;border:1px solid #cbd5e1;background:#fff;border-radius:999px;padding:5px 10px;cursor:pointer;display:inline-flex;align-items:center;gap:5px;color:var(--ink2)}
  .pill.active{color:#fff;font-weight:700;border-color:transparent}
  .grid{display:grid;grid-template-columns:minmax(0,1fr) 360px;gap:14px;align-items:start}
  @media(max-width:1250px){.grid{grid-template-columns:1fr}}
  .card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:12px;box-shadow:0 4px 18px rgba(20,35,60,.04)}
  .canvas{overflow-x:auto;border-radius:10px}
  svg{display:block;width:100%;min-width:1180px;height:auto;user-select:none}
  .track-flow{animation:mflow 2.8s linear infinite}
  .track-dash{animation:dflow 2.3s linear infinite}
  @keyframes mflow{from{stroke-dashoffset:52}to{stroke-dashoffset:0}}
  @keyframes dflow{from{stroke-dashoffset:26}to{stroke-dashoffset:0}}
  body.paused .track-flow,body.paused .track-dash{animation-play-state:paused}
  .side{display:flex;flex-direction:column;gap:12px}
  .panel{background:#fff;border:1px solid var(--line);border-radius:12px;padding:13px 15px;max-height:40vh;overflow:auto;box-shadow:0 4px 18px rgba(20,35,60,.04)}
  .field{font-size:12px;line-height:1.62;color:#334155;margin-bottom:8px}
  .field b{display:block;font-size:11px;color:var(--ink3);margin-bottom:2px}
  .chip{display:block;width:100%;text-align:left;border:1px solid var(--line);background:#f8fafc;border-radius:8px;padding:7px 9px;margin-bottom:5px;font-size:11.5px;cursor:pointer;color:var(--ink)}
  .chip:hover{border-color:#94a3b8}
  .b-row{background:#fff;border-left:4px solid #ef4444}
  table{width:100%;border-collapse:collapse;font-size:12px;background:#fff}
  th,td{padding:9px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;line-height:1.6}
  th{background:#f8fafc}
  .tbl{overflow:auto;border-radius:12px;border:1px solid var(--line)}
  .hidden{display:none !important}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div><h1>__TITLE_H1__</h1><div class="sub">__SUB_H__</div></div>
    <div class="top-actions">
      <div class="seg"><button id="vMetro" class="active">🚇 地铁图视图</button><button id="vBreaks">▤ 断点清单</button></div>
      <button class="btn" id="bPlay">⏸ 暂停流动</button>
      <button class="btn" id="bBad">🚨 只看断点与不可达</button>
    </div>
  </header>
  <div class="legend">
    <div class="lg"><b>实线 · 自动可达主流程</b><br>有触发、白名单放行、近期有产出实证；列车圆点沿轨道运行。</div>
    <div class="lg"><b>虚线 · 跨轮次供读</b><br>台账回流或条件支路；琥珀虚轨表示会跑但空转、部分受阻。</div>
    <div class="lg"><b>红灰断线 + 红 ✕ · 不可达</b><br>列车到此中断（事件被白名单丢弃、缺桥接代码或无监听者）。</div>
    <div class="lg"><b>黑双环 · 权威台账库</b><br>同一库只出现一次；多条线穿过同一坐标即为真实共享交换点。</div>
  </div>
  <div class="pills" id="pills"></div>
  <div id="metroBox" class="grid">
    <div class="card"><div class="canvas"><svg id="svg" viewBox="0 0 __W__ __H__">
      <rect x="10" y="10" width="__WM__" height="__HM__" rx="16" fill="#f8fafc"/>
      <g id="tBottom">__T_BOTTOM__</g>
      <g id="tTop">__T_TOP__</g>
      <g id="trains">__TRAINS__</g>
      <g id="hubs">__HUBS__</g>
      <g id="gates">__GATES__</g>
      <g id="sts">__STS__</g>
      <g id="labels">__HUB_LBLS____ST_LBLS__</g>
    </svg></div></div>
    <div class="side">
      <div class="panel" id="detail"></div>
      <div class="panel"><div style="font-size:13px;font-weight:700;margin-bottom:8px">换乘枢纽（共享数据/事件交换点）</div><div id="hubList"></div></div>
      <div class="panel"><div style="font-size:13px;font-weight:700;margin-bottom:8px">断点索引（点击定位）</div><div id="brList"></div></div>
    </div>
  </div>
  <div id="breaksBox" class="hidden">
    <div class="tbl"><table><thead><tr><th>编号</th><th>标题</th><th>机制与原因</th><th>线上铁证</th></tr></thead><tbody id="brTbody"></tbody></table></div>
  </div>
</div>
<script>
const SPEC = __DATA__;
const LMAP = Object.fromEntries(SPEC.lines.map(l=>[l.id,l]));
const SMAP = Object.fromEntries(SPEC.stations.map(s=>[s.id,s]));
const HMAP = Object.fromEntries(SPEC.hubs.map(h=>[h.id,h]));
let selectedLine=null, onlyBad=false, paused=false;
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

// Train animation along reachable tracks
const trainState = SPEC.trains.map(t=>({...t, p:t.phase||0, el:document.querySelector(`.train-dot[data-idx="${SPEC.trains.indexOf(t)}"]`), pathEl:document.getElementById(t.path)}));
let lastT = performance.now();
function tick(now){
  const dt = Math.min(64, now-lastT)/1000; lastT = now;
  if(!paused){
    for(const tr of trainState){
      if(!tr.pathEl) continue;
      const len = tr.pathEl.getTotalLength();
      tr.p = (tr.p + tr.speed*dt) % 1;
      const pt = tr.pathEl.getPointAtLength(tr.p*len);
      tr.el.setAttribute('transform',`translate(${pt.x.toFixed(1)},${pt.y.toFixed(1)})`);
    }
  }
  requestAnimationFrame(tick);
}
requestAnimationFrame(tick);

function renderPills(){
  const box=document.getElementById('pills'); box.innerHTML='';
  const all=document.createElement('button'); all.className='pill'+(selectedLine?'':' active'); all.textContent=`全部 ${SPEC.lines.length} 条线`;
  all.onclick=()=>selectLine(null); box.appendChild(all);
  for(const L of SPEC.lines){
    const b=document.createElement('button'); b.className='pill'+(selectedLine===L.id?' active':'');
    if(selectedLine===L.id) b.style.background=L.color;
    b.innerHTML=`<span style="width:8px;height:8px;border-radius:50%;background:${selectedLine===L.id?'#fff':L.color};display:inline-block"></span>${esc(L.num||L.name)}`;
    b.onclick=()=>selectLine(selectedLine===L.id?null:L.id); box.appendChild(b);
  }
}

function updateVisuals(){
  document.querySelectorAll('#metroBox [data-lines]').forEach(el=>{
    const lines=el.dataset.lines.split(',').filter(Boolean);
    let on=!selectedLine || lines.some(l=>l===selectedLine);
    if(el.classList.contains('track-flow') && onlyBad) on=false;
    el.style.opacity = on ? '' : (onlyBad?'0.07':'0.16');
  });
  if(onlyBad){
    SPEC.stations.filter(s=>s.status==='ok').forEach(s=>{const e=document.querySelector(`g[data-sid="${s.id}"]`); if(e)e.style.opacity='0.12';});
    document.querySelectorAll('.track-base[data-tid]').forEach(e=>{
      const t=SPEC.tracks.find(x=>x.id===e.dataset.tid); if(t && t.kind==='solid') e.style.opacity='0.1';
    });
  }
  trainState.forEach((tr,i)=>{ tr.el.style.opacity = (!onlyBad && (!selectedLine || tr.lines.includes(selectedLine))) ? '1':'0'; });
}

function selectLine(id){
  selectedLine=id; renderPills(); updateVisuals();
  if(!id){ showOverview(); return; }
  const L=LMAP[id];
  document.getElementById('detail').innerHTML=`<div style="font-size:11px;font-weight:700;color:${L.color}">正在单线查看</div><h3 style="margin:4px 0 8px">${esc(L.name)}</h3><div class="field"><b>线路说明</b>${esc(L.desc||'')}</div>`;
}

function dFields(d){
  if(!d) return '';
  const keys=[['from','入口与触发'],['who','谁处理'],['produce','产出与落库'],['consume','下游消费'],['verdict','闭环判定'],['evidence','现场证据']];
  return keys.filter(([k])=>d[k]).map(([k,lbl])=>`<div class="field"><b>${lbl}</b>${esc(d[k])}</div>`).join('');
}

function showOverview(){
  document.getElementById('detail').innerHTML=`<h3 style="margin:0 0 6px">全网拓扑总览</h3><div class="sub">点击轨道上的站点、枢纽或红 ✕ 断口查看机制与证据；点右侧换乘枢纽查看多线交汇关系。</div>`;
}
function showSt(id){
  const s=SMAP[id]; if(!s) return;
  document.getElementById('detail').innerHTML=`<div style="font-size:11px;font-weight:700;color:#b91c1c">${esc(s.status)}</div><h3 style="margin:4px 0 6px">${esc(s.title)}</h3><div class="sub" style="margin-bottom:8px">${esc(s.sub||'')}</div>`+dFields(s.d);
}
function showHub(id){
  const h=HMAP[id]; if(!h) return;
  document.getElementById('detail').innerHTML=`<div style="font-size:11px;font-weight:700;color:#334155">⇄ 共享换乘枢纽</div><h3 style="margin:4px 0 6px">${esc(h.name)}</h3><div class="sub" style="margin-bottom:8px">${esc(h.sub||'')}</div><div class="field">${esc(h.desc||'')}</div>`;
}
function showTrack(id){
  const t=SPEC.tracks.find(x=>x.id===id); if(!t) return;
  document.getElementById('detail').innerHTML=`<h3 style="margin:0 0 6px">${esc(t.label||'轨道段')}</h3><div class="field"><b>轨道类型</b>${esc(t.kind)}</div>`;
}

document.querySelectorAll('[data-sid]').forEach(e=>e.addEventListener('click',()=>showSt(e.dataset.sid)));
document.querySelectorAll('[data-hid]').forEach(e=>e.addEventListener('click',()=>showHub(e.dataset.hid)));
document.querySelectorAll('[data-gid]').forEach(e=>e.addEventListener('click',()=>showTrack(e.dataset.gid.slice(5))));
document.querySelectorAll('#labels [data-badge]').forEach(e=>e.addEventListener('click',()=>selectLine(selectedLine===e.dataset.badge?null:e.dataset.badge)));

function jumpTarget(t){
  if(t.target_type==='hub' && HMAP[t.target_id]){ showHub(t.target_id); const e=document.querySelector(`g[data-hid="${t.target_id}"]`); if(e)e.scrollIntoView({block:'center',inline:'center',behavior:'smooth'}); }
  else if(SMAP[t.target_id]){ showSt(t.target_id); const e=document.querySelector(`g[data-sid="${t.target_id}"]`); if(e)e.scrollIntoView({block:'center',inline:'center',behavior:'smooth'}); }
}

// Side lists & break table
document.getElementById('hubList').innerHTML = SPEC.hubs.map(h=>`<button class="chip" onclick="jumpTarget({target_type:'hub',target_id:'${h.id}'})"><b>${esc(h.name)}</b><br><span style="color:#64748b;font-size:11px">${esc(h.sub||'')}</span></button>`).join('');
document.getElementById('brList').innerHTML = SPEC.breaks.map(b=>`<button class="chip b-row" onclick="jumpTarget(SPEC.breaks.find(x=>x.id==='${b.id}'))"><b style="color:#dc2626">${esc(b.id)}</b> ${esc(b.title)}</button>`).join('');
document.getElementById('brTbody').innerHTML = SPEC.breaks.map(b=>`<tr><td><b style="color:#dc2626">${esc(b.id)}</b></td><td>${esc(b.title)}</td><td>${esc(b.desc||'')}</td><td>${esc(b.evidence||'')}</td></tr>`).join('');

document.getElementById('vMetro').onclick=function(){
  this.classList.add('active'); document.getElementById('vBreaks').classList.remove('active');
  document.getElementById('metroBox').classList.remove('hidden'); document.getElementById('breaksBox').classList.add('hidden');
};
document.getElementById('vBreaks').onclick=function(){
  this.classList.add('active'); document.getElementById('vMetro').classList.remove('active');
  document.getElementById('breaksBox').classList.remove('hidden'); document.getElementById('metroBox').classList.add('hidden');
};
document.getElementById('bPlay').onclick=function(){
  paused=!paused; document.body.classList.toggle('paused',paused); this.textContent=paused?'▶ 继续流动':'⏸ 暂停流动';
};
document.getElementById('bBad').onclick=function(){
  onlyBad=!onlyBad; this.classList.toggle('on',onlyBad); this.textContent=onlyBad?'✕ 取消只看断点':'🚨 只看断点与不可达'; updateVisuals();
};

renderPills(); updateVisuals(); showOverview();
</script>
</body>
</html>
'''
    out = (template
           .replace("__TITLE__", escape(title))
           .replace("__TITLE_H1__", escape(title))
           .replace("__SUB_H__", escape(subtitle))
           .replace("__DATA__", data_json)
           .replace("__WM__", str(W - 20)).replace("__HM__", str(H - 20))
           .replace("__W__", str(W)).replace("__H__", str(H))
           .replace("__T_BOTTOM__", ordered_tracks_bottom)
           .replace("__T_TOP__", ordered_tracks_top)
           .replace("__TRAINS__", svg_trains)
           .replace("__HUBS__", hubs_svg)
           .replace("__GATES__", gates_svg)
           .replace("__STS__", st_svg)
           .replace("__HUB_LBLS__", hubs_lbl_svg)
           .replace("__ST_LBLS__", st_lbl_svg))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="渲染自然地铁拓扑单文件 HTML")
    ap.add_argument("spec", help="渲染规格 JSON 路径")
    ap.add_argument("-o", "--out", required=True, help="输出 HTML 路径")
    a = ap.parse_args(argv)
    with open(a.spec, encoding="utf-8") as f:
        spec = json.load(f)
    html = build_html(spec)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"已生成自然地铁图 HTML：{a.out}（{len(html.encode('utf-8'))} 字节）")


if __name__ == "__main__":
    main()
