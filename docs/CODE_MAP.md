# Code map

[Home](../README.md) · [Documentation](README.md)

Paths below are relative to the repository root.

The root is the active BRON checkout. See [Project structure and storage](PROJECT_STRUCTURE.md)
for the archive, PostgreSQL, originals and credentials. The query pipeline is grouped
under `backend/pipeline/`; it is no longer a set of root-level Python files.

## Pipeline en belangrijke bestanden

```text
Browser → identiteit/rechten → collectie-snapshot uit PostgreSQL
        → vraag + begrensde geschiedenis → planning
        → lexicaal/vector/graaf/tabellen → bewijsselectie
        → optionele geverifieerde berekening → antwoord → antwoordcontrole
        → gestreamd antwoord, originele bronlinks, gebruik en auditcase

Upload/import → hashcontrole → extractie/LightRAG-scratch
              → transactionele PostgreSQL-index + nieuwe collectierevisie
```

### Server, opslag en toegang

| Bestand | Verantwoordelijkheid |
| --- | --- |
| `start_bron.py`, `stop_bron.py` | Starten en stoppen vanuit Python of een IDE zonder shellscripts; lokale poort 9636. |
| `run.py` | Configuratie laden en Uvicorn starten; handmatige ontwikkel-/hostingpoort 9635. |
| `Start-BRON.vbs`, `Start-Local.cmd`, `Stop-Local.cmd`, `scripts/local_starter.py` | Lokale start, browserinrichting, PostgreSQL en stoppen; eigen configuratie op poort 9636. |
| `Start-Collections.ps1` | Compatibiliteitsalias voor dezelfde lokale starter; geen afzonderlijke app of configuratie. |
| `Start-Demo.cmd`, `scripts/Start-Demo.ps1` | Voorbereide demo-host starten vanuit Windows, met versie- en toegangscontrole voordat de tunnel wordt gepubliceerd. |
| `backend/app.py` | FastAPI-lifecycle, geautoriseerde collectie-/document-/chat-/query-/bronroutes en streaming. |
| `backend/config.py` | Instellingen, vaste organisatie-/collectie-ID's en configuratievalidatie. |
| `backend/version.py` | Centrale release-identiteit voor API en distributie. |
| `backend/store.py` | PostgreSQL-transacties, collecties, documenten, chats, credentials, jobs, usage en queryleases. |
| `backend/schema.sql` | Basisschema en indexen voor de collectieapp. |
| `backend/access_schema.sql` | Migratie voor accounts, groepen, toegangsrechten en beheerlogboek. |
| `backend/access.py` | Actuele account-, rol- en collectierechten. |
| `backend/administration.py` | Gedeelde beheeroperaties voor dashboard en CLI, conflictcontrole en audit. |
| `admin.py` | Vertrouwde server-CLI voor dezelfde beheeroperaties. |
| `backend/access_auth.py` | Verifieert Cloudflare Access JWT's en maakt stabiele gebruikersidentiteiten. |
| `backend/email_domains.py` | Exacte domeincontrole voor aanmelding en accountbeheer; standaard SCP, PBL en UU. |
| `backend/identity.py` | Het kleine gedeelde `Principal`-waardetype; geen opslagafhankelijkheid. |
| `backend/provider.py` | Providerclient per gebruiker/verzoek, chat/embeddingbinding, begrensde embeddingbatches en tokenregistratie; hergebruik van identieke query-embeddings blijft binnen dat ene verzoek. |
| `backend/provider_gateway.py` | Gedeelde PostgreSQL-capaciteit, providerheaders, wachttijden, retries en inhoudsvrije metingen. |
| `backend/ingestion_checkpoint.py`, `backend/ingestion_stages.py` | Duurzame extractie en exacte API-resultaten; herhaalbare LightRAG-opbouw met stabiele bronverwijzingen. |
| `backend/ingestion_batch.py`, `backend/ingestion_contract.py` | Uploadmodus en beschikbaarheid, Batch-indiening, polling, gedeeltelijke resultaten en herstel. |
| `backend/ingestion_worker.py` | Geïsoleerde workerprocessen, herstart, ouderprocesbewaking en afsluiten. |
| `backend/runtime.py` | Collectie-snapshotcache per revisie, `DatabaseCatalog`, `DatabaseVectors` en request-local `DatabaseQueries`. |
| `backend/metadata_router.py`, `backend/verified_bibliography.json` | Optionele bibliografische zoekroute met gecontroleerde PDF-hashes, toegestane bronscope en oorspronkelijke citeerbare passages; standaard uit. |
| `backend/ingestion.py` | Upload/mapimport, veilige paden, hash-deduplicatie, jobleases en indexpublicatie. LightRAG-bestandsopslag is hier tijdelijk scratch en blijft nodig. |
| `backend/ingestion_vectors.py` | Verzamelt definitieve graafvectorrecords in een verse importpoging en schrijft ze in begrensde batches vóór databasepublicatie. |
| `backend/ingestion_progress.py` | Begrensde fase-/fragmentvoortgang per job, echte activiteit en veilige publieke velden; geen ruwe globale logs. |
| `backend/ingestion_status.py` | Veilige openbare verwerkingsmeldingen zonder ruwe parser- of providerfouten. |
| `scripts/copy_collection.py` | Gecontroleerde overdracht van een bestaande PDF-organisatiecollectie naar een lege doelcollectie, met behoud van de index en hashcontrole. |
| `backend/graph.py` | Begrensde, doorzoekbare kennisgraaf voor de collectie-interface. |
| `backend/input_security.py` | Controleert gebruikersinvoer vóór providercalls. |
| `backend/input_security_patterns.json` | Gedeelde patroondefinities voor backend en frontend. |
| `backend/upstream_request.py` | Geïsoleerde import van LightRAG's requestmodel zonder CLI-argumenten te consumeren. |

