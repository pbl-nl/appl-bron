"""Opt-in bibliography retrieval from reviewed, hash-bound source facts.

This module never generates answers or searches outside the authorized snapshot.
An unsupported question, incomplete bibliography or unlocatable citation returns
None so the ordinary evidence retrieval pipeline remains responsible.
"""
from functools import lru_cache
import json
from pathlib import Path
import re


MAX_METADATA_TOKENS = 4000


def normalized(value):
    return re.sub(r'[^\w]+', ' ', value.casefold()).strip()


def contains(text, phrase):
    return bool(re.search(r'(?<!\w)' + re.escape(normalized(phrase)) + r'(?!\w)', text))


# Whole-query recognition is deliberately conservative: a substantive question
# mentioning an author must not be answered from bibliography alone.
_OBJECT = r'(?:(?:het rapport|de publicatie|het document|the report) )?bronobject'
_AUTHOR_QUESTIONS = tuple(re.compile(pattern) for pattern in (
    rf'wie (?:is|zijn|was|waren) (?:de )?(?:auteur|auteurs|schrijver|schrijvers) van {_OBJECT}',
    rf'wie (?:schreef|schreven) {_OBJECT}',
    rf'wie (?:heeft|hebben) {_OBJECT} geschreven',
    rf'door wie (?:is|werd) {_OBJECT} geschreven',
    rf'(?:noem|geef) (?:de |alle )?(?:auteurs|schrijvers) van {_OBJECT}',
    rf'welke (?:auteurs|schrijvers) (?:schreven|staan op de titelpagina van) {_OBJECT}',
    rf'who (?:wrote|authored) {_OBJECT}',
    rf'who (?:is|are) the authors? of {_OBJECT}',
))
_PUBLICATION_QUESTIONS = tuple(re.compile(pattern) for pattern in (
    r'welke (?:rapporten|publicaties|documenten|titels) (?:schreef|schreven) bronpersoon',
    r'welke (?:rapporten|publicaties|documenten|titels) (?:heeft|hebben) bronpersoon geschreven',
    r'welke (?:rapporten|publicaties|documenten|titels) zijn (?:geschreven door|van) bronpersoon',
    r'(?:noem|geef) (?:de )?(?:rapporten|publicaties|documenten) van bronpersoon',
    r'which (?:reports|publications|documents) did bronpersoon (?:write|author)',
))


@lru_cache(maxsize=1)
def manifest():
    """Read only curated public source facts, never experiment questions/gold."""
    return json.loads(Path(__file__).with_name('verified_bibliography.json').read_text(encoding='utf-8'))


def _bindings(source, documents):
    reviewed = {}
    for row in source.get('documents', []):
        sha = row.get('sha256', '')
        names = row.get('authors', []) + row.get('corporate_authors', [])
        aliases = row.get('title_aliases', [])
        if (not re.fullmatch(r'[a-f0-9]{64}', sha) or type(row.get('author_page')) is not int
                or row['author_page'] < 1 or not names or not aliases
                or any(not isinstance(value, str) or not value.strip() for value in names + aliases)
                or sha in reviewed):
            raise ValueError('Invalid or ambiguous verified bibliography.')
        reviewed[sha] = row
    # Keep all live IDs for a hash. An identical upload in another collection or
    # outside the selected documents cannot replace the permitted local ID.
    return {number: reviewed[doc['sha256']] for number, doc in documents.items()
            if doc.get('queryable') and doc.get('sha256') in reviewed
            and (not doc.get('pages') or reviewed[doc['sha256']]['author_page'] <= doc['pages'])}


def _choose(query, allowed, records):
    question = normalized(query)
    titles = [(number, alias) for number, row in records.items() for alias in row['title_aliases']
              if contains(question, alias)]
    if titles:
        hashes = {records[number]['sha256'] for number, _ in titles}
        if len(hashes) != 1:
            return None
        number = min(number for number, _ in titles)
        alias = max((alias for _, alias in titles), key=lambda value: len(normalized(value)))
        shape = re.sub(r'(?<!\w)' + re.escape(normalized(alias)) + r'(?!\w)', 'bronobject', question)
        if any(pattern.fullmatch(shape) for pattern in _AUTHOR_QUESTIONS):
            return [number], 'authors_of_publication'
        return None
    if len(allowed) == 1:
        number = next(iter(allowed))
        shape = re.sub(r'\b(?:dit rapport|deze publicatie|dit document|this report)\b', 'bronobject', question)
        if number in records and (any(pattern.fullmatch(shape) for pattern in _AUTHOR_QUESTIONS)
                or question in {'wie zijn de auteurs', 'wie is de auteur', 'who are the authors'}):
            return [number], 'authors_of_publication'
    # A list of an author's reports is only complete when the entire selected
    # catalogue has reviewed metadata. Otherwise ordinary retrieval must run.
    if set(records) != allowed:
        return None
    names = {name for row in records.values() for name in row['authors'] + row['corporate_authors']
             if contains(question, name)}
    if len(names) != 1:
        return None
    name = names.pop()
    shape = re.sub(r'(?<!\w)' + re.escape(normalized(name)) + r'(?!\w)', 'bronpersoon', question)
    if not any(pattern.fullmatch(shape) for pattern in _PUBLICATION_QUESTIONS):
        return None
    selected, hashes = [], set()
    for number, row in sorted(records.items()):
        if name in row['authors'] + row['corporate_authors'] and row['sha256'] not in hashes:
            selected.append(number)
            hashes.add(row['sha256'])
    return (selected, 'publications_by_author') if selected else None


