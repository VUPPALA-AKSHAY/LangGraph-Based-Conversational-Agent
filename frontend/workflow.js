/* Drags, saves and redraws the workflow map nodes. */
(() => {
  const svg = document.querySelector(".map > svg");
  const nodes = [...svg.querySelectorAll(".node")];
  const routeLabel = svg.querySelector(":scope > text");
  const defaults = Object.fromEntries(nodes.map(node => {
    const {e, f} = node.transform.baseVal[0].matrix;
    return [node.id, {x:e, y:f}];
  }));
  let positions = structuredClone(defaults);
  const key = "atlas.workflow";
  const clamp = (n, max) => Math.max(5, Math.min(max, n));
  function place(id, x, y) {
    positions[id] = {x:clamp(x,245), y:clamp(y,387)};
  }
  try {
    const saved = JSON.parse(localStorage.getItem(key));
    for (const {id} of nodes) {
      if (Number.isFinite(saved?.[id]?.x) && Number.isFinite(saved[id].y))
        place(id, saved[id].x, saved[id].y);
    }
  } catch {}
  function save() {
    try { localStorage.setItem(key, JSON.stringify(positions)); } catch {}
  }
  function draw() {
    for (const node of nodes) {
      const {x,y} = positions[node.id];
      node.setAttribute("transform", "translate(" + x + " " + y + ")");
    }
    const {ingest, classify, direct, approval, respond} = positions;
    function connect(id, from, to) {
      const x = from.x + 105, y = from.y + 68, end = to.x + 105;
      const mid = (y + to.y) / 2;
      document.getElementById(id).setAttribute("d", `M${x} ${y} C${x} ${mid} ${end} ${mid} ${end} ${to.y}`);
    }
    connect("start",ingest,classify);
    connect("to-direct",classify,direct);
    connect("gate",classify,approval);
    connect("from-direct",direct,respond);
    connect("finish",approval,respond);
    routeLabel.setAttribute("x",approval.x+105);
    routeLabel.setAttribute("y",clamp(approval.y-14,440));
    routeLabel.style.visibility = approval.y-classify.y < 104 ? "hidden" : "visible";
  }
  const pointer = e => new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  for (const node of nodes) {
    let drag;
    node.setAttribute("tabindex","0");
    node.setAttribute("aria-label",node.querySelector("text").textContent + ". Drag or use arrow keys to move.");
    node.onpointerdown = e => {
      if (e.button !== 0 || !e.isPrimary) return;
      e.preventDefault();
      node.classList.add("dragging");
      const point = pointer(e);
      drag = {dx:point.x-positions[node.id].x, dy:point.y-positions[node.id].y};
      node.setPointerCapture(e.pointerId);
    };
    node.onpointermove = e => {
      if (!drag || !node.hasPointerCapture(e.pointerId)) return;
      const point = pointer(e);
      place(node.id,point.x-drag.dx,point.y-drag.dy);
      draw();
    };
    node.onlostpointercapture = () => { drag = null; node.classList.remove("dragging"); save(); };
    node.onkeydown = e => {
      const direction = {ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
      if (!direction) return;
      e.preventDefault();
      const {x,y} = positions[node.id];
      place(node.id,x+direction[0]*5,y+direction[1]*5);
      draw();
      save();
    };
  }
  document.getElementById("reset-map").onclick = () => {
    positions = structuredClone(defaults);
    draw();
    save();
  };
  draw();
})();
