[Home](README.md) · [Documentation](docs/README.md) · [Complete experiment table](docs/experiments/all-experiments.md)

Historical records below retain the status at the time of each experiment. Current release/deployment instructions are in the README. Raw archives are kept locally and excluded from Git.

# BRON — onderzoek, besluiten en bekende grenzen tot v3.5

Samengesteld op 29 oktober 2026 uit de bewaarde onderzoeksrapporten, protocollen,
besluitbestanden en statuslogboeken. Dit is het centrale onderzoeksgeheugen voor
v3.5. De losse onderzoekswerkmappen horen niet meer bij de actieve applicatie.
De ruwe antwoorden, broncriteria, beoordelingen, scripts, foutgevallen en bevroren
experimentele runtimes blijven terugvindbaar in de gecontroleerde back-up.

## Pilotonderzoek en gerichte reparaties, 29 oktober 2026

Het nieuwe [pilotdossier](docs/experiments/README.md) bewaart
190 publieke vragen, een vergelijking van opties op 60 daarvan, 72 antwoorden
op 24 vooraf gereserveerde vragen, ontwikkelproeven en 48 herhaalde controles.
De huidige defaults blijven behouden. Gerichte herlezing voegde geen bewijs-ID's
toe; checklist, ruimere context en meer review-redenering leverden geen betrouwbare
gezamenlijke winst in dekking en bronondersteuning op. Geen prototype is gepromoveerd.

Gereserveerde vragen: raw volledig ondersteund 18/24 huidig, 16/24 structured,
15/24 research. Een aantoonbaar te strenge periode in de rubric is afzonderlijk
gecorrigeerd voor alle drie: 19/24, 17/24, 16/24. Huidig herstelt 59/71 gevraagde
feiten en ondersteunt 124/132 beoordeelde claims. Dit zijn modelondersteunde
beoordelingen met gerichte broncontrole, geen onafhankelijke certificering.
In de publieke 190-vragenproef verbetert review volledige ondersteuning van 102
naar 132 antwoorden (130 als twee intern inconsistente grades worden afgewezen).
Review kan tegelijk juiste voorwaarden of bronverwijzingen verwijderen; uitschakelen
is daarom geen onderbouwde algemene oplossing.

Behouden reparaties: vertaal-audit schrijft naar de ingestelde gebruikers-/collectiemap
en maakt die aan; letterlijk geciteerde bronintervallen worden brongebonden als
haakjes weergegeven; expliciet afgewezen breuknotatie is niet automatisch een
uitgevoerde berekening. De laatste twee zijn na inzage in de holdout gerepareerd:
380 offline review-replays herstellen vijf onterechte weigeringen, zonder nieuwe
fallbacks. De oorspronkelijke scores zijn niet aangepast voor deze codereparaties.
167 backend-, 6 auth- en 26 frontendtests slagen; TypeScript slaagt.

Open: tabelkoppen/voetnootkoppeling, verlies van visuele kenmerken bij import,
semantische review-/citaatfouten, onnodige verduidelijking bij ontbrekende
documentidentiteit, te strikte historische filtering en taalherkenning van korte
antwoorden met veel eigennamen. Nieuwe uploads krijgen geen automatische OCR of
visuele tabelinterpretatie. Zie het [bijgewerkte visuele overzicht](docs/architecture.html)
en de [architectuur op één pagina](docs/architecture.pdf).

**Lees cijfers binnen hun eigen proef.** Veel scores zijn ordinale AI-beoordelingen
op een schaal van 1–5, geen gemeten populatiepercentages. Kleine Nederlandse
ontwikkelsets, Engelse componentbenchmarks, bron-gecontroleerde beoordelingen en
automatische trefwoordcriteria zijn verschillende meetinstrumenten. Een latere
herhaling op bekende vragen is geen nieuwe holdout. Een plan of prototype is geen
bewezen productverbetering. Onderstaande besluiten behouden die verschillen.

## Vindplaats van het oorspronkelijke bewijs

Back-up: `../../backups/pre-v3.5-20261029/` vanaf deze applicatiemap.

- `research-history.zip`: 47.296 bestanden, 6.662.928.400 ongecomprimeerde bytes;
  rapporten, plannen, scripts, benchmarkuitvoer en bevroren onderzoekscode uit de
  oorspronkelijke hoofdmap en de collections-versie. Alle archiefleden zijn met
  SHA-256 tegen hun bron gecontroleerd.
- `research-history.manifest.json`: oorspronkelijke relatieve paden, omvang en hash.
  Het compacte bronregister (local archive record) wijst naar
  rapporten en besluit-/protocolbestanden in dat archief.
