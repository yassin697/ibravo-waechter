# Ibravo-Wächter

Prüft jede Minute jede Website, die Ibravo betreut (Liste: `seiten.json`), meldet Fehler sofort (GitHub-Issue + Push über ntfy) und repariert bekannte Fehler selbst (`reparaturen.py`). Jeder neue Fehler wird zu einer Lernregel (`LERNREGELN.md`).

Neuer Kunde: beim Live-Gang einen Eintrag in `seiten.json` ergänzen.
Geheimnisse (nur in den GitHub-Einstellungen, nie in Dateien): `NTFY_THEMA`, `IONOS_API_KEY`.

So läuft er: GitHub startet geplante Läufe nur unregelmäßig. Darum bleibt jeder Lauf bis zu 5 Stunden aktiv und prüft in einer Schleife jede Minute; der nächste Lauf wartet und übernimmt. Alarm erst, wenn eine Seite 3 Minuten in Folge gestört ist. Alle Messungen stehen in `messwerte/JJJJ-MM-TT.csv`, ab 21 Uhr kommt ein leiser Tagesbericht aufs Handy.
