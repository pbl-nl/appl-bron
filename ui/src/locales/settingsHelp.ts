const en = {
  query: {
    retrieval: 'Search approach',
    retrievalOptions: {
      reranked: 'Focused evidence selection', iterative: 'Evidence selection + follow-up search',
      graph: 'Subquestions + knowledge network', decomposed: 'Subquestions + text and tables',
      fused: 'Text and tables', legacy: 'Earlier LightRAG + PathRAG approach (all publications)'
    },
    retrievalHelp: {
      reranked: 'Searches text and available tables, then selects relevant evidence before writing the answer.',
      iterative: 'Selects evidence, then searches again for missing points. The extra search and selection can take longer.',
      graph: 'Splits the question into searches and follows connections in the knowledge network to find source passages.',
      decomposed: 'Splits the question into searches across text and available tables, without the additional graph search.',
      fused: 'Combines text and table results directly, without subquestion planning or AI evidence selection.',
      legacy: 'Uses the earlier LightRAG retrieval pipeline across all publications. Configure its query mode and optional paths below.'
    },
    fine: 'Detailed settings', evidence: 'Maximum evidence budget',
    evidenceHelp: 'Allows up to {{budget}} tokens of source evidence. More space can increase processing time and cost; it does not guarantee a better answer.',
    answer: 'Answer style', research: 'Research answer (about 300 words)', concise: 'Concise (about 150 words)',
    detailed: 'Detailed (about 600 words)', custom: 'Saved custom answer style', researchFull: 'Research answer (complete)',
    answerHelp: {
      research: 'Requests about 300 words while retaining requested table cells and method details.',
      concise: 'Requests about 150 words while retaining essential citations and limitations.',
      detailed: 'Requests about 600 words with relevant methods, citations and limitations.',
      custom: 'Uses your saved custom answer instructions.', paragraphs: 'Organises the answer into several paragraphs.',
      paragraph: 'Requests a single paragraph.', bullets: 'Organises the answer as bullet points.'
    },
    instructions: 'Additional instructions', instructionExample: 'For example: explain differences between population groups.',
    citations: 'BRON continues to include source references.', planning: 'Compare search planning', variant: 'Experimental variant',
    planningOptions: {
      current: 'Current question-driven planning', original: 'Original + standalone question',
      complementary: 'Complementary aspects and search terms', standard: 'Fixed methods and figures searches'
    },
    planningHelp: {
      current: 'Plans searches from your question and adds methods or figures searches when the question needs them.',
      original: 'Searches only the original question and its standalone version, without extra aspect searches.',
      complementary: 'Plans complementary aspect searches and removes near-duplicates to broaden evidence coverage.',
      standard: 'Always adds methods and figures searches, including when your question does not explicitly request them.',
      inactive: 'This setting has no effect with “Text and tables”, which does not plan subquestions.'
    },
    chunks: 'How large are the text blocks?',
    chunksHelp: 'The index uses blocks of up to 1,200 tokens with 150 tokens of overlap. A different block size requires reprocessing. Selected blocks are divided into short original passages for citations. The older top-k controls belong to the earlier LightRAG approach.',
    resetMode: 'Reset query mode', resetFormat: 'Reset answer format', reset: 'Reset to default',
    paths: 'Follow connections (PathRAG)', pathsHelp: 'Experimental: includes connections between concepts and their source passages. This can take longer.',
    media: 'Tables and figures',
    mediaOptions: { none: 'Running text only', layout: 'Include PDF layout', structured: 'Include tables and figures', verified: 'Also read the original page' },
    mediaHelp: {
      none: 'Uses running text without additional table, figure or page context.',
      layout: 'Adds available PDF layout context to help interpret the text.',
      structured: 'Adds available tables and figures, including columns, units and footnotes.',
      verified: 'Also provides the original page for visual checking. This can increase processing time and cost.'
    },
    modeHelp: {
      local: 'Finds source evidence through concepts that match the question.',
      global: 'Finds source evidence through broader relationships and themes.',
      hybrid: 'Combines concept-based and relationship-based retrieval.',
      mix: 'Combines concepts, relationships and direct text-vector retrieval.',
      naive: 'Retrieves text blocks directly using their meaning vectors.', bypass: 'Sends the question and conversation history to the model without retrieving sources.'
    }
  },
  experiments: {
    title: 'Experimental improvements', active: '{{count}} active', off: 'Off', explanation: 'Explanation',
    intro: 'Results and token usage vary by question. Your choices are saved.',
    metadata: 'Target searches about authors', metadataHelp: 'Experimental: uses verified author and report information when available, with a small evidence budget. Other questions keep the ordinary search approach.',
    intent: 'Clarify ambiguous questions', intentHelp: 'For unclear references: asks for clarification or preserves both meanings. This can avoid unnecessary searches.',
    intentUnavailable: ' Choose an approach with evidence selection or subquestions to use this.',
    tables: 'Keep small tables together', tablesHelp: 'For table questions: keeps recognisable small tables and headings together in one source reference.',
    methods: 'Limit methods context', methodsHelp: 'For broad questions: adds fewer methods passages. This can save tokens but miss nuances.',
    context: 'Source context and missing evidence',
    contextOptions: { none: 'Off — current search approach', metadata: 'Include headings and dates', structured: 'Also follow source references', adaptive: 'Also search for missing evidence' },
    contextHelp: {
      none: 'Keeps the current search approach. No extra headings, linked passages or follow-up evidence search are added by this setting.',
      metadata: 'Adds headings and dates to individual passages. This can use more tokens.',
      structured: 'Retrieves linked passages alongside headings and dates. This can use more tokens.',
      adaptive: 'Follows references and adds at most one search round for missing evidence. This can take longer and use more tokens.'
    },
    time: 'Distinguish measurement year from publication date', timeHelp: 'For historical questions: separates measurement year, publication and later corrections. Enables source context.',
    cutoff: 'Only sources published on or before', cutoffHelp: 'For what was known at the time. Empty means all dates; unknown publication dates are excluded when a limit is set.',
    disable: 'Turn these options off'
  },
  provider: {
    saveError: 'The settings could not be saved.', welcome: 'Welcome to BRON — first setup', title: 'Models, API and usage',
    settings: 'Settings', models: 'Models and API', usage: 'Token usage', loading: 'Loading settings.',
    intro: 'Choose your AI provider. BRON uses a language model for answers and an embedding model to find passages.',
    database: 'PostgreSQL is connected', localOnly: ' — on this computer only',
    managed: 'Your administrator chooses the provider and models. You can save your own API key for this provider below.',
    chatSection: '1. Language model for answers', provider: 'Provider', compatible: 'Other OpenAI-compatible API',
    help: { openai: 'Connects to OpenAI using its standard API address. Choose an available model and provide your API key.', 'azure-openai': 'Connects to an Azure OpenAI or Microsoft Foundry resource through its v1 API. Enter the resource endpoint, such as https://name.openai.azure.com, your chat deployment name and a key from Keys and Endpoint.', 'openai-compatible': 'Connects to another service that supports the OpenAI Chat Completions API. Enter its API address and exact model name. A local service without authentication can use a placeholder key such as “local”.' },
    embeddingHelp: { openai: 'Uses the OpenAI Embeddings API, for example with text-embedding-3-small.', 'azure-openai': 'Uses an embedding deployment in an Azure OpenAI or Microsoft Foundry resource. Enter the resource endpoint and deployment name; the deployment must support 1536 dimensions, such as text-embedding-3-small.', 'openai-compatible': 'Uses another service that supports the OpenAI Embeddings API. Enter its API address and exact model name; the model must support 1536 dimensions.' },
    base: 'API base URL', azureBase: 'Azure OpenAI endpoint', model: 'Model name', deployment: 'Deployment name', chatKey: 'API key for the language model',
    savedKey: 'Saved — ends in {{suffix}}', sharedKey: 'Organisation key available', pasteKey: 'Paste your API key',
    embeddingSection: '2. Embedding model for search', dimensions: 'BRON uses 1536 dimensions.',
    locked: 'This model and API are fixed while this installation contains documents.',
    locksAfterImport: 'After the first document import, this model and API are fixed to keep your search index consistent.',
    embeddingBase: 'Embedding API base URL', embeddingModel: 'Embedding model', embeddingDeployment: 'Embedding deployment name', sameKey: 'Use the same API key',
    embeddingKey: 'API key for embeddings', pasteEmbeddingKey: 'Paste the key for this API',
    keySafety: 'Keys are stored encrypted and are never shown again.',
    deleteIntro: 'To choose another embedding provider, API or model, first delete all documents from this installation. The embedding settings unlock automatically afterwards.',
    deleteDocuments: 'Delete all documents…',
    deleteWarningTitle_one: 'Permanently delete {{count}} document?',
    deleteWarningTitle_other: 'Permanently delete {{count}} documents?',
    deleteWarning: 'This deletes every document in all collections of this installation, including the original files, search index and knowledge network. Processing that is still running is stopped. Conversations are kept, but lose their document selection. This cannot be undone: to use the documents again you must upload them again, which incurs new API costs.',
    deleteAcknowledge: 'I understand that all documents will be permanently deleted.',
    deleteConfirm_one: 'Permanently delete {{count}} document',
    deleteConfirm_other: 'Permanently delete {{count}} documents',
    cancel: 'Cancel',
    documentsDeleted: 'All documents have been deleted. You can now choose the embedding provider, API and model.',
    testCost: 'Testing sends one short message and one short embedding request to your providers; small API charges may apply.',
    testing: 'Testing both connections. This takes up to 45 seconds.', testSave: 'Test and save', saveKey: 'Save key',
    continue: 'Continue to BRON', removeKeys: 'Remove personal keys', later: 'Set up later — questions and document processing will remain unavailable',
    month: 'This month — Amsterdam', tokens: 'tokens', usageHelp: 'Usage for questions and document processing, as reported by your provider. This is not a billed amount. Connection tests appear in your provider’s usage overview.',
    ingestion: 'Document processing', embeddings: 'Search vectors', questions: 'Questions',
    rowUsage: '{{input}} input · {{output}} output · {{count}} calls', unknownUsage: 'Usage unknown for {{count}} interrupted call(s).',
    emptyUsage: 'No usage has been recorded this month.',
    savedModels: 'Both models work. Your settings are saved; BRON is ready for your documents.',
    savedPersonal: 'Your personal API key is stored encrypted.', removed: 'Your personal API keys have been removed.'
  }
}

