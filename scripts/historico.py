# Acrescenta o dia de hoje ao historico.json (balcão Deral por núcleo + insumos do "limpo e seco").
# Roda depois do premio.py, no mesmo workflow. Cada dia guarda:
#   cbot  = 1º vencimento CBOT (centavos US$/bu)      fonte: Yahoo Finance (ZS=F)
#   fx    = dólar PTAX venda (R$/US$)                 fonte: Banco Central (SGS 1)
#   premio= prêmio Paranaguá do mês corrente (¢/bu)   fonte: premio.json (FAEP/CMA)
#   fretes= frete CMA por praça até Paranaguá (R$/t)  fonte: premio.json
#   balcao= preço Deral por núcleo regional (R$/sc)   fonte: premio.json
# O app calcula, para cada dia: limpo e seco = ((cbot+premio)/100*36,7437 - FOB)*fx - frete, por saca.
import json, os, sys, urllib.request, datetime as dt

UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'}
ARQ = 'historico.json'
MAX_DIAS = 400


def get_json(url):
    return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40).read().decode('utf-8'))


def cbot_ultimo():
    j = get_json('https://query1.finance.yahoo.com/v8/finance/chart/ZS=F?range=5d&interval=1d')
    r = j['chart']['result'][0]
    closes = [c for c in r['indicators']['quote'][0]['close'] if c]
    return round(float(closes[-1]), 2)  # ZS=F já vem em centavos de US$/bu


def ptax_ultimo():
    j = get_json('https://api.bcb.gov.br/dados/serie/bcdata.sgs.1/dados/ultimos/1?formato=json')
    return round(float(j[-1]['valor'].replace(',', '.')), 4)


def premio_mes(p, hoje):
    meses = p.get('meses') or {}
    if not meses: return None
    k = '%d-%02d' % (hoje.year, hoje.month)
    if k in meses: return meses[k]
    ks = sorted(meses)
    fut = [x for x in ks if x >= k]
    return meses[fut[0] if fut else ks[-1]]


def main():
    hoje = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)).date()
    if hoje.weekday() >= 5:
        print('fim de semana, nada a gravar'); return
    p = json.load(open('premio.json', encoding='utf-8'))
    dia = {'d': hoje.isoformat()}
    try: dia['cbot'] = cbot_ultimo()
    except Exception as e: print('cbot falhou:', e)
    try: dia['fx'] = ptax_ultimo()
    except Exception as e: print('ptax falhou:', e)
    pm = premio_mes(p, hoje)
    if pm is not None: dia['premio'] = pm
    if p.get('fretes'):
        dia['fretes'] = {k: v['valor'] for k, v in p['fretes'].items() if v.get('valor')}
    if p.get('deral'):
        dia['balcao'] = {k.lower(): v['valor'] for k, v in p['deral'].items() if v.get('valor')}
    h = json.load(open(ARQ, encoding='utf-8')) if os.path.exists(ARQ) else {'serie': []}
    serie = [x for x in h.get('serie', []) if x.get('d') != dia['d']]
    serie.append(dia)
    serie.sort(key=lambda x: x['d'])
    h['serie'] = serie[-MAX_DIAS:]
    h['unidades'] = {'cbot': 'centavos US$/bu', 'premio': 'centavos US$/bu', 'fx': 'R$/US$ (PTAX venda)',
                     'fretes': 'R$/t até Paranaguá (CMA)', 'balcao': 'R$/sc 60 kg (Deral)'}
    h['fontes'] = 'CBOT: Yahoo Finance (ZS=F) · Dólar: Banco Central (PTAX) · Prêmio e frete: FAEP/CMA · Balcão: Deral/Seab-PR'
    h['atualizado_em'] = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
    json.dump(h, open(ARQ, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('gravado', json.dumps(dia, ensure_ascii=False))


if __name__ == '__main__':
    try: main()
    except Exception as e:
        print('historico falhou:', e); sys.exit(0)  # nunca derruba o workflow do prêmio
