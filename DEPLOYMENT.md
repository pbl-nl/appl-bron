# Overdracht aan de hostingpartner

Lever de applicatie als container aan met een aparte PostgreSQL-database en
persistent bestandsvolume. Deze map bevat de Dockerfile, Compose-configuratie,
gebouwde webinterface, broncode en configuratievoorbeelden. `package_hosting.py`
maakt hiervan een ZIP zonder gegevens, API-sleutels, lokale omgeving of backups.
De container is op deze Windows-machine nog niet gebouwd: Docker is hier niet
geïnstalleerd. De partner moet de image bouwen en de stagingcontroles uitvoeren.

## Startcapaciteit

Voor een eerste pilot van 10–20 gelijktijdig actieve gebruikers: begin met
4 vCPU, 16 GB RAM en 100 GB SSD voor app en database samen. Dit is een startschatting
voor de huidige kleine collectie met model- en embeddingoproepen via een API,
geen loadtestresultaat. Er is geen GPU nodig. Voor twintig gelijktijdige zware
zoekopdrachten plus grotere uploads is 8 vCPU / 32 GB een ruimere start.
Meet p95 antwoordtijd, geheugen, databasebelasting, wachtrij en providerquota.
De serverlimiet van twintig vragen zegt niets over de beschikbare tokens/minuut
bij de modelprovider. De hoeveelheid documenten bepaalt de opslaggroei.

## Voorbereiden

1. Gebruik een Linux-host met Docker Engine en Compose, of bouw de image in de
   CI van de hostingpartner. Gebruik voor productie vaste, gecontroleerde image-digests.
2. Kopieer `.env.example` naar `.env` of lever dezelfde waarden via de secret manager.
   Genereer een willekeurig URL-veilig databasewachtwoord en een Fernet-sleutel.
   Met Python: `from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())`.
   Deel echte sleutels alleen via het afgesproken beveiligde kanaal.
3. Zet het publieke domein in `BRON_ALLOWED_HOSTS` en de beheerders in
   `BRON_ADMIN_EMAILS` (kommagescheiden geverifieerde SCP-adressen). Dit maakt
   alleen ontbrekende accounts aan; bestaande rollen worden daarna via het
   dashboard of de CLI beheerd. Zie [ADMINISTRATION.md](ADMINISTRATION.md).
4. Maak `secrets/access.json` op basis van `access.example.json` met het bestaande
   Cloudflare Access-teamdomein en de application audience. De app verifieert het
   ondertekende JWT en staat geverifieerde `scp.nl`-identiteiten toe.
5. Plaats TLS en Cloudflare Access vóór de app. De origin is standaard uitsluitend
   via de loopbackpoort bereikbaar; de database heeft geen gepubliceerde poort.
   Laat de reverse proxy het originele Host en de Access assertion doorgeven.
   Houd streaming ingeschakeld, buffering uit en de proxytimeout ruim genoeg
   voor zoek- en antwoordstappen (bijvoorbeeld 300 seconden).
6. Stel `BRON_SHARED_API_KEY` in als er een organisatiesleutel beschikbaar is.
   De gebruiker kan in BRON een eigen sleutel bewaren. Zonder een van beide
   kan die gebruiker wel navigeren, maar geen nieuwe vragen of ingestion starten.

```sh
docker compose build app
docker compose up -d
docker compose ps
```

Gebruik `BRON_DEV_USER` en `BRON_DEV_INHERIT_API_KEY` uitsluitend in de bestaande
lokale ontwikkelomgeving. Ze zijn bewust afwezig uit Compose. Ontbrekende
authenticatieconfiguratie stopt het opstarten. De database bevat een startschema
en één lege organisatiecollectie; de bestaande corpusdata worden apart overgedragen.

De app heeft uitgaand HTTPS nodig naar de geconfigureerde modelprovider en de
Cloudflare Access JWKS-endpoint. Tokenizerbestanden worden tijdens de imagebuild
opgehaald. Het model is configureerbaar met `BRON_MODEL`; deze versie is getest
met de aanwezige `gpt-6-luna`-configuratie en `text-embedding-3-small` (1536 dimensies).
Controleer dat de accounts van gebruikers toegang hebben tot deze modellen.

## Gegevens overzetten en herstellen

De bestaande v2-data zijn reeds naar de lokale v3-database gemigreerd. Voor hosting
verdient een PostgreSQL-dump plus de v3-bestandsmap de voorkeur boven opnieuw
ingesten. Maak een gecoördineerde backup tijdens een korte onderhoudspauze:

