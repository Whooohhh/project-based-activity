<script setup>

import { ref } from 'vue';
import { api, TEMPLATE_URL } from '../lib/api.js';
import { ru } from '../lib/format.js';
import { useData } from '../composables/useData.js';

const emit = defineEmits(['changed', 'settings-file']);
const { tePlan, setTePlan } = useData();
const busy = ref(false), error = ref(''), drag = ref(false), input = ref(null);

async function take(file) {
  if (!file) return;

  if (/\.json$/i.test(file.name)) {
    try {
      const j = JSON.parse(await file.text());
      if (j && j.format === 'css-forecast-state') { error.value = ''; emit('settings-file', file); if (input.value) input.value.value = ''; return; }
    } catch (e) {  }
  }
  busy.value = true; error.value = '';
  try {
    const p = await api.parseTePlan(file);
    setTePlan(p);
    emit('changed');
  } catch (e) { error.value = e.message; }
  finally { busy.value = false; if (input.value) input.value.value = ''; }
}
const onPick = e => take(e.target.files && e.target.files[0]);
const onDrop = e => { drag.value = false; take(e.dataTransfer && e.dataTransfer.files[0]); };

function remove() { setTePlan(null); error.value = ''; emit('changed'); }
</script>

<template>
  <div class="card upload">
    <div class="head">
      <h2>Базовые значения ТЕ</h2>
      <a class="link-a" :href="TEMPLATE_URL" download>Скачать шаблон файла (CSV)</a>
    </div>

    <div v-if="!tePlan" class="drop" :class="{ over: drag, busy }"
         @dragover.prevent="drag = true" @dragleave="drag = false" @drop.prevent="onDrop">
      <p class="drop-t">Загрузите файл с количеством ТЕ на будущие годы по объектам</p>
      <p class="mu drop-s">CSV или JSON, значения рассчитаны экономистами. Они станут базовыми, а ручные изменения ниже — сценарием поверх них. Сюда же можно загрузить ранее скачанный файл настроек.</p>
      <button class="btn pri" :disabled="busy" @click="input.click()">{{ busy ? 'Проверяем файл…' : 'Выбрать файл' }}</button>
      <span class="mu drop-s">или перетащите файл сюда</span>
      <p class="mu drop-s" style="margin-top:8px">Без файла базой служит ТЕ последнего фактического года (без изменений).</p>
    </div>

    <div v-else class="loaded">
      <div class="loaded-top">
        <div>
          <b class="fname">{{ tePlan.file_name }}</b>
          <div class="mu">Объектов в файле: {{ tePlan.objects }} из {{ tePlan.objects_total }} · годы {{ tePlan.years[0] }}–{{ tePlan.years[tePlan.years.length - 1] }}</div>
        </div>
        <div class="btns">
          <button class="btn sm" :disabled="busy" @click="input.click()">Заменить файл</button>
          <button class="btn sm ghost" @click="remove">Убрать файл</button>
        </div>
      </div>
      <div class="tw"><table>
        <tr><th>Всего ТЕ в сети</th><th>{{ tePlan.years[0] - 1 }} (факт)</th><th v-for="(y, i) in tePlan.years" :key="y">{{ y }}</th></tr>
        <tr><td>Базовые значения</td><td>{{ ru(tePlan.total_last_observed, 0) }}</td><td v-for="(t, i) in tePlan.totals" :key="i">{{ ru(t, 0) }}</td></tr>
      </table></div>
      <ul class="warns" v-if="tePlan.warnings && tePlan.warnings.length">
        <li v-for="(w, i) in tePlan.warnings" :key="i">{{ w }}</li>
      </ul>
    </div>

    <div class="card err inline" v-if="error">{{ error }}</div>
    <input ref="input" type="file" accept=".csv,.json,.txt,text/csv,application/json" hidden @change="onPick">

    <details class="fmt">
      <summary>Формат файла</summary>
      <p>Одна строка — один объект, годы в столбцах (или «длинная» таблица: <code>cnsiId; year; count_te</code>). Объект определяется по <code>cnsiId</code> или по названию <code>shortName</code>. Разделитель «;», «,» или табуляция, десятичная запятая допустима, кодировка UTF-8 или Windows-1251. JSON — список записей с теми же полями.</p>
      <pre>cnsiId;shortName;2026;2027;2028
7290;РЦС-2 ОКТ;175,10;178,00;180,40</pre>
    </details>
  </div>
</template>