- `application.zip`, `collections.zip`, `database.dump`: de applicatie en gegevens
  van vóór deze refactor, inclusief de lokale configuratie. Dit is een **privéback-up**.
- De oude uitvoerbare versie blijft in `../collections-v3`. De oudere hoofdmap en
  eerdere snapshots zijn niet overschreven. Ze zijn historisch, geen modules van v3.5.

Archiefpaden hieronder zijn relatief aan de oorspronkelijke BRON-hoofdmap. Open
een specifiek bestand uit het ZIP; zet oude scripts niet zonder controle terug
in de actieve pipeline. Protocol-, antwoord- en bronhashes zijn leidend bij replay.

## Wat de huidige pipeline bewust behoudt

De vraag en toegestane documenten bepalen de zoekruimte. Een planner, lexicale en
dichte zoekacties, intacte tabellen en begrensde graafpaden leveren kandidaten.
Een selector kiest oorspronkelijk bewijs binnen het budget. Alleen dat bewijs
onderbouwt generatie en de daaropvolgende antwoordcontrole. Citaten verwijzen naar
oorspronkelijke passages/PDF-pagina's, niet naar graafsamenvattingen.

| Besluit | Reden en status |
| --- | --- |
| Gerichte bewijsselectie (`reranked`) als standaard | Betere dekking in de kleine gereserveerde proef; brede context alleen bleek onvoldoende. |
| Bestaande graafroute, maximaal drie stappen; geen Entity Resolution als standaard | Alternatieven lieten geen overtuigende algemene winst zien. Bronherkomst blijft aan iedere verbinding gekoppeld. |
| Bestaande modelconfiguratie, lage reasoning-instelling; embeddings met 1536 dimensies | Refactor verandert geen model, prompts, index of standaardbudget. Modelwissel vereist een aparte evaluatie en mogelijk herindexering. |
| 24.000 tokens bewijs en 120.000 tokens totaalbudget per vraag | Kleinere contexten verloren dekking; één ledger begrenst planning, selectie, generatie en controle samen. |
| Som, verschil en gemiddelde alleen op gevalideerde bronoperanden | Expliciete rekenvragen kunnen deterministisch worden afgehandeld; willekeurige afgeleide percentages blijven onbetrouwbaar. |
| Contextstrategie en onderzoeksexperimenten blijven optioneel | Metadata, structured/adaptive, verduidelijking, compacte tabelpassages, methodereservering en tijdinterpretatie zijn geen bewezen universele vervanging. Bestaande UI-instellingen blijven beschikbaar. |
| PostgreSQL voor collecties, chats, rechten, index en gebruik | Voorkomt parallelle autoriteiten. Bronbestanden, PDF-woordcoördinaten, afbeeldingen en auditcases blijven noodzakelijke bestanden. |
| Fouten in gestructureerde modeluitvoer stoppen de betreffende stap | Geen stilzwijgende JSON-reparatie of verborgen onbeperkte herpogingen. Providerkosten en ontbrekende usage blijven zichtbaar. |

## Van eerste pilot naar citeerbaar bewijs

### Eerste beoordeling en PathRAG

`checks/research-evaluation/report.html`: tien vragen op vijf PDF's, met GPT-4.1-mini.
Numerieke én tekstuele tabelweergave konden dezelfde verkeerde cellen opleveren;
causale formuleringen werden soms sterker dan de bron. De afzonderlijke
vraag-/datadiagnose was geen letterlijke reconstructie van alle modelprompts.
Er was geen onafhankelijke beoordelings-API of representatieve accuracymeting.

`checks/pathrag-evaluation/report.html`: 14 vragen × twee armen × twee herhalingen
= 56 echte antwoorden. Nuance 3,39→3,43; recall 3,71→3,79; precision 3,61→3,64.
Gemiddelde winst ongeveer 0,05 versus een vooraf gekozen drempel van 0,5;
vier vragen beter, één slechter, negen gelijk; exploratieve p=0,375.
Elf vragen kregen een pad. Prompttokens 28.566→32.110 (+12,4%);
generatietijd 5,85→6,26 s, exclusief retrieval.

De numerieke controles waren 12/16 correct en tekstuele 30/32; de conditionele
noemer werd in beide armen eenmaal goed en eenmaal fout behandeld. Buurhulp kreeg
7 en 5 in plaats van 3 en 4 uit de juiste kolom; ontbrekende waarden werden soms
ingevuld. De goede tabel was vaak al aanwezig. **Besluit:** meer graafcontext is
geen oplossing voor cel-/noemerinterpretatie; geen brede kwaliteitsclaim.

