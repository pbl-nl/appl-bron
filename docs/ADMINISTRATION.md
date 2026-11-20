# BRON 4 — gebruikers, groepen en kennisbeheer

Open **Beheer** in de zijbalk. Deze ingang verschijnt alleen voor administrators.
De lokale ontwikkelomgeving gebruikt `local@scp.nl` als administrator. Dat zegt
niets over de rechten van collega's: hun geverifieerde organisatieaanmelding en
de rechten in PostgreSQL bepalen wat zij kunnen zien en wijzigen.

## Rollen en rechten

| Mogelijkheid | Gebruiker | Kennisbeheerder | Administrator |
| --- | --- | --- | --- |
| Eigen persoonlijke collecties maken en vullen | Ja | Ja | Ja |
| Privécollecties van anderen bekijken | Nee | Nee | Nee |
| Gedeelde organisatiekennis raadplegen | Volgens publiek/groepen | Volgens publiek/groepen, plus eigen organisatiecollecties | Alle organisatiecollecties |
| Organisatiecollectie aanmaken | Nee | Ja | Ja |
| Documenten in organisatiecollecties toevoegen | Met groepsrecht Bewerken | In eigen organisatiecollecties of met groepsrecht Bewerken | Ja |
| Gebruikers, groepen en collectietoegang beheren | Nee | Nee | Ja |

Een groepsrecht **Lezen** omvat vragen stellen, documenten en bronpassages openen
en de kennisgraaf bekijken. **Bewerken** omvat ook uploads, mapimport en opnieuw
verwerken. De rol Kennisbeheerder staat het maken van organisatiecollecties toe;
de maker behoudt beheer over die collecties zolang die deze rol heeft.
Administrators kunnen rollen toekennen, inclusief andere administrators.

Iedere actieve gebruiker kan persoonlijke collecties maken. Deze blijven aan
de eigen aanmeldidentiteit gekoppeld, ook wanneer iemand administrator wordt.
API-sleutels en persoonlijke gesprekken worden niet in het beheerdashboard getoond.

## Een organisatiecollectie beschikbaar stellen

1. Voeg collega's toe onder **Beheer → Gebruikers** met hun organisatie-e-mailadres.
   Kies de passende rol. Dit kan vóór hun eerste aanmelding. BRON verstuurt geen
   uitnodigingsmail en maakt geen wachtwoorden aan.
2. Maak onder **Groepen** bijvoorbeeld een onderzoeksteam en selecteer de leden.
3. Een administrator of kennisbeheerder maakt de organisatiecollectie onder
   **Collecties** en voegt de documenten toe. Nieuwe collecties beginnen beperkt
   toegankelijk: administrators en de maker met de rol Kennisbeheerder.
4. Kies onder **Collectierechten** de collectie. Laat **Alleen geselecteerde groepen**
   staan en geef een groep Lezen of Bewerken. Of kies **Iedereen binnen de organisatie**
   als alle actieve collega's mogen lezen. Bewerken wordt afzonderlijk toegekend.

Rechten uit verschillende groepen tellen op. Een inactieve groep verleent geen
rechten. Het deactiveren van een gebruiker blokkeert alle toegang tot BRON, maar
bewaart documenten, gesprekken en groepslidmaatschappen voor eventueel herstel.
De laatste actieve administrator kan niet gedeactiveerd of gedegradeerd worden.
Bij gelijktijdige wijzigingen vraagt BRON om het overzicht te vernieuwen.

Bestaande gedeelde collecties behouden bij deze upgrade hun oorspronkelijke
publiek: de hele organisatie. Pas dit zo nodig aan via Collectierechten.

## Aanmelding en eerste administrator

Productie gebruikt de bestaande **Cloudflare Access-aanmelding**: BRON verifieert
de handtekening, geldigheid, audience en organisatie-identiteit van het JWT.
SSO en eventueel MFA worden bij de organisatie/identity provider ingesteld.
De standaard toegestane domeinen zijn exact `scp.nl`, `pbl.nl` en `uu.nl`.
`BRON_ALLOWED_DOMAINS` kan deze lijst begrenzen; de bestaande enkelvoudige
`BRON_ALLOWED_DOMAIN` blijft geldig wanneer geen meervoudige instelling is gezet.
Dezelfde domeincontrole geldt voor accounts en groepsleden in het dashboard en de CLI.
Nieuwe geldige organisatieaccounts krijgen standaard de rol Gebruiker, tenzij
een administrator vooraf een andere rol heeft vastgelegd. Beperk de toegelaten
accounts zo nodig ook in de Access-policy. Zie [DEPLOYMENT.md](DEPLOYMENT.md).

