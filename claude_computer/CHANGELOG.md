# Changelog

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
