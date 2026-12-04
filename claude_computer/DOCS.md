# Claude Computer

Claude bekommt einen eigenen kleinen Linux-Computer mit Browser und Desktop-Programmen, der als App in Home Assistant läuft. Du gibst Aufgaben im Chat, schaust in der Seitenleiste live zu und beantwortest Rückfragen direkt auf dem Handy.

## Zwei Wege, Claude Computer zu nutzen

1. **Aus dem Claude-Chat (ohne API-Schlüssel):** Wenn Claude im Claude-Chat über eine Home-Assistant-Verbindung (zum Beispiel ha-mcp) auf dein Home Assistant zugreifen kann, steuert es den Desktop direkt von dort. Es sieht den Bildschirm über die Kamera `camera.claude_computer` und führt Aktionen über die Fernsteuerung der App aus. Die Anleitung für Claude liefert die App selbst unter `/api/remote`. Genutzt wird dein Claude-Abo, kein API-Guthaben.
2. **Mit eigenem Chat in Home Assistant (mit API-Schlüssel):** Die App arbeitet selbstständig mit der Claude-API, mit Live-Ansicht, Rückfragen und Aufgaben aus Automationen. Das ist unten beschrieben.

### Kamera für den Bildschirm einrichten

Unter Einstellungen → Geräte & Dienste → Integration hinzufügen → **Generic Camera** eine Kamera mit dem Namen „Claude Computer“ anlegen. Als Standbild-URL die Adresse eintragen, die die App unter `/api/remote/camera-url` meldet (`http://<app-hostname>:8099/cam/screen.jpg?token=…`). Der Token schützt das Bild, er liegt in `/data/state/cam_token` der App.

### Sparsam steuern

Im Claude-Chat kostet vor allem jedes Bild Nutzung, und es bleibt bis zum Ende der Unterhaltung im Verlauf. Die Fernsteuerung ist deshalb auf wenig Text und kleine Bilder ausgelegt:

- **Browser ohne Bild:** Mit `page` findet, klickt und füllt Claude Elemente über ihren sichtbaren Text (`find`, `click`, `fill`) und liest gezielt Stellen einer Seite (`read` mit `query`). Die Antwort enthält Titel und Adresse der Seite, oft braucht es danach gar kein Bild.
- **Kleine Bilder:** Für die Übersicht reicht das Kamerabild in halber Größe (640×400). Kleine Schrift liest Claude über einen Ausschnitt (`view` mit `zoom`), der nur für den nächsten Blick gilt.
- **Knappe Antworten:** Die App meldet nur Ergebnisse und Fehler, ohne Tab-Listen und ohne Bestätigungen wie „Geklickt“. Nach Aktionen wartet sie, bis der Bildschirm ruhig ist, damit ein einziger Blick reicht.
- **Neue Unterhaltung je Aufgabe:** Ein langer Chat schleppt alle bisherigen Bilder mit. Für eine neue Aufgabe lohnt sich ein neuer Chat.

## Einrichtung (eigener Chat mit API-Schlüssel)

