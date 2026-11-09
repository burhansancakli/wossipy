# wossipy

wossipy is an initial Python client for the public WossiDiA-PowerGraph API. It
does not connect to a database. The first milestone provides:

- API access to the catalog and graph endpoint.
- Persistent catalog caching, with explicit refresh.
- Conversion of API JSON responses into native Python dictionaries and lists.
- A `Subgraph` object exposing the API's nodes and edges.
- NetworkX conversion and graph drawing.

Install wossipy and its graph dependencies in the active environment:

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
This avoids downloading each entire edge-type collection. To restrict
traversal to selected types instead, pass an explicit list of edge types;
those edge collections are cached at `.cache/wossipy/edges/` for 24 hours by
default, and `force_refresh=True` fetches them again.

### Draw a subgraph with NetworkX

NetworkX and Matplotlib are installed with WossiPy. The graph conversion and
drawing methods are part of WossiPy's `Subgraph`:

```python
from wossipy import WossiClient

subgraph = WossiClient().get_incident_subgraph(
    120000001,
    max_depth=2,
)

network = subgraph.to_networkx()
subgraph.draw(output_path="teilgraph.png", show=True)
print(network.number_of_nodes(), network.number_of_edges())
```

`to_networkx()` returns a NetworkX multigraph without drawing it. `draw()`
renders the graph, optionally saves an image, and returns the same graph.
Relationships with more than two endpoints are represented with an
intermediate relationship node.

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
