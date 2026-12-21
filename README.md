# Wetter-Dashboard

Wetteranzeige für ein altes iPad (iPad Air 2013, iOS 12.5) im Hochformat, mit kleinem Backend in Docker.

**Seiten (Wischen oder Seitenpunkte):**

0. **Flüge** (links von Start): Flugzeuge in der Luft im Umkreis von 25 km (einstellbar) auf einer OpenStreetMap-Karte, farbig markiert, darunter eine Tabelle nach Entfernung mit Flug, Airline, Flugzeugtyp, Strecke, Höhe in Metern (mit Steig-/Sinkpfeil) und Entfernung. Antippen eines Flugzeugs oder einer Zeile hebt beide hervor.
1. **Start** (hier startet das Dashboard): Außen- und Innentemperatur und Luftfeuchte aus Home Assistant mit Trendpfeilen, 24-Stunden-Vorhersage, Wetterfakt zum heutigen Tag, Sonnenauf- und -untergang, Hinweise und Warnungen (antippen zeigt Details)
2. **Regenradar**: −30 Minuten bis +2 Stunden (DWD RADOLAN über Bright Sky), dazu Heute, Morgen und Übermorgen
3. **30 Tage**: Temperatur, Niederschlag und Sonnenstunden der DWD-Station (Tage antippen zeigt Werte)
4. **Temperatur im Vergleich**: dieselben 30 Kalendertage der letzten 5 Jahre und vor 10, 25, 50 und 100 Jahren, dazu der Durchschnitt seit Messbeginn
5. **Niederschlag im Vergleich** und 6. **Sonne im Vergleich**: Summen mit Klimamittel 1991–2020

Dazu kommen ein automatischer Nachtmodus, die Rückkehr zur Startseite nach 2 Minuten, ein Hinweis bei veralteten Daten und eine **Einstellungsseite für Handy oder PC** unter `http://<server>:8080/einstellungen`.

## Datenquellen

