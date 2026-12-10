"""Ibravo-Wächter: prüft alle Seiten aus seiten.json und meldet Fehler (und Entwarnung).

Läuft alle 5 Minuten als GitHub Action. Keine fremden Bibliotheken.
- Prüfungen je Seite: HTTP-Status, erwarteter Text, Ladezeit, SSL-Zertifikat (Tage bis Ablauf), DNS (AAAA ohne Freigabe).
- Bei Fehler: zweiter Versuch nach 20 Sekunden (keine Fehlalarme), dann Meldung.
- Meldungen: GitHub-Issue (Mail + GitHub-App) und Push über ntfy (Geheimnis NTFY_THEMA).
- Bekannte Fehler: Reparaturen in reparaturen.py (nur mit Freigabe in seiten.json).
"""
import datetime, json, os, socket, ssl, sys, time, urllib.error, urllib.parse, urllib.request

HIER = os.path.dirname(os.path.abspath(__file__))
UA = {'User-Agent': 'Ibravo-Waechter/1 (+https://ibravo-ai.de)'}


def zertifikat_tage(host):
    ctx = ssl.create_default_context()
    with socket.create_connection((host, 443), timeout=15) as s:
        with ctx.wrap_socket(s, server_hostname=host) as t:
            bis = ssl.cert_time_to_seconds(t.getpeercert()['notAfter'])
    return int((bis - time.time()) // 86400)


def dns(name, typ):
    url = 'https://dns.google/resolve?name=%s&type=%s' % (urllib.parse.quote(name), typ)
    try:
        d = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=10))
        return [a['data'] for a in d.get('Answer', []) if a.get('type') == {'A': 1, 'AAAA': 28}[typ]]
    except Exception:
        return None


def pruefe(seite):
    fehler = []
    url = seite['url']
    host = urllib.parse.urlparse(url).hostname
    t0 = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25)
        code, inhalt = r.status, r.read(400000).decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        code, inhalt = e.code, e.read(20000).decode('utf-8', 'replace')
    except Exception as e:
        return ['nicht erreichbar: %s' % (str(e)[:160])]
    dauer = time.time() - t0
    if code != seite.get('status', 200):
        fehler.append('Status %s statt %s' % (code, seite.get('status', 200)))
    if seite.get('enthaelt') and seite['enthaelt'] not in inhalt:
        fehler.append('erwarteter Text fehlt: „%s“' % seite['enthaelt'])
    if dauer > seite.get('max_sekunden', 10):
        fehler.append('zu langsam: %.1f s' % dauer)
    try:
        tage = zertifikat_tage(host)
        if tage < seite.get('zertifikat_min_tage', 14):
            fehler.append('SSL-Zertifikat läuft in %d Tagen ab' % tage)
    except Exception as e:
        fehler.append('SSL-Fehler: %s' % str(e)[:160])
    if seite.get('ipv6') is False:
        v6 = dns(host, 'AAAA')
        if v6:
            fehler.append('IPv6-Eintrag (AAAA) vorhanden, aber nicht freigegeben: %s' % ', '.join(v6))
    return fehler


def melde_ntfy(titel, text, prio='high'):
    thema = os.environ.get('NTFY_THEMA')
    if not thema:
        return
    req = urllib.request.Request('https://ntfy.sh/' + thema, data=text.encode('utf-8'),
                                 headers={'Title': titel.encode('utf-8'), 'Priority': prio, 'Tags': 'rotating_light' if prio == 'high' else 'white_check_mark'})
    try:
        urllib.request.urlopen(req, timeout=15)
    except Exception as e:
        print('ntfy fehlgeschlagen:', e)


def github(methode, pfad, daten=None):
    token, repo = os.environ.get('GITHUB_TOKEN'), os.environ.get('GITHUB_REPOSITORY')
    if not token or not repo:
        return None
    req = urllib.request.Request('https://api.github.com/repos/%s/%s' % (repo, pfad), method=methode,
                                 data=None if daten is None else json.dumps(daten).encode(),
                                 headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json', **UA})
    try:
        return json.load(urllib.request.urlopen(req, timeout=20))
    except Exception as e:
        print('GitHub-API:', e)
        return None


def offene_issues():
    r = github('GET', 'issues?state=open&labels=ausfall&per_page=100') or []
    return {i['title']: i['number'] for i in r}


def main():
    if os.environ.get('WAECHTER_PROBE') == 'ja':
        melde_ntfy('🔔 Probe-Alarm vom Ibravo-Wächter', 'Wenn du das liest, kommen Meldungen auf dein Handy an. Alles in Ordnung.', prio='high')
        print('Probe-Alarm gesendet' if os.environ.get('NTFY_THEMA') else 'Probe-Alarm: NTFY_THEMA fehlt')
    seiten = json.load(open(os.path.join(HIER, 'seiten.json'), encoding='utf-8'))['seiten']
    jetzt = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=1))).strftime('%d.%m.%Y %H:%M')
    offen = offene_issues()
    try:
        import reparaturen
    except Exception:
        reparaturen = None
    gesamt_fehler = 0
    for s in seiten:
        name = s['name']
        titel = 'Ausfall: ' + name
        f = pruefe(s)
        if f:
            time.sleep(20)
            f = pruefe(s)  # zweiter Versuch gegen Fehlalarme
        repariert = []
        if f and reparaturen:
            repariert = reparaturen.versuche(s, f) or []
            if repariert:
                time.sleep(10)
                f = pruefe(s)
        print(('FEHLER ' if f else 'ok     ') + name + (' – ' + '; '.join(f) if f else ''))
        if f:
            gesamt_fehler += 1
            text = '%s (%s)\n%s\nZeit: %s%s' % (name, s['url'], '\n'.join('• ' + x for x in f), jetzt,
                                                 ('\nAutomatisch versucht: ' + ', '.join(repariert)) if repariert else '')
            if titel not in offen:
                github('POST', 'issues', {'title': titel, 'body': text, 'labels': ['ausfall']})
                melde_ntfy('🔴 ' + titel, text)
        elif titel in offen:
            nr = offen[titel]
            text = 'Wieder in Ordnung seit %s.%s' % (jetzt, (' Automatisch repariert: ' + ', '.join(repariert)) if repariert else '')
            github('POST', 'issues/%d/comments' % nr, {'body': text})
            github('PATCH', 'issues/%d' % nr, {'state': 'closed'})
            melde_ntfy('✅ Wieder da: ' + name, text, prio='default')
    print('Seiten: %d, mit Fehler: %d' % (len(seiten), gesamt_fehler))


if __name__ == '__main__':
    sys.path.insert(0, HIER)
    main()
