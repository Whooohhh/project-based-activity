<script setup>

import { reactive, ref, computed, watch, nextTick, onMounted, onBeforeUnmount } from 'vue';
import { api } from '../lib/api.js';
import ChartCanvas from '../components/ChartCanvas.vue';
import { ru, pct3, sgn } from '../lib/format.js';
import { forecastInsights } from '../lib/forecast.js';
import TePlanUpload from '../components/TePlanUpload.vue';
import { useData, tePlanBody } from '../composables/useData.js';

const PRESETS = [[0, 'Базовые значения'], [5, '+5 %'], [10, '+10 %'], [-5, '−5 %'], [-10, '−10 %']];

const FC = '#e21a1a', FACT = '#6b7785', NORM = '#1e7b3a', BASE = '#1f4e8c';

const { meta, hist, db, tePlan, setTePlan } = useData();
const M = meta.value, H = hist.value, DB = db.value;

const st = reactive({ scope: { type: 'network', key: null }, horizon: 3, tePct: [0, 0, 0, 0, 0], preset: 0, open: false, q: '', more: false, details: false, dialog: false });

const res = ref(null), loading = ref(false), error = ref('');
const comboEl = ref(null);

let seq = 0, timer = null;

const dirs = M.groups.filter(g => g.type === 'directorate');

const foundDirs = computed(() => dirs.filter(d => d.name.toLowerCase().includes(st.q.toLowerCase())));
const foundObjs = computed(() => { const q = st.q.toLowerCase(); return M.objects.filter(o => (o.name + ' ' + o.directorate_name).toLowerCase().includes(q)); });
const showNet = computed(() => 'вся сеть'.includes(st.q.toLowerCase()));

const scopeName = computed(() => {
  if (st.scope.type === 'network') return 'Вся сеть';
  if (st.scope.type === 'directorate') return (dirs.find(g => g.scope_key === st.scope.key) || {}).name || '';
  const o = M.objects.find(x => x.id === st.scope.key); return o ? o.name : '';
});

const scopeKey = computed(() => st.scope.type === 'network' ? 'net' : st.scope.type === 'directorate' ? 'dir:' + st.scope.key : String(st.scope.key));

const isOn = (type, key) => st.scope.type === type && st.scope.key === key;

const pick = (type, key) => { st.scope = { type, key }; st.open = false; st.q = ''; st.more = false; };

const onDocClick = e => { if (comboEl.value && !comboEl.value.contains(e.target)) st.open = false; };
const onKey = e => { if (e.key === 'Escape') { st.dialog = false; st.open = false; } };

const nYears = H.years.length, lastObs = M.last_observed_year;
const histSeries = computed(() => scopeKey.value === 'net' || scopeKey.value.startsWith('dir:') ? H.groups[scopeKey.value] : H.objects[scopeKey.value]);
const te0 = computed(() => (histSeries.value && histSeries.value.TE[nYears - 1]) || 0);

const norm = computed(() => {
  if (st.scope.type === 'object') return (M.objects.find(o => o.id === st.scope.key) || {}).K_norm ?? null;
  const dir = dirs.find(g => g.scope_key === st.scope.key);
  const key = st.scope.type === 'network' ? 'n' : (DB.E.find(e => e.l === 1 && dir && e.d === dir.division_id) || {}).k;
  const v = key && DB.N[key] && DB.N[key]['0'] && DB.N[key]['0'][2025] && DB.N[key]['0'][2025]['7'];
  return v ? v[2] : null;
});

const nInputs = computed(() => st.horizon);

const baseTe = computed(() => cur.value ? cur.value.base.TE : []);

const teRows = computed(() => Array.from({ length: nInputs.value }, (_, i) => {
  const b = baseTe.value[i];
  return { i, year: lastObs + 1 + i, base: b, te: b == null ? null : b * (1 + st.tePct[i] / 100) };
}));

const setAbs = (i, v) => {
  const x = parseFloat(String(v).replace(/\s/g, '').replace(',', '.')), b = baseTe.value[i];
  if (Number.isFinite(x) && b > 0) { st.tePct[i] = Math.round(Math.max(-90, Math.min(500, (x / b - 1) * 100)) * 1000) / 1000; st.preset = null; }
};

const applyPreset = g => { st.preset = g; for (let i = 0; i < st.tePct.length; i++) st.tePct[i] = g; };

