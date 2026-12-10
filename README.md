# Ibravo-Wächter

Prüft alle 5 Minuten jede Website, die Ibravo betreut (Liste: `seiten.json`), meldet Fehler sofort (GitHub-Issue + Push über ntfy) und repariert bekannte Fehler selbst (`reparaturen.py`). Jeder neue Fehler wird zu einer Lernregel (`LERNREGELN.md`).

Neuer Kunde: beim Live-Gang einen Eintrag in `seiten.json` ergänzen.
Geheimnisse (nur in den GitHub-Einstellungen, nie in Dateien): `NTFY_THEMA`, `IONOS_API_KEY`.