### Luna, media en zoekstrategie

`checks/optimization/`: uitgebreid naar tien unieke PDF's en 650 pagina's;
22 vragen, negen ontwikkeling en dertien gereserveerd, 52 gereserveerde antwoorden.
De gekozen configuratie steeg van 4,58 naar 4,72 bij ongeveer 47% meer tokens;
de winst zat vooral bij diagrammen. In 26 geselecteerde antwoorden werden geen
materiële fouten gevonden; dit is geen garantie voor alle antwoorden of media.
Vier ontwikkelvragen scoorden identiek bij low/medium reasoning (4,6667):
low 8,156 s en 33.833,75 tokens versus medium 10,41 s en 34.150 tokens.
De toenmalige selectie gebruikte gestructureerde media en ruimere contextinstellingen;
latere bewijsselectie verving die brede route. Embeddings bleven ongewijzigd.

`checks/realistic-evaluation/report.html`: zes ontwikkelroutes, acht vragen per
route. Gemiddelde kwaliteit: reranked 4,75; iterative 4,62; decomposed 4,58;
graph 4,46; tekst+tabellen 4,42; eerdere BRON 4,42. Acht gereserveerde vragen,
twee antwoorden per arm: oude versie 4,04 versus selectie 4,62; recall 3,62→4,50;
66% minder antwoordcontexttokens. Vijf vragen beter, nul slechter, drie gelijk;
exploratieve gepaarde p=0,0625. Materiële fouten 0/16 in beide armen;
kritieke omissies vier→twee. Een AI-agent beoordeelde met broncontrole;
stijl kon de geblindeerde variant verraden.

De oorzaak van een ontbrekende bron was precieser dan 'retrieval mist het rapport':
36 graafelementen verwezen ernaar, maar geen oorspronkelijke passage kwam in de
bronnenlijst. Hierdoor kon een juiste rapporttitel een verkeerd citaat krijgen.
Generieke knopen zoals uitgevers brachten weinig bewijs; samengevoegde
beschrijvingen en bestandsnamen mochten niet positioneel gekoppeld worden.
De oplossing gebruikt chunk-ID's als herkomst en de graaf alleen als zoekhulp.

Een afzonderlijke graafablatie gaf 4,75 versus 4,625, twee winst/nul verlies/zes
gelijk, p=0,50. **Niet** de hele winst van bewijsselectie aan de graaf toeschrijven.
De kleine APPL-vergelijking van vijf vragen (BRON 4,4 versus APPL 3,6/3,4) was
geen volledige APPL-reproductie; de latere publieke proef is informatiever.

### Kleinere passages, planning en entiteiten

`checks/refinement-evaluation/`: zeven bekende vragen, daarna vijf hergebruikte
APPL-vragen. Nuance 4,71→4,86; recall 4,14→4,71; precision bleef 4,86;
citatiekwaliteit 4,71→4,57 (eerste implementatie 4,29). Er werden 3.248 stabiele
passage-ID's gemaakt, maximaal 180 en mediaan 119 woorden. Acht buurhulpcellen en
zes urencellen waren goed; een onbewijsbare conditionele verdeling kreeg onthouding.
Impliciete noemers en lokale citaten bleven zwak. De laatste selectie was bekende,
niet-blinde ontwikkeling. APPL-subset: BRON 4,6/4,6/5 versus Light 3,2/3/4,6 en
Path 3/3,2/4,2 voor nuance/recall/precision. Een formatteringsfout bleef bewaard;
alleen die foutieve run werd herhaald.

`checks/bron-v1/planning/decision.json`: acht bekende vragen. Ankerdekking bij
huidige planner 91,875%; alleen oorspronkelijke vraag 100%; complement 93,333%;
standaardvariant 91,25%. In drie geblindeerde antwoordparen gaf de oorspronkelijke
vraag geen inhoudelijke winst; synthese verloor nuance/recall en twee citaten
waren gedeeltelijk onderbouwd. De benodigde ankers zaten al in alle pools.
Planning duurde 13,73 versus 12,99 s. **Besluit:** huidige planner behouden;
kandidaatdekking alleen is geen maat voor antwoordkwaliteit.

`checks/bron-v2/`: Entity Resolution met none/casefold/curated; 18 retrievalruns,
negen antwoorden, in totaal 42 LLM-calls en 890.895 LLM-tokens exclusief embeddings.
Ankerdekking 93,3% / 86,7% / 96,7%; curated haalde de +5 procentpunt-drempel niet
(+3,4). Alle kandidaatpools bevatten 100% van de ankers. Nuance 4,33 / 4 / 4,67;
recall overal 4. Slechts drie bekende antwoorden per arm. Alle 15.615 verbindingen
behielden provenance; nul scopelekken in 18 offline en 18 live controles.
Een parser miste citatiereeksen in één van negen antwoorden; reviewpakket hersteld
zonder antwoorden te vervangen. **Besluit:** geen ER-default; aliassen optioneel.