`BRON_ADMIN_EMAILS` maakt bij het opstarten alleen nog ontbrekende beheeraccounts
aan. Voor bestaande accounts zijn de database en het dashboard leidend:
een herstart draait een ingetrokken rol of blokkade niet terug.
De CLI kan een eerste beheerder aanmaken of toegang herstellen.
Het lokale ontwikkelaccount is uitsluitend voor loopbackgebruik; gebruik dit
niet als gedeelde identiteit voor collega's.

## Dezelfde administratie via de CLI

Voer `admin.py` uit in de applicatiemap met de bijbehorende serverconfiguratie.
Deze route is bedoeld voor vertrouwde serverbeheerders met toegang tot de
databaseconfiguratie. Webgebruikers kunnen deze route niet aanroepen.
CLI en dashboard delen validatie, transacties, conflictcontrole en logboek.

```powershell
& ./.venv/Scripts/python.exe admin.py list
& ./.venv/Scripts/python.exe admin.py user-set onderzoeker@scp.nl --role member
& ./.venv/Scripts/python.exe admin.py user-set kennisbeheerder@scp.nl --role curator
& ./.venv/Scripts/python.exe admin.py user-set beheerder@scp.nl --role admin
& ./.venv/Scripts/python.exe admin.py group-set "Onderzoeksteam" --member onderzoeker@scp.nl
```

In de container gebruik je bijvoorbeeld `docker compose exec app python admin.py list`.
`list` geeft de ID's en versienummers terug. Voor bestaande groepen gebruik je
`group-set "Onderzoeksteam" --id GROUP_UUID --member onderzoeker@scp.nl`.
Voor collecties:

```sh
python admin.py collection-set COLLECTION_UUID --audience groups --grant GROUP_UUID:read
python admin.py collection-set COLLECTION_UUID --audience organisation --grant GROUP_UUID:edit
```

Vervang de UUID-plaatsen door de ID's uit `list`. Herhaal `--member` en `--grant`
voor meerdere leden/rechten. Deze opties **vervangen de volledige lijst**;
weglaten maakt de betreffende lijst leeg. `--inactive` deactiveert een account
of groep; weglaten activeert deze. Een optionele `--revision` vereist precies
die versie, nuttig voor scripts die wijzigingen vooraf hebben voorbereid.
Gebruik `python admin.py --help` en de hulp van elk subcommando voor alle opties.

Het logboek registreert wie wat wijzigde, wanneer, via web of CLI, en de toestand
ervoor en erna. Het dashboard toont de laatste 100 wijzigingen; oudere regels
blijven in PostgreSQL. Dit is een operationeel logboek, geen onveranderbare externe
auditopslag. CLI-regels vermelden `serveroperator:<OS-gebruiker>`.

## Kennisgraaf

Open **Collecties → een collectie → Kennisgraaf bekijken**. Zoek een begrip,
zoom in en klik op begrippen of verbindingen voor uitleg en bronlinks.
**Verken dit begrip** toont de directe omgeving tot twee stappen afstand.
De beginweergave toont maximaal 160 begrippen en 1.200 verbindingen om de browser
bruikbaar te houden; de zoekfunctie doorzoekt de gehele collectie. Het aantal
getoonde en totale begrippen staat boven de graaf. Er is ook een bedienbare
begrippenlijst onder de visualisatie. De graaf is alleen-lezen en gebruikt
dezelfde toegangscontrole als de collectie.

## Upgrade en herstel

Schema-migratie 2 voegde accounts, groepen, rechten en logboek toe zonder het corpus te vervangen. Maak voor een upgrade een gecoördineerde database- en bestandsback-up en bewaar de encryptiesleutel; zie [Deployment](DEPLOYMENT.md).

Een rollback vereist de passende applicatie, database en bestandsback-up. Start een oude app niet tegen een nieuwer schema: oudere versies kennen mogelijk de huidige groepsbeperkingen niet. Bewaar eerst eventueel nieuw werk.

De server controleert rechten bij iedere aanvraag en nogmaals voor het afleveren
van een nieuw antwoord. Een lopende ingestion controleert schrijfrechten vóór de
databasecommit. De interface vernieuwt rechten bij vensterfocus en iedere 30 seconden.
Eerder afgeleverde of gedownloade informatie kan daardoor niet worden teruggenomen.

De centrale servercontrole, expliciete rechten en afgeschermde nieuwe collecties
volgen de principes uit de [OWASP Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html).
De registratie van beheerwijzigingen volgt de [OWASP Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html).
