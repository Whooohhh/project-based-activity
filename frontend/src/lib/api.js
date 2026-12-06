async function req(url, opt) {
  const r = await fetch(url, opt);
  let j = null;
  try { j = await r.json(); } catch (e) {  }
  if (!r.ok) throw new Error((j && j.error) || `Ошибка сервера ${r.status}`);
  return j;
}

const post = (url, body) => req(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

export const api = {
  db: () => req('/data/db.json'),
  meta: () => req('/api/meta'),
  history: () => req('/api/history'),
  validationDetail: () => req('/api/validation/detail'),
  forecast: body => post('/api/forecast', body),

  parseTePlan: file => { const fd = new FormData(); fd.append('file', file); return req('/api/te-plan/parse', { method: 'POST', body: fd }); },
};

export const TEMPLATE_URL = '/api/te-plan/template';
