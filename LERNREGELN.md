# Lernregeln des Wächters

Jeder Fehler, der einmal passiert, wird hier festgehalten und – wenn möglich – zu einer automatischen Reparatur.

| Datum | Fehler | Ursache | Reparatur (automatisch?) | Vorbeugung beim Live-Gang |
|---|---|---|---|---|
| 09.12.2026 | ibravo-ai.de und koffeyberlin.com über IPv6 nicht erreichbar (SSL-Fehler) | IPv6-Zugang von IONOS (2001:8d8:100f:f000::200) liefert kein gültiges HTTPS | Ja: AAAA-Eintrag über die IONOS-DNS-API löschen (`reparaturen.ipv6_eintrag_entfernen`) | AAAA erst setzen, wenn HTTPS über IPv6 geprüft ist; in seiten.json `"ipv6": false` |
| 13.12.2026 | Alle paar Stunden „Ausfall“-Meldungen, „Wieder da“ erst ca. 1 Std. später | 1) IONOS-Webspace (217.160.0.183) hängt zeitweise 6–25+ s, auch bei der reinen 401-Antwort → Server/Plattform, nicht unsere Dateien. 2) GitHub startet geplante Läufe nur alle 52–131 Min. statt alle 5 Min. → Dauer der Störung unbekannt | Nein. Wächter umgebaut: jeder Lauf prüft bis zu 5 Std. jede Minute; Alarm erst nach 3 gestörten Minuten in Folge, Entwarnung mit echter Dauer; Messwerte in `messwerte/`, Tagesbericht ab 21 Uhr | Bestellsysteme und wichtige Kundenseiten nicht auf geteiltem Webspace betreiben |
| 01.01.2027 | Wächter prüfte täglich stundenlang nicht (z. B. 01.01. 10:35–13:22) | GitHub startet geplante Läufe zu spät, kein Lauf wartete beim Ende des alten | Ja: Jeder Lauf startet am Ende selbst den nächsten | Pausen ab 30 Min. stehen im Abendbericht |
