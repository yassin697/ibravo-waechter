# Ibravo-Wächter

Prüft jede Minute jede Website, die Ibravo betreut (Liste: `seiten.json`), meldet Fehler sofort (GitHub-Issue + Push über ntfy) und repariert bekannte Fehler selbst (`reparaturen.py`). Jeder neue Fehler wird zu einer Lernregel (`LERNREGELN.md`).

Neuer Kunde: beim Live-Gang einen Eintrag in `seiten.json` ergänzen.
Geheimnisse (nur in den GitHub-Einstellungen, nie in Dateien): `NTFY_THEMA`, `IONOS_API_KEY`.

So läuft er: Jeder Lauf bleibt bis zu 5 Stunden aktiv, prüft jede Minute und startet am Ende selbst den nächsten (`.github/workflows/waechter.yml`). Der Zeitplan von GitHub ist nur das Sicherheitsnetz. Alarm erst, wenn eine Seite 3 Minuten in Folge gestört ist. Alle Messungen stehen in `messwerte/JJJJ-MM-TT.csv`.

Abendbericht (ab 21 Uhr, aufs Handy): je Website drei kurze Zeilen mit online, Tempo und Links der Startseite. Seiten mit gleichem `gruppe` in `seiten.json` werden zusammengefasst; die erste Seite der Gruppe ist die Hauptadresse. Bei Seiten mit Passwort (Status 401) werden keine Links geprüft.

Probe: Actions › Wächter › Run workflow › `probe` = `ja` schickt Probe-Alarm und Probe-Bericht.