## Publieke benchmarks en gerichte verbeteringen

### Pilot, graafvarianten en APPL op grotere schaal

`checks/iteration-2026-10-28/REPORT.md`: platte witruimte maakte tabelpreviews
onherkenbaar. Schema-bewuste previews herstelden rij-/kolomkoppen. Vier Nederlandse
formuleringen waren vóór en na al inhoudelijk correct; de correctie bewees betere
zichtbaarheid, geen nieuwe algemene kwaliteitswinst. Tabelkaarten, voortgang,
bronpaneel en Verder verkennen werden functioneel gecontroleerd, inclusief PDF-pagina 33.

`checks/public-benchmarks/REPORT.md`: DocBench-pilot negen vragen/twee PDF's,
7/9 gevonden in lexicale, dichte en gecombineerde ranking; 5/5 tabelvragen.
Auteursvraag en uitputtende telling faalden. GraphRAG-pilot rangschikte 72 vragen
op één Engelse roman en beoordeelde twaalf. Dit zijn componentproeven.

`checks/public-benchmarks-traversal/REPORT.md`: twaalf vragen bij gelijk budget
van zes chunks. Paths met twee/drie stappen en neighbors haalden recall 0,375;
geen graaf en source-first 0,264. Source-first één winst/drie verlies/acht gelijk.
**Besluit:** bestaande drie-stappenroute behouden; geen algemene traversalwinnaar.

`checks/appl-bron-benchmark/` (zie bronregister voor exacte rapportnaam):
190 vragen, twintig bronnen, 570 antwoorden: 70 DocBench-vragen op vijftien PDF's
(886 pagina's) en 120 GraphRAG-vragen op vijf korte romans.

| Beoordeling | BRON | APPL Light | APPL Path |
| --- | ---: | ---: | ---: |
| DocBench, primaire rubric | 51/70 | 44/70 | 54/70 |
| GraphRAG, primaire rubric | 83/120 | 74/120 | 71/120 |
| GraphRAG contextrecall | 84,5% | 77,7% | 80,3% |
| DocBench, aanvullende broncontrole | 57/70 | 46/70 | 54/70 |
| GraphRAG, aanvullende broncontrole | 107/120 | 90/120 | 100/120 |

Op vijftien tabelvragen scoorde BRON 7 versus 11 en 13; deze benchmark gebruikte
platte tekst, niet BRON's afzonderlijke gestructureerde mediastore. De rubric
verandert de rangorde. De proef is geen officiële end-to-end reproductie.
BRON gebruikte ongeveer tweemaal zoveel tokens; gedeelde caches en gelijktijdige
runs verhinderen een zuivere snelheidsvergelijking. Vijf romanclusters beperken
onafhankelijkheid. Hergebruik van een Flashrank-instance en promptdeduplicatie
werden bij APPL besproken, maar niet als gemeten algemene winst vastgesteld.

Broncontrole vond ook fouten in de gold: vier bestuursleden inclusief Teiko Kudo;
DS-DST 93,97 voor de testset versus 86,36 voor een subset. Toyota's mondiale 28,7
werd door alle systemen gemist. Bewaar zowel originele als gecorrigeerde criteria;
geen achteraf gewijzigde gold zonder verklaring.

### Preview-, retrieval- en rekenproeven

`checks/bron-improvement-2026-10-28/REPORT.md`: dertien retrievalconfiguraties.
Volledige previews stegen op een tekstholdout van 65/88 naar 69/88 met +55%
inputtokens, maar verloren met eerlijke native media 43/60→42/60 bij +47% tokens.
Tabelgerichte berekening 45/60 versus gewone berekening 48/60. Vensters, buren,
iteratie, PPR, casefold, graaf verwijderen en selector verwijderen boden geen
betrouwbare algemene verbetering. PPR was geen HippoRAG-reproductie.

**Wel overgenomen:** deterministische som, verschil en gemiddelde van 2–12
geverifieerde bronoperanden, alleen bij een expliciete rekenvraag. Ontwikkeling:
drie verbeteringen naar 57/60, andere antwoorden gelijk, +1,1% inputtokens.
Bron-gescheiden bevestiging: zestig vragen op zeven nieuwe bronnen, waaronder een
PDF van 844 pagina's. Gecontroleerde vergelijking 52/60→53/60 (DocBench 16→17/20;
GraphRAG 36/40 gelijk), zestig contexten gelijk, 59 antwoorden gelijk;
gemiddelde input 25.292→25.519 (+0,9%). Voorbeeld BoolQ 0,525−0,072=0,453.

