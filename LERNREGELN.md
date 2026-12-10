# Lernregeln des Wächters

Jeder Fehler, der einmal passiert, wird hier festgehalten und – wenn möglich – zu einer automatischen Reparatur.

| Datum | Fehler | Ursache | Reparatur (automatisch?) | Vorbeugung beim Live-Gang |
|---|---|---|---|---|
| 09.12.2026 | ibravo-ai.de und koffeyberlin.com über IPv6 nicht erreichbar (SSL-Fehler) | IPv6-Zugang von IONOS (2001:8d8:100f:f000::200) liefert kein gültiges HTTPS | Ja: AAAA-Eintrag über die IONOS-DNS-API löschen (`reparaturen.ipv6_eintrag_entfernen`) | AAAA erst setzen, wenn HTTPS über IPv6 geprüft ist; in seiten.json `"ipv6": false` |