1. Stop de app zodat geen vragen, uploads of indexeringen meer schrijven.
2. Maak met `pg_dump -Fc` een dump van de geconfigureerde database (lokaal voor
   v3.5 `bron_v35`; wachtwoord via secret/env,
   nooit in een commando dat in logs terechtkomt).
3. Archiveer `var/collections` respectievelijk het `application-data`-volume.
   Originele bestanden en bronmetadata zijn samen met de DB nodig. Scratch- en
   uploadtempfolders zijn niet nodig. Neem geen ontwikkel-PostgreSQL-datafolder
   rechtstreeks over naar Linux.
4. Bewaar `BRON_ENCRYPTION_KEY` apart bij de secrets-backup. Bij een servermigratie
   blijft die sleutel gelijk. Bewaar ook de identity-providerconfiguratie zodat
   bestaande gebruikerseigenaren dezelfde identiteit houden.
5. Herstel met `pg_restore` in een lege database, herstel het bestandsvolume en
   zet de eigenaar daarvan op UID 10001. Start de app, controleer login,
   documentaantallen, bronweergave en persoonlijk sleutelgebruik.
6. Bewaar de backup en voer regelmatig een herstelproef in een aparte omgeving uit.

De v2-snapshot blijft beschikbaar voor rollback. Overschakelen naar v2 herstelt de
oude applicatie en oude gegevens; nieuwe v3-chats of uploads worden niet terugvertaald.
De eenmalige v2-import is afgerond en gearchiveerd. v3.5 herstelt de database
en bestanden uit een gecontroleerde v3-back-up; heringestie is niet nodig.
Zie [README](README.md) voor de lokale v3.5-locatie en [onderzoekshistorie](RESEARCH_HISTORY.md) voor de migratiebesluiten.

## Servermappen en opschalen

Browseruploads werken zonder servermapconfiguratie. Geef voor optionele
serverpad-import iedere gebruiker uitsluitend zijn toegestane locaties:

```json
{"onderzoeker@scp.nl":{"Onderzoeksmap":"/imports/onderzoeker"}}
```

Dit JSON-object is de waarde van `BRON_IMPORT_ROOTS`. Mount de betreffende map
read-only in de container en voeg de env-waarde aan Compose toe. Een gebruiker
selecteert een locatienaam en een subpad; paden buiten de toegewezen locatie en
symbolische verwijzingen worden geweigerd. Dit is een eenmalige import, geen
automatische synchronisatie van toekomstige wijzigingen.

De standaardinstellingen zijn `BRON_MAX_CONCURRENT=20`,
`BRON_PER_USER_CONCURRENT=2` en `BRON_INGESTION_WORKERS=2`. Verhoog pas na meten.
Bij meerdere app-instances moeten PostgreSQL, encryptiesleutel, instellingen en
hetzelfde bestandsvolume gedeeld zijn. Iedere instance gebruikt maximaal 25
databaseverbindingen. Langlopende jobs worden geleased en na uitval hervat.

De meegeleverde Compose gebruikt gewone PostgreSQL 17, zoals lokaal getest.
Wie pgvector wil inzetten kan de officiële pgvector-image gebruiken of de
extensie op managed PostgreSQL laten installeren. De app detecteert de extensie.
Dit SQL-pad gebruikt exacte cosinevergelijking; er is nog geen ANN-index of
loadtest voor grote collecties. Zie de [pgvector-documentatie](https://github.com/pgvector/pgvector)
en [Docker Compose-productiedocumentatie](https://docs.docker.com/compose/how-tos/production/).

## Stagingcontroles voor ingebruikname

- Echte SCP-accounts met rollen Gebruiker, Kennisbeheerder en Administrator:
  privébestanden en gesprekken zijn onderling onzichtbaar; groepsrechten bepalen
  toegang tot organisatiecollecties. Controleer ook blokkeren, rolwisseling,
  lees-/bewerkrechten en toegang tot bronlinks en kennisgraaf na intrekking.
- Twee verschillende providerkeys: correct gebruik, gebruiksregistratie en foutmelding
  bij ongeldige sleutel; geen sleutel in responses of logs.
- Bestand, geneste map, toegestane servermap, duplicate, ongeldige map en scan zonder OCR.
- Bronpassage en PDF-weergave, chat bewaren/herladen, tokenoverzicht.
- App herstarten tijdens ingestion, backup herstellen en providerquota testen.
- Gecontroleerde belasting met 10 en 20 gebruikers; limieten en capaciteit daarop afstemmen.
