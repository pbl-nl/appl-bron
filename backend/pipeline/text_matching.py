"""Shared Dutch lexical matching for text, table previews and history."""
from backend.pipeline.path_context import normalize

STOP = set("de het een en van in op uit met voor naar als is zijn aan die dat deze dit geef welke hoe wat kan ik of te om door bij tot over alle wordt worden per tussen volgens maak ook niet wel jaar tabel figuur rapport publicatie".split())


def terms(text):
    return {w for w in normalize(text).split() if len(w) > 2 and w not in STOP}