const resetTo = ref([0, 0, 0, 0, 0]), fromSettings = ref(false);
const presetOf = a => a.every(v => v === a[0]) ? a[0] : null;
const resetScenario = () => { for (let i = 0; i < st.tePct.length; i++) st.tePct[i] = resetTo.value[i] || 0; st.preset = presetOf(st.tePct); };

const canReset = computed(() => st.tePct.some((v, i) => Math.abs(v - (resetTo.value[i] || 0)) > 1e-9));

const hasScenario = computed(() => st.tePct.slice(0, nInputs.value).some(v => Math.abs(v) > 1e-9));

const onBaseChanged = () => { resetTo.value = [0, 0, 0, 0, 0]; fromSettings.value = false; resetScenario(); clearTimeout(timer); run(); };

const SAVE_FORMAT = 'css-forecast-state', SAVE_VERSION = 1;
const stateMsg = ref(null);
const pad = n => String(n).padStart(2, '0');

function saveState() {
  const d = new Date();
  const data = {
    format: SAVE_FORMAT, version: SAVE_VERSION, saved_at: d.toISOString(),
    scope: { type: st.scope.type, key: st.scope.key }, scope_name: scopeName.value,
    horizon: st.horizon, te_pct: st.tePct.slice(), preset: st.preset,
    te_plan: tePlan.value || null,
  };
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `prognoz_${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}_${pad(d.getHours())}${pad(d.getMinutes())}.json`;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  stateMsg.value = { ok: true, text: 'Файл сохранён. Чтобы вернуть эти настройки, загрузите его в поле «Базовые значения ТЕ».' };
}

async function loadState(file) {
  if (!file) return;
  try {
    let d;
    try { d = JSON.parse(await file.text()); } catch (e) { throw new Error('Файл не читается: это не JSON.'); }
    if (!d || d.format !== SAVE_FORMAT) throw new Error('Это не файл, сохранённый на вкладке «Прогноз».');

    const sc = d.scope || {}, notes = [];
    let scope = { type: 'network', key: null };
    if (sc.type === 'directorate' && dirs.some(g => g.scope_key === sc.key)) scope = { type: 'directorate', key: sc.key };
    else if (sc.type === 'object' && M.objects.some(o => o.id === sc.key)) scope = { type: 'object', key: sc.key };
    else if (sc.type !== 'network') notes.push('область из файла не найдена, выбрана вся сеть');
    const horizon = [3, 4, 5].includes(d.horizon) ? d.horizon : 3;
    const pct = Array.isArray(d.te_pct) ? d.te_pct.slice(0, 5).map(v => Number.isFinite(+v) ? +v : 0) : [];
    while (pct.length < 5) pct.push(0);
    const plan = d.te_plan && d.te_plan.values ? d.te_plan : null;

    st.scope = scope; st.horizon = horizon; st.tePct = pct; st.preset = presetOf(pct);
    resetTo.value = pct.slice(); fromSettings.value = pct.some(v => Math.abs(v) > 1e-9);
    st.open = false; st.q = ''; st.more = false;
    setTePlan(plan);
    await nextTick();
    clearTimeout(timer); run();
    stateMsg.value = { ok: true, text: 'Настройки загружены' + (notes.length ? ' (' + notes.join('; ') + ')' : '') + '.' };
  } catch (e) {
    stateMsg.value = { ok: false, text: e.message };
  }
}

async function run() {
  const my = ++seq; loading.value = true; error.value = '';
  try {
    const r = await api.forecast({ horizon: st.horizon, scope: st.scope, te_pct: hasScenario.value ? st.tePct.slice(0, nInputs.value) : [], te_base: tePlanBody() });
    if (my === seq) res.value = r;
  } catch (e) { if (my === seq) error.value = e.message; }
  finally { if (my === seq) loading.value = false; }
}

watch(() => JSON.stringify([st.scope, st.horizon, st.tePct.slice(0, nInputs.value)]), () => { clearTimeout(timer); timer = setTimeout(run, 300); });

onMounted(() => { document.addEventListener('click', onDocClick); document.addEventListener('keydown', onKey); run(); });

onBeforeUnmount(() => { clearTimeout(timer); document.removeEventListener('click', onDocClick); document.removeEventListener('keydown', onKey); });

