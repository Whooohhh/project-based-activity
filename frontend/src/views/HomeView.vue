<script setup>

import { ref, computed, onMounted } from 'vue';
import { api } from '../lib/api.js';
import ChartCanvas from '../components/ChartCanvas.vue';
import { pct3, ru, sgn } from '../lib/format.js';
import { historyInsights } from '../lib/forecast.js';
import { useData, tePlanBody } from '../composables/useData.js';

const { meta: metaRef, hist: histRef, tePlan } = useData();
const M = metaRef.value, H = histRef.value, net = H.groups.net, n = H.years.length;
const last = M.last_observed_year;

const fc = ref(null);

onMounted(async () => {
  try { fc.value = await api.forecast({ horizon: 3, scope: { type: 'network' }, te_pct: [], te_base: tePlanBody() }); } catch (e) {  }
});

const withNorm = M.objects.filter(o => o.K != null && o.K_norm != null);
const below = withNorm.filter(o => o.K < o.K_norm);

const kpis = [
  { l: 'Объектов в расчёте', v: M.objects.length, s: `РЦС и НС, ${M.groups.length - 1} дирекций` },
  { l: `Кг сети, ${last}`, v: pct3(net.K[n - 1]) + ' %' },
  { l: `Ниже норматива, ${last}`, v: `${below.length} из ${withNorm.length}`, s: 'объектов', bad: below.length > 0 },
  { l: `ТЕ сети, ${last}`, v: ru(net.TE[n - 1], 0) },
];

const worst = withNorm.map(o => ({ name: o.name, dir: o.directorate_name, gap: (o.K - o.K_norm) * 100 }))
  .sort((a, b) => a.gap - b.gap).slice(0, 5);

const facts = historyInsights(M, H);

const chart = computed(() => {
  if (!fc.value) return null;
  const hy = H.years.filter(y => y >= 2021), off = n - hy.length;
  const k = net.K.slice(off).map(v => v == null ? null : v * 100), lastK = k[k.length - 1];
  const ys = fc.value.years, pred = fc.value.groups.net.scenario.K.map(v => v * 100), nulls = c => Array(c).fill(null);
  return {
    labels: [...hy, ...ys],
    sets: [
      { label: 'Факт', data: [...k, ...nulls(ys.length)], borderColor: '#6b7785', backgroundColor: '#6b7785', pointRadius: 4, borderWidth: 2.5, tension: .25 },
      { label: 'Прогноз', data: [...nulls(hy.length - 1), lastK, ...pred], borderColor: '#e21a1a', backgroundColor: '#e21a1a', borderDash: [7, 5], pointRadius: 4, borderWidth: 2.5, tension: .25 },
    ],
  };
});

const opt = { fmt: v => v.toFixed(3).replace('.', ',') + ' %', yt: 'Кг сети, %', tick: v => Number(v).toFixed(2).replace('.', ',') };
</script>

<template>
  <div class="stack">

    <div class="card intro">
      <h2>Что будет с готовностью сети связи</h2>
      <p>Прогноз коэффициента готовности (Кг) РЦС и НС на 3–5 лет с учётом количества ТЕ и сравнением с нормативом.</p>
      <p class="intro-st">{{ tePlan ? 'Базовые значения ТЕ загружены из файла «' + tePlan.file_name + '» (' + tePlan.years[0] + '–' + tePlan.years[tePlan.years.length - 1] + ').' : 'Файл с базовыми значениями ТЕ ещё не загружен — загрузите его на странице прогноза.' }}</p>
      <div class="btns">
        <router-link class="btn pri" to="/forecast">{{ tePlan ? 'Открыть прогноз' : 'Загрузить файл и открыть прогноз' }}</router-link>
        <router-link class="btn" to="/check">Проверка модели</router-link>
      </div>
    </div>

    <div class="kpis">
      <div class="card kpi" v-for="(k, i) in kpis" :key="i">
        <span>{{ k.l }}</span><b :class="{ neg: k.bad }">{{ k.v }}</b><small v-if="k.s">{{ k.s }}</small>
      </div>
    </div>

    <div class="grid2">
      <div class="card">
        <h2>Кг сети: факт и прогноз на 3 года</h2>
        <chart-canvas v-if="chart" :labels="chart.labels" :sets="chart.sets" :opt="opt" />
        <div v-else class="loading">Считаем прогноз…</div>
      </div>
      <div class="card">
        <h2>Дальше всего от норматива, {{ last }}</h2>
        <div class="tw"><table>
          <tr><th>Объект</th><th>К норм., п.п.</th></tr>
          <tr v-for="r in worst" :key="r.name">
            <td>{{ r.name }}<div class="mu" style="font-size:12px">{{ r.dir }}</div></td>
            <td class="neg">{{ sgn(r.gap) }}</td>
          </tr>
        </table></div>
      </div>
    </div>

    <div class="card">
      <h2>Три основных показателя</h2>
      <ul class="points">
        <li><b>Среднее время восстановления (Тв)</b> — через него количество ТЕ влияет на готовность: логистические потери, сбор бригады и выезд заложены в Тв. Это самая прямая связь с численностью людей.</li>
        <li><b>Интенсивность отказов (λ)</b> — как часто возникают отказы.</li>
        <li><b>Коэффициент готовности (Кг)</b> — комплексный показатель: Кг = 1 / (1 + λ · Тв). Именно его модель прогнозирует и сравнивает с нормативом.</li>
      </ul>
    </div>
    <div class="card">

      <h2>Что показывают данные прошлых лет</h2>
      <ul class="points"><li v-for="(p, i) in facts" :key="i" :class="p.t">{{ p.s }}</li></ul>
    </div>
  </div>
</template>
