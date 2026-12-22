# wossipy

wossipy is an initial Python client for the public WossiDiA-PowerGraph API. It
does not connect to a database. The first milestone provides:

- API access to the catalog and graph endpoint.
- Persistent catalog caching, with explicit refresh.
- Conversion of API JSON responses into native Python dictionaries and lists.
- A `Subgraph` object exposing the API's nodes and edges.
- NetworkX conversion and interactive HTML graph export.

Install WossiPy in the active environment:

```sh
python -m pip install -e .
```

## Run `main.py`

From the project directory, run the example to fetch and pretty-print one node
by its WossiDiA signature:

```sh
python main.py
```

`main.py` loads the package from the local `src/` directory.

In Python, look up a node by signature with:

```python
from wossipy import WossiClient

node = WossiClient().get_node_by_signature("XMD-M045-000-000-034")
print(node)
```

## Useful commands

Show all node types:

```sh
python main.py types
```

List a few literature records:

```sh
python main.py nodes am_literature --limit 3
```

Show one record by PowerGraph ID:

```sh
python main.py node 120000001
```

Get a subgraph around the literature node, following all edge types:

```sh
python main.py neighborhood 120000001 --max-depth 1
```

Follow two relationship steps across all edge types:

```sh
python main.py neighborhood 120000001 --max-depth 2
```

`--max-depth 1` (the default) returns edges directly touching the pivot.
Level 2 follows all edge types once more from newly reached nodes; level 3
follows another step. When `edge_types` is omitted, WossiPy asks the API's
`/graph/{pnid}/{path}` endpoint directly, using `<edge>node` once per depth.
To restrict traversal to selected types, pass an explicit list of edge types;
WossiPy still uses the graph endpoint and filters the returned graph locally.
Edge collections are not downloaded or cached. Only the catalog is cached.

### Create an interactive HTML graph

Export a live subgraph to a static HTML file with the command-line helper:

```sh
python show_subgraph.py 120000001 --max-depth 2 --output wossidia.html
```

The starting node can also be specified by its WossiDiA signature:

```sh
python show_subgraph.py XMD-M030-000-011-349 --max-depth 1 --output wossidia.html
```

To compare two nodes, pass the second ID or signature with `--second-pivot`.
The same depth is fetched around each pivot; their neighborhoods are merged,
and shared nodes are highlighted:

```sh
python show_subgraph.py XMD-M030-000-011-349 \
  --second-pivot XMD-M030-000-002-462 \
  --max-depth 1 \
  --output wossidia.html
```

Use `--edge-type` more than once to include only selected edge types. You can
also export from Python:

```python
from wossipy import WossiClient

subgraph = WossiClient().get_incident_subgraph(
    120000001,
    max_depth=2,
)

html_path = subgraph.to_html("wossidia.html")
print(f"Open {html_path} in your browser")
```

Open the generated file in a browser. The graph data and explorer are embedded
in the HTML; the page loads D3 from a CDN, so the browser needs an internet
connection. Node and edge types are filterable, and multi-endpoint
relationships with exactly two participants render as direct lines; clicking
one shows its type and roles. Relationships with more participants use a
junction node to avoid implying pairwise connections. `to_networkx()` remains
available for Python graph analysis.

### Run the live explorer

Run the local Python server with a starting PowerGraph ID or WossiDiA signature:

```sh
python -m wossipy.server 120000001
```

You can also omit the pivot to start with an empty graph:

```sh
python -m wossipy.server
```

Then open `http://127.0.0.1:8000`. Enter an ID or signature and choose a
neighborhood depth from 1 to 3. **Set** replaces the graph with that node's
neighborhood. **Add** combines the current pivots and the entered node as a
co-occurrence graph. There is no fixed pivot-count limit. The active pivots
appear in a list; each can be changed or removed independently. Removing the
last pivot leaves an empty graph, and **Set** can start a new one.
The dataset selector is hidden in this live mode. The server listens only on
this computer; stop it with Ctrl+C. This live mode requires the project to be
installed in the active environment. The static HTML export remains available
separately.

Use **Search WossiDiA** for a name, a numeric PowerGraph ID or a
signature such as `XMD-M030-000-011-349`. Typing highlights a local match.
Press Enter or choose **Find** to look up the node. Exact IDs and
signatures already in the graph need no request. Choose depth, then
**Set pivot** to start a graph, **Add as pivot** to extend it or **Set**
to replace all pivots. When editing a pivot use **Apply**. Static HTML
exports only search their embedded graph.

`WossiClient().search_first("Werwolf")` and `GET /api/search?q=Werwolf`
look up numeric IDs and signatures directly. For text they search one
type at a time, starting with words, people and places. The
first nonempty API response ends the search. The first record in API order
wins, even if a later record is an exact match. No match returns Python
`None` or JSON `{"result": null}`. The upstream API returns all matches
for the queried type. No further types are requested after a hit.

