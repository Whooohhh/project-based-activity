<script setup>

import { onMounted } from 'vue';
import { useData } from './composables/useData.js';

const { meta, error, load } = useData();

onMounted(load);
</script>

<template>
  <div class="shell">
    <header class="top">
      <div class="wrap top-in">

        <a class="brand" href="#/">
          <span class="logo">НИИАС</span>
        </a>

        <nav class="nav">
          <router-link to="/" active-class="" exact-active-class="on">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/></svg>Главная</router-link>
          <router-link to="/forecast" active-class="on">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 17l6-6 4 4 8-9M15 6h6v6"/></svg>Прогноз</router-link>
          <router-link to="/check" active-class="on">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12l5 5 9-10"/></svg>Проверка модели</router-link>
        </nav>
      </div>

      <div class="wrap titleband">
        <h1>Прогноз готовности сети связи</h1>
        <p>Коэффициент готовности РЦС и НС с учётом количества технологических единиц</p>
      </div>
    </header>
    <main class="page">

      <div v-if="error" class="card err">Не удалось загрузить данные: {{ error }}. Проверьте, что сервер запущен.</div>
      <div v-else-if="!meta" class="card loading">Загрузка…</div>
      <router-view v-else />
    </main>
    <footer class="site-foot">НИИАС · Прогноз коэффициента готовности сети связи</footer>
  </div>
</template>
