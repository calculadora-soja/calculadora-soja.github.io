# Preenche o historico.json com até 12 meses para trás. Rodar UMA vez pelo GitHub (Actions → "Preencher histórico" → Run workflow).
# 1) CBOT (Yahoo ZS=F) e dólar PTAX (Banco Central): séries diárias de 1 ano, fontes estáveis.
# 2) Balcão Deral por núcleo e prêmio Paranaguá: tentativa automática no histórico público do RuralNews
#    (republica Deral/CMA). Se a página mudar, o script só registra no log e segue.
# 3) Importação manual opcional: dados/importar.csv  →  data;tipo;nome;valor
#       2026-03-10;balcao;Londrina;118,50
#       2026-03-10;premio;;-45
#       2026-03-10;frete;Londrina-PR-FOB;210
# Nada que já exista no histórico é apagado: o backfill só completa campos vazios.
import csv, json, os, re, sys, urllib.request, datetime as dt

UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36',
      'Accept-Language': 'pt-BR,pt;q=0.9'}
ARQ = 'historico.json'
NUCLEOS = ['apucarana', 'campo mourão', 'cascavel', 'cianorte', 'cornélio procópio', 'curitiba', 'dois vizinhos',
           'francisco beltrão', 'guarapuava', 'irati', 'ivaiporã', 'jacarezinho', 'laranjeiras do sul', 'londrina',
           'maringá', 'paranavaí', 'pato branco', 'pitanga', 'ponta grossa', 'toledo', 'umuarama', 'união da vitória']


def baixar(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read().decode('utf-8', 'replace')


def sem_acento(t):
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFD', t.lower()) if unicodedata.category(c) != 'Mn').strip()


def num(v):
    v = re.sub(r'[^\d,.\-+]', '', v)
    if ',' in v: v = v.replace('.', '').replace(',', '.')
    return float(v)


def dia(h, d):
    for x in h['serie']:
        if x['d'] == d: return x
    x = {'d': d}; h['serie'].append(x); return x


def cbot(h, ini):
    j = json.loads(baixar('https://query1.finance.yahoo.com/v8/finance/chart/ZS=F?range=1y&interval=1d'))
    r = j['chart']['result'][0]; n = 0
    for t, c in zip(r['timestamp'], r['indicators']['quote'][0]['close']):
        if not c: continue
        d = dt.datetime.fromtimestamp(t, dt.timezone.utc).date().isoformat()
        if d >= ini:
            x = dia(h, d); x.setdefault('cbot', round(float(c), 2)); n += 1
    print('cbot: %d dias' % n)


def ptax(h, ini):
    a = dt.date.fromisoformat(ini).strftime('%d/%m/%Y'); b = dt.date.today().strftime('%d/%m/%Y')
    j = json.loads(baixar('https://api.bcb.gov.br/dados/serie/bcdata.sgs.1/dados?formato=json&dataInicial=%s&dataFinal=%s' % (a, b)))
    for r in j:
        d = dt.datetime.strptime(r['data'], '%d/%m/%Y').date().isoformat()
        x = dia(h, d); x.setdefault('fx', round(float(r['valor']), 4))
    print('ptax: %d dias' % len(j))


def ruralnews(h, ini):
    """Lê as tabelas de histórico (data · praça · valor) das páginas cotacoes-historico.php?sub=N."""
    achou_b = achou_p = 0
    for sub in (8, 188, 2, 3, 175, 168, 173, 172):
        for pg in range(1, 80):
            url = 'https://ruralnews.agr.br/cotacoes-historico.php?sub=%d&pagina=%d' % (sub, pg)
            try: s = baixar(url)
            except Exception as e: print('ruralnews', sub, pg, 'falhou:', e); break
            premio_pag = bool(re.search(r'Pr[êe]mio\s+Soja\s+Paranagu', s, re.I))
            linhas = re.findall(r'<tr[^>]*>(.*?)</tr>', s, re.S)
            novos = 0
            for row in linhas:
                cel = [re.sub(r'<[^>]+>|&nbsp;', ' ', c).strip() for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', row, re.S)]
                if len(cel) < 2: continue
                m = re.search(r'(\d{2})[/-](\d{2})[/-](\d{4})', ' '.join(cel))
                if not m: continue
                d = '%s-%s-%s' % (m.group(3), m.group(2), m.group(1))
                if d < ini: continue
                txt = sem_acento(' '.join(cel))
                vals = []
                for c in cel:
                    if re.fullmatch(r'[+\-]?\d{1,3}(\.\d{3})*,\d{1,2}|[+\-]?\d+,\d{1,2}', c.replace(' ', '')):
                        vals.append(num(c))
                if not vals: continue
                if '(deral)' in txt:
                    nome = next((n for n in NUCLEOS if sem_acento(n) in txt), None)
                    if nome and 50 < vals[-1] < 400:
                        x = dia(h, d); x.setdefault('balcao', {}).setdefault(nome, vals[-1]); achou_b += 1; novos += 1
                elif premio_pag:
                    v = vals[0] if abs(vals[0]) < 10 else vals[0] / 100  # US$/bu → ¢/bu abaixo
                    x = dia(h, d)
                    if 'premio' not in x: x['premio'] = round(v * 100, 1); achou_p += 1; novos += 1
            if not novos: break
    print('ruralnews: %d valores de balcão, %d de prêmio' % (achou_b, achou_p))


def importar(h):
    p = 'dados/importar.csv'
    if not os.path.exists(p): return
    n = 0
    for r in csv.reader(open(p, encoding='utf-8'), delimiter=';'):
        if len(r) < 4 or not re.match(r'\d{4}-\d{2}-\d{2}', r[0]): continue
        d, tipo, nome, val = r[0], r[1].strip().lower(), r[2].strip(), num(r[3]); x = dia(h, d)
        if tipo == 'balcao': x.setdefault('balcao', {})[nome.lower()] = val
        elif tipo == 'premio': x['premio'] = val
        elif tipo == 'frete': x.setdefault('fretes', {})[nome] = val
        elif tipo in ('cbot', 'fx'): x[tipo] = val
        n += 1
    print('importar.csv: %d linhas' % n)


def main():
    h = json.load(open(ARQ, encoding='utf-8')) if os.path.exists(ARQ) else {'serie': []}
    ini = (dt.date.today() - dt.timedelta(days=372)).isoformat()
    for fn in (cbot, ptax, ruralnews):
        try: fn(h, ini)
        except Exception as e: print(fn.__name__, 'falhou:', e)
    importar(h)
    # dias sem prêmio/frete herdam o último valor conhecido (prêmio e frete mudam devagar)
    h['serie'] = sorted([x for x in h['serie'] if dt.date.fromisoformat(x['d']).weekday() < 5], key=lambda x: x['d'])
    ult = {}
    for x in h['serie']:
        for k in ('premio', 'fretes'):
            if k in x: ult[k] = x[k]
            elif k in ult: x[k] = ult[k]; x.setdefault('herdado', []).append(k)
    h['serie'] = h['serie'][-400:]
    h['atualizado_em'] = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
    json.dump(h, open(ARQ, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    com = [x for x in h['serie'] if x.get('balcao') and all(k in x for k in ('cbot', 'fx', 'premio'))]
    print('dias completos para o gráfico: %d (de %d)' % (len(com), len(h['serie'])))


if __name__ == '__main__':
    main()