1. **API-Schlüssel holen:** Auf [platform.claude.com](https://platform.claude.com) anmelden, Guthaben aufladen (ab 5 $) und unter *API Keys* einen Schlüssel erstellen.
2. **Konfiguration:** Den Schlüssel unter *Konfiguration* bei `api_key` eintragen. Für Push-Nachrichten bei `notify_service` deinen Handy-Dienst angeben, zum Beispiel `mobile_app_mein_handy`.
3. **Starten:** App starten und *In Seitenleiste anzeigen* einschalten. Der Eintrag heißt „Claude“.

Der erste Start dauert auf einem Raspberry Pi einige Minuten, weil Home Assistant das Image baut.

## Bedienung

- **Chat:** Aufgabe eintippen und senden. Während Claude arbeitet, kannst du Hinweise schicken, die beim nächsten Schritt berücksichtigt werden. Mit „Neu“ beginnst du eine frische Unterhaltung ohne Vorwissen.
- **Bildschirm:** Zeigt den Desktop live. Mit **Selbst steuern** übernimmst du Maus und Tastatur, etwa um dich auf einer Webseite anzumelden. Claude pausiert so lange. **Text eingeben** tippt Text oder Passwörter in das aktive Feld, ohne dass sie im Chat landen.
- **Rückfragen:** Vor Käufen, dem Versenden von Nachrichten, dem Löschen von Daten und ähnlichen Schritten fragt Claude nach. Die Frage erscheint im Chat und, wenn du gerade nicht hinschaust, als Push-Nachricht mit Antwort-Knöpfen.
- **Dateien:** Im Menü unter *Dateien* findest du Downloads und kannst Dateien für Claude hochladen. Der Ordner `/share/claude_computer` ist zusätzlich mit Home Assistant geteilt.
- **Verlauf:** Frühere Unterhaltungen lassen sich wieder öffnen und fortsetzen.

## Aufgaben aus Home Assistant

Jede Automation und jedes Skript kann Claude eine Aufgabe geben:

```yaml
event: claude_computer_task
event_data:
  task: "Prüfe, ob es für meinen Router eine neue Firmware gibt"
```

Mit `new_session: false` hängt Claude die Aufgabe an die laufende Unterhaltung an. Wenn Claude fertig ist, kommt das Ergebnis als Push-Nachricht. Auf die Nachricht kannst du direkt antworten.

Der Sensor `sensor.claude_computer` zeigt den Zustand (`bereit`, `arbeitet`, `wartet auf Antwort`, `pausiert`) und die Kosten des Tages.

## Optionen

| Option | Bedeutung |
| --- | --- |
| `api_key` | Anthropic-API-Schlüssel |
| `model` | Standardmodell: Sonnet 5.5 (empfohlen), Opus 5.5 (stärker, teurer), Haiku 5.5 (günstig) |
| `effort` | Denkaufwand: `low`, `medium`, `high`, `xhigh` |
| `notify_service` | Dienst für Push-Nachrichten, ohne `notify.`; mehrere mit Komma trennen |
| `screen_resolution` | Auflösung des Desktops, empfohlen `1280x800` |
| `max_steps` | Schritte je Aufgabe, danach fragt Claude nach |
| `max_cost_usd` | Kosten je Aufgabe in US-Dollar, danach fragt Claude nach |
| `allow_local_network` | Erlaubt dem Browser-Werkzeug Adressen im Heimnetz |
| `show_thinking` | Zeigt Zusammenfassungen von Claudes Überlegungen |
| `ram_limit_mb` | Arbeitsspeicher-Grenze für Browser und Desktop-Programme in MB (Standard 1800) |

## Kosten

Die App nutzt die Claude-API und wird nach Verbrauch abgerechnet, nicht über ein Claude-Abo. Bildschirmfotos machen den größten Teil aus. Eine einfache Web-Aufgabe mit Sonnet 5.5 kostet typischerweise einige Cent, lange Aufgaben mit vielen Schritten mehr. Die Kosten jeder Aufgabe stehen im Chat, die Tageskosten oben rechts. Das Kostenlimit je Aufgabe schützt vor Überraschungen.

## Sicherheit

- Claude arbeitet als Benutzer ohne Root-Rechte in einem eigenen Container. Der Zugang zu Home Assistant und der API-Schlüssel sind für Claudes Terminal und den Browser nicht erreichbar.
- Die Oberfläche ist nur über Home Assistant erreichbar (Ingress), es werden keine Ports geöffnet.
- Webseiten können versuchen, Claude mit versteckten Anweisungen zu beeinflussen. Claude ist angewiesen, solche Inhalte zu ignorieren und vor folgenreichen Schritten zu fragen. Melde dich trotzdem nur bei Diensten an, bei denen du Claude vertraust, und am besten nicht bei Bank oder Haupt-E-Mail-Konto.
- Das Heimnetz ist für das Browser-Werkzeug standardmäßig gesperrt.

## Speicherschutz

Damit der Desktop Home Assistant und den Pi nie lahmlegt, läuft im Hintergrund die Speicherwache. Sie beendet nie ein Programm und schließt keinen Tab, sondern bremst nur:

- Browser und Desktop-Programme laufen immer mit niedrigerer CPU-Priorität, Home Assistant hat Vorrang.
- **Bremse:** Belegt der Desktop mehr als `ram_limit_mb` oder sind im ganzen System weniger als 700 MB frei, friert die Wache die Desktop-Programme im Takt ein (1 s laufen, 2 s Pause). Alles bleibt bedienbar, nur langsam, und der Speicher wächst kaum noch.
- **Stopp:** Bei weniger als 400 MB frei stehen die Programme, alle 10 s laufen sie kurz an. Die App wartet in dieser Zeit selbst, bevor sie Aktionen ausführt, statt Claude immer wieder nachfragen zu lassen.
- Ab 1 GB frei (und unter dem Budget) läuft nach 10 s alles wieder normal. Nichts geht verloren, eine Aufgabe dauert nur länger.
- Erst wenn der Kernel trotz allem keinen Speicher mehr findet, trifft es zuerst die Desktop-Programme und nie Home Assistant.

Eine harte Speichergrenze für den Container lässt Home Assistant nicht zu, die Wache übernimmt diese Aufgabe. Ihre Eingriffe stehen in `~/.local/state/speicherwache.log`, der aktuelle Stand in `/share/claude_computer/speicherwache.json`.

Eigene Programme, die beim Start der App mitstarten sollen (zum Beispiel ein Sync-Programm), trägst du in das ausführbare Skript `~/.config/claude-autostart.sh` ein.

## Grenzen

- Der Desktop ist Linux: Windows-Programme laufen hier nicht.
- Auf dem Raspberry Pi 4 ist der Browser spürbar langsamer als auf einem PC. Die App braucht im Betrieb etwa 600 MB bis 1 GB Arbeitsspeicher.
- Programme, die Claude im Terminal nachinstalliert, sind nach einem Neustart der App wieder weg. Dateien im Home-Ordner bleiben erhalten.
