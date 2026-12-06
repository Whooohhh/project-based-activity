import { createRouter, createWebHashHistory } from 'vue-router';
import HomeView from './views/HomeView.vue';
import ForecastView from './views/ForecastView.vue';
import CheckView from './views/CheckView.vue';

export default createRouter({
  history: createWebHashHistory(),
  routes: [

    { path: '/', name: 'home', component: HomeView },

    { path: '/forecast', name: 'forecast', component: ForecastView },

    { path: '/check', name: 'check', component: CheckView },

    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],

  scrollBehavior: () => ({ top: 0 }),
});
