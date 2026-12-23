// Robô de cotações: busca numa única consulta ao TradingView a soja CBOT
// (1º vencimento + vencimentos futuros) e o dólar futuro B3, confere os valores
// e grava cotacoes.json. O app lê este arquivo; se ele estiver velho ou faltar
// um vencimento, o app busca direto no TradingView (plano B).
//
// Uso: node scripts/cotacoes.mjs [arquivo]   (padrão: cotacoes.json)
// Grava só se algum preço mudou ou se a última gravação tem mais de 60 min.
import { readFileSync, writeFileSync, existsSync } from 'node:fs';

const ARQ = process.argv[2] || 'cotacoes.json';
const MCODE = 'FGHJKMNQUVXZ';
const ZS_MESES = [0, 2, 4, 6, 7, 8, 10]; // soja CBOT: jan mar mai jul ago set nov
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';

// Faixas de valores plausíveis: fora disso é erro da fonte e mantemos o valor anterior
const FAIXA = { zs: [500, 3000], dol: [3000, 10000] }; // ¢/bu e pontos (R$ x 1000)

function tickers(agora) {
  const out = ['CBOT:ZS1!'];
  const folga = new Date(agora.getTime() - 3 * 864e5); // inclui vencimentos dos últimos dias (fuso/rolagem)
  for (let y = agora.getFullYear(); y <= agora.getFullYear() + 2; y++)
    for (let m = 0; m < 12; m++) {
      if (new Date(y, m, 14) < folga) continue;
      if (ZS_MESES.includes(m)) out.push('CBOT:ZS' + MCODE[m] + y);
      if (new Date(y, m, 1) <= new Date(agora.getFullYear(), agora.getMonth() + 21, 1)) out.push('BMFBOVESPA:DOL' + MCODE[m] + y);
    }
  return out;
}

const valido = (tk, p) => {
  const [min, max] = tk.includes(':ZS') ? FAIXA.zs : FAIXA.dol;
  return typeof p === 'number' && isFinite(p) && p >= min && p <= max;
};

async function buscar(tks) {
  const r = await fetch('https://scanner.tradingview.com/futures/scan', {
    method: 'POST',
    headers: { 'User-Agent': UA, 'Content-Type': 'application/json' },
    body: JSON.stringify({ symbols: { tickers: tks }, columns: ['close', 'description', 'update_time'] }),
    signal: AbortSignal.timeout(30000),
  });
  if (!r.ok) throw new Error('TradingView HTTP ' + r.status);
  const j = await r.json();
  const out = {};
  for (const x of j.data || []) out[x.s] = { p: x.d[0], d: x.d[1], t: x.d[2] ?? null };
  return out;
}

async function main() {
  const agora = new Date();
  const ant = existsSync(ARQ) ? JSON.parse(readFileSync(ARQ, 'utf8')) : { q: {} };
  const tks = tickers(agora);
  const novos = await buscar(tks);

  const q = {};
  let mudou = false, ok = 0, mantidos = 0;
  for (const tk of tks) {
    const n = novos[tk];
    if (n && valido(tk, n.p)) {
      q[tk] = n;
      ok++;
      const a = ant.q?.[tk];
      if (!a || a.p !== n.p || a.t !== n.t) mudou = true;
    } else if (ant.q?.[tk]) {
      q[tk] = ant.q[tk]; // fonte falhou ou valor absurdo: mantém o anterior
      mantidos++;
      if (n) console.warn('Valor fora da faixa ignorado:', tk, n.p);
    }
  }
  if (!ok) throw new Error('nenhuma cotação válida recebida; arquivo mantido');
  if (!q['CBOT:ZS1!']) throw new Error('sem CBOT 1º vencimento; arquivo mantido');

  const idade = ant.atualizado_em ? agora - new Date(ant.atualizado_em) : Infinity;
  console.log(`${ok} cotações válidas, ${mantidos} mantidas do arquivo anterior, ${tks.length} pedidas`);
  if (!mudou && idade < 60 * 60e3) return console.log('Sem mudança; arquivo não regravado.');

  writeFileSync(ARQ, JSON.stringify({ atualizado_em: agora.toISOString(), fonte: 'TradingView', q }, null, 1) + '\n');
  console.log('Gravado ' + ARQ);
}

main().catch((e) => {
  console.error(e.message);
  process.exit(1);
});