def retrieve_metadata(request, catalog, passages, chunks, tokenizer, *, source=None):
    """Return the normal retrieval result schema, or None to run full retrieval.

    Call only after collection authorization and validate_scope. The additional
    ID intersection here is defense in depth, not a replacement for either.
    Existing passage IDs are mandatory so the normal source viewer can resolve
    every citation. All PDF reading/location work belongs on a worker thread.
    """
    if (request.metadata_route != 'verified-v1' or request.context_strategy != 'none'
            or request.intent_policy != 'current' or request.temporal_cutoff):
        return None
    documents = {number: doc for number, doc in catalog.by_id.items() if doc.get('queryable')}
    allowed = set(documents) if request.document_ids is None else set(request.document_ids)
    if not allowed or not allowed <= set(documents):
        return None
    scoped = {number: documents[number] for number in allowed}
    records = _bindings(manifest() if source is None else source, scoped)
    choice = _choose(request.query, allowed, records)
    if choice is None:
        return None
    chosen, intent = choice
    references, blocks, projection = [], [], []
    located_candidates = 0
    for number in chosen:
        row, doc = records[number], documents[number]
        names = row['authors'] + row['corporate_authors']
        units, author_page_quotes = [], []
        for chunk_id, chunk in sorted(chunks.items(), key=lambda item: item[1].get('chunk_order_index', 0)):
            if catalog.chunk_documents.get(chunk_id) != number:
                continue
            for unit in passages.split_chunk(chunk_id):
                if (unit.get('document') != number or unit.get('pdf_sha256') != doc['sha256']
                        or unit.get('file_path') != doc['pdf_url']
                        or not any(contains(normalized(unit['text']), name) for name in names)):
                    continue
                located_candidates += 1
                if located_candidates > 32:
                    return None
                located = passages.get(unit['evidence_id'])
                verified_pages = [page for page in (located or {}).get('pages', [])
                                  if page.get('page') == row['author_page'] and page.get('matched_words', 0) > 0]
                if verified_pages:
                    units.append(unit)
                    author_page_quotes.extend(page.get('quote', '') for page in verified_pages)
            found = normalized('\n'.join(author_page_quotes))
            if units and all(contains(found, name) for name in names):
                break
        body = normalized('\n'.join(unit['text'] for unit in units))
        located_body = normalized('\n'.join(author_page_quotes))
        if not units or any(not contains(body, name) or not contains(located_body, name) for name in names):
            return None
        # Complete author bundles only. Partial matches never stand in for a
        # full author list, and an oversized bundle falls back without truncation.
        for unit in units:
            ref = {key: unit[key] for key in ('evidence_id', 'parent_chunk_id', 'document', 'title', 'file_path')}
            ref.update(reference_id=str(len(references) + 1), kind='text', pages=[row['author_page']], text=unit['text'])
            references.append(ref)
            roles = json.dumps({'person_authors': row['authors'], 'corporate_authors': row['corporate_authors']}, ensure_ascii=False)
            blocks.append(f"\nBEWIJS [{ref['reference_id']}] {ref['title']} | PDF-pagina's {ref['pages']}\n"
                          f"Gecontroleerde bibliografische rollen, gebonden aan de oorspronkelijke PDF: {roles}\n"
                          f"Oorspronkelijke bronpassage:\n{unit['text']}\n")
        projection.extend({'document': number, 'role': role, 'name': name,
                           'pdf_sha256': row['sha256'], 'pdf_page': row['author_page']}
                          for role, values in (('PERSON_AUTHOR', row['authors']), ('CORPORATE_AUTHOR', row['corporate_authors']))
                          for name in values)
    context = '\n'.join(blocks)
    tokens = len(tokenizer.encode(context))
    budget = min(MAX_METADATA_TOKENS, request.evidence_budget)
    if tokens > budget:
        return None
    parents = list(dict.fromkeys(ref['parent_chunk_id'] for ref in references))
    audit = {'route': 'verified-v1', 'intent': intent, 'scope_checked': True,
             'source_document_ids': chosen, 'budget': budget, 'tokens': tokens,
             'provenance': 'reviewed_original_authorship_pages', 'ready_answer': False}
    return {'evidence': references, 'context': context, 'queries': [request.query],
            'plan': {'resolved_query': request.query, 'metadata_route': audit},
            'context_audit': {'metadata_route': audit}, 'metadata_projection': projection,
            'entity_resolution_strategy': request.entity_resolution_strategy,
            'graph_enabled': False, 'graph': {}, 'exploration': {}, 'selection': {},
            'search_scores': {'text': {}, 'media': {}}, 'tokens': tokens,
            'document_ids': None if request.document_ids is None else sorted(allowed),
            'call_usage': [], 'query_searches': [], 'media_decisions': [],
            'selected_text_ids': parents, 'selected_media_ids': [],
            'candidate_text_ids': parents, 'candidate_media_ids': [],
            'admitted_parent_chunk_ids': parents, 'catalogue_version': catalog.version}
