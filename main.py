import json

from wossipy import WossiClient

# Single node fetch Beispiel
signature = "XMD-M045-000-000-034"
node = WossiClient().get_node_by_signature(signature)
print(json.dumps(node, ensure_ascii=False, indent=4))

#{
#    "id": 130000034,
#    "signature": "XMD-M045-000-000-034",
#    "type": {
#        "13": "am_litabbrev"
#    },
#    "attributes": {
#        "abbrev": "Adler"
#    }
#}

# Teilgraph fetch Beispiel
subgraph = WossiClient().get_incident_subgraph(
    120000001,
    max_depth=2,
)

data = {
    "pivot_id": subgraph.pivot_id,
    "edge_types": subgraph.metadata["edgeTypes"],
    "max_depth": subgraph.metadata["max_depth"],
    "nodes": list(subgraph.nodes),
    "edges": list(subgraph.edges),
}

pretty_json = json.dumps(data, ensure_ascii=False, indent=4)
print(pretty_json)

graph = subgraph.draw(output_path="teilgraph.png", show=True)
print(graph.number_of_nodes(), graph.number_of_edges())
