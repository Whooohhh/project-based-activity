export const ru = (v, d = 0) => v == null || Number.isNaN(v) ? '—' : Number(v).toLocaleString('ru', { maximumFractionDigits: d, minimumFractionDigits: d });

export const pct3 = k => k == null ? '—' : (k * 100).toLocaleString('ru', { minimumFractionDigits: 3, maximumFractionDigits: 3 });

export const sgn = (v, d = 3) => v == null ? '—' : (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toLocaleString('ru', { minimumFractionDigits: d, maximumFractionDigits: d });
