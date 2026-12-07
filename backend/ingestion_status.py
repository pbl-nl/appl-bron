"""Public ingestion messages: never expose arbitrary parser/provider exceptions."""
STAGES = frozenset({'In wachtrij', 'Tekst lezen', 'Zoekindex en kennisnetwerk opbouwen',
    'Wacht op hervatten', 'Wacht op capaciteit', 'Wacht op batch', 'Wacht op opnieuw proberen',
    'Mislukt', 'Beschikbaar voor vragen'})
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

RECOVERY_ERRORS = {
    'credentials_changed': 'De API-instellingen of sleutel zijn gewijzigd. Controleer deze en probeer opnieuw.',
    'inputs_changed': 'De verwerkingsinstellingen zijn gewijzigd. Probeer opnieuw om een nieuwe verwerking te starten.',
    'uncertain': 'Een eerdere API-aanvraag is mogelijk uitgevoerd. Opnieuw proberen kan extra API-kosten geven.',
    'quota': 'Het API-tegoed of een bestedingslimiet is bereikt. Controleer je provideraccount en probeer opnieuw.',
    'authentication': 'De API-sleutel of toegangsrechten zijn niet geaccepteerd. Controleer Instellingen en probeer opnieuw.',
    'invalid_request': 'De provider accepteert deze modelinstellingen niet. Controleer Instellingen en probeer opnieuw.',
    'retry_exhausted': 'De provider blijft aanvragen weigeren. Je voortgang is bewaard. Controleer je provider en probeer later opnieuw.',
    'batch_unsupported': 'Batchverwerking is niet beschikbaar voor deze API-instellingen.',
    'batch_credentials': 'De API-sleutel heeft geen toegang tot Batch. Controleer de rechten en probeer opnieuw.',
    'batch_quota': 'Het API-tegoed of een bestedingslimiet blokkeert de batch. Controleer je API-project.',
    'batch_uncertain': 'De batch is mogelijk ingediend. Controleer het API-project voordat je opnieuw probeert.',
    'batch_incomplete': 'De batch bevat geen volledig herleidbaar resultaat. Controleer de batch in je API-project.',
    'batch_too_large': 'Een aanvraag is groter dan de ingestelde Batch-capaciteit. Vraag de beheerder de limiet te verhogen.',
    'batch_failed': 'De provider kon een batchaanvraag niet verwerken. Controleer je API-instellingen en probeer opnieuw.',
}


def public_job(row):
    from .store import serial
    from .ingestion_progress import public_progress
    result = serial(row)
    fallback = {'pending': 'In wachtrij', 'processing': 'Bezig met verwerken',
                'complete': 'Beschikbaar voor vragen', 'failed': 'Mislukt', 'cancelled':'Gestopt', 'cancelling':'Wacht op stoppen'}
    if result.get('stage') not in STAGES:
        result['stage'] = fallback.get(result['status'], 'Verwerking')
    if result['status']=='failed' and result.get('wait_reason') in RECOVERY_ERRORS:
        result['error'] = RECOVERY_ERRORS[result['wait_reason']]
    elif result.get('error') and result['error'] not in ERRORS:
        result['error'] = 'Verwerking mislukt. Controleer het bestand en je API-instellingen en probeer opnieuw.'
    reason = result.get('wait_reason')
    if reason == 'provider_retry': reason = 'retry'
    result['wait_reason'] = reason if reason in {'capacity','batch','retry','cancellation',*RECOVERY_ERRORS} else None
    result['mode'] = result.get('mode') if result.get('mode') in {'batch','hybrid'} else 'quick'
    result['control_error'] = 'cleanup_retry' if result.get('control_error') else None
    result['progress'] = public_progress(result.get('progress')) if result['status'] != 'pending' or result['wait_reason'] else {}
    return result


async def public_jobs(db, rows):
    identifiers = [row['id'] for row in rows]
    metrics = await db.fetch("""SELECT job_id,count(*) AS batch_rounds,
        count(*) FILTER(WHERE state IN ('complete','cleaned')) AS batch_completed,
        min(created_at) FILTER(WHERE state NOT IN ('complete','cleaned','failed')) AS batch_wait_since
        FROM ingestion_batches WHERE job_id=ANY($1::uuid[]) GROUP BY job_id""", identifiers)
    by_id = {row['job_id']: dict(row) for row in metrics}
    result = []
    for row in rows:
        detail = by_id.get(row['id'], {})
        detail.pop('job_id', None)
        result.append(public_job({**dict(row), **detail}))
    return result
