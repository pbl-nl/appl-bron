"""Unmodified scoring function from the user's local PathRAG implementation.

Source: ../PathRAG/PathRAG/PathRAG/operate.py:1058-1110
Commit: afb88e57ae24c2d245614b5c6c44e4cb0eef5d5e
SHA256(source file): 4F819C73AD94A5E6FA629B9F2A68D835A88ED03554C2FD6258BF999B521DB6F7
Origin: https://github.com/BUPT-GAMMA/PathRAG (see research.md for verified provenance).
Upstream README declares MIT; matching LICENSE text was not present locally.
Local integration changes are kept outside this function.
"""
from collections import defaultdict

def bfs_weighted_paths(G, path, source, target, threshold, alpha):
    results = [] 
    edge_weights = defaultdict(float)  
    node = source
    follow_dict = {}

    for p in path:
        for i in range(len(p) - 1):  
            current = p[i]
            next_num = p[i + 1]

            if current in follow_dict:
                follow_dict[current].add(next_num)
            else:
                follow_dict[current] = {next_num}

    for neighbor in follow_dict[node]:
        edge_weights[(node, neighbor)] += 1/len(follow_dict[node])

        if neighbor == target:
            results.append(([node, neighbor]))
            continue
        
        if edge_weights[(node, neighbor)] > threshold:

            for second_neighbor in follow_dict[neighbor]:
                weight = edge_weights[(node, neighbor)] * alpha / len(follow_dict[neighbor])
                edge_weights[(neighbor, second_neighbor)] += weight

                if second_neighbor == target:
                    results.append(([node, neighbor, second_neighbor]))
                    continue

                if edge_weights[(neighbor, second_neighbor)] > threshold:    

                    for third_neighbor in follow_dict[second_neighbor]:
                        weight = edge_weights[(neighbor, second_neighbor)] * alpha / len(follow_dict[second_neighbor]) 
                        edge_weights[(second_neighbor, third_neighbor)] += weight

                        if third_neighbor == target :
                            results.append(([node, neighbor, second_neighbor, third_neighbor]))
                            continue
    path_weights = []
    for p in path:
        path_weight = 0
        for i in range(len(p) - 1):
            edge = (p[i], p[i + 1])
            path_weight += edge_weights.get(edge, 0)  
        path_weights.append(path_weight/(len(p)-1))

    combined = [(p, w) for p, w in zip(path, path_weights)]

    return combined