Look up a node by its numeric PowerGraph ID instead:

```python
from wossipy import WossiClient

client = WossiClient()
node = client.get_node(120000001)
print(node["attributes"]["title"])
```

By default, the catalog is cached in the current project directory at
`.cache/wossipy/catalog.json`. This cache directory is ignored by Git. Run
wossipy from the project root to keep the catalog there, or pass `cache_dir` to
`WossiClient` to choose a specific location. Invalid cache contents and API
errors are reported rather than silently replaced.

The API overview does not document the path syntax of `/graph/{pnid}/{path}`;
wossipy also provides the one-step subgraph command above without requiring
that syntax. Hypergraph support and visualization are outside this first
milestone.

## Choose a graph layout

Use **Layout** in the explorer or pass `layout=force` (default) or
`layout=radial`. Changing the layout recomputes positions locally and resets
the viewport. The live explorer records the selection in browser history.
HTML downloads retain the layout, dragged positions and zoom. The SVG link
preserves the layout, ordered pivots, individual depths and focus. Ring
positions follow the pivots so changing focus only changes the highlight.

For force SVGs, Python runs the bundled D3 5.16.0 and the explorer's
layout code inside QuickJS-NG. Install the updated package in the service
environment with `python -m pip install .` and restart the service. The
Python distribution `quickjs-ng` provides the `quickjs` import. Node.js,
npm and a browser on the server are unnecessary. Radial SVG uses Python.

Both layouts return final coordinates. No host JavaScript is needed to
display the SVG. The service caches the last eight small layout inputs
and their coordinates per process, independently of focus and labels.
This does not cache archive requests. At most two simulations run at once,
each with a 128 MiB engine memory limit and a 30-second execution limit.
A failed simulation reports an error instead of changing the layout.

## Public explorer link

SVG and embedded graph links default to `https://mining.wossidia.de/`.
Set `WOSSIPY_EXPLORER_URL` or start the service with
`python -m wossipy.server --explorer-url https://example.org/wossipy/`.
The command-line option takes precedence. Python callers can pass
`render_graph_svg(graph, explorer_url="https://example.org/wossipy/")`.
This setting changes the click destination only.

## Share a standalone SVG preview

Give the embedding site one public URL, replacing the sample IDs as needed.

```text
https://mining.wossidia.de/?svg-only=1&layout=force&pivot=42&depth=2&pivot=43&depth=1&focus=43
```

The response is an `image/svg+xml` document with no JavaScript or external
assets. It pairs pivots and depths in order. One depth applies to all pivots.
The optional focus highlights a node and its neighbors. Circles represent
nodes and triangles represent hyperedges. Colored outlines mark pivots.
The preview fits the whole graph, while the explorer can zoom to a focus.
Dense graphs show a subset of labels.

Opening the URL directly or embedding it as an SVG document with `object`
keeps the entire graphic clickable, including its background. The link
opens the regular explorer at `https://mining.wossidia.de/` in the top window
with the same pivots, depths and valid focus. No loader is needed.

```html
<object type="image/svg+xml" width="100%" height="480"
        data="https://mining.wossidia.de/?svg-only=1&amp;pivot=42&amp;depth=2&amp;pivot=43&amp;depth=1&amp;focus=43">
  <a href="https://mining.wossidia.de/?pivot=42&amp;depth=2&amp;pivot=43&amp;depth=1&amp;focus=43">Open graph</a>
</object>
```

An `img` displays the picture but disables links inside SVG images. If the
host accepts only an image URL, a click through to the explorer requires
the host to supply a separate link around the image.

```html
<a href="https://mining.wossidia.de/?pivot=42&amp;depth=2&amp;pivot=43&amp;depth=1&amp;focus=43" target="_top">
  <img src="https://mining.wossidia.de/?svg-only=1&amp;pivot=42&amp;depth=2&amp;pivot=43&amp;depth=1&amp;focus=43"
       width="900" alt="Open the WossiDiA graph for pivots 42 and 43">
</a>
```

Apache must forward GET requests at the public root with the query string
intact and serve the SVG inline. The host must allow the mining origin in
its CSP `object-src` or `img-src` as applicable. For `object`, embedding
headers on the SVG response must permit the host, and sandbox restrictions
must allow top navigation by user activation. Neither example needs a
cross-origin JavaScript read.

## Optional interactive embedding on apps.wossidia.de

For a clickable preview, use the SVG URL with `object` as shown above.
For additional zoom and drag support, the host can provide D3 **5.16.0**
and import the separate module below. It reuses the SVG coordinates.

### One-time integration

Use a dedicated container and load the module from the public WossiPy
service. This example assumes the host already provides `window.d3`.
Pass a locally imported D3 instance as the third argument if needed.

