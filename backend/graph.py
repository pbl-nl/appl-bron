"""Bounded, read-only exploration of one authorized collection's graph."""
from urllib.parse import quote
from fastapi import HTTPException


def search(snapshot, query, limit=30):
    query = query.strip().casefold()
    if not query:
        return []
    candidates = [name for name in snapshot.graph if query in str(name).casefold()]
    candidates.sort(key=lambda n: (str(n).casefold() != query, -snapshot.graph.degree(n), str(n)))
    return [{'id': str(name), 'label': str(name), 'degree': snapshot.graph.degree(name)} for name in candidates[:limit]]


def view(snapshot, collection, focus=None, limit=160):
    graph = snapshot.graph
    if focus and focus not in graph:
        raise HTTPException(404, 'Dit begrip is niet beschikbaar in deze collectie.')
    if focus:
        chosen = [focus]
        frontier = [focus]
        seen = {focus}
        # Two hops, with high-degree neighbours first. The response stays bounded
        # even for collections with tens of thousands of entities.
        for _ in range(2):
            next_layer = sorted({n for seed in frontier for n in graph.neighbors(seed)} - seen,
                                key=lambda n: (-graph.degree(n), str(n)))
            chosen.extend(next_layer[:max(0, limit-len(chosen))])
            seen.update(next_layer)
            frontier = next_layer[:max(0, limit)]
            if len(chosen) >= limit:
                break
    else:
        chosen = sorted(graph, key=lambda n: (-graph.degree(n), str(n)))[:limit]
    chosen_set = set(chosen)
    prefix = f'/api/collections/{collection}'

    def sources(attrs):
        items = []
        seen = set()
        for source_id in str(attrs.get('source_id', '')).split('<SEP>'):
            chunk = snapshot.chunks.get(source_id)
            if not chunk:
                continue
            number = chunk['_document_id']
            if number in seen:
                continue
            seen.add(number)
            doc = snapshot.catalog.by_id[number]
            items.append({'document_id': number, 'title': doc['title'],
                          'url': prefix + '/bron?bewijs=' + quote(source_id, safe='')})
            if len(items) >= 8:
                break
        return items

    nodes = [{'id': str(n), 'label': str(n), 'type': str(graph.nodes[n].get('entity_type', 'Begrip'))[:80],
              'description': str(graph.nodes[n].get('description', '')).replace('<SEP>', '\n')[:3000],
              'degree': graph.degree(n), 'sources': sources(graph.nodes[n])} for n in chosen]
    edges = []
    for a, b, attrs in graph.subgraph(chosen_set).edges(data=True):
        if len(edges) >= 1200:
            break
        edges.append({'source': str(a), 'target': str(b), 'label': str(attrs.get('keywords', 'Relatie'))[:120],
                      'description': str(attrs.get('description', '')).replace('<SEP>', '\n')[:2000],
                      'sources': sources(attrs)})
    return {'nodes': nodes, 'edges': edges, 'total_nodes': graph.number_of_nodes(),
            'total_edges': graph.number_of_edges(), 'limited': len(nodes) < graph.number_of_nodes() or len(edges) < graph.number_of_edges(),
            'focus': focus, 'revision': snapshot.revision}
