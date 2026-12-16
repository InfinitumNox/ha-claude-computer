# Changelog

## 1.5.0

- Speicherwache sanfter: vier Stufen (normal, sanft, bremse, stopp) mit kurzen Pausen (sanft 2 s laufen / 0,25 s Pause, bremse 1 s / 0,5 s, stopp 0,5 s / 3 s). Die alten langen Pausen (2 s bzw. 10 s) ließen Browser und Steuerung in Zeitüberschreitungen laufen, das sah wie ein Absturz aus
- Belegt der Desktop selbst wenig (unter 500 MB), bremst die Wache höchstens sanft: dann liegt der Engpass bei Home Assistant oder anderen Apps, Einfrieren bringt dort nichts
- Voller Swap allein bremst nicht mehr (auf Home Assistant OS ist er meist voll). Vorher blieb die Wache dadurch stundenlang im Bremsmodus
- Eine Stufe zurück erst mit 200 MB Abstand, damit es nicht flattert
- Chromium schlanker: Speichersparmodus legt lange unbenutzte Tabs schlafen, kein Back-Forward-Cache, gleiche Seiten teilen sich einen Prozess, keine Vorab-Ladungen, Komponenten-Updates und Optimierungs-Modelle aus, Festplatten-Cache 100 MB

## 1.4.0

- Pi-Sperre: Aufrufe von `/api/remote` nennen mit `"owner"` ihre Aufgabe. Steuert gerade eine andere Aufgabe, kommt sofort „Belegt“ zurück und nichts wird ausgeführt, statt sich hinten anzustellen. `{"owner": …, "release": true}` gibt den Pi frei, nach 15 Minuten ohne Aktion fällt die Sperre von selbst, `"force": true` übernimmt. Stand in `/share/claude_computer/belegt.json`
- Neue Aktion `page tabs`: alle Tabs mit Titel, Adresse und JS-Speicher, damit schwere Tabs auffallen
- Downloads: Chromium speichert selbst direkt in `/data/home/Downloads`. Vorher scheiterten Downloads, weil Playwright sie in einen Ordner lenkte, den der Desktop-Benutzer nicht beschreiben darf
- Neuer Sensor `sensor.claude_computer_speicher` (normal, bremse, stopp) mit freiem Speicher und wer den Pi gerade nutzt. Ist der Desktop über 30 Minuten angehalten oder über 2 Stunden gebremst, kommt eine Benachrichtigung
- Backups enthalten auch den Login der Filen-CLI nicht (`~/.config/filen-cli`, `~/.config/filen-dav`)

## 1.3.0

- Speicherschutz: die neue Speicherwache bremst den Desktop, bevor Home Assistant oder der Pi am Speicher hängen bleiben. Sie friert Browser und Programme im Takt ein, statt etwas zu beenden, Tabs und laufende Arbeit bleiben erhalten
- Neue Option `ram_limit_mb` (Standard 1800): RAM-Budget für Browser und Desktop-Programme
- Ist der Desktop angehalten, wartet die App selbst, bevor sie Aktionen ausführt
- Desktop-Programme laufen mit niedrigerer CPU-Priorität und werden bei echtem Speichermangel vom Kernel zuerst getroffen, nie Home Assistant
- Chromium: höchstens drei Renderer-Prozesse
- Eigener Autostart über `~/.config/claude-autostart.sh`

## 1.2.2

- Backups enthalten keine hinterlegten Zugangsdaten mehr (`~/.config/kp`) und keine selbst installierten Programme (`~/.local/opt`, `~/.local/apt`), die Backups werden dadurch auch deutlich kleiner

## 1.2.1

- `page click`, `find` und `elements` bevorzugen wirklich sichtbare Elemente: verdeckte Kopien aus geschlossenen Menüs werden markiert oder ausgelassen
- Nach Desktop-Aktionen nennt die Antwort den Titel des aktiven Fensters, oft reicht das statt eines Bildes

## 1.2.0

- Sparmodus für die Steuerung aus dem Claude-Chat: neue Aktionen `page` (open, back, find, click, fill, read, elements, scroll), die Elemente über ihren Text finden und bedienen, ohne Bild
- Kamera-Ausschnitt mit `view` und `zoom`: kleine Bilder statt ganzer Bildschirm, gilt bis zur nächsten Aktion
- Knappe Antworten als Text: keine Tab-Listen und keine leeren Bestätigungen mehr, dafür Titel und Adresse der Seite, Dialoge und Downloads in einer Zeile
- Nach Aktionen wartet die App, bis der Bildschirm ruhig ist
- Kürzere Anleitung unter `/api/remote`, lange Terminal- und Seitentexte werden gekürzt

## 1.1.0

- Fernsteuerung für Claude im Claude-Chat ohne API-Schlüssel: Aktionen über `/api/remote` (Desktop, Browser, Terminal), Bildschirm als Kamerabild unter `/cam/screen.jpg`
- Anleitung für Claude unter `/api/remote`

## 1.0.1

- Live-Bildschirm: X-Server läuft als derselbe Benutzer wie der VNC-Server, damit gemeinsamer Speicher funktioniert
- Desktop-Dienste warten, bis der X-Server wirklich antwortet

## 1.0.0

- Erste Version: Linux-Desktop mit Chromium, Live-Ansicht per Ingress, Chat mit Verlauf
- Computer- und Browser-Werkzeuge von Claude (computer_toolset_20260801, browser_toolset_20260801), Terminal
- Rückfragen mit Push-Nachrichten und Antwort-Knöpfen, Aufgaben per Event, Status-Sensor
- Datei-Upload und Downloads, Kostenanzeige und Limits
