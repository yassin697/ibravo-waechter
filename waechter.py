"""Ibravo-Wächter: prüft alle Seiten aus seiten.json jede Minute und meldet echte Störungen.

Läuft als GitHub Action. GitHub startet geplante Läufe nur unregelmäßig (oft nur stündlich),
darum bleibt jeder Lauf mehrere Stunden aktiv und prüft in einer Schleife jede Minute.
Am Ende startet jeder Lauf selbst den nächsten (waechter.yml), der Zeitplan ist nur noch das Sicherheitsnetz.

- Je Prüfung: HTTP-Status, erwarteter Text, Ladezeit. Einmal je Lauf: SSL-Zertifikat, DNS (AAAA ohne Freigabe).
- Alarm erst, wenn eine Seite STOERUNG_MINUTEN Prüfungen in Folge gestört ist (keine Fehlalarme bei einzelnen Hängern).
- Entwarnung, wenn sie ENTWARNUNG_PRUEFUNGEN Prüfungen in Folge wieder in Ordnung ist, mit der echten Dauer.
- Jede Messung landet in messwerte/JJJJ-MM-TT.csv (wird alle 30 Minuten ins Repo geschrieben).
- Einmal am Tag (ab 21 Uhr) ein kurzer Abendbericht je Website (online, Tempo, Links der Startseite).
- Meldungen: GitHub-Issue (Label ausfall) und Push über ntfy (Geheimnis NTFY_THEMA).
- Bekannte Fehler: Reparaturen in reparaturen.py (nur mit Freigabe in seiten.json).
"""
import concurrent.futures, csv, datetime, html.parser, json, os, socket, ssl, subprocess, sys, time
import urllib.error, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

HIER = os.path.dirname(os.path.abspath(__file__))
MESS = os.path.join(HIER, 'messwerte')
UA = {'User-Agent': 'Ibravo-Waechter/2 (+https://ibravo-ai.de)'}
BERLIN = ZoneInfo('Europe/Berlin')

LAUFZEIT_MIN = float(os.environ.get('LAUFZEIT_MIN', '0'))   # 0 = nur eine Runde
TAKT_SEK = 60
STOERUNG_MINUTEN = 3          # so viele gestörte Prüfungen in Folge = Alarm
ENTWARNUNG_PRUEFUNGEN = 2     # so viele gute Prüfungen in Folge = Entwarnung
SPEICHERN_ALLE_MIN = 30
BERICHT_AB_STUNDE = 21


def jetzt():
    return datetime.datetime.now(BERLIN)


def uhr(t):
    return t.strftime('%d.%m.%Y %H:%M')


# ---------- Prüfungen ----------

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
    """Eine Prüfung. Gibt (fehlerliste, sekunden) zurück."""
    url = seite['url']
    t0 = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25)
        code, inhalt = r.status, r.read(400000).decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        code, inhalt = e.code, e.read(20000).decode('utf-8', 'replace')
    except Exception as e:
        return ['nicht erreichbar: %s' % (str(e)[:160])], time.time() - t0
    dauer = time.time() - t0
    fehler = []
    if code != seite.get('status', 200):
        fehler.append('Status %s statt %s' % (code, seite.get('status', 200)))
    if seite.get('enthaelt') and seite['enthaelt'] not in inhalt:
        fehler.append('erwarteter Text fehlt: „%s“' % seite['enthaelt'])
    if dauer > seite.get('max_sekunden', 10):
        fehler.append('zu langsam: %.1f s' % dauer)
    return fehler, dauer


def pruefe_einmalig(seite):
    """Zertifikat und DNS: einmal je Lauf. Fehler hier sind dauerhaft, nicht nur ein Hänger."""
    fehler = []
    host = urllib.parse.urlparse(seite['url']).hostname
    try:
        tage = zertifikat_tage(host)
        if tage < seite.get('zertifikat_min_tage', 14):
            fehler.append('SSL-Zertifikat läuft in %d Tagen ab' % tage)
    except Exception:
        pass  # Erreichbarkeit prüft die Minutenprüfung
    if seite.get('ipv6') is False:
        v6 = dns(host, 'AAAA')
        if v6:
            fehler.append('IPv6-Eintrag (AAAA) vorhanden, aber nicht freigegeben: %s' % ', '.join(v6))
    return fehler


# ---------- Meldungen ----------

