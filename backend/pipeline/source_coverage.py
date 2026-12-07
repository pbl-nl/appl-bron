"""Display-only notice for explicitly named publications missing from references."""
import re


def normalized(text):
    return ' '.join(re.findall(r'\w+', text.casefold()))


def source_coverage(query, references, publications):
    query = ' ' + normalized(query) + ' '
    available = {item['file_path'] for item in references}
    requested = []
    for publication in publications:
        title = publication['title']
        variants = [title]
        short = title.split(':', 1)[0]
        if len(short.split()) >= 4:
            variants.append(short)
        if any(' ' + normalized(variant) + ' ' in query for variant in variants):
            requested.append({'title':title, 'pdf_url':publication['pdf_url']})
    return {'requested':requested, 'missing':[item for item in requested if item['pdf_url'] not in available]}
