"""Experimental, bounded catalogue identity for query planning; no source claims."""
from __future__ import annotations

import json

VERSION = 'planning-source-scope-v2'


def planning_source_scope(documents, selected_ids, tokenizer, maximum_tokens=600, maximum_documents=6, eligible_ids=None):
    """Expose only explicitly selected source identities; never sample the collection.

    Titles are untrusted catalogue labels, not publication/observation dates or
    evidence for a result. Omitted identities remain explicitly accounted for.
    """
    if type(maximum_tokens) is not int or maximum_tokens <= 0:
        raise ValueError('Planning metadata budget must be positive')
    if type(maximum_documents) is not int or maximum_documents < 0:
        raise ValueError('Planning document limit must be non-negative')
    if selected_ids is not None:
        if not isinstance(selected_ids, list) or any(type(i) is not int or i not in documents for i in selected_ids):
            raise ValueError('Unknown selected source; do not widen planning scope')
        ids = sorted(set(selected_ids))
    else:
        ids = []
    eligible = set(documents) if eligible_ids is None else set(eligible_ids)
    if not eligible <= set(documents):
        raise ValueError('Unknown eligible document')
    requested = set(documents) if selected_ids is None else set(ids)
    result = {'kind': 'collection' if selected_ids is None else 'selected' if ids else 'empty',
              'document_count': len(documents) if selected_ids is None else len(ids),
              'documents': [], 'identities_omitted': len(documents) if selected_ids is None else len(ids),
              'filtered_out_count': len(requested - eligible),
              'metadata_only': True}
    cost = lambda value: len(tokenizer.encode(json.dumps(value, ensure_ascii=False)))
    if cost(result) > maximum_tokens:
        raise ValueError('Planning metadata budget cannot fit the scope envelope')
    for key in [i for i in ids if i in eligible][:maximum_documents]:
        title = documents[key].get('title')
        title = title if isinstance(title, str) else ''
        row = {'document': key, 'title': title[:240], 'title_truncated': len(title) > 240}
        candidate = {**result, 'documents': [*result['documents'], row],
                     'identities_omitted': result['identities_omitted'] - 1}
        if cost(candidate) > maximum_tokens:
            break
        result = candidate
    return result