Een oorspronkelijke onafhankelijke vergelijking gaf 50→49; die werd beïnvloed
door een race rond een proceslokale cachelock. Daarom is ook de vergelijking met
identieke verzoeken en hergebruikte providerantwoorden bewaard, geen selectie van
alleen gunstige runs. De uiteindelijke releaseherhaling was regressiecontrole op
bekende vragen. Vier bron-gecontroleerde uitkomsten waren 18,35%, 75.832 gebruikers,
812.144 duizend aandelen en 0,453. Rekenkundige juistheid bewijst nog geen juiste
populatie, kolom of noemer; validatie en antwoordcontrole blijven nodig.

## Context, geschiedenis en onderzoeksworkflows

### Contextuele retrieval bleef optioneel

`checks/context-retrieval-implementation-2026-10-28/REPORT.md`: op 212 bestaande vragen ging ondersteund
antwoord 166→171, met 23 winsten en 18 verliezen; interval −1,99 tot +7 procentpunt.
Eigen 22 vragen: correct 19→20, ondersteund bleef 19. DocBench 70: correct 58→63,
ondersteund 56→61. GraphRAG 120: correct 98 gelijk, ondersteund 91 gelijk.
Zestig verse ontwikkelvragen daalden ondersteund 56→53. Zestig gereserveerde
vragen 53→54 na herhaling van een HTTP-520-fout; eerste poging 53 gelijk.
Twee malformed-JSON-regressies zijn expliciet hersteld en herhaald.
LLM-tokens +5,4% op regressie en ongeveer +9% op de gereserveerde set.

Negen retrievalvarianten × twaalf pilotvragen (108 retrievals); zeven varianten
met 84 antwoorden. Ondersteund: baseline 12/12, metadata 10, contextvectors 11,
structured 9, bounded 10, adaptive 10, planner bypass 8. In een andere pilot van
achttien vragen: baseline 17, structured 18, context 17, adaptive 17, bounded history
18, aliassen 18; herhaling gaf instabiliteit. Budgetten 8k/16k/24k haalden
13/16/17 ondersteunde antwoorden; 16k bespaarde niet betrouwbaar totale tokens.
Korte bounded history was soms identiek aan baseline en dus geen behandelingseffect.

De funnel is beslissend: ontwikkeling 90 ankers, gevonden 88→90, zichtbaar 87→89,
geselecteerd 72→68, geciteerd 65→64. Gereserveerd 107 ankers: beide 104 gevonden
en 100 zichtbaar, geselecteerd 89→87, geciteerd 81→78. Het knelpunt zat vaak ná
retrieval. Broncontrole van twintig antwoorden, 47 ankers en 112 citaten vond
onder meer één fout goldanker en overzekere romaninterpretatie.

Metadata dekten 529 canonieke chunks: 481 met koppen, 497 met exacte spans;
91 kruisverwijzingen waarvan 46 opgelost, vier ambigu en 41 niet beschikbaar.
Geen contextvectors-default of algemene winstclaim; extra metadata kost ook budget.

### Werkstroomproeven: afgeronde onderdelen, onvoltooide onderzoeksvraag

`checks/researcher-workflows-2026-10-28/STATUS.md` bevat opeenvolgende updates: latere
implementatiestatus gaat vóór vroege notities 'nog niet live'. Het bredere doel
van betrouwbaar onderzoek over meerdere vragen was **niet afgerond**. De
gereserveerde set van 48 workflows blijft gereserveerd; niet als geslaagde test tellen.