const cur = computed(() => {
  if (!res.value) return null;
  const k = scopeKey.value;
  return (k === 'net' || k.startsWith('dir:') ? res.value.groups[k] : res.value.objects[k]) || null;
});
const years = computed(() => res.value ? res.value.years : []);
const endYear = computed(() => years.value[years.value.length - 1]);

const kEnd = computed(() => cur.value ? cur.value.scenario.K[cur.value.scenario.K.length - 1] : null);
const kBaseEnd = computed(() => cur.value ? cur.value.base.K[cur.value.base.K.length - 1] : null);
const kFact = computed(() => histSeries.value.K[nYears - 1]);
const teEnd = computed(() => cur.value ? cur.value.scenario.TE[cur.value.scenario.TE.length - 1] : null);

const gapEnd = computed(() => kEnd.value == null || norm.value == null ? null : (kEnd.value - norm.value) * 100);
const state = computed(() => gapEnd.value == null ? '' : (gapEnd.value >= 0 ? 'ok' : 'bad'));
const teChange = computed(() => te0.value > 0 && teEnd.value != null ? (teEnd.value / te0.value - 1) * 100 : null);

const k100 = a => a.map(v => v == null ? null : v * 100);
const nulls = n => Array(n).fill(null);

const hy = H.years.filter(y => y >= 2021), off = nYears - hy.length;

const chartK = computed(() => {
  if (!cur.value) return null;
  const hk = k100(histSeries.value.K).slice(off), last = hk[hk.length - 1], labels = [...hy, ...years.value];
  const join = arr => [...nulls(hy.length - 1), last, ...k100(arr)];
  const sets = [
    { label: 'Факт', data: [...hk, ...nulls(years.value.length)], borderColor: FACT, backgroundColor: FACT, pointRadius: 4, borderWidth: 2.5, tension: .25 },
    { label: hasScenario.value ? 'Прогноз: ваш сценарий' : 'Прогноз', data: join(cur.value.scenario.K), borderColor: FC, backgroundColor: FC, borderDash: [7, 5], pointRadius: 4, borderWidth: 2.5, tension: .25 },
  ];
  if (hasScenario.value) sets.push({ label: 'Прогноз: базовые ТЕ', data: join(cur.value.base.K), borderColor: BASE, borderDash: [2, 4], pointRadius: 3, borderWidth: 1.8, tension: .25 });
  if (norm.value != null) sets.push({ label: 'Норматив', data: labels.map(() => norm.value * 100), borderColor: NORM, borderDash: [3, 5], pointRadius: 0, borderWidth: 1.5, tension: 0 });
  return { labels, sets };
});

const chartTe = computed(() => {
  if (!cur.value) return null;
  const ht = histSeries.value.TE.slice(off), last = ht[ht.length - 1], join = arr => [...nulls(hy.length - 1), last, ...arr];
  const sets = [
    { label: 'Факт', data: [...ht, ...nulls(years.value.length)], borderColor: FACT, backgroundColor: FACT, pointRadius: 4, borderWidth: 2.5, tension: .25 },
    { label: tePlan.value ? 'Базовые значения (файл)' : 'Базовые значения (как в ' + lastObs + ')', data: join(cur.value.base.TE), borderColor: BASE, backgroundColor: BASE, borderDash: hasScenario.value ? [2, 4] : [7, 5], pointRadius: 4, borderWidth: 2.5, tension: .25 },
  ];
  if (hasScenario.value) sets.push({ label: 'Сценарий', data: join(cur.value.scenario.TE), borderColor: FC, backgroundColor: FC, borderDash: [7, 5], pointRadius: 4, borderWidth: 2.5, tension: .25 });
  return { labels: [...hy, ...years.value], sets };
});

const chartTr = computed(() => {
  if (!cur.value) return null;
  const sets = [{ label: hasScenario.value ? 'Сценарий' : 'Прогноз', data: cur.value.scenario.Tr, borderColor: FC, backgroundColor: FC, borderDash: [7, 5], pointRadius: 4, borderWidth: 2.5, tension: .25 }];
  if (hasScenario.value) sets.push({ label: 'Базовые ТЕ', data: cur.value.base.Tr, borderColor: BASE, backgroundColor: BASE, borderDash: [2, 4], pointRadius: 3, borderWidth: 1.8, tension: .25 });
  return { labels: years.value, sets };
});

