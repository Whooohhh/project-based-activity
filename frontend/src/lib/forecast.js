import { pct3, ru, sgn } from './format.js';

const pp = v => Math.abs(v).toFixed(3).replace('.', ',');

export function forecastInsights({ fcYears, lastYear, kFact, norm, baseK, scenK, hasScenario }) {
  const out = [];
  const n = fcYears.length, last = fcYears[n - 1];
  const range = n > 1 ? `${fcYears[0]}–${last} гг.` : `${fcYears[0]} г.`;
  if (norm != null) {

    const gaps = scenK.map(k => (k - norm) * 100);
    const below = gaps.map(g => g < 0);
    const nb = below.filter(Boolean).length;
    if (nb === n) out.push({ t: 'bad', s: `Прогноз ниже норматива во все годы ${range}` });
    else if (nb === 0) out.push({ t: 'good', s: `Прогноз выше норматива во все годы ${range}` });
    else if (!below[0]) out.push({ t: 'bad', s: `Норматив перестанет выполняться с ${fcYears[below.indexOf(true)]} г.` });
    else out.push({ t: 'warn', s: `Норматив начнёт выполняться с ${fcYears[below.indexOf(false)]} г.` });
    if (nb) {
      const w = gaps.indexOf(Math.min(...gaps));
      out.push({ t: '', s: `Сильнее всего отставание в ${fcYears[w]} г.: ${pp(gaps[w])} п.п. ниже норматива` });
    } else {
      const w = gaps.indexOf(Math.min(...gaps));
      out.push({ t: '', s: `Минимальный запас — в ${fcYears[w]} г.: ${pp(gaps[w])} п.п. выше норматива` });
    }
  }
  if (kFact != null) {
    const d = (scenK[n - 1] - kFact) * 100;
    out.push({ t: '', s: Math.abs(d) < 0.005 ? `Кг к ${last} г. почти не изменится относительно ${lastYear} г.` : `Кг к ${last} г. ${d > 0 ? 'вырастет' : 'снизится'} на ${pp(d)} п.п. относительно ${lastYear} г.` });
  }
  if (hasScenario) {
    const d = (scenK[n - 1] - baseK[n - 1]) * 100;
    let s = Math.abs(d) < 0.005 ? 'Ваш сценарий по ТЕ почти не влияет на прогноз Кг' : `Ваш сценарий по ТЕ меняет Кг к ${last} г. на ${d > 0 ? '+' : '−'}${pp(d)} п.п.`;
    if (norm != null) {
      const cb = baseK.filter(k => k < norm).length, cs = scenK.filter(k => k < norm).length;
      s += cb === cs ? '; число лет ниже норматива то же' : `; лет ниже норматива: ${cb} → ${cs}`;
    }
    out.push({ t: '', s });
  }
  return out;
}

export function historyInsights(meta, hist) {
  const out = [];
  const yrs = hist.years.filter(y => y >= 2023);
  const idx = yrs.map(y => hist.years.indexOf(y));
  const objs = meta.objects.filter(o => o.K_norm != null);
  const kOf = o => idx.map(i => hist.objects[String(o.id)].K[i]);
  const failedAll = objs.filter(o => kOf(o).every(k => k != null && k < o.K_norm));
  const failedNow = objs.filter(o => o.K != null && o.K < o.K_norm);
  out.push({ t: failedNow.length ? 'warn' : 'good', s: `В ${yrs[yrs.length - 1]} г. норматив не выполнялся у ${failedNow.length} из ${objs.length} объектов` });
  out.push({ t: failedAll.length ? 'bad' : 'good', s: `У ${failedAll.length} объектов норматив не выполнялся ни в одном из лет ${yrs[0]}–${yrs[yrs.length - 1]}` });
  const byDir = {};
  failedNow.forEach(o => { byDir[o.directorate_name] = (byDir[o.directorate_name] || 0) + 1; });
  const top = Object.entries(byDir).sort((a, b) => b[1] - a[1])[0];
  if (top) out.push({ t: '', s: `Больше всего объектов ниже норматива в дирекции «${top[0]}»: ${top[1]}` });
  const net = hist.groups.net;
  const k0 = net.K[idx[0]], k1 = net.K[idx[idx.length - 1]];
  out.push({ t: '', s: `Кг сети за ${yrs[0]}–${yrs[yrs.length - 1]} гг.: ${pct3(k0)} % → ${pct3(k1)} % (${sgn((k1 - k0) * 100)} п.п.)` });
  const t0 = net.TE[idx[0]], t1 = net.TE[idx[idx.length - 1]];
  if (t0 > 0) out.push({ t: '', s: `Количество ТЕ в сети: ${ru(t0, 0)} → ${ru(t1, 0)} (${sgn((t1 / t0 - 1) * 100, 1)} %)` });
  return out;
}

export function trimAxis(values, padShare = 0.1) {
  const v = values.filter(x => x != null && Number.isFinite(x));
  if (!v.length) return {};
  const lo = Math.min(...v), hi = Math.max(...v), span = Math.max(hi - lo, 0.02);
  const r = x => Math.round(x * 100) / 100;
  return { min: r(lo - span * padShare), max: Math.min(100, r(hi + span * padShare)) };
}
