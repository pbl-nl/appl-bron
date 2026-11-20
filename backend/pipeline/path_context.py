"""Bounded, deterministic graph path scoring over collection-scoped evidence."""
from __future__ import annotations

import re
import unicodedata
from itertools import combinations
from dataclasses import dataclass

import networkx as nx

from vendor.pathrag_scoring import bfs_weighted_paths

VERSION = "scp-pathrag-1"
MAX_SEEDS = 6
MAX_PATHS = 15
MAX_CANDIDATES_PER_PAIR = 1500
MAX_EXPANSIONS = 60000
ADDED_TOKEN_BUDGET = 6000


@dataclass(frozen=True)
class PathSettings:
    max_hops: int = 3
    max_paths: int = 15
    max_seeds: int = 6
    alpha: float = 0.8
    threshold: float = 0.3
    budget: int = 6000

    def __post_init__(self):
        if not (1 <= self.max_hops <= 4 and 1 <= self.max_paths <= 30 and 2 <= self.max_seeds <= 8
                and 0 < self.alpha <= 1 and 0 <= self.threshold <= 1 and 0 <= self.budget <= 12000):
            raise ValueError("Ongeldige PathRAG-instellingen")


def normalize(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.findall(r"\w+", value))


def canonical(path):
    path = tuple(path)
    return min(path, path[::-1])


def enumerate_paths(graph, seeds, settings=PathSettings()):
    """Simple paths <=3 hops; deterministic order and explicit work limits.

    Same search scope as local PathRAG, with distance pruning and hard bounds.
    A path is identified by traversal order (up to reversal), not its node set.
    """
    pairs, expansions, capped = {}, 0, False
    for source, target in combinations(dict.fromkeys(seeds), 2):
        distances = nx.single_source_shortest_path_length(graph, target, cutoff=settings.max_hops)
        if source not in distances:
            continue
        found = []

        def visit(path):
            nonlocal expansions, capped
            if expansions >= MAX_EXPANSIONS or len(found) >= MAX_CANDIDATES_PER_PAIR:
                capped = True
                return
            current = path[-1]
            if current == target:
                found.append(path)
                return
            if len(path) >= settings.max_hops + 1:
                return
            for neighbor in sorted(graph.neighbors(current)):
                if expansions >= MAX_EXPANSIONS or len(found) >= MAX_CANDIDATES_PER_PAIR:
                    capped = True
                    break
                expansions += 1
                if neighbor in path or distances.get(neighbor, settings.max_hops + 1) > settings.max_hops - len(path):
                    continue
                visit(path + [neighbor])

        visit([source])
        if found:
            pairs[source, target] = found
        if expansions >= MAX_EXPANSIONS:
            break
    return pairs, {"candidate_paths": sum(map(len, pairs.values())), "expansions": expansions, "search_capped": capped}


def ranked_paths(graph, seeds, settings=PathSettings()):
    pairs, stats = enumerate_paths(graph, seeds, settings)
    scores = {}
    for (source, target), paths in pairs.items():
        # Original searches both directions. Keep the higher orientation score.
        for start, end, oriented in [(source, target, paths), (target, source, [p[::-1] for p in paths])]:
            for path, score in bfs_weighted_paths(graph, oriented, start, end, settings.threshold, settings.alpha):
                key = canonical(path)
                scores[key] = max(scores.get(key, 0), score)
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    return ranked[:settings.max_paths], stats