const nl: typeof en = {
  query: {
    retrieval: 'Zoekaanpak',
    retrievalOptions: { reranked: 'Gerichte bewijsselectie', iterative: 'Bewijsselectie + aanvullende zoekronde', graph: 'Deelvragen + kennisnetwerk', decomposed: 'Deelvragen + tekst en tabellen', fused: 'Tekst en tabellen', legacy: 'Eerdere LightRAG + PathRAG-aanpak (alle publicaties)' },
    retrievalHelp: {
      reranked: 'Zoekt in tekst en beschikbare tabellen en selecteert relevant bewijs voordat het antwoord wordt geschreven.',
      iterative: 'Selecteert bewijs en zoekt daarna opnieuw naar ontbrekende punten. De extra zoek- en selectieronde kan langer duren.',
      graph: 'Deelt je vraag op in zoekvragen en volgt verbindingen in het kennisnetwerk om bronpassages te vinden.',
      decomposed: 'Deelt je vraag op in zoekvragen voor tekst en beschikbare tabellen, zonder de aanvullende graafzoekslag.',
      fused: 'Combineert tekst- en tabelresultaten direct, zonder planning van deelvragen of AI-bewijsselectie.',
      legacy: 'Gebruikt de eerdere LightRAG-zoekaanpak voor alle publicaties. Stel hieronder de vraagmodus en eventuele paden in.'
    },
    fine: 'Fijnmazige instellingen', evidence: 'Maximaal bronbudget',
    evidenceHelp: 'Laat maximaal {{budget}} tokens aan bronbewijs toe. Meer ruimte kan verwerkingstijd en kosten verhogen; het garandeert geen beter antwoord.',
    answer: 'Antwoordvorm', research: 'Onderzoeksantwoord (circa 300 woorden)', concise: 'Bondig (circa 150 woorden)', detailed: 'Uitgebreid (circa 600 woorden)', custom: 'Bewaarde eigen antwoordvorm', researchFull: 'Onderzoeksantwoord (volledig)',
    answerHelp: { research: 'Vraagt circa 300 woorden, met behoud van gevraagde tabelcellen en methodedetails.', concise: 'Vraagt circa 150 woorden, met behoud van noodzakelijke bronverwijzingen en beperkingen.', detailed: 'Vraagt circa 600 woorden, met relevante methoden, bronverwijzingen en beperkingen.', custom: 'Gebruikt je bewaarde eigen instructies voor de antwoordvorm.', paragraphs: 'Verdeelt het antwoord over meerdere alinea’s.', paragraph: 'Vraagt één alinea.', bullets: 'Ordent het antwoord als opsomming.' },
    instructions: 'Aanvullende instructies', instructionExample: 'Bijvoorbeeld: licht verschillen tussen doelgroepen toe.', citations: 'BRON blijft bronverwijzingen gebruiken.',
    planning: 'Zoekplanning vergelijken', variant: 'Experimentele variant',
    planningOptions: { current: 'Huidige vraaggestuurde planning', original: 'Oorspronkelijke + zelfstandige vraag', complementary: 'Aanvullende aspecten en zoektermen', standard: 'Vaste methoden- en cijferzoekvraag' },
    planningHelp: { current: 'Plant zoekvragen vanuit je vraag en voegt zoekvragen naar methoden of cijfers toe als die nodig zijn.', original: 'Zoekt alleen met de oorspronkelijke vraag en de zelfstandige versie, zonder extra aspectzoekvragen.', complementary: 'Plant aanvullende aspectzoekvragen en verwijdert bijna-dubbelen voor een bredere bewijsdekking.', standard: 'Voegt altijd zoekvragen naar methoden en cijfers toe, ook als je vraag daar niet expliciet om vraagt.', inactive: 'Deze instelling heeft geen effect bij “Tekst en tabellen”; die aanpak plant geen deelvragen.' },
    chunks: 'Hoe groot zijn de tekstblokken?', chunksHelp: 'De index is opgebouwd met blokken van maximaal 1.200 tokens en 150 tokens overlap. Een andere bloklengte vereist opnieuw verwerken. Voor bronverwijzingen worden gekozen blokken verder verdeeld in korte, oorspronkelijke passages. De oudere top-k-regelaars staan bij de eerdere LightRAG-aanpak.',
    resetMode: 'Terug naar standaardvraagmodus', resetFormat: 'Terug naar standaardantwoordformaat', reset: 'Terug naar standaard',
    paths: 'Verbanden volgen (PathRAG)', pathsHelp: 'Proefstand: betrekt verbindingen tussen begrippen en bijbehorende bronpassages. Kan langer duren.',
    media: 'Tabellen en figuren', mediaOptions: { none: 'Alleen lopende tekst', layout: 'PDF-opmaak meenemen', structured: 'Tabellen en figuren meenemen', verified: 'Ook originele pagina lezen' },
    mediaHelp: { none: 'Gebruikt lopende tekst zonder extra tabel-, figuur- of paginacontext.', layout: 'Voegt beschikbare PDF-opmaakcontext toe om de tekst te duiden.', structured: 'Voegt beschikbare tabellen en figuren toe, inclusief kolommen, eenheden en voetnoten.', verified: 'Geeft ook de originele pagina mee voor visuele controle. Dit kan verwerkingstijd en kosten verhogen.' },
    modeHelp: { local: 'Vindt bronbewijs via begrippen die bij de vraag passen.', global: 'Vindt bronbewijs via bredere relaties en thema’s.', hybrid: 'Combineert zoeken via begrippen en relaties.', mix: 'Combineert begrippen, relaties en rechtstreeks zoeken met tekstvectoren.', naive: 'Zoekt rechtstreeks tekstblokken op basis van hun betekenisvectoren.', bypass: 'Stuurt de vraag en gespreksgeschiedenis naar het model zonder bronnen op te halen.' }
  },
  experiments: {
    title: 'Experimentele verbeteringen', active: '{{count}} actief', off: 'Uit', explanation: 'Toelichting', intro: 'Resultaat en tokengebruik verschillen per vraag. Je keuzes blijven bewaard.',
    metadata: 'Vragen over auteurs gericht zoeken', metadataHelp: 'Proef: gebruikt gecontroleerde auteurs- en rapportgegevens wanneer die beschikbaar zijn, met een klein bronbudget. Andere vragen blijven de gewone zoekaanpak gebruiken.',
    intent: 'Onduidelijke vragen verduidelijken', intentHelp: 'Bij onduidelijke verwijzingen: vraagt door of behoudt beide betekenissen. Kan onnodig zoeken besparen.', intentUnavailable: ' Kies hiervoor een zoekaanpak met bewijsselectie of deelvragen.',
    tables: 'Kleine tabellen bijeenhouden', tablesHelp: 'Bij tabelvragen: houdt herkenbare kleine tabellen en koppen samen in één bronverwijzing.', methods: 'Methodecontext beperken', methodsHelp: 'Bij brede vragen: voegt minder methodepassages toe. Kan tokens besparen, maar nuances missen.',
    context: 'Broncontext en ontbrekend bewijs', contextOptions: { none: 'Uit — huidige zoekaanpak', metadata: 'Koppen en datums meenemen', structured: 'Ook bronverwijzingen volgen', adaptive: 'Ook ontbrekend bewijs zoeken' },
    contextHelp: { none: 'Behoudt de huidige zoekaanpak. Deze instelling voegt geen extra koppen, gekoppelde passages of aanvullende bewijszoekronde toe.', metadata: 'Geeft losse passages koppen en datums mee. Kan meer tokens kosten.', structured: 'Haalt gekoppelde passages erbij, met koppen en datums. Kan meer tokens kosten.', adaptive: 'Volgt verwijzingen en zoekt maximaal één extra ronde naar ontbrekend bewijs. Kan langer duren en meer tokens kosten.' },
    time: 'Meetjaar en publicatiedatum onderscheiden', timeHelp: 'Bij historische vragen: scheidt meetjaar, publicatie en latere correcties. Zet broncontext aan.', cutoff: 'Alleen bronnen gepubliceerd uiterlijk op', cutoffHelp: 'Voor wat toen bekend was. Leeg = alle datums; onbekende publicatiedatums vallen buiten een ingestelde grens.', disable: 'Deze opties uitzetten'
  },
  provider: {
    saveError: 'De instellingen konden niet worden opgeslagen.', welcome: 'Welkom bij BRON — eerste installatie', title: 'Modellen, API en verbruik', settings: 'Instellingen', models: 'Modellen en API', usage: 'Tokenverbruik', loading: 'Instellingen laden.',
    intro: 'Kies de AI-provider die je wilt gebruiken. BRON gebruikt een taalmodel voor antwoorden en een embeddingmodel om passages te zoeken.', database: 'PostgreSQL is verbonden', localOnly: ' — alleen op deze computer', managed: 'Je beheerder kiest de provider en modellen. Je kunt hieronder je eigen API-sleutel voor deze provider opslaan.',
    chatSection: '1. Taalmodel voor antwoorden', provider: 'Provider', compatible: 'Andere OpenAI-compatibele API',
    help: { openai: 'Verbindt met OpenAI via het standaard API-adres. Kies een beschikbaar model en vul je API-sleutel in.', 'azure-openai': 'Verbindt met een Azure OpenAI- of Microsoft Foundry-resource via de v1-API. Vul het resource-endpoint in, zoals https://naam.openai.azure.com, de deploymentnaam van je taalmodel en een sleutel uit Sleutels en eindpunt.', 'openai-compatible': 'Verbindt met een andere dienst die de OpenAI Chat Completions-API ondersteunt. Vul het API-adres en de exacte modelnaam in. Een lokale dienst zonder authenticatie kan een tijdelijke sleutel zoals “local” gebruiken.' },
    embeddingHelp: { openai: 'Gebruikt de OpenAI Embeddings-API, bijvoorbeeld met text-embedding-3-small.', 'azure-openai': 'Gebruikt een embeddingdeployment in een Azure OpenAI- of Microsoft Foundry-resource. Vul het resource-endpoint en de deploymentnaam in; de deployment moet 1536 dimensies ondersteunen, zoals text-embedding-3-small.', 'openai-compatible': 'Gebruikt een andere dienst die de OpenAI Embeddings-API ondersteunt. Vul het API-adres en de exacte modelnaam in; het model moet 1536 dimensies ondersteunen.' },
    base: 'API-basis-URL', azureBase: 'Azure OpenAI-endpoint', model: 'Modelnaam', deployment: 'Deploymentnaam', chatKey: 'API-sleutel voor het taalmodel', savedKey: 'Opgeslagen — eindigt op {{suffix}}', sharedKey: 'Organisatiesleutel beschikbaar', pasteKey: 'Plak je API-sleutel',
    embeddingSection: '2. Embeddingmodel voor zoeken', dimensions: 'BRON gebruikt 1536 dimensies.', locked: 'Dit model en deze API staan vast zolang deze installatie documenten bevat.', locksAfterImport: 'Na de eerste documentimport staan dit model en deze API vast om je zoekindex consistent te houden.',
    embeddingBase: 'Embedding-API-basis-URL', embeddingModel: 'Embeddingmodel', embeddingDeployment: 'Deploymentnaam voor embeddings', sameKey: 'Dezelfde API-sleutel gebruiken', embeddingKey: 'API-sleutel voor embeddings', pasteEmbeddingKey: 'Plak de sleutel voor deze API',
    keySafety: 'Sleutels worden versleuteld opgeslagen en nooit opnieuw getoond.',
    deleteIntro: 'Wil je een andere embeddingprovider, -API of -model kiezen? Verwijder dan eerst alle documenten uit deze installatie. Daarna worden de embeddinginstellingen automatisch vrijgegeven.',
    deleteDocuments: 'Alle documenten verwijderen…',
    deleteWarningTitle_one: '{{count}} document definitief verwijderen?',
    deleteWarningTitle_other: '{{count}} documenten definitief verwijderen?',
    deleteWarning: 'Hiermee verwijder je alle documenten in alle collecties van deze installatie, inclusief de originele bestanden, zoekindex en het kennisnetwerk. Lopende verwerking wordt gestopt. Gesprekken blijven bewaard, maar verliezen hun documentselectie. Dit kan niet ongedaan worden gemaakt: om de documenten weer te gebruiken moet je ze opnieuw uploaden, waarvoor opnieuw API-kosten gelden.',
    deleteAcknowledge: 'Ik begrijp dat alle documenten definitief worden verwijderd.',
    deleteConfirm_one: '{{count}} document definitief verwijderen',
    deleteConfirm_other: '{{count}} documenten definitief verwijderen',
    cancel: 'Annuleren',
    documentsDeleted: 'Alle documenten zijn verwijderd. Je kunt nu de embeddingprovider, -API en -model kiezen.', testCost: 'Testen verstuurt één kort testbericht en één korte embeddingaanvraag naar je providers; hiervoor kunnen kleine API-kosten gelden.', testing: 'Beide verbindingen testen. Dit duurt maximaal 45 seconden.', testSave: 'Testen en opslaan', saveKey: 'Sleutel opslaan', continue: 'Verder naar BRON', removeKeys: 'Eigen sleutels verwijderen', later: 'Later instellen — vragen en documentverwerking zijn dan nog niet beschikbaar',
    month: 'Deze maand — Amsterdam', tokens: 'tokens', usageHelp: 'Gebruik voor vragen en documentverwerking, volgens je provider. Dit is geen factuurbedrag. Verbindingstests staan in het gebruiksoverzicht van je provider.', ingestion: 'Documentverwerking', embeddings: 'Zoekvectoren', questions: 'Vragen', rowUsage: '{{input}} invoer · {{output}} uitvoer · {{count}} aanroepen', unknownUsage: 'Verbruik onbekend voor {{count}} onderbroken aanroep(en).', emptyUsage: 'Deze maand is nog geen verbruik geregistreerd.',
    savedModels: 'Beide modellen werken. Je instellingen zijn opgeslagen; BRON is klaar voor je documenten.', savedPersonal: 'Je persoonlijke API-sleutel is versleuteld opgeslagen.', removed: 'Je persoonlijke API-sleutels zijn verwijderd.'
  }
}

export default { en, nl }
