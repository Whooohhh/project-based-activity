import { ref } from 'vue';
import { api } from '../lib/api.js';

const meta = ref(null), hist = ref(null), db = ref(null), error = ref('');
let started = false;

const KEY = 'css-te-plan';
const readStored = () => { try { return JSON.parse(sessionStorage.getItem(KEY)); } catch (e) { return null; } };
const tePlan = ref(readStored());

export const tePlanBody = () => tePlan.value ? { values: tePlan.value.values } : undefined;

export function useData() {

  async function load() {
    if (started) return;
    started = true;
    try {
      const [d, m, h] = await Promise.all([api.db(), api.meta(), api.history()]);
      db.value = d; meta.value = m; hist.value = h;
    } catch (e) {
      error.value = e.message;
      started = false;
    }
  }

  function setTePlan(p) {
    tePlan.value = p;
    try { p ? sessionStorage.setItem(KEY, JSON.stringify(p)) : sessionStorage.removeItem(KEY); } catch (e) {  }
  }
  return { meta, hist, db, error, load, tePlan, setTePlan };
}
