<script setup>

import { reactive, ref, computed, onMounted } from 'vue';
import { api } from '../lib/api.js';
import ChartCanvas from '../components/ChartCanvas.vue';
import { pct3, sgn } from '../lib/format.js';
import { trimAxis } from '../lib/forecast.js';

const comma = (v, d = 3) => v == null ? '—' : v.toFixed(d).replace('.', ',');

const data = ref(null), error = ref('');

const st = reactive({ q: '', dir: '', zoom: false, all: false });

onMounted(async () => { try { data.value = await api.validationDetail(); } catch (e) { error.value = e.message; } });

const M = computed(() => data.value ? data.value.metrics : null);

const rowsAll = computed(() => !data.value ? [] : data.value.rows.map(r => ({ ...r, e: (r.K_model - r.K) * 100 })));

const dirs = computed(() => [...new Set(rowsAll.value.map(r => r.directorate))].sort());

const rows = computed(() => {
  const q = st.q.toLowerCase();
  const list = rowsAll.value.filter(r => (!st.dir || r.directorate === st.dir) && (r.name + ' ' + r.directorate).toLowerCase().includes(q))
    .sort((a, b) => Math.abs(b.e) - Math.abs(a.e));
  return st.all || st.q || st.dir ? list : list.slice(0, 10);
});

const total = computed(() => rowsAll.value.length);

const scatter = computed(() => {
  const pts = rowsAll.value.filter(r => !st.zoom || r.K >= 0.995);
  const ax = trimAxis(pts.flatMap(r => [r.K * 100, r.K_model * 100]), 0.08);
  const lo = ax.min ?? 99, hi = ax.max ?? 100;
  return {
    sets: [
      { label: 'Объекты', data: pts.map(r => ({ x: r.K * 100, y: r.K_model * 100, n: r.name })), backgroundColor: '#e21a1a', pointRadius: 4 },
      { label: 'Точный прогноз', data: [{ x: lo, y: lo }, { x: hi, y: hi }], type: 'line', borderColor: '#6b7785', borderDash: [5, 5], pointRadius: 0, showLine: true },
    ],
    opt: { xmin: lo, xmax: hi, ymin: lo, ymax: hi, xt: 'Факт 2025, %', yt: 'Прогноз модели, %',
      tip: c => c.raw && c.raw.n ? `${c.raw.n}: факт ${c.raw.x.toFixed(3)} %, модель ${c.raw.y.toFixed(3)} %` : 'Точное совпадение' },
  };
});

const summary = computed(() => {
  if (!M.value) return '';
  const m = M.value.model, n = data.value.n;
  return `Модель ошибается в среднем на ${comma(m.mae)} п.п. Кг и в среднем ${m.bias >= 0 ? 'слегка завышает' : 'слегка занижает'} готовность (на ${comma(Math.abs(m.bias))} п.п.). Точнее, чем «Кг как в прошлом году», она оказалась на ${m.better_than_naive} из ${n} объектов.`;
});
</script>

<template>
  <div class="stack">

    <div class="card err" v-if="error">{{ error }}</div>
    <div class="card loading" v-else-if="!data">Считаем проверку…</div>
    <template v-else>
      <div class="card">
        <h2>Как модель справилась с 2025 годом</h2>
        <p class="lead" style="margin:0">Модели HGB с KMeans спрогнозировали годовое изменение интенсивности событий и среднее время восстановления. Для каждого показателя взяли 75% прогноза и 25% значения 2024 года. Рассчитанный по ним Кг сравнили с фактом 2025 года по {{ data.n }} подразделениям.</p>
      </div>

      <div class="kpis">
        <div class="card kpi"><span>Средняя ошибка Кг (MAE)</span><b>{{ comma(M.model.mae, 5) }} п.п.</b><small>«как в прошлом году» — {{ comma(M.naive.mae, 5) }} п.п.</small></div>
        <div class="card kpi"><span>Коэффициент детерминации (R²)</span><b>{{ comma(M.model.r2, 4) }}</b><small>RMSE {{ comma(M.model.rmse, 5) }} п.п.</small></div>
        <div class="card kpi"><span>Смещение</span><b>{{ sgn(M.model.bias) }} п.п.</b><small>плюс — модель завышает Кг</small></div>
        <div class="card kpi"><span>Обнаружено нарушений</span><b>{{ data.decisions.true_alarm }} из {{ data.decisions.actual_below_norm }}</b><small>Пропущено {{ data.decisions.missed }} · ложных тревог {{ data.decisions.false_alarm }}</small></div>
      </div>
      <div class="card"><div class="note">{{ summary }}</div></div>
      <div class="card">
        <div class="head">
          <h2>Прогноз и факт по объектам</h2>
          <label class="chk"><input type="checkbox" v-model="st.zoom"> Приблизить (Кг ≥ 99,5 %)</label>
        </div>
        <div class="sub">Каждая точка — объект. Чем ближе к пунктирной линии, тем точнее; выше линии — модель завысила Кг.</div>

        <chart-canvas type="scatter" :sets="scatter.sets" :opt="scatter.opt" :height="400" />
      </div>
      <div class="card">
        <div class="head"><h2>{{ st.all || st.q || st.dir ? 'Объекты' : 'Самые большие ошибки' }}</h2></div>

        <div class="filters">
          <input type="search" v-model="st.q" placeholder="Поиск по названию…">
          <select v-model="st.dir">
            <option value="">Все дирекции</option>
            <option v-for="d in dirs" :key="d" :value="d">{{ d }}</option>
          </select>
        </div>
        <div class="tw"><table>
          <tr><th>Объект</th><th>Дирекция</th><th>Факт, %</th><th>Модель, %</th><th>Ошибка, п.п.</th></tr>
          <tr v-for="r in rows" :key="r.id">
            <td>{{ r.name }}</td><td class="mu">{{ r.directorate }}</td><td>{{ pct3(r.K) }}</td><td>{{ pct3(r.K_model) }}</td>
            <td :class="Math.abs(r.e) > M.model.mae * 2 ? 'neg' : ''">{{ sgn(r.e) }}</td>
          </tr>
        </table></div>
        <button class="link" v-if="!st.q && !st.dir" @click="st.all = !st.all">{{ st.all ? 'Показать только 10 самых больших' : 'Показать все (' + total + ')' }}</button>
      </div>
      <div class="foot">Настройки сравнивали по результатам 2025 года. Эта проверка характеризует годовой прогноз.</div>
    </template>
  </div>
</template>
