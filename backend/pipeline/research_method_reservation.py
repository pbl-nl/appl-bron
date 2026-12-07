"""Experimental admission filter; source selection and method discovery stay intact.

This only filters already discovered method candidates. Exact publication-page
identities are provenance links, not proof that every linked source is relevant.
Scope/version/date eligibility must be enforced by the caller's allowed chunks.
"""

VERSION = 'selected-documents-v1'


def reserve_methods(method_ids, selected_documents, chunk_documents, documents, allowed_text, allowed_documents=None):
    selected = set(selected_documents) & set(documents)
    eligible = ({chunk_documents[cid] for cid in allowed_text if cid in chunk_documents}
                if allowed_documents is None else set(allowed_documents) & set(documents))
    selected &= eligible
    permitted = set(selected)
    links = []
    # One explicit hop only, never family/title similarity or transitive closure.
    for source, doc in documents.items():
        target_url = doc.get('date_source_url')
        if not isinstance(target_url, str) or not target_url:
            continue
        for target, page in documents.items():
            if page.get('source_kind') != 'web_snapshot' or page.get('pdf_url') != target_url:
                continue
            if source in eligible and target in eligible and (source in selected or target in selected):
                permitted.update((source, target))
                links.append({'source': source, 'target': target, 'kind': 'publication_provenance_page'})
    candidates = list(dict.fromkeys(cid for cid in method_ids if cid in allowed_text))
    # A selector that returns no usable source is a separate failure mode. Do
    # not turn existing partial evidence into an empty answer in this ablation.
    retained = [cid for cid in candidates if not selected or chunk_documents.get(cid) in permitted]
    return retained, {'version': VERSION, 'selected_documents': sorted(selected),
        'permitted_documents': sorted(permitted), 'provenance_links': links,
        'fallback': 'no_selected_document' if not selected else None,
        'candidate_method_ids': candidates, 'retained_method_ids': retained,
        'excluded_method_ids': [cid for cid in candidates if cid not in retained]}
