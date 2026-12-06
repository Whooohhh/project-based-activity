<script setup>

import { ref, onMounted, onBeforeUnmount, watch } from 'vue';
import { Chart, registerables } from 'chart.js';

Chart.register(...registerables);

const props = defineProps({
  type: { type: String, default: 'line' },
  labels: { type: Array, default: () => [] },
  sets: { type: Array, default: () => [] },
  opt: { type: Object, default: () => ({}) },
  height: { type: Number, default: 320 },
});

const el = ref(null);
let ch = null;

const plain = v => JSON.parse(JSON.stringify(v));

const mq = window.matchMedia('(max-width: 640px)');
const narrow = () => mq.matches;

function draw() {
  if (!el.value) return;
  if (ch) ch.destroy();
  const o = props.opt, tx = '#5b6773', gr = '#e3e7eb', ax = o.h ? 'x' : 'y';
  const sm = narrow(), fs = sm ? 11 : 12;
  Chart.defaults.font.size = fs;
  Chart.defaults.color = tx;
  Chart.defaults.borderColor = gr;

  ch = new Chart(el.value, {
    type: props.type,
    data: { labels: plain(props.labels), datasets: plain(props.sets) },
    options: {
      responsive: true, maintainAspectRatio: false, spanGaps: false,
      elements: sm ? { point: { radius: 3, hitRadius: 14 } } : {},
      indexAxis: o.h ? 'y' : 'x',
      interaction: props.type === 'scatter' ? { mode: 'nearest', intersect: true } : { mode: 'index', intersect: false },
      plugins: {
        legend: { display: !o.noLegend, position: 'bottom', labels: { color: tx, boxWidth: sm ? 10 : 14, boxHeight: 2, padding: sm ? 8 : 14, font: { size: fs } } },
        tooltip: { callbacks: { label: c => o.tip ? o.tip(c) : (c.parsed[ax] == null ? null : `${c.dataset.label}: ${o.fmt ? o.fmt(c.parsed[ax]) : c.parsed[ax]}`) } },
      },
      scales: {
        x: { ticks: { color: tx, maxTicksLimit: sm ? 6 : 11, ...(o.xtick ? { callback: o.xtick } : {}) }, grid: { display: !!(o.h || props.type === 'scatter'), color: gr }, min: o.xmin, max: o.xmax, title: { display: !!o.xt, text: o.xt, color: tx, font: { size: fs } } },
        y: { ticks: { color: tx, maxTicksLimit: sm ? 6 : 11, ...(o.tick ? { callback: o.tick } : {}) }, grid: { color: gr }, min: o.ymin, max: o.ymax, title: { display: !!o.yt, text: o.yt, color: tx, font: { size: fs } } },
      },
    },
  });
}

onMounted(() => { draw(); mq.addEventListener('change', draw); });

onBeforeUnmount(() => { mq.removeEventListener('change', draw); if (ch) ch.destroy(); });

watch(() => JSON.stringify([props.labels, props.sets, props.type, props.opt.yt, props.opt.xt, props.opt.xmin, props.opt.xmax, props.opt.ymin, props.opt.ymax]), draw);
</script>

<template>

  <div class="cv" :style="{ height: height + 'px' }"><canvas ref="el"></canvas></div>
</template>