### Vraag, bewijs, generatie en controle

| Bestand | Verantwoordelijkheid |
| --- | --- |
| `backend/pipeline/pilot_queries.py` | Requestcontract en gedeelde orchestratie van voorbereiding, generatie, review, audit en kosten. De productrouter staat in `backend/app.py`. |
| `config/pilot-defaults.json` | Gedeelde bestaande basisinstellingen voor de query-UI. De `PilotRequest`-velden bepalen de extra retrieval-/experimentdefaults. |
| `backend/pipeline/conversation_context.py` | Geschiedenis binnen budget en huidige bronscope brengen. |
| `backend/pipeline/query_planning.py` | Plannerprompt en geldige, begrensde zoekplannen. |
| `backend/pipeline/evidence_retrieval.py` | Scoping vóór ranking; fusie van lexicale/vector/media/graafresultaten; selectie en bewijscontext. Catalogus en vectoradapter worden expliciet aangeleverd. |
| `backend/pipeline/candidate_previews.py` | Brongebonden kandidaatpreviews, waaronder de behouden optionele previewvariant. |
| `backend/pipeline/selection_context.py` | Begrensde, oorspronkelijke tekstvensters voor selectie. |
| `backend/pipeline/text_matching.py` | Gedeelde Nederlandse stopwoorden en lexicalisatie. |
| `backend/pipeline/table_retrieval.py` | Tabelherkenning, schema-bewuste previews en toelating van intacte media. |
| `backend/pipeline/passage_units.py` | Stabiele citeerbare tekstpassages en exacte PDF-woordherkomst. |
| `backend/pipeline/document_context.py` | Documentmetadata, secties en broncontext voor de optionele contextuele route. |
| `backend/pipeline/contextual_retrieval.py` | Metadata/structured/adaptive retrieval met dezelfde bronscope en budgetgrenzen. |
| `backend/pipeline/temporal_context.py` | Datumbereiken en beschikbaarheid van bronnen op een cutoff. |
| `backend/pipeline/path_context.py` | Begrensde deterministische paden en instellingen voor de actieve graafroute. |
| `vendor/pathrag_scoring.py` | Behouden PathRAG-scorealgoritme met oorspronkelijke bron-/licentievermelding. |
| `backend/pipeline/entity_resolution.py` | Optionele aliasresolutie met behoud van bron-ID's. |
| `config/entity_resolution_aliases.json` | Expliciete, experimentele aliasgroepen; geen standaardherbouw van de graaf. |
| `backend/pipeline/related_exploration.py` | Brongebonden begrippen voor Verder verkennen. |
| `backend/pipeline/research_intent.py` | Optionele verduidelijking en conditionele scope, met toegeschreven alternatieven. |
| `backend/pipeline/research_planning_context.py` | Begrensde documentidentiteit voor de planner; geen vervangend bewijs. |
| `backend/pipeline/research_method_reservation.py` | Optionele reservering van methodedetails uit geselecteerde documenten. |
| `backend/pipeline/research_table_passages.py` | Optionele compacte tabelpassages met behoud van bronverband. |
| `backend/pipeline/research_temporal.py` | Optionele interpretatie van historische cutoffs versus retrospectieve vergelijking. |
| `backend/pipeline/generation_messages.py` | Exacte berichtopbouw en instructies voor antwoordgeneratie. |
| `backend/pipeline/source_calculations.py` | Expliciete rekenplannen, bronoperanden valideren, deterministisch rekenen en resultaatcontrole. |
| `backend/pipeline/answer_review.py` | Laatste modelcontrole, citatie-/reken-/taalvalidatie en gesloten fallback bij ongeldige uitvoer. |
| `backend/pipeline/source_coverage.py` | Controle op dekking van expliciet genoemde bronnen. |
| `backend/pipeline/dutch_output.py` | Controle van de Nederlandse antwoordtaal. |
| `backend/pipeline/evidence_sources.py` | Citaten ontleden, valideren en bronverwijzingen samenstellen. |
| `backend/pipeline/request_limits.py` | Eén tokenledger over alle modelstappen, ook bij gelijktijdige calls en onbekende kosten. |
| `backend/pipeline/request_cost.py` | Token-/usageverantwoording voor audit en interface. |
| `backend/static/source-viewer.html` | Oorspronkelijke PDF-/paginaviewer met passagehighlight; collectieautorisatie blijft op de server. |

