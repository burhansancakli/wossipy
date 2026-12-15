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
