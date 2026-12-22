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
    max_depth=3,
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

html_path = subgraph.to_html("wossidia.html")
print(
    f"Saved interactive graph to {html_path} "
    f"({len(subgraph.nodes)} nodes, {len(subgraph.edges)} relationships)"
)

#752100144
#180002777
#120000001
#270002877
#180002777 # adler am_word, degree 1 empfohlen
#752665264

# Werwolf und Vampire als Coccurenze Graph
#python show_subgraph.py XMD-M030-000-011-349 --second-pivot XMD-M030-000-002-462 --max-depth 1 --output wossidia.html

#XMD-M030-000-047-416 blutsaguer

# verwandlung XMD-M030-000-048-308
# fuchs XMD-M030-000-001-599

#hexe XMD-M030-000-196-652


# räuberhauptmann XMD-M030-000-008-707







# Knoten auf dem App suchen, ohne eine andere Webseite zu besuchen. Ich weiß genau nicht, womit darf man das machen, genau gesagt, durch welchem API.

# ausfilterung soll das Graph verkleinern. z.B. nur bestimmte Kantenarten, oder nur bestimmte Knotentypen.

# ✅ d3 version überprüfen 5.16.0. Also seh mal nach ob das Programm mit diesem d3 version laufen würde.

# light mode und dark mode.

# ✅ den Zustand muss man auf jeden Fall im query state auf url lagern, aktualisieren und von dort ausgelesen werden. Sonst kann man den Zustand nicht speichern und teilen. Z.B. wenn man auf dem knoten klickt, der Zustand soll sich in url verändern

# ✅ Es soll einen query-Zustand geben, damit man nur div-only statt das gesamte HTML bekommt. Das wird für die Integration mit apps.wossidia.de benötigt. Vielleicht Screensoht vom url könnte man auch bekommen.

# (vielleicht unit und integrations tests? ich glaube, man braucht das schon seit langem)




# ich könnte censys Ergebnisse Alf-Christian zeigen
груселиг




# kelly family schnullzige?

#01.09 alf-christ geburtstag
