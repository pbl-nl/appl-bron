"""Disambiguate literal source intervals from the answer's citation syntax.

Only change brackets to parentheses when the central value and both bounds occur
together in a source cited in the same paragraph. Unknown citations stay unknown.
This is formatting, not validation of a measurement's meaning or uncertainty type.
"""
import re
from decimal import Decimal
from backend.pipeline.evidence_sources import citation_ids

NUMBER=r'\d+(?:[.,]\d+)?'
UNIT=r'(?:%|(?:mega|kilo)?ton|kg|mg|g|km|cm|mm|m[²³]?|procent|miljoen|miljard)'
INTERVAL=re.compile(rf'(?<![\d.,])(?P<value>{NUMBER})(?P<unit>\s*(?:{UNIT}\s*)?)'
                    rf'(?P<interval>\[\s*(?P<low>{NUMBER})\s*[-–—]\s*(?P<high>{NUMBER})\s*\])')

def _compact(text):
    return re.sub(r'\s+','',text).replace(',','.').replace('–','-').replace('—','-')

def normalize_source_intervals(text,evidence_by_id):
    changes=[]
    parts=re.split(r'(\n\s*\n)',text)
    for i in range(0,len(parts),2):
        paragraph=parts[i]
        # An interval cannot cite the evidence used to prove that it is an
        # interval: remove all candidate intervals before collecting citations.
        citation_text=INTERVAL.sub(lambda m:m['value']+m['unit'],paragraph)
        sources=[_compact(evidence_by_id[c]) for c in citation_ids(citation_text) if c in evidence_by_id]
        def replace(match):
            value,low,high=(_compact(match[k]) for k in ('value','low','high'))
            if not Decimal(low)<=Decimal(value)<=Decimal(high):return match[0]
            # Bare integer + brackets can also be a chapter number followed by
            # genuine citations. Require a measurement unit or an explicit
            # estimate label; decimal source intervals are already distinctive.
            tail=paragraph[match.end():]
            before=paragraph[max(0,match.start()-45):match.start()]
            measurement=(match['unit'].strip() or re.match(rf'\s*{UNIT}(?!\w)',tail,re.I)
                         or re.search(r'(?:raming|schatting|uitstoot|emissie|waarde)(?:\s+\w+){0,3}\s*$',before,re.I)
                         or ',' in match['value'] or '.' in match['value'])
            if not measurement:return match[0]
            literal=re.compile(r'(?<![\d.])'+re.escape(value)+r'[^\d\[\].!?;]{0,36}\['+
                               re.escape(low)+'-'+re.escape(high)+r'\]')
            if not any(literal.search(source) for source in sources):return match[0]
            interval=match['interval']
            rendered='('+interval[1:-1].replace('-','–').replace('—','–')+')'
            changes.append({'original':interval,'rendered':rendered})
            return match['value']+match['unit']+rendered
        parts[i]=INTERVAL.sub(replace,paragraph)
    return ''.join(parts),changes