const rows = computed(() => {
  if (!cur.value) return [];
  const c = cur.value, n = norm.value, gap = k => n == null || k == null ? null : (k - n) * 100;
  const out = [{ y: lastObs, fact: true, te: te0.value, k: kFact.value, gap: gap(kFact.value) }];
  years.value.forEach((y, i) => out.push({ y, fact: false, te: c.scenario.TE[i], teb: c.base.TE[i], k: c.scenario.K[i], kb: c.base.K[i], gap: gap(c.scenario.K[i]),
    lam: c.scenario.lam[i], tr: c.scenario.Tr[i], n: c.scenario.N[i] }));
  return out;
});

const risk = computed(() => {
  if (!res.value || st.scope.type === 'object') return [];
  const list = M.objects.filter(o => st.scope.type === 'network' || o.directorate === st.scope.key).map(o => {
    const r = res.value.objects[String(o.id)]; if (!r) return null;
    const k = r.scenario.K[r.scenario.K.length - 1];
    return { id: o.id, name: o.name, dir: o.directorate_name, k, norm: o.K_norm, gap: o.K_norm == null ? null : (k - o.K_norm) * 100 };
  }).filter(Boolean);
  return list.sort((a, b) => (a.gap ?? 1e9) - (b.gap ?? 1e9));
});

const riskBelow = computed(() => risk.value.filter(r => r.gap != null && r.gap < 0).length);
const riskShown = computed(() => st.more ? risk.value : risk.value.slice(0, 8));

const points = computed(() => !cur.value ? [] : forecastInsights({
  fcYears: years.value, lastYear: lastObs, kFact: kFact.value, norm: norm.value,
  baseK: cur.value.base.K, scenK: cur.value.scenario.K, hasScenario: hasScenario.value,
}));

const optK = { fmt: v => v.toFixed(3).replace('.', ',') + ' %', yt: 'Кг, %', tick: v => Number(v).toFixed(2).replace('.', ',') };
const optTe = { fmt: v => ru(v, 1), yt: 'ТЕ' };
const optTr = { fmt: v => ru(v, 2) + ' ч', yt: 'Тв, ч' };
</script>

