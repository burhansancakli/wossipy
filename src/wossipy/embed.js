// The Python route serves layout.js and this file as one ES module.
const explorerRoot = "https://mining.wossidia.de/";
const palette = [
  "#c9a24b", "#8a9a5b", "#b3563b", "#5c7a9e", "#a0678c", "#6ba3a0",
  "#c98a4b", "#7d7db0", "#9a5b5b", "#5b9a7d", "#b0a06b", "#6b8ac9",
  "#9a7db0", "#7db09a", "#c9705b", "#8ab06b", "#d4b25e", "#7396b5"
];
const pivotColors = ["#ffd166", "#5eead4", "#f472b6", "#fb923c", "#a78bfa",
                     "#60a5fa", "#a3e635", "#f87171", "#2dd4bf", "#e879f9"];

function dataUrl(input) {
  // Input controls graph parameters only, never the destination or resource.
  const url = new URL("./graph.json", import.meta.url);
  const params = input instanceof URL || (typeof input === "string" && /^https?:/i.test(input.trim()))
    ? new URL(input).searchParams : new URLSearchParams(input);
  for (const [key, value] of params) {
    if (["pivot", "depth", "layout", "focus"].includes(key)) url.searchParams.append(key, value);
  }
  return url;
}

function requireD3(d3) {
  if (d3?.version !== "5.16.0") throw new Error("WossiPy requires D3 5.16.0");
}

export async function mountGraph(container, input, d3 = globalThis.d3) {
  requireD3(d3);
  const response = await fetch(dataUrl(input), {credentials: "omit", redirect: "error"});
  if (!response.ok) throw new Error(`WossiPy HTTP ${response.status}`);
  const data = await response.json();
  const graph = document.createElement("div");
  graph.className = "wossipy-graph";
  drawGraph(graph, data, d3);
  container.replaceChildren(graph);
  return graph;
}

// Retain support for fragments already inserted by the host.
export function initGraph(graph, d3 = globalThis.d3) {
  if (graph.shadowRoot) return graph;
  requireD3(d3);
  drawGraph(graph, JSON.parse(graph.dataset.wossipy), d3);
  return graph;
}

function drawGraph(graph, data, d3) {
  const {nodes, links, pivots, depths, focus, layout = "force"} = data;
  if (layout === "force") forceLayout(d3, nodes, links);
  else if (layout === "radial") radialLayout(nodes, links, pivots);
  else throw new Error("Unsupported WossiPy layout");

  const selected = nodes.find(n => String(n.id) === focus);
  const destination = new URL(explorerRoot);
  destination.searchParams.set("layout", layout);
  pivots.forEach((id, i) => {
    destination.searchParams.append("pivot", id);
    destination.searchParams.append("depth", depths[i]);
  });
  if (!pivots.length) destination.searchParams.set("depth", data.empty_depth ?? 1);
  if (selected) destination.searchParams.set("focus", selected.id);

  const anchor = document.createElement("a");
  anchor.href = destination.href;
  anchor.target = "_top";
  anchor.draggable = false;
  anchor.setAttribute("aria-label", "Open interactive WossiDiA graph");
  graph.attachShadow({mode: "open"}).appendChild(anchor);
  const width = 960, height = 600;
  const svg = d3.select(anchor).append("svg").attr("viewBox", `0 0 ${width} ${height}`)
    .attr("width", "100%").attr("role", "img").attr("aria-label", "WossiDiA graph");
  svg.append("rect").attr("width", width).attr("height", height).attr("fill", "#14171f");
  if (!nodes.length) {
    svg.append("text").attr("x", 24).attr("y", 40).attr("fill", "#fff").text("No nodes");
    return;
  }
  const layer = svg.append("g");
  const maxDegree = d3.max(nodes, n => n.degree) || 1;
  const radius = d3.scaleSqrt().domain([0, maxDegree]).range([4, 36]);
  const colors = d3.scaleOrdinal().domain([...new Set(nodes.map(n => n.group_label))].sort()).range(palette);
  const pivotIndex = new Map(pivots.map((id, i) => [id, i]));
  const neighbors = new Set([selected]);
  const lines = layer.append("g").selectAll("line").data(links).join("line")
    .attr("stroke", "#4a5266").attr("stroke-width", 1.42)
    .attr("stroke-opacity", link => {
      if (!selected) return 0.62;
      if (link.source !== selected && link.target !== selected) return 0.025;
      neighbors.add(link.source).add(link.target);
      return 0.62;
    });
  const items = layer.selectAll("g.node").data(nodes).join("g").attr("class", "node")
    .attr("opacity", n => !selected || neighbors.has(n) ? 1 : 0.07)
    .call(d3.drag().on("drag", n => {
      n.x = d3.event.x;
      n.y = d3.event.y;
      position();
    }));
  items.append("title").text(n => pivotIndex.has(n.id)
    ? `${n.label} · Pivot ${pivotIndex.get(n.id) + 1} · Depth ${depths[pivotIndex.get(n.id)]}`
    : n.label);
  items.append("path")
    .attr("d", n => d3.symbol().type(n.is_relationship ? d3.symbolTriangle : d3.symbolCircle)
      .size(radius(n.degree) ** 2 * (n.is_relationship ? 1.44 : 1))())
    .attr("fill", n => colors(n.group_label))
    .attr("stroke", n => n === selected ? "#c9a24b" : pivotIndex.has(n.id)
      ? pivotColors[pivotIndex.get(n.id) % pivotColors.length] : n.is_shared ? "#fff" : "#14171f")
    .attr("stroke-width", n => n === selected || pivotIndex.has(n.id) ? 3 : n.is_shared ? 2.5 : 1.2)
    .attr("stroke-dasharray", n => n.is_shared ? "2,1" : null);
  const labels = items.append("text").attr("text-anchor", "middle")
    .attr("y", n => -radius(n.degree) - 4).attr("fill", n => n === selected ? "#ffd166" : "#b9b2a0")
    .attr("font-family", "sans-serif").attr("stroke", "#14171f").attr("stroke-width", 3)
    .attr("paint-order", "stroke").attr("pointer-events", "none")
    .text(n => n === selected || pivotIndex.has(n.id) || n.degree > maxDegree * 0.32 ? n.label : "");

  function position() {
    lines.attr("x1", l => l.source.x).attr("y1", l => l.source.y)
      .attr("x2", l => l.target.x).attr("y2", l => l.target.y);
    items.attr("transform", n => `translate(${n.x},${n.y})`);
  }
  position();
  const [left, right] = d3.extent(nodes, n => n.x);
  const [top, bottom] = d3.extent(nodes, n => n.y);
  const font = Math.max(15, Math.round(Math.max(540, right-left, bottom-top) / 55));
  const scale = Math.min(width / Math.max(720, right-left+24*font), height / Math.max(400, bottom-top+10*font));
  const zoom = d3.zoom().extent([[0, 0], [width, height]]).scaleExtent([0.01, 12])
    .on("zoom", () => {
      layer.attr("transform", d3.event.transform);
      labels.attr("font-size", Math.max(10, 12 / d3.event.transform.k));
    });
  svg.call(zoom).call(zoom.transform, d3.zoomIdentity.translate(width/2, height/2)
    .scale(scale).translate(-(left+right)/2, -(top+bottom)/2));
}
