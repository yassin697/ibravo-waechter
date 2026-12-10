"""Bekannte Fehler, die der Wächter selbst repariert. Jede Reparatur nur, wenn die Seite sie in seiten.json erlaubt.

Neue Fehlerart = neue Funktion hier + Eintrag in LERNREGELN.md (gemeinsam mit Claude, nach Yassins OK).
"""
import json, os, urllib.parse, urllib.request

IONOS = 'https://api.hosting.ionos.com/dns/v1'


def _ionos(methode, pfad):
    key = os.environ.get('IONOS_API_KEY')
    if not key:
        raise RuntimeError('kein IONOS-Schlüssel')
    req = urllib.request.Request(IONOS + pfad, method=methode, headers={'X-API-Key': key, 'Accept': 'application/json'})
    r = urllib.request.urlopen(req, timeout=20)
    roh = r.read()
    return json.loads(roh) if roh else None


def ipv6_eintrag_entfernen(host):
    """Reparatur 1 (Vorfall 09.12.2026): Unfreigegebenen AAAA-Eintrag löschen, IPv4 bleibt."""
    zonen = _ionos('GET', '/zones')
    zone = max((z for z in zonen if host == z['name'] or host.endswith('.' + z['name'])), key=lambda z: len(z['name']), default=None)
    if not zone:
        return False
    daten = _ionos('GET', '/zones/%s?recordType=AAAA' % zone['id'])
    weg = 0
    for r in daten.get('records', []):
        if r.get('type') == 'AAAA' and r.get('name') == host:
            _ionos('DELETE', '/zones/%s/records/%s' % (zone['id'], r['id']))
            weg += 1
    return weg > 0


def versuche(seite, fehler):
    getan = []
    host = urllib.parse.urlparse(seite['url']).hostname
    for f in fehler:
        if f.startswith('IPv6-Eintrag') and seite.get('reparatur_ipv6'):
            try:
                if ipv6_eintrag_entfernen(host):
                    getan.append('IPv6-Eintrag von %s gelöscht' % host)
            except Exception as e:
                getan.append('IPv6-Reparatur fehlgeschlagen (%s)' % str(e)[:80])
    return getan