```html
<div id="graph-slot"></div>
<script type="module">
  import {mountGraph} from "https://mining.wossidia.de/embed.js";

  const slot = document.getElementById("graph-slot");
  async function showGraph(graphUrl) {
    try {
      await mountGraph(slot, graphUrl, window.d3);
    } catch (error) {
      slot.textContent = "Could not load the graph.";
      console.error(error);
    }
  }

  await showGraph("https://mining.wossidia.de/?svg-only=1&pivot=180011349&depth=1&pivot=180002462&depth=1&layout=force&focus=180011349");
</script>
```

For subsequent graphs, supply only the graph URL to `showGraph` in the
same module. A query string with or without a leading `?` also works.
Each repeated `depth` belongs to the corresponding `pivot`, in order.
A single depth applies to all pivots. Use depths 1–3. The default layout
is `force`. Use `layout=radial` for rings. An unknown focus is ignored.

The loader reads only `pivot`, `depth`, `layout` and `focus`. It makes one
credential-free GET to `./?svg-only=1` relative to the imported module,
rejecting redirects. A supplied URL cannot change the data endpoint.
The module parses the response as SVG, reads the marked nodes and links
and redraws them with D3 in a shadow root without panels or search.
No response markup is inserted into the host document. The SVG carries
`data-layout`, ordered `data-pivots` and `data-depths`, and optional
`data-focus`. Every node shape has a `data-node-id` and every line has
`data-source` and `data-target`, including the links to hyperedge nodes. Clicking the preview
opens the full explorer at `https://mining.wossidia.de/` in the top window
with the same graph selection. Dragging and zooming remain local.

### Apache and browser requirements

Serve the module and SVG directory from the same public WossiPy origin.
For example, on a dedicated mining virtual host with Apache `mod_proxy`
and `mod_proxy_http`, preserve the query string and MIME types.

```apache
ProxyPass        / http://127.0.0.1:8000/
ProxyPassReverse / http://127.0.0.1:8000/
```

For a prefix such as `/wossipy/`, replace the public slash in both
mappings with the prefix and import `/wossipy/embed.js`. The SVG is then
requested from `/wossipy/?svg-only=1`. Keep the trailing slashes. Serve
the Python module response because it combines the shared layout code
and loader. The example exposes the whole service. Apply the site's
access controls at the proxy. The configured explorer also needs its API routes.

Cross-origin reads are allowed only from `https://apps.wossidia.de` for
the module, SVG and legacy JSON and DIV endpoints. The host CSP must
allow the module in `script-src` and the SVG fetch in `connect-src`.
Use the host's nonce or put the example in an approved module if required.
Legacy `?div-only=1` fragments still work with `initGraph(element, d3)`.
The browser loader does not request `graph.json`.

## Development

Run the test suite with:

```sh
python -m unittest discover -s tests
```


# Beispiel
python show_subgraph.py 120000001 \                                                              
  --max-depth 3 \
  --output wossidia.html \
  --edge-type ref_undir \
  --edge-type abbrev_lit \
  --edge-type ref_dir \
  --edge-type lit_abbrev

### Graph als PNG speichern

Mit **Download PNG** in der Kopfzeile speicherst du den aktuellen
Ausschnitt inklusive Zoom, Filter und Auswahl als `wossipy-graph.png`.
Ohne Knoten bleibt der Button deaktiviert. Seitenleisten und Bedienelemente
erscheinen nicht im Bild.

Im Servermodus sendet der Browser die Graphfläche als RGBA-Pixel an
`POST /api/screenshot`. Python kodiert sie mit der Standardbibliothek
(`struct`, `zlib`) im Speicher. Neu erzeugte statische HTML-Dateien verwenden
dafür die Canvas-API des Browsers. D3 wird wie bisher vom CDN geladen.
Grenzen sind 12 Millionen Pixel und 16.384 Pixel pro Seite bei einem
Bildpixel pro CSS-Pixel.

### Interaktiven Graphen als HTML speichern

**Download HTML** speichert den aktuellen Datensatz als
`wossipy-graph.html`. Die Datei enthält auch ausgeblendete Knoten,
Kanten und deren Attribute. Filter entfernen keine Daten aus der Datei.
Bei einem leeren Graphen sind beide Downloads deaktiviert.

Öffne die Datei im Browser. Positionen, Zoom, Bildmitte, Filter,
Suchtext und Knotenauswahl bleiben erhalten. Du kannst den Graphen
weiter untersuchen und erneut als HTML oder PNG speichern.
Pivot-Änderungen sind deaktiviert. Ein Python-Server ist nicht erforderlich.
D3 wird weiterhin über cdnjs geladen und benötigt ohne Browser-Cache
eine Internetverbindung.