| Proef | Uitkomst | Besluit |
| --- | --- | --- |
| 22 vragen, 88 selectorcalls: current/windows/quotes/windows+quotes | Zichtbare ankers 22/24/22/24 van 38; geselecteerd 27/27/22/25; tokens 26.177/25.362/26.320/25.505. | Quote-instructies hielpen selectie niet; geen algemene vervanging. |
| 44 volledige antwoorden, current versus windows | Correct 20/22→21/22; ondersteund 20/22 gelijk; citatiefouten één→twee; tokens 45.716→45.467. | Circa 0,5% besparing rechtvaardigt geen blanket-default. |
| Acht vragen × drie citatiebundelarmen | Alle acht ondersteund per arm; tokens 41.852/41.124/42.048; 137 exacte spans van maximaal 300 woorden. | Ongeveer 1,7% besparing; bundels waren geen geregistreerde productie-ID's. Niet overgenomen. |
| Verse workflows: zes bronfamilies, elf PDF's, 672 pagina's | 190 ontwikkelchunks, 425 gereserveerde chunks; 48 bron-gecontroleerde vragen over twee beurten. 46/48 ontwikkelruns klaar; gedeelde malformed planner-JSON liet beide armen eenmaal falen. | Fouten niet weglaten uit de noemer. |
| 23 complete default/structured-paren | Default 20 correct, 17 ondersteund; structured 18 correct, 16 ondersteund. Onvoorwaardelijk 17/24 versus 16/24 ondersteund. Tokens 49.339 versus 48.032. | Geen structured-default. |
| Elf vervolgvragen met echte geschiedenis | Default ondersteund 9→10; structured 10→9. | Geschiedenis kan de noemer doen verschuiven; beoordelaar instabiel. |
| Tijdinterpretatie: twaalf gerichte gevallen | Ondersteund 8→12; drie deterministische valse onthoudingen opgelost, vierde stochastisch. Negen controles +4,1% tokens (56.511→58.808). | Expliciete broncutoff en retrospectieve vergelijking onderscheiden. |
| Tijdinterpretatie op volledige 23 paren | Ondersteund 16→18; correct 19 gelijk; tokens 48.032→54.483. | Specifieke foutreparatie, geen algemene kostenwinst. |
| Twaalf echte vervolgvragen | 12 ondersteund versus 11 bij gecontroleerde geschiedenis; hele twee-beurtenworkflow slechts 8/12 ondersteund, drie bekende fouten en één ontbrekende eerste beoordeling. | Geen perfecte workflowclaim; gemiddeld 112.149 LLM-tokens +940 embeddingtokens en 8,17 calls. |

De JSON-responseformatfix is ingevoerd: zes echte planningscalls kostten 5.074
tokens; een herstelde query 111.845 tokens. Planner-/reviewschemafouten blijven
gesloten falen; geen vrije salvage. Het afzonderlijke rekenplan heeft wel een
expliciet begrensde JSON-herpoging. Het requestbudget van 120k is ook in de standaardroute actief.
Expliciet ontkende broncutoffs kregen voorrang boven een algemene vergelijking
van versies; 56 scope-/datumtests en 24 interpretaties controleerden dit.

**Verworpen rekenuitbreiding:** proportion vroeg teller-/noemerscope, kolomkoppen
en positieve noemer. Rekenkundige validatie loste verkeerde populatie en herhaalde
koppen niet op; reviewers weigerden soms wel geldige resultaten. Teruggedraaid
naar sum/difference/mean. `source_proportions.py` en bijbehorende experimenten
zijn gearchiveerd, niet onderdeel van v3.5.

**Open bronstructuurprobleem:** vetdruk/significantie ging verloren ondanks een
aanwezige legenda. Platte zoektekst kan opmaak niet herstellen. Rij-/kolomscope,
hiërarchie en gekoppelde secties vragen aantoonbare geometrische bronevidentie.
Het offline `research_layout.py`-prototype was daarvoor geen productoplossing.

Intentieprobes v1–v4: respectievelijk tien/twintig calls/17.158 tokens,
acht/zestien/14.569, tien/13.566 tokens, acht/zestien/17.938. Ontbrekende referenten
werden verduidelijkt, maar open vragen ook overmatig verduidelijkt. Zoekqueries
konden 2024 verliezen terwijl de resolved query het behield. Een brongebonden
identiteitsenvelop van 600 tokens bevat alleen identiteit, geen bronfeiten;
plannerkosten 724→1.518 tokens, geen bewezen totale besparing.

De huidige optionele `clarify`-route stopt daadwerkelijk vóór zoeken/genereren
bij een verduidelijkingsvraag. Bij een conditioneel antwoord blijven beide
onderbouwde alternatieven in generatie, controle en geschiedenis aanwezig.
Methodereservering voor geselecteerde documenten is eveneens optioneel;
kwalitatieve ontbrekende perspectieven blijven niet universeel opgelost.

Een latere historie-/serviceproef met vier verzoeken gaf none 41.834 tokens,
structured 52.943 (+26,55%), adaptive 52.943 logisch maar nul nieuwe LLM-tokens
en 96 embeddingtokens door exacte hergebruikte resultaten; strikte cutoff nul.
Zeventien geciteerde units hadden geen materiële bronfout, maar structured liet
expliciet 2020 weg terwijl de passage beschikbaar was. 'Including 2024' werd
'through 2024': een fidelityfout, zonder aangetoonde uitsluiting in die run.
Adaptive stopte bij een uitgeputte kandidaatpool van 29/29; context bleef exact gelijk.

