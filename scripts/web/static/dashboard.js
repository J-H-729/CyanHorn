(() => {
  "use strict";
  const payload = document.getElementById("dashboard-data");
  if (!payload) return;
  const data = JSON.parse(payload.textContent);
  const ns = "http://www.w3.org/2000/svg";
  function svg(parent, name, attrs = {}, text = "") {
    const child = document.createElementNS(ns, name);
    for (const [key, value] of Object.entries(attrs)) child.setAttribute(key, value);
    if (text) child.textContent = text;
    parent.append(child);
    return child;
  }
  function activate(element, action) {
    element.addEventListener("click", action);
    element.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); action(); }
    });
  }

  function drawGraph(stage, graph, onSelect) {
    stage.replaceChildren();
    const w = Math.max(300, Math.min(stage.clientWidth - 14, 940));
    const narrow = w < 485;
    const h = narrow ? 260 : Math.max(217, Math.min(295, w * .37));
    const root = svg(stage, "svg", {viewBox: "0 0 " + w + " " + h, role: "group", "aria-label": "焦点函数 " + graph.center.name + " 的有向调用关系"});
    const defs = svg(root, "defs");
    const halo = svg(defs, "radialGradient", {id: "focus-halo"});
    svg(halo, "stop", {offset: "0%", "stop-color":"#48d4ae", "stop-opacity":".21"});
    svg(halo, "stop", {offset: "100%", "stop-color":"#48d4ae", "stop-opacity":"0"});
    const c = {x:w * .50, y:h * .47};
    svg(root, "circle", {cx:c.x, cy:c.y, r:Math.min(w * .19,108), fill:"url(#focus-halo)"});
    const edges = svg(root, "g", {"aria-hidden":"true"});
    const nodes = svg(root, "g");
    const arrangements = {
      1: [[.19,.47]],
      2: [[.22,.25],[.19,.72]],
      3: [[.23,.15],[.13,.47],[.23,.80]],
      4: [[.27,.10],[.12,.36],[.16,.64],[.29,.86]],
      5: [[.29,.09],[.14,.27],[.22,.48],[.12,.67],[.29,.85]]
    };
    const incomingColor = "#81acfc", outgoingColor = "#ac96ef", focusColor = "#66ebc7";
    function connect(start, end, color, weight) {
      const mid = (start.x + end.x) / 2;
      const path = svg(edges, "path", {d: "M" + start.x + "," + start.y + " C" + mid + "," + start.y + " " + mid + "," + end.y + " " + end.x + "," + end.y,
        fill:"none", stroke:color, "stroke-width":Math.min(2.5,1 + Math.log2(weight) * .28), opacity:".58"});
      const length = path.getTotalLength();
      const p = path.getPointAtLength(length * .58);
      const next = path.getPointAtLength(length * .58 + 1);
      const angle = Math.atan2(next.y - p.y,next.x - p.x) * 180 / Math.PI;
      svg(edges,"path",{d:"M-3.5 -2.5 2 0 -3.5 2.5z", fill:color, transform:"translate("+p.x+" "+p.y+") rotate("+angle+")"});
    }
    function drawSide(neighbors, incoming) {
      neighbors.forEach((node, i) => {
        const [fraction, row] = arrangements[neighbors.length][i];
        const x = w * (incoming ? fraction : 1-fraction);
        const y = h * (incoming ? row : Math.max(.07,row-.025));
        const color = incoming ? incomingColor : outgoingColor;
        const radius = Math.min(10, 5.5 + Math.log2(node.weight + 1) * 1.25);
        connect(incoming ? {x,y} : c, incoming ? c : {x,y}, color, node.weight);
        const desc = (incoming ? node.name + " → " + graph.center.name : graph.center.name + " → " + node.name) + " · " + node.weight + " 处调用";
        const group = svg(nodes,"g",{class:"graph-node", tabindex:"0", role:"button","aria-label":desc + "，查看 " + node.name});
        svg(group,"title",{},desc + "\n" + node.path + ":" + node.start);
        svg(group,"circle",{cx:x,cy:y,r:radius+5,fill:color,"fill-opacity":".055",stroke:color,"stroke-opacity":".19"});
        svg(group,"circle",{cx:x,cy:y,r:radius,fill:color,"fill-opacity":".19",stroke:color,"stroke-width":"1.2"});
        svg(group,"circle",{cx:x,cy:y,r:2.8,fill:color});
        const maxChars = Math.max(9,Math.min(23, Math.floor(w * .29 / 7.6)));
        const label = node.name.length > maxChars ? node.name.slice(0,maxChars-1) + "…" : node.name;
        const half = label.length * (narrow ? 3.1 : 3.85);
        svg(group,"text",{x:Math.max(half+3, Math.min(w-half-3,x)),y:y+radius+17,class:"graph-label",
          "text-anchor":"middle",style:narrow ? "font-size:10px" : ""},label);
        activate(group, () => onSelect(node.id));
      });
    }
    drawSide(graph.incoming, true);
    drawSide(graph.outgoing, false);
    const center = svg(nodes,"g");
    svg(center,"title",{},graph.center.name + "\n" + graph.center.path + ":" + graph.center.start);
    svg(center,"circle",{cx:c.x,cy:c.y,r:25,fill:"none",stroke:focusColor,"stroke-opacity":".26","stroke-dasharray":"2 5"});
    svg(center,"circle",{cx:c.x,cy:c.y,r:19,fill:"#19372f",stroke:focusColor,"stroke-opacity":".5"});
    svg(center,"circle",{cx:c.x,cy:c.y,r:13,fill:"#225346",stroke:focusColor,"stroke-width":"1.6"});
    svg(center,"circle",{cx:c.x,cy:c.y,r:6,fill:focusColor});
    const maxFocus = Math.max(10,Math.min(26,Math.floor(w*.30/7.5)));
    const name = graph.center.name.length > maxFocus ? graph.center.name.slice(0,maxFocus-1)+"…" : graph.center.name;
    svg(center,"text",{x:c.x,y:c.y+40,"text-anchor":"middle",class:"graph-label center-label",style:narrow ? "font-size:11px" : ""},name);
    if (!graph.incoming.length && !graph.outgoing.length) {
      svg(root,"text",{x:c.x,y:h*.84,"text-anchor":"middle",class:"flow-label"},graph.recursive ? "该函数仅有递归调用" : "该函数没有已解析的内部调用");
    }
  }

  function enableGraph(initial) {
    let graph = initial, revision = 0, drawnWidth = -1;
    const previous = [];
    const stage = document.getElementById("graph-stage");
    const select = document.getElementById("focus-select");
    const back = document.getElementById("graph-back");
    const status = document.getElementById("graph-status");
    const loc = document.getElementById("focus-location");
    function draw() {
      drawnWidth = stage.clientWidth;
      drawGraph(stage, graph, id => load(id));
      const node = graph.center;
      if (!Array.from(select.options).some(option => option.value === String(node.id))) {
        select.add(new Option(node.name, node.id));
      }
      select.value = String(node.id);
      loc.textContent = node.path + ":" + node.start + "–" + node.end;
      loc.title = loc.textContent;
      const totals = "调用方 " + graph.incoming.length + "/" + graph.incoming_total + " · 被调用方 " + graph.outgoing.length + "/" + graph.outgoing_total;
      status.textContent = totals + (graph.recursive ? " · 递归调用 " + graph.recursive + " 处" : "");
      back.disabled = previous.length === 0;
    }
    async function load(id, goBack = false) {
      const current = ++revision;
      if (id === graph.center.id) return;
      const url = new URL(data.endpoint, location.href);
      url.searchParams.set("focus", id);
      try {
        const response = await fetch(url);
        if (!response.ok) throw new Error("load");
        const next = await response.json();
        if (current !== revision) return;
        if (goBack) previous.pop(); else previous.push(graph.center.id);
        graph = next;
        draw();
      } catch {
        if (current !== revision) return;
        select.value = String(graph.center.id);
        status.textContent = "函数关系读取失败，请重试。";
      }
    }
    select.addEventListener("change", () => load(Number(select.value)));
    back.addEventListener("click", () => load(previous[previous.length-1],true));
    new ResizeObserver(() => { if (stage.clientWidth !== drawnWidth) draw(); }).observe(stage);
    draw();
  }

  function drawFlow(stage) {
    const {matrix,labels,colors} = data;
    const rows = matrix.map(row => row.reduce((sum,n) => sum+n,0));
    const cols = labels.map((_,i) => matrix.reduce((sum,row) => sum+row[i],0));
    const total = rows.reduce((sum,n) => sum+n,0);
    const w = 500, h = 222, x1 = 85, x2 = w-85, top = 8, gap = 8;
    const slots = Math.max(rows.filter(Boolean).length,cols.filter(Boolean).length);
    const scale = (h-2*top-gap*(slots-1))/total;
    const root = svg(stage,"svg",{viewBox:"0 0 "+w+" "+h,role:"group","aria-label":"模块内部调用流向，左侧为调用方，右侧为目标模块"});
    function place(totals) {
      let y = (h - (total*scale + (totals.filter(Boolean).length-1)*gap)) / 2;
      return totals.map(n => {
        const node = {top:y, next:y, height:n*scale};
        if (n) y += node.height + gap;
        return node;
      });
    }
    const left = place(rows), right = place(cols);
    const defs = svg(root,"defs");
    const bands = svg(root,"g");
    const mid = w/2;
    matrix.forEach((row,i) => row.forEach((weight,j) => {
      if (!weight) return;
      const a = left[i].next, b = right[j].next, t = weight*scale;
      const gradientId = "flow-"+i+"-"+j;
      const grad = svg(defs,"linearGradient",{id:gradientId});
      svg(grad,"stop",{offset:"0%","stop-color":colors[i]});
      svg(grad,"stop",{offset:"100%","stop-color":colors[j]});
      const d = "M"+x1+" "+a+" C"+mid+" "+a+" "+mid+" "+b+" "+x2+" "+b+
        " V"+(b+t)+" C"+mid+" "+(b+t)+" "+mid+" "+(a+t)+" "+x1+" "+(a+t)+" Z";
      const desc = labels[i]+" → "+labels[j]+" · "+weight.toLocaleString()+" 处调用";
      const band = svg(bands,"path",{d,fill:"url(#"+gradientId+")",class:"flow-band",tabindex:"0",role:"button","aria-label":desc});
      svg(band,"title",{},desc);
      activate(band, () => {
        bands.querySelector(".selected")?.classList.remove("selected");
        band.classList.add("selected");
        document.getElementById("flow-readout").textContent = desc;
      });
      left[i].next += t;
      right[j].next += t;
    }));
    function axis(nodes,x,onLeft) {
      let lastBaseline = 0;
      nodes.forEach((node,i) => {
        if (!node.height) return;
        svg(root,"rect",{x:onLeft ? x-5 : x,y:node.top,width:5,height:node.height,fill:colors[i],rx:1});
        const y = Math.min(h-1,Math.max(lastBaseline+12,node.top+node.height/2+4));
        lastBaseline = y;
        const label = labels[i];
        const text = svg(root,"text",{x:x+(onLeft ? -10 : 10),y,"text-anchor":onLeft ? "end" : "start",class:"flow-label"},label.length > 11 ? label.slice(0,10)+"…" : label);
        svg(text,"title",{},label+" · "+(onLeft ? rows[i] : cols[i]).toLocaleString()+" 处调用");
      });
    }
    axis(left,x1,true);
    axis(right,x2,false);
  }

  if (data.graph) enableGraph(data.graph);
  const modulesDialog = document.getElementById("modules-dialog");
  document.getElementById("show-modules")?.addEventListener("click", () => modulesDialog.showModal());
  document.getElementById("close-modules")?.addEventListener("click", () => modulesDialog.close());
  const flow = document.getElementById("flow-stage");
  if (flow) drawFlow(flow);
  const matrix = document.querySelector(".matrix-table");
  matrix?.addEventListener("click", event => {
    const cell = event.target.closest(".matrix-cell");
    if (!cell) return;
    matrix.querySelector(".selected")?.classList.remove("selected");
    cell.classList.add("selected");
    document.getElementById("matrix-readout").textContent = cell.getAttribute("aria-label");
  });
})();
