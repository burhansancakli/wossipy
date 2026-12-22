const d3 = require("./d3-5.16.0.min.js");
const {forceLayout} = require("./layout.js");
const {nodes, links} = JSON.parse(require("fs").readFileSync(0, "utf8"));
forceLayout(d3, nodes, links);
process.stdout.write(JSON.stringify(nodes.map(n => [n.x, n.y])));