PDF-outlineproef: 107 entries, 104 bron-gecontroleerd, twee genegeerd, één niet
gematcht. 190 ontwikkelchunks, 296 exacte heading-spans, twaalf gewijzigde
afhankelijkheden bron-gecontroleerd. Subkoppen ontbraken; codeboekheuristiek gaf
151 ruisige kandidaten; appendixscope bleef ambigu. Een sectie-ingang is niet
automatisch de hele sectie. Geen gemeten antwoordverbetering; offline prototype
verwijderd uit de actieve release.

Op 29 oktober zijn bestaande experimenten in de UI gebundeld, standaard uit.
Optievalidatie moest HTTP 422 teruggeven in plaats van een upstream ValueError
als serverfout. Deze productmogelijkheden zijn in v3.5 behouden.

## Opslag, identiteit en operationele fouten

| Geobserveerd probleem | Oplossing / blijvende grens |
| --- | --- |
| URL versus bestandsnaam en CRLF omzeilden oude scan-deduplicatie: twintig registraties, tien onbedoeld | Canonieke URL normaliseren; een scan zonder nieuwe bestanden mag geen werk hervatten. Offline reparatie gaf tien documenten, 529 chunks, 10.736 knopen, 15.615 verbindingen, geen verweesde links. Opnieuw gebouwde samenvattingen/vectoren waren niet bytegelijk. v3 gebruikt hash-deduplicatie in PostgreSQL. |
| Elf registraties voor tien unieke PDF's in oude catalogus | Identieke bytes vóór extractie herkennen, stabiele document-ID's niet hergebruiken; canonieke tekstpreferentie voorkomt dubbele stemmen. |
| Bronhighlight als bewijs voor volledige bewering behandeld | Woord-/pagina-overeenkomst bewijst vindplaats; inhoudelijke claimdekking vereist aparte controle. |
| Deep-copy van gebonden provider tijdens ingestion faalde | Per-job closures gebruiken, provider/requesttoestand niet tussen gebruikers delen. |
| Identieke tekst uit verschillende documenten kreeg dezelfde chunk-ID | Documentgebonden ID's; indexwijzigingen transactioneel met revisie-increment. |
| Uitgesloten documenten leken via graaf of history bereikbaar | Voor ranking filteren; randen en knopen brongebonden filteren; oude assistant-antwoorden buiten scope uitsluiten; actuele rechten per route controleren. |
| Parallelle vragen of verlopen job/lease | PostgreSQL coördineert globale en per-gebruikerlimieten, jobleases en revisies. Geen proceslokale lock als enige coördinatie. |

De v3-migratie behield aanvankelijk tien documenten, 565 chunks, 27.980 vectoren,
11.026 entiteiten, 16.389 relaties, 52 mediarecords en elf historische chats.
Dat is de migratiemeting, niet de latere v3.5-back-upstand. Bij de v3.5-back-up
waren er elf documenten in twee collecties, 566 chunks, 28.003 vectoren,
27.437 graafrecords en vijftien chats. Alle tabelaantallen zijn na herstel vergeleken.

Gebruikers, groepen, lees-/bewerkrechten, beheerders en persoonlijke sleutels
blijven in PostgreSQL. Een administrator krijgt daarmee geen toegang tot andermans
privécollecties. Fernet beschermt opgeslagen providersleutels; dezelfde encryptiesleutel
is nodig na herstel. Sleutels worden niet in benchmarkresultaten bewaard.

Lokale zoektests gebruiken exacte NumPy-cosinevergelijking op PostgreSQL-rijen.
De optionele pgvector-SQL-route en containerdeployment zijn hier niet integraal
beproefd; er is geen ANN-index of representatieve belastingstest. Nieuwe uploads
hebben geen OCR of onafhankelijke volledige media-extractie; bestaande
gestructureerde media en oorspronkelijke bronbestanden blijven daarom behouden.

De invoercontrole van 29 oktober blokkeert bekende patronen voor onder meer
e-mailadressen en API-sleutels in vraag, instructies, antwoordtype en geschiedenis,
vóór modelcalls. Zes gedeelde synthetische fixtures controleren client/server.
Dit is patrooncontrole, geen volledige anonimisatie en geen scan van uploads of
opgehaalde brontekst. De statische modulariteitsaudit deed zelf geen tests;
de genoemde adaptergrenzen zijn ontwerpbevindingen, geen meetresultaten.

## Laatste routingproef vóór v3.5