| Was | Quelle |
| --- | --- |
| Sensoren innen/außen | Home Assistant REST-API (Zigbee-Sensoren) |
| Vorhersage, amtliche Warnungen, Radar | [Bright Sky](https://brightsky.dev) (freie API für DWD-Open-Data: MOSMIX, Warnungen, RADOLAN RV) |
| Historische Tageswerte (Fakten, 30 Tage, Vergleiche) | [DWD Climate Data Center](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/), Station 00691 Bremen |
| Flugzeuge und Strecken | [adsb.lol](https://adsb.lol) (frei, ohne Schlüssel): Positionen über `/v2/point`, Start und Ziel über `/api/0/routeset`, ersatzweise über [adsbdb.com](https://www.adsbdb.com). Airline-Namen und Flugzeugtypen kommen aus einer eingebauten Tabelle (`backend/app/aviation_data.py`). |
| Hintergrundkarte Radar und Flüge | OpenStreetMap (© OpenStreetMap-Mitwirkende), einmalig geladen, abgedunkelt und lokal gespeichert |

Die DWD-Tageswerte werden beim ersten Start einmal komplett geladen (seit 1890, etwa 1 Minute) und danach jede Nacht um 3:30 Uhr aktualisiert. Der DWD veröffentlicht die Tageswerte mit 1 bis 2 Tagen Verzug. Fehlende Tage füllt das Dashboard mit stündlichen Bright-Sky-Messwerten, die Temperatur von heute kommt vom Außensensor.

## Installation auf der Debian-VM

Voraussetzung: Docker mit Compose-Plugin, installiert nach der Anleitung auf [docs.docker.com](https://docs.docker.com/engine/install/debian/).

```bash
git clone https://github.com/jefdel27/wetter-dashboard.git
cd wetter-dashboard
cp .env.example .env
nano .env               # HA_TOKEN eintragen (siehe unten), optional SETTINGS_PASSWORD
docker compose up -d --build
```

Danach im Browser `http://<IP-der-VM>:8080/einstellungen` öffnen und prüfen:

1. **Home Assistant**: die Adresse (z. B. `http://192.168.1.20:8123`) eintragen. Dann auf „Verbindung testen & Sensoren laden“ tippen. Danach lassen sich die Sensoren aus einer Liste wählen.
2. **Sensoren**: Außen- und Innensensor zuordnen. Weitere Sensoren kannst du jederzeit ergänzen.
3. **Speichern**.

Das Token erzeugst du in Home Assistant unter *Profil › Sicherheit › Langlebige Zugangstoken*.

**Aktualisieren:** `git pull && docker compose up -d --build`. Das iPad lädt die neue Version automatisch nach spätestens einer Minute.

**Daten** (Einstellungen, Datenbank, Kartenkacheln) liegen in `./data` und bleiben bei Updates erhalten.

### Erst mal ohne Home Assistant ausprobieren

Mit `DEMO=1` in der `.env` zeigt das Dashboard erfundene Werte für alle Seiten. Damit lässt sich auf dem iPad schon testen, ob Wischen und Animationen flüssig laufen. Danach `DEMO=0` setzen, `docker compose up -d` ausführen und `data/wetter.sqlite3` löschen, damit die Demo-Historie verschwindet.

## iPad einrichten

1. In Safari `http://<IP-der-VM>:8080` öffnen.
2. Teilen › **Zum Home-Bildschirm**. Vom Home-Bildschirm aus startet das Dashboard ohne Adressleiste im Vollbild.
3. Einstellungen › Anzeige & Helligkeit › **Automatische Sperre: Nie**.
4. Optional: Einstellungen › Allgemein › Bedienungshilfen › **Geführter Zugriff** einschalten. Dann in der App dreimal die Home-Taste drücken, damit das iPad im Dashboard bleibt.
5. Ladekabel dauerhaft anschließen.

**Nachtmodus:** Standardmäßig dunkelt das Display zwischen Sonnenuntergang und Sonnenaufgang ab. Einmal Antippen weckt es für eine Minute, das Mond-Symbol oben rechts schaltet bis zum nächsten Wechsel von Hand um. Feste Uhrzeiten und die Stärke der Abdunkelung lassen sich in den Einstellungen ändern. Ganz ausschalten kann eine Webseite den Bildschirm nicht.

## Technik

```
backend/app/
  main.py              API, Hintergrundaufgaben (HA alle 60 s, DWD nachts, Warnungen alle 5 min)
  config.py            Einstellungen (data/settings.json) und Prüfung der Eingaben
  db.py                SQLite: Sensorwerte, DWD-Tageswerte
  homeassistant.py     Sensorabfrage und Verlauf beim Start
  brightsky.py         Vorhersage, Warnungen, Radar, stündliche Messwerte
  radar.py             Hintergrundkarte und eingefärbte Radarbilder (PNG)
  dwd.py               Import der DWD-Tageswerte
  facts.py             Wetterfakten (feste Satzvorlagen, bewertet und rotierend)
  analysis.py          30 Tage und Jahresvergleiche
  flights.py           Flugbewegungen (adsb.lol), Flugkarte
  aviation_data.py     Airlines und Flugzeugtypen
  warnings_engine.py   Hinweise (Lüften, trocken, Frost) und DWD-Warnungen
  astro.py             Sonnenauf- und -untergang
  demo.py              Demo-Modus
frontend/
  src/main.js          Rahmen: Skalierung, Wischen, Nachtmodus, Datenabruf
  src/pages/*.js       eine Datei pro Seite
  settings/            Einstellungsseite
```

Das Frontend wird mit esbuild für `safari12` gebaut und nutzt keine Frameworks. Die Seite ist für 768 × 1024 Punkte gestaltet und wird auf andere Displays skaliert. Im Hochformat füllt sie die Breite, im Querformat die Höhe.

**Neue Seite hinzufügen (z. B. Kalender):** eine Datei `frontend/src/pages/kalender.js` mit `id`, `name`, `init(el, app)`, `update(ctx)` und optional `show()`, `hide()` und `tick(now)` anlegen. Dann in `REGISTRY` in `src/main.js` eintragen und in `backend/app/config.py` bei `PAGES` ergänzen. Sie erscheint danach in den Einstellungen und lässt sich dort ein- und ausschalten.

**Benachrichtigungen (später):** `warnings_engine.register_notifier(fn)` bekommt jede neu aufgetretene Warnung. Dort ließe sich z. B. `notify.mobile_app_…` von Home Assistant aufrufen.

### Entwicklung

```bash
cd frontend && npm ci && npm run build          # baut nach frontend/dist
cd backend && pip install -r requirements.txt pytest
python -m pytest                                  # Tests
DEMO=1 DATA_DIR=/tmp/wd STATIC_DIR=../frontend/dist uvicorn app.main:app --port 8080
```

`http://localhost:8080/#3` öffnet direkt die vierte Seite.

### API

| Endpunkt | Inhalt |
| --- | --- |
| `GET /api/state` | Sensoren, Vorhersage, Warnungen, Wetterfakt, Sonnenzeiten, Nachtmodus, Status |
| `GET /api/analysis` | 30 Tage und Vergleiche |
| `GET /api/radar` | Radarbilder und Kartenecken |
| `GET /api/flights` | Flugzeuge im Umkreis mit Kartenposition |
| `GET/PUT /api/settings` | Einstellungen (mit `SETTINGS_PASSWORD` geschützt) |
| `GET /api/health` | Lebenszeichen |

## Hinweise

- Ein Sensor gilt als veraltet, wenn Home Assistant länger als 30 Minuten (einstellbar) keinen Wert gemeldet hat. Ab Home Assistant 2024.3 zählt dabei jede Meldung, auch wenn sich der Wert nicht ändert.
- Das Ladekabel-Symbol aus dem Entwurf fehlt, weil Safari auf iOS 12 den Ladezustand nicht an Webseiten weitergibt.
- Flugdaten stammen von freiwilligen ADS-B-Empfängern. Flugzeuge ohne ADS-B-Sender (manche Kleinflugzeuge, Militär) fehlen. Strecken sind nicht für jedes Rufzeichen bekannt, dann steht dort „Strecke unbekannt“.
- Die Flugseite fragt nur alle 10 Sekunden neue Daten ab, solange sie angezeigt wird. Dazwischen bewegen sich die Flugzeuge anhand von Kurs und Geschwindigkeit weiter.
- Pollen und UV-Index sind vorbereitet, aber noch nicht eingebaut.
