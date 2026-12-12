# Bongskriver for Home Assistant

Egen integrasjon som styrer [Bongskriver](https://github.com/Banzhee/bongskriver) (morgenbong
for Star TSP100) fra Home Assistant: slå morgenbongen av og på, endre klokkeslett, skriv ut
bongen, handlelisten eller en lapp, og se den sist utskrevne bongen.

Testet med Home Assistant 2026.10.

## Failsafe

Integrasjonen skal aldri ta Home Assistant ned, heller ikke når serveren er borte:

- **Oppsettet stopper ikke.** Er Bongskriver nede når Home Assistant starter, lastes
  integrasjonen likevel. Entitetene er «utilgjengelig» til serveren svarer, og **Tilkobling**
  er av.
- **Ingen forespørsel kan henge.** Statushenting gis opp etter 10 sekunder. Utskrift får vente
  i opptil 200 sekunder (bongen bygges på nytt, og mandager lager ChatGPT middagslisten), men
  tilkoblingen må være oppe innen 10 sekunder.
- **Kommer tilbake av seg selv.** Status hentes hvert 30. sekund. Når serveren svarer igjen,
  blir entitetene tilgjengelige uten omstart.
- **Én logglinje, ikke spam.** Feilen logges én gang når forbindelsen brytes, og én gang når
  den er tilbake.
- **Feil i handlinger blir en feilmelding.** En knapp eller handling som feiler (skriveren er
  av, serveren svarer ikke), viser en melding i grensesnittet og stopper bare den automasjonen,
  ikke resten. Bruk `continue_on_error: true` hvis automasjonen skal fortsette.
- **Avvist API-nøkkel** starter «Logg inn på nytt» under Enheter og tjenester i stedet for å
  feile i det stille.
- **Uventede svar** (en feilside fra Caddy, feil adresse, manglende felter) gir «utilgjengelig»
  eller «ukjent», aldri unntak.

All nettverkskode ligger i [`api.py`](custom_components/bongskriver/api.py), som bare slipper
ut tre feiltyper. Testene i `tests/` kjører dette mot avvist tilkobling, en server som godtar
tilkoblingen uten å svare, en tilkobling som brytes midt i svaret, og søppelsvar.

## Installasjon

1. Kopier mappen `custom_components/bongskriver` til `/config/custom_components/` i Home
   Assistant, f.eks. med Samba- eller SSH-tillegget:

   ```bash
   scp -r custom_components/bongskriver root@homeassistant.local:/config/custom_components/
   ```

2. Start Home Assistant på nytt.
3. **Innstillinger → Enheter og tjenester → Legg til integrasjon → Bongskriver**.
4. Fyll ut:
   - **Adresse**: `https://bongskriver.halvarp.no`. Navnet slås opp i Pi-hole. Bruker Home
     Assistant en annen DNS-server, skriv `https://10.2.1.124` i stedet (sertifikatet gjelder
     for IP-adressen også).
   - **API-nøkkel**: verdien av `BONGSKRIVER_TOKEN` i `/etc/bongskriver.env` på serveren. La
     feltet stå tomt hvis serveren ikke bruker nøkkel (slik den står nå).
   - **Sjekk sertifikatet**: av. Caddy bruker en lokal sertifikatutsteder som Home Assistant
     ikke kjenner.

Adresse og nøkkel kan endres senere med **Rekonfigurer** på integrasjonen.

Har du `switch: - platform: rest` og `rest_command` for Bongskriver i `configuration.yaml` fra
før, kan de fjernes. Integrasjonen gjør det samme.

## Entiteter

Alle hører til enheten **Bongskriver**.

| Entitet | Hva |
|---|---|
| `switch.bongskriver_morgenbong` | Automatisk utskrift av og på (ferie, borte-modus). |
| `time.bongskriver_utskriftstid` | Klokkeslett for morgenbongen. |
| `button.bongskriver_skriv_ut_bongen` | Skriv ut dagens bong nå. |
| `button.bongskriver_skriv_ut_handlelisten` | Skriv ut handlelisten og tøm den. |
| `todo.bongskriver_handleliste` | Den felles handlelisten. Legg til, gi nytt navn og slett. En vare som hukes av, fjernes (Bongskriver har ikke «ferdig»). |
| `sensor.bongskriver_neste_utskrift` | Neste planlagte utskrift. Ukjent når automatisk utskrift er av. |
| `sensor.bongskriver_siste_utskrift` | Siste utskrift av bongen, med `ok`, `message` og `source` som attributter. |
| `binary_sensor.bongskriver_utskriftsfeil` | På når siste utskrift feilet. |
| `binary_sensor.bongskriver_tilkobling` | Om Bongskriver svarer. Alltid tilgjengelig, også når serveren er nede. |
| `image.bongskriver_siste_bong` | Bilde av den sist utskrevne bongen. |

Entitets-ID-ene over gjelder når Home Assistant er satt opp på norsk. På engelsk blir de
f.eks. `switch.bongskriver_morning_receipt`.

## Handlinger

`bongskriver.print_note` skriver ut en lapp med en gang:

```yaml
action: bongskriver.print_note
data:
  text: "Middag kl. 18!"
  title: Beskjed       # valgfri
  size: stor           # vanlig, stor eller enorm
  symbol: hjerte       # hjerte, stjerne, sol eller smil
  sender: Pappa        # valgfri
```

Med `response_variable` får du meldingen fra serveren tilbake (`{{ svar.message }}`).

`bongskriver.set_schedule` endrer tidsplanen. Alle feltene er valgfrie, men minst ett må være med:

```yaml
action: bongskriver.set_schedule
data:
  enabled: true
  time: "07:00"
  days: [mon, tue, wed, thu, fri]
```

Har du flere Bongskriver-servere, legg til `config_entry_id`.

## Eksempler

Varsle når Bongskriver har vært nede i ti minutter:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.bongskriver_tilkobling
    to: "off"
    for: "00:10:00"
actions:
  - action: notify.notify
    data:
      message: "Bongskriver svarer ikke."
```

Ingen morgenbong når alle er borte:

```yaml
triggers:
  - trigger: state
    entity_id: zone.home
    to: "0"
    for: "02:00:00"
actions:
  - action: switch.turn_off
    target:
      entity_id: switch.bongskriver_morgenbong
```

Varsle hvis bongen ikke ble skrevet ut:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.bongskriver_utskriftsfeil
    to: "on"
actions:
  - action: notify.notify
    data:
      message: "Bongen feilet: {{ state_attr('binary_sensor.bongskriver_utskriftsfeil', 'message') }}"
```

## Utvikling

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python -r requirements_test.txt
.venv/bin/python -m pytest
```

`tests/test_e2e.py` kjører mot en ekte Bongskriver og hoppes over uten
`BONGSKRIVER_E2E_URL`. Se toppen av filen for hvordan den startes. Testen setter en
TCP-mellomstasjon mellom Home Assistant og serveren og bryter forbindelsen underveis.

```
custom_components/bongskriver/
  api.py            HTTP-klient med tidsavbrudd og tre feiltyper (ingen HA-importer)
  coordinator.py    henter status hvert 30. sekund og kjører kommandoer
  config_flow.py    oppsett, ny nøkkel og rekonfigurering
  services.py       bongskriver.print_note og bongskriver.set_schedule
  switch.py time.py button.py sensor.py binary_sensor.py todo.py image.py
  diagnostics.py    diagnostikk uten API-nøkkelen
  translations/     norsk (nb) og engelsk
```