def melde_ntfy(titel, text, prio='high', tags=None):
    """Push aufs Handy. Gibt True zurück, wenn ntfy die Nachricht angenommen hat (3 Versuche)."""
    thema = os.environ.get('NTFY_THEMA')
    if not thema:
        print('(kein NTFY_THEMA)', titel)
        return False
    if tags is None:
        tags = {'high': 'rotating_light', 'default': 'white_check_mark'}.get(prio, '')
    for versuch in range(3):
        req = urllib.request.Request('https://ntfy.sh/' + thema, data=text.encode('utf-8'),
                                     headers={'Title': titel.encode('utf-8'), 'Priority': prio, 'Tags': tags})
        try:
            urllib.request.urlopen(req, timeout=15)
            return True
        except Exception as e:
            print('ntfy fehlgeschlagen:', type(e).__name__, getattr(e, 'code', ''))
            if versuch < 2:
                time.sleep(5)
    return False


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


# ---------- Messwerte ----------

def messwert(t, name, fehler, dauer):
    os.makedirs(MESS, exist_ok=True)
    datei = os.path.join(MESS, t.strftime('%Y-%m-%d') + '.csv')
    neu = not os.path.exists(datei)
    with open(datei, 'a', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        if neu:
            w.writerow(['zeit', 'seite', 'ergebnis', 'sekunden', 'hinweis'])
        if not fehler:
            erg = 'ok'
        elif all(x.startswith('zu langsam') for x in fehler):
            erg = 'langsam'
        else:
            erg = 'fehler'
        w.writerow([t.strftime('%H:%M:%S'), name, erg, '%.2f' % dauer, '; '.join(fehler)])


def speichern(nachricht):
    """Messwerte ins Repo schreiben (hält den Wächter auch bei GitHub aktiv)."""
    if not os.environ.get('GITHUB_ACTIONS'):
        return
    try:
        subprocess.run(['git', 'add', 'messwerte'], cwd=HIER, check=True)
        if subprocess.run(['git', 'diff', '--cached', '--quiet'], cwd=HIER).returncode == 0:
            return
        subprocess.run(['git', 'commit', '-q', '-m', nachricht], cwd=HIER, check=True)
        for _ in range(3):
            subprocess.run(['git', 'pull', '-q', '--rebase', '-X', 'theirs'], cwd=HIER)
            if subprocess.run(['git', 'push', '-q'], cwd=HIER).returncode == 0:
                return
            time.sleep(5)
    except Exception as e:
        print('Speichern fehlgeschlagen:', e)


# ---------- Abendbericht ----------

class _Links(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if v and ((tag == 'a' and k == 'href') or (tag in ('img', 'script') and k == 'src')):
                self.links.append(v)


def _status(url):
    """HTTP-Status einer Adresse, 0 = nicht erreichbar. Ein zweiter Versuch gegen einzelne Hänger."""
    code = 0
    for versuch in range(2):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                return r.status
        except urllib.error.HTTPError as e:
            code = e.code
        except Exception:
            code = 0
        if versuch == 0:
            time.sleep(2)
    return code


def pruefe_links(url):
    """Alle Links und Bilder der Startseite, nur eigene Domain. Gibt (geprüft, defekte Pfade) zurück, None = nicht prüfbar."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
            inhalt = r.read(2000000).decode('utf-8', 'replace')
    except Exception:
        return None
    p = _Links()
    p.feed(inhalt)
    host = urllib.parse.urlparse(url).hostname
    ziele = []
    for l in p.links:
        try:
            voll = urllib.parse.urldefrag(urllib.parse.urljoin(url, l.strip()))[0]
            u = urllib.parse.urlparse(voll)
        except ValueError:
            continue
        if u.scheme not in ('http', 'https') or u.hostname != host or any(w in voll.lower() for w in ('logout', 'abmelden')):
            continue
        voll = urllib.parse.quote(voll, safe=":/?&=%#+,;@!$'()*~[]")
        if voll not in ziele:
            ziele.append(voll)
    ziele = ziele[:80]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        codes = list(pool.map(_status, ziele))
    # 401/403 = geschützter Bereich, kein toter Link
    defekt = [urllib.parse.urlparse(z).path for z, c in zip(ziele, codes) if c == 0 or (c >= 400 and c not in (401, 403))]
    return len(ziele), defekt


def _laengste_stoerung(zeilen):
    """Meiste gestörte Prüfungen in Folge (entspricht etwa Minuten)."""
    lang = jetzt_lang = 0
    for z in zeilen:
        jetzt_lang = jetzt_lang + 1 if z['ergebnis'] == 'fehler' else 0
        lang = max(lang, jetzt_lang)
    return lang


def _pausen(zeilen):
    """Minuten, in denen der Wächter selbst nicht geprüft hat."""
    m = [int(z['zeit'][:2]) * 60 + int(z['zeit'][3:5]) for z in zeilen]
    return sum(b - a for a, b in zip(m, m[1:]) if b - a > 5)


def baue_bericht(t, seiten, linkpruefung=pruefe_links):
    """Kurzer Abendbericht: je Website zwei Zeilen. Gibt (titel, text) zurück oder None ohne Messwerte."""
    datei = os.path.join(MESS, t.strftime('%Y-%m-%d') + '.csv')
    if not os.path.exists(datei):
        return None
    je = {}
    with open(datei, encoding='utf-8') as f:
        for z in csv.DictReader(f):
            je.setdefault(z['seite'], []).append(z)
    gruppen = {}
    for s in seiten:
        if s['name'] in je:
            gruppen.setdefault(s.get('gruppe', s['name']), []).append(s)
    if not gruppen:
        return None
    bloecke, probleme, pause = [], 0, 0
    for gruppe, teile in gruppen.items():
        haupt = teile[0]
        zs = sorted(float(z['sekunden']) for z in je[haupt['name']])
        median = zs[len(zs) // 2]
        vorschau = haupt.get('status', 200) != 200
        infos, punkt = [], '🟢'
        stoerung = max(_laengste_stoerung(je[s['name']]) for s in teile)
        gestoert = [s['name'] for s in teile if je[s['name']][-1]['ergebnis'] == 'fehler']
        if gestoert:
            punkt = '🔴'
            infos.append('gerade gestört')
        elif stoerung >= STOERUNG_MINUTEN:
            punkt = '🟠'
            infos.append('war ca. %d Min. gestört, läuft wieder' % stoerung)
        else:
            infos.append('Vorschau online' if vorschau else 'Online')
        infos.append('schnell' if median < 1.5 else 'Tempo in Ordnung' if median < 3 else 'langsam (%s s)' % ('%.1f' % median).replace('.', ','))
        if median >= 3 and punkt == '🟢':
            punkt = '🟠'
        if not vorschau and not gestoert:
            erg = linkpruefung(haupt['url'])
            if erg is None:
                infos.append('Links nicht geprüft')
            elif erg[1]:
                infos.append('%d Link%s defekt: %s' % (len(erg[1]), '' if len(erg[1]) == 1 else 's', ', '.join(erg[1][:3])))
                if punkt == '🟢':
                    punkt = '🟠'
            elif erg[0]:
                infos.append('alle Links ok')
        probleme += punkt != '🟢'
        pause = max(pause, _pausen(je[haupt['name']]))
        bloecke.append('%s %s\n%s\n%s' % (punkt, gruppe, urllib.parse.urlparse(haupt['url']).hostname, ' · '.join(infos)))
    if probleme:
        titel = '⚠️ %d von %d Websites prüfen' % (probleme, len(gruppen))
    else:
        titel = '✅ Alles läuft prima'
    fuss = 'Abendbericht %s' % t.strftime('%d.%m.')
    if pause >= 30:
        fuss += ' · Wächter pausierte heute %d Min.' % pause
    return titel, '\n\n'.join(bloecke) + '\n\n' + fuss


def tagesbericht(t, seiten):
    tag = t.strftime('%Y-%m-%d')
    merker = os.path.join(MESS, 'berichte.txt')
    schon = open(merker, encoding='utf-8').read().split() if os.path.exists(merker) else []
    if t.hour < BERICHT_AB_STUNDE or tag in schon:
        return
    bericht = baue_bericht(t, seiten)
    # Erst abhaken, wenn die Nachricht wirklich angenommen wurde – sonst beim nächsten Speichern neu versuchen
    if bericht and melde_ntfy(bericht[0], bericht[1], prio='default', tags=''):
        with open(merker, 'a', encoding='utf-8') as f:
            f.write(tag + '\n')


# ---------- Ablauf ----------

def main():
    seiten = json.load(open(os.path.join(HIER, 'seiten.json'), encoding='utf-8'))['seiten']
    try:
        import reparaturen
    except Exception:
        reparaturen = None

    if os.environ.get('WAECHTER_PROBE') == 'ja':
        ok = melde_ntfy('🔔 Probe-Alarm', 'Der Wächter funktioniert. Zeit: ' + uhr(jetzt()), prio='default', tags='')
        bericht = baue_bericht(jetzt(), seiten)
        if bericht:
            ok = melde_ntfy(bericht[0], bericht[1], prio='default', tags='') and ok
        print('Probe gesendet' if ok else 'Probe fehlgeschlagen')
        if not ok:
            sys.exit(1)
        return

    offen = offene_issues()
    # Zustand je Seite: Folge gestörter/guter Prüfungen und Beginn der Störung
    zustand = {s['name']: {'schlecht': 0, 'gut': 0, 'seit': None, 'fehler': [],
                           'gemeldet': ('Ausfall: ' + s['name']) in offen} for s in seiten}

    # Einmalige Prüfungen (Zertifikat, DNS) – sofort melden, mit Reparaturversuch
    for s in seiten:
        f = pruefe_einmalig(s)
        repariert = reparaturen.versuche(s, f) if (f and reparaturen) else []
        if repariert:
            time.sleep(10)
            f = pruefe_einmalig(s)
        titel = 'Problem: ' + s['name']
        if f and titel not in offen:
            text = '%s (%s)\n%s\nZeit: %s%s' % (s['name'], s['url'], '\n'.join('• ' + x for x in f), uhr(jetzt()),
                                                 ('\nAutomatisch versucht: ' + ', '.join(repariert)) if repariert else '')
            github('POST', 'issues', {'title': titel, 'body': text, 'labels': ['ausfall']})
            melde_ntfy('🟠 ' + titel, text)
        elif not f and titel in offen:
            github('POST', 'issues/%d/comments' % offen[titel], {'body': 'Behoben seit %s.' % uhr(jetzt())})
            github('PATCH', 'issues/%d' % offen[titel], {'state': 'closed'})
            melde_ntfy('✅ Behoben: ' + s['name'], 'Behoben seit %s.' % uhr(jetzt()), prio='default')

    ende = time.time() + LAUFZEIT_MIN * 60
    zuletzt_gespeichert = time.time()
    runde = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(seiten)) as pool:
        while True:
            start = time.time()
            t = jetzt()
            ergebnisse = list(pool.map(pruefe, seiten))
            runde += 1
            for s, (f, dauer) in zip(seiten, ergebnisse):
                name, z = s['name'], zustand[s['name']]
                titel = 'Ausfall: ' + name
                messwert(t, name, f, dauer)
                if f:
                    z['schlecht'] += 1
                    z['gut'] = 0
                    z['seit'] = z['seit'] or t
                    z['fehler'] = f
                    if z['schlecht'] >= STOERUNG_MINUTEN and not z['gemeldet']:
                        text = '%s (%s)\n%s\nGestört seit %s (%d Prüfungen in Folge, je 1 Minute Abstand)' % (
                            name, s['url'], '\n'.join('• ' + x for x in f), z['seit'].strftime('%H:%M'), z['schlecht'])
                        nr = (github('POST', 'issues', {'title': titel, 'body': text, 'labels': ['ausfall']}) or {}).get('number')
                        if nr:
                            offen[titel] = nr
                        melde_ntfy('🔴 ' + titel, text)
                        z['gemeldet'] = True
                else:
                    z['gut'] += 1
                    if z['gut'] >= ENTWARNUNG_PRUEFUNGEN:
                        if z['gemeldet']:
                            dauer_txt = ''
                            if z['seit']:
                                minuten = int((t - z['seit']).total_seconds() // 60)
                                dauer_txt = ' Dauer der Störung: etwa %d Minuten (von %s bis %s).' % (
                                    minuten, z['seit'].strftime('%H:%M'), t.strftime('%H:%M'))
                            text = 'Wieder in Ordnung seit %s.%s' % (uhr(t), dauer_txt)
                            if titel not in offen:
                                offen.update(offene_issues())
                            if titel in offen:
                                github('POST', 'issues/%d/comments' % offen[titel], {'body': text})
                                github('PATCH', 'issues/%d' % offen[titel], {'state': 'closed'})
                                offen.pop(titel, None)
                            melde_ntfy('✅ Wieder da: ' + name, text, prio='default')
                            z['gemeldet'] = False
                        z['schlecht'], z['seit'] = 0, None
            schlecht = [s['name'] for s, (f, _) in zip(seiten, ergebnisse) if f]
            print('%s Runde %d: %s' % (t.strftime('%H:%M:%S'), runde,
                                       'alle ok' if not schlecht else 'gestört: ' + ', '.join(schlecht)), flush=True)

            if time.time() - zuletzt_gespeichert > SPEICHERN_ALLE_MIN * 60:
                tagesbericht(jetzt(), seiten)
                speichern('Messwerte ' + uhr(jetzt()))
                zuletzt_gespeichert = time.time()
            if time.time() + TAKT_SEK > ende:
                break
            time.sleep(max(0, TAKT_SEK - (time.time() - start)))

    tagesbericht(jetzt(), seiten)
    speichern('Messwerte ' + uhr(jetzt()))
    print('Fertig nach %d Runden.' % runde)


if __name__ == '__main__':
    sys.path.insert(0, HIER)
    main()