<template>
  <div class="stack">

    <te-plan-upload @changed="onBaseChanged" @settings-file="loadState" />

    <div class="card statebar">
      <div class="head">
        <h2>Сохранить настройки</h2>
        <div class="btns" style="margin:0">
          <button class="btn sm" @click="saveState">Скачать настройки (файл)</button>
        </div>
      </div>
      <p class="mu scen-t" style="margin:0">В файл попадают область, горизонт, сценарий по ТЕ и загруженный файл с базовыми ТЕ. Чтобы вернуть всё как было, загрузите этот файл в поле «Базовые значения ТЕ» выше: оно само распознает его.</p>
      <p class="mu scen-t" v-if="stateMsg" :style="{ margin: '6px 0 0', color: stateMsg.ok ? 'var(--ok, #1e7b3a)' : 'var(--red)' }">{{ stateMsg.text }}</p>
    </div>

    <div class="card controls">
      <div class="field">

        <span class="lbl">Объект</span>
        <div class="combo" ref="comboEl">
          <button class="pick" @click="st.open = !st.open"><span class="v">{{ scopeName }}</span><i>▾</i></button>
          <div class="pop" v-if="st.open">
            <input type="search" v-model="st.q" placeholder="Найти РЦС, НС или дирекцию…" autofocus>
            <div class="opts">
              <button v-if="showNet" :class="{ on: isOn('network', null) }" @click="pick('network', null)">Вся сеть</button>
              <template v-if="foundDirs.length">
                <div class="grp">Дирекции</div>
                <button v-for="g in foundDirs" :key="g.key" :class="{ on: isOn('directorate', g.scope_key) }" @click="pick('directorate', g.scope_key)">{{ g.name }}<small>объектов: {{ g.objects }}</small></button>
              </template>
              <template v-if="foundObjs.length">
                <div class="grp">РЦС / НС</div>
                <button v-for="o in foundObjs" :key="o.id" :class="{ on: isOn('object', o.id) }" @click="pick('object', o.id)">{{ o.name }}<small>{{ o.directorate_name }}</small></button>
              </template>
              <div class="none" v-if="!showNet && !foundDirs.length && !foundObjs.length">Ничего не найдено</div>
            </div>
          </div>
        </div>
      </div>
      <div class="field">

        <span class="lbl">Горизонт</span>
        <div class="seg"><button v-for="h in [3, 4, 5]" :key="h" :class="{ on: st.horizon === h }" @click="st.horizon = h">{{ h }} {{ h < 5 ? 'года' : 'лет' }}</button></div>
      </div>
    </div>

    <div class="card scen">
      <div class="head">
        <h2>Сценарий: что если ТЕ станет больше или меньше</h2>
        <button class="btn sm" :disabled="!canReset" @click="resetScenario">{{ fromSettings ? 'Сбросить к загруженным настройкам' : 'Сбросить к базовым значениям' }}</button>
      </div>
      <p class="mu scen-t" v-if="fromSettings">Кнопка «Сбросить» возвращает сценарий из загруженного файла настроек. Новый файл с базовыми ТЕ сбрасывает его.</p>
      <p class="mu scen-t">Отклонение считается от базовых значений {{ tePlan ? 'из файла' : 'без файла (ТЕ ' + lastObs + ' г.)' }}. Можно выбрать готовый вариант или ввести число ТЕ по годам (например, 8285 для всей сети).</p>
      <div class="seg"><button v-for="p in PRESETS" :key="p[0]" :class="{ on: st.preset === p[0] }" @click="applyPreset(p[0])">{{ p[1] }}</button></div>
      <div class="te-in" v-if="teRows.length && teRows[0].base != null">
        <label v-for="r in teRows" :key="r.i">{{ r.year }}<input type="text" inputmode="decimal" :value="ru(r.te, 1)" @change="setAbs(r.i, $event.target.value)"><small class="mu" v-if="hasScenario">база {{ ru(r.base, 1) }}</small></label>
      </div>
      <p class="mu scen-t" style="margin-top:10px">Модель учитывает ТЕ с задержкой в один год: ТЕ года t влияет на Кг года t+1, поэтому ТЕ последнего года горизонта на Кг внутри горизонта не отражается.</p>
    </div>

    <div class="card err" v-if="error">{{ error }}</div>
    <div class="card loading" v-else-if="!cur">Считаем прогноз…</div>
    <template v-else>

      <div class="card hero" :class="[state, { busy: loading }]">
        <div class="verdict">
          <template v-if="gapEnd != null">
            <b>{{ gapEnd >= 0 ? 'Норматив выполняется' : 'Ниже норматива' }} к {{ endYear }} г.</b>
            <p>{{ scopeName }}: Кг {{ gapEnd >= 0 ? 'выше' : 'ниже' }} норматива на {{ Math.abs(gapEnd).toFixed(3).replace('.', ',') }} п.п.</p>
          </template>
          <template v-else><b>{{ scopeName }}</b><p>Норматив для этого объекта не задан</p></template>
        </div>
        <button class="btn" v-if="points.length" @click="st.dialog = true">Выводы по прогнозу</button>
      </div>

      <div class="kpis" :class="{ busy: loading }">
        <div class="card kpi"><span>Кг, {{ lastObs }} (факт)</span><b>{{ pct3(kFact) }} %</b></div>
        <div class="card kpi"><span>Кг, {{ endYear }} (прогноз)</span><b>{{ pct3(kEnd) }} %</b>
          <small v-if="hasScenario">при базовых ТЕ: {{ pct3(kBaseEnd) }} %</small></div>
        <div class="card kpi" v-if="norm != null"><span>Норматив Кг</span><b>{{ pct3(norm) }} %</b></div>
        <div class="card kpi"><span>ТЕ, {{ lastObs }} → {{ endYear }}</span><b>{{ ru(te0, 0) }} → {{ ru(teEnd, 0) }}</b>
          <small v-if="teChange != null">{{ sgn(teChange, 1) }} %</small></div>
      </div>

      <div class="grid2" :class="{ busy: loading }">
        <div class="card"><h2>Коэффициент готовности, %</h2><chart-canvas :labels="chartK.labels" :sets="chartK.sets" :opt="optK" /></div>
        <div class="card"><h2>Количество ТЕ</h2><chart-canvas :labels="chartTe.labels" :sets="chartTe.sets" :opt="optTe" /></div>
      </div>

      <div class="grid2" :class="{ busy: loading }">
        <div class="card"><h2>Среднее время восстановления Тв, ч</h2><chart-canvas :labels="chartTr.labels" :sets="chartTr.sets" :opt="optTr" :height="260" /></div>
        <div class="card"><h2>Как ТЕ связано с Кг</h2>
          <p class="mu" style="margin:0 0 8px">Кг = 1 / (1 + λ · Тв). Количество ТЕ влияет на Кг прежде всего через среднее время восстановления Тв: в нём заложены логистические потери, сбор бригады и выезд. Поэтому Тв — самый прямой показатель связи с численностью людей.</p>
          <p class="mu" style="margin:0">Три основных показателя: Тв, интенсивность отказов λ и коэффициент готовности Кг.</p></div>
      </div>

      <div class="card" :class="{ busy: loading }">

        <div class="head"><h2>По годам</h2>
          <label class="chk"><input type="checkbox" v-model="st.details"> Подробнее (λ, Тв, число событий)</label></div>
        <div class="tw"><table>
          <tr><th>Год</th><th>ТЕ</th><th v-if="hasScenario">ТЕ базовые</th><th>Кг, %</th><th v-if="hasScenario">Кг при базовых ТЕ, %</th><th>К нормативу, п.п.</th><th v-if="st.details">λ, 1/ч</th><th v-if="st.details">Тв, ч</th><th v-if="st.details">Событий</th><th></th></tr>
          <tr v-for="r in rows" :key="r.y" :class="{ fact: r.fact }">
            <td>{{ r.y }} <span class="tag gr" v-if="r.fact">факт</span></td>
            <td>{{ ru(r.te, 1) }}</td><td v-if="hasScenario">{{ r.fact ? '' : ru(r.teb, 1) }}</td><td>{{ pct3(r.k) }}</td><td v-if="hasScenario">{{ r.fact ? '' : pct3(r.kb) }}</td>
            <td :class="r.gap == null ? '' : (r.gap < 0 ? 'neg' : 'pos')">{{ r.gap == null ? '—' : sgn(r.gap) }}</td>
            <td v-if="st.details">{{ r.fact ? '' : r.lam.toExponential(2) }}</td><td v-if="st.details">{{ r.fact || r.tr == null ? '' : r.tr.toFixed(2) }}</td><td v-if="st.details">{{ r.fact ? '' : ru(r.n, 0) }}</td>
            <td><span v-if="r.gap != null" class="tag" :class="r.gap < 0 ? 'bad' : 'ok'">{{ r.gap < 0 ? 'Ниже нормы' : 'В норме' }}</span></td>
          </tr>
        </table></div>
      </div>

      <div class="card" v-if="risk.length" :class="{ busy: loading }">
        <div class="head"><h2>Объекты: Кг к {{ endYear }} г.</h2>
          <span class="mu">ниже норматива: {{ riskBelow }} из {{ risk.length }}</span></div>
        <div class="tw"><table>
          <tr><th>Объект</th><th v-if="st.scope.type === 'network'">Дирекция</th><th>Кг, %</th><th>Норматив, %</th><th>К нормативу, п.п.</th><th></th></tr>
          <tr v-for="r in riskShown" :key="r.id"><td>{{ r.name }}</td><td v-if="st.scope.type === 'network'" class="mu">{{ r.dir }}</td>
            <td>{{ pct3(r.k) }}</td><td>{{ pct3(r.norm) }}</td>
            <td :class="r.gap == null ? '' : (r.gap < 0 ? 'neg' : 'pos')">{{ r.gap == null ? '—' : sgn(r.gap) }}</td>
            <td><span v-if="r.gap != null" class="tag" :class="r.gap < 0 ? 'bad' : 'ok'">{{ r.gap < 0 ? 'Ниже нормы' : 'В норме' }}</span></td></tr>
        </table></div>
        <button class="link" v-if="risk.length > 8" @click="st.more = !st.more">{{ st.more ? 'Свернуть' : 'Показать все (' + risk.length + ')' }}</button>
      </div>
    </template>

    <div class="overlay" v-if="st.dialog" @click.self="st.dialog = false">
      <div class="modal" role="dialog" aria-label="Выводы по прогнозу">
        <div class="head"><h2>Выводы по прогнозу</h2><button class="x" @click="st.dialog = false" aria-label="Закрыть">✕</button></div>
        <p class="mu" style="margin:0 0 12px">{{ scopeName }}, горизонт {{ st.horizon }} {{ st.horizon < 5 ? 'года' : 'лет' }}</p>
        <ul class="points"><li v-for="(p, i) in points" :key="i" :class="p.t">{{ p.s }}</li></ul>
      </div>
    </div>
  </div>
</template>