De bestanden met `research_` zijn hier **actieve optionele productfuncties**.
Hun naam alleen was geen reden om ze te verwijderen. Niet-gepromoveerde
outline-, layout- en proportionprototypes staan alleen in de historische back-up.

### Browser en distributie

| Bestand of samenhangende map | Verantwoordelijkheid |
| --- | --- |
| `ui/src/main.tsx` | Start alleen de collections-app. |
| `ui/src/features/CollectionsApp.tsx` | Applicatieshell, collectie-/documentbeheer, sleutelinstelling en gespreksnavigatie. |
| `ui/src/features/IngestionOverview.tsx`, `ui/src/hooks/useIngestionMonitor.ts` | Verwerkingsstatus over toegankelijke collecties volgen tijdens navigatie, met veilige foutmeldingen en opnieuw proberen. |
| `ui/src/features/QueryChat.tsx` | Vraag-/antwoordflow, streaming, geschiedenis en requestinstellingen. |
| `ui/src/features/CollectionGraph.tsx` | Huidige collectie-kennisgraaf. |
| `ui/src/features/Administration.tsx` | Beheer van accounts, groepen en collectierechten. |
| `ui/src/api/collections.ts` | Geautoriseerde collectie-API. |
| `ui/src/api/lightrag.ts` | Query-, publicatie- en broncontracten die door de huidige query-UI worden hergebruikt. |
| `ui/src/lib/demoSession.ts` | Actieve sessiestatus die door de gedeelde UI wordt gebruikt. |
| `ui/src/components/retrieval/ChatMessage.tsx`, `AnswerTable.tsx` | Antwoord, citaten en tabelweergave. |
| `ui/src/components/retrieval/SourcePanel.tsx` | Bronpaneel en oorspronkelijke passage-/PDF-links. |
| `ui/src/components/retrieval/AnswerProgress.tsx` | Werkelijke pipelinevoortgang. |
| `ui/src/components/retrieval/RequestUsageDetails.tsx`, `ContextMeter.tsx` | Tokenbudget en geregistreerd gebruik. |
| `ui/src/components/retrieval/QuerySettings.tsx`, `ExperimentalSettings.tsx` | Standaard- en optionele onderzoeksinstellingen; uitleg volgt de geselecteerde optie. |
| `ui/src/components/retrieval/PublicationFilter.tsx`, `SCPWelcome.tsx` | Bronselectie en startscherm. |
| `ui/src/components/retrieval/conversation.ts` | Geschiedenispayload; gesprekken worden opgeslagen via de collectie-API. |
| `ui/src/lib/inputSecurity.ts`, `experimentalSettings.ts` | Clientvalidatie en consistente optiecombinaties. |
| `ui/src/components/ui/`, `components/collection/Modal.tsx`, `ThemeProvider.tsx`, `hooks/useTheme.tsx` | De nog gebruikte bedieningselementen, dialogen en themakeuze. |
| `ui/src/stores/settings.ts` | Voorkeuren voor zoekinstellingen, thema en bewaarde interfacetaal. |
| `ui/src/index.css`, `i18n.ts`, `locales/`, `public/` | Vormgeving, Nederlandse/Engelse interfaceteksten, logo's en statische assets. De taalkeuze verandert geen broninhoud of antwoordprompts. |
| `ui/src/pilotDefaults.ts`, `lib/constants.ts`, `lib/utils.ts` | Gedeelde defaults, constanten en UI-hulpfuncties. |
| `ui/package.json`, `bun.lock`, `vite.config.ts`, `tsconfig*.json` | Frontendafhankelijkheden, build en typecontrole. |
| `webui/` | Gegenereerde productiebuild; aanpassen via `ui/`. |
| `checks/test_*.py`, `ui/src/**/*.test.ts` | Collectie-/autorisatie-/ingestion-/pipeline-/UI-regressies. |
| `checks/fixtures/` | Kleine draagbare bron- en invoerfixtures voor die tests. |
| `docs/RELEASE_CHECKS.md`, `docs/release-*/` | Functionele en visuele controles per release. Oude private traces blijven uitgesloten. |
| `docs/PERFORMANCE.md` | Gemeten optimalisaties, reproduceerbare controles en grenzen van de metingen. |
| `requirements.txt`, `Dockerfile`, `compose.yaml`, `.dockerignore` | Serverafhankelijkheden en hostingconfiguratie. |
| `.env.example`, `access.example.json` | Configuratiesjablonen zonder echte secrets. |
| `package_hosting.py` | Bouwt een gecontroleerde ZIP met broncode en webbuild, zonder runtime-/privégegevens. |

## Welke opslag blijft noodzakelijk?

PostgreSQL is leidend voor documenten, chunks, vectoren, graafrecords, media,
rechten, chats, credentials en gebruik. `var/collections/<uuid>/` bewaart originele
bronbestanden, afgeleide bronpagina's/previews, `evidence_store` met PDF-woorden en
provenance, en auditcases. Die laatste bevatten de broncontext van eerdere antwoorden
en mogen niet worden behandeld als nutteloze caches. PostgreSQL en bestanden
moeten samen worden geback-upt.

Verwijderd uit v3.5: oude SQLite-chat-/mediastores, JSON-catalogusfallbacks,
duplicaatcatalogi/embeddings en oude import-/visiontussenproducten. Ingestion
gebruikt nog tijdelijke LightRAG JSON/vectorbestanden in scratch vóór de
transactionele databasepublicatie; die code dient dus nog een functie.

De back-up bevat ook alle oude onderzoeksbestanden. De centrale geschiedenis
vermeldt de resultaten en grenzen; de exacte ruwe bewijzen zijn herstelbaar zonder
de actieve applicatie opnieuw met losse researchmappen te vullen.
