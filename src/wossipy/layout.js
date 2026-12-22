// Use a fixed origin so canvas size and zoom never affect the simulation.
function forceLayout(d3, nodes, links) {
  const radius = d3.scaleSqrt().domain([0, d3.max(nodes, n => n.degree) || 1]).range([4, 36]);
  for (const node of nodes) {
    delete node.x;
    delete node.y;
    node.vx = node.vy = 0;
  }
  d3.forceSimulation(nodes)
    .force("link", d3.forceLink(links).id(d => d.id)
      .distance(l => 70 - Math.min(45, (l.weight || 1))).strength(0.25))
    .force("charge", d3.forceManyBody().strength(-110))
    .force("center", d3.forceCenter(0, 0))
    .force("collide", d3.forceCollide(d => radius(d.degree) + 5))
    .stop().tick(320);
}

// Mirror svg_export._positions. Focus changes the highlight, never the rings.
function radialLayout(nodes, links, pivots) {
  const byId = new Map(nodes.map(n => [n.id, n]));
  const adjacent = new Map(nodes.map(n => [n, []]));
  for (const link of links) {
    if (typeof link.source !== "object") link.source = byId.get(link.source);
    if (typeof link.target !== "object") link.target = byId.get(link.target);
    adjacent.get(link.source).push(link.target);
    adjacent.get(link.target).push(link.source);
  }
  const seen = new Set();
  let radius = 0;
  function walk(ring) {
    ring.forEach(n => seen.add(n));
    while (ring.length) {
      if (radius || seen.size > 1) {
        radius = Math.max(radius + Math.max(105, ring.length * 0.6), ring.length * 29 / (2 * Math.PI));
      }
      const next = [];
      ring.forEach((node, i) => {
        const angle = 2 * Math.PI * i / ring.length - Math.PI / 2;
        node.x = Math.round(radius * Math.cos(angle));
        node.y = Math.round(radius * Math.sin(angle));
        for (const other of adjacent.get(node)) {
          if (!seen.has(other)) {
            seen.add(other);
            next.push(other);
          }
        }
      });
      ring = next;
    }
  }
  walk(pivots.map(id => byId.get(id)).filter(Boolean));
  for (const node of nodes) if (!seen.has(node)) walk([node]);
}

if (typeof module !== "undefined" && module.exports) module.exports = {forceLayout, radialLayout};