`versions/collections-v3/checks/question-routing-2026-10-29/REPORT.md`:
zes gepaarde vragen (twee numeriek, twee relationeel, twee breed), twaalf verse
verzoeken en 48 LLM-calls. Alle eerste pogingen slaagden. De gecombineerde
heuristische variant zette bij numeriek graaf uit/compact aan, bij relationeel
graaf aan, bij breed graaf uit/structured aan, steeds met aanvullende instructie.
Bewijsbudget 24k en requestbudget 120k bleven gelijk.

LLM-tokens 351.803→387.741 (+10,2%), gemiddeld 58.634→64.624; embeddingtokens
2.149→1.602; bewijstokens 8.832→11.284; mediane tijd 25→24,3 s en gemiddelde
25,4→28,9 s. Accuracyscore 4,83 bleef gelijk; volledigheid 4,50→4,67;
citatiekwaliteit 4,67→4,83; nul materiële fouten. Twee voorkeuren, vier gelijke
oordelen; slechts één rubricverbetering. Eén antwoord citeerde acht cellen beter,
maar baseline had die waarden al goed. Beide misten een spanning rond investeringen.

**Besluit: niet overgenomen.** De maximaal +10%-kostendrempel werd overschreden.
De heuristiek matchte slechts 14/22 contrastgevallen: `uren` matchte ook `figuren`,
en kwantitatieve/kwalitatieve intentie werd verward. De bestaande semantische
planner herkende beide numerieke vragen al. Compacte tabelpassages matchten de
gekozen chunks niet, dus geen aantoonbaar bewijsvoordeel. Geen extra algemene
herformuleerstap toevoegen op basis van deze proef.

## Niet opnieuw proberen zonder nieuw bewijs

1. Meer context, volledige previews of extra zoekrondes als algemene oplossing:
   eerst aantonen waar een bron uit de funnel verdwijnt; selectie/citatie was vaak
   het probleem. Houd bronset, budget en mediarepresentatie gelijk.
2. Heuristische vraagrouting of casefold als goedkope universele verbetering:
   gebruik contrastgevallen, meervoudige intenties en herhaalde gepaarde runs.
3. Percentages/noemers door vrije modelberekeningen laten oplossen: correcte
   getallen zijn onvoldoende zonder dezelfde populatie, rij, kolom, periode en eenheid.
4. AI-samenvattingen of graafbeschrijvingen als citeerbare primaire bron behandelen.
5. JSON 'repareren' door stilzwijgend vrije tekst te accepteren, mislukte eerste
   pogingen wissen, of alleen de beste rerun rapporteren.
6. Oude SQLite/JSON-stores weer als fallback naast PostgreSQL activeren. Als
   migratie nodig is: afzonderlijke gecontroleerde import met expliciete herkomst.
7. Kleine bekende ontwikkelsets, gedeelde contextgeneraties of gecorrigeerde gold
   als onafhankelijk kwaliteitsbewijs presenteren; kosten inclusief alle stappen tellen.

Open werk: bronhiërarchie en tabelgeometrie/significantie; volledige kwalitatieve
methodedekking; trouw aan jaartallen en conditionele scope; betrouwbare meerbeurten-
evaluatie op de nog gereserveerde bronfamilies; OCR/nieuwe media-ingestie; grotere
collecties, pgvector, hosting en echte gelijktijdige belasting. Dit zijn geen
voltooide functies die door de refactor verwijderd mochten worden.

## v3.5-refactor en bewijskracht

v3.5 verandert de applicatiestructuur en verwijdert niet-aangeroepen oude
serverroutes, SQLite-adapters, import-/onderzoekshulpmiddelen en onbereikbare UI.
Authenticatie-identiteit en teksttokenisatie staan nu in kleine gedeelde modules;
retrieval krijgt expliciet de collectiecatalogus en databasevectoradapter.
De gekozen prompts, modelinstellingen, gebruikersinterface en vraagroute blijven gelijk.

De validatie (local archive record) bevat de exacte verwijderinventaris,
testuitvoer, voor-/na-vergelijking en screenshots. Vijf representatieve vragen
werden eerst met echte providercalls vastgelegd. De nieuwe pipeline moet exact
dezelfde 24 providerverzoeken doen; opgeslagen antwoorden maken de vergelijking
deterministisch. Resultaat, geselecteerd bewijs, bronlinks, audits en processtappen
worden vergeleken; alleen willekeurige run-ID's, heartbeat en tijden zijn uitgesloten.
Dit toont gelijkheid voor deze paden, geen bewijs dat alle toekomstige stochastische
antwoorden identiek zijn of dat alle historische benchmarks opnieuw zijn uitgevoerd.
