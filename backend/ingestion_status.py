"""Public ingestion messages: never expose arbitrary parser/provider exceptions."""
STAGES = frozenset({'In wachtrij', 'Tekst lezen', 'Zoekindex en kennisnetwerk opbouwen',
    'Wacht op hervatten', 'Mislukt', 'Beschikbaar voor vragen'})
ERRORS = frozenset({
    'Dit PDF-bestand is beveiligd. Upload een onbeveiligde kopie.',
    "Maximaal 2000 pagina's per document.",
    'Deze PDF bevat geen leesbare tekst. Voer eerst OCR uit en upload de tekstherkende PDF.',
    'Dit document is na uitpakken te groot.',
    'Dit document bevat te veel tekst; splits het in kleinere documenten.',
    'Dit document bevat geen leesbare tekst.',
    'Het bestand is gewijzigd of niet beschikbaar.',
    'Er is geen verwerkingsresultaat ontvangen.',
    'De indexering is niet afgerond. Controleer je API-sleutel en probeer opnieuw.',
    'Verwerking onderbroken. Probeer opnieuw.',
    'Deze verwerking is overgenomen door een andere worker.',
    'Verwerking mislukt. Controleer het bestand en je API-instellingen en probeer opnieuw.',
})


def public_job(row):
    from .store import serial
    from .ingestion_progress import public_progress
    result = serial(row)
    fallback = {'pending': 'In wachtrij', 'processing': 'Bezig met verwerken',
                'complete': 'Beschikbaar voor vragen', 'failed': 'Mislukt'}
    if result.get('stage') not in STAGES:
        result['stage'] = fallback.get(result['status'], 'Verwerking')
    if result.get('error') and result['error'] not in ERRORS:
        result['error'] = 'Verwerking mislukt. Controleer het bestand en je API-instellingen en probeer opnieuw.'
    result['progress'] = public_progress(result.get('progress')) if result['status'] != 'pending' else {}
    return result
