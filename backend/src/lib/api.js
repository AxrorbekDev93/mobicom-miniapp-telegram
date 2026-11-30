import axios from "axios";

export const http = axios.create({
  headers: { 'ngrok-skip-browser-warning': '1' },
  baseURL: window.location.origin,           // same-origin: /api/...
  timeout: 20000,
});

export async function tmaAuth(initData, telegramId) {
  const r = await http.post(`/api/tma/auth/?telegram_id=${telegramId}`, { initData });
  return r.data;
}

export async function me(telegramId) {
  const r = await http.get(`/api/me/?telegram_id=${telegramId}`);
  return r.data;
}

export async function categories(telegramId) {
  const r = await http.get(`/api/categories/?telegram_id=${telegramId}`);
  return r.data?.items || [];
}

export async function categoryProducts(categoryId, telegramId, storeCode) {
  const qs = new URLSearchParams();
  qs.set("telegram_id", telegramId);
  if (storeCode) qs.set("store_code", storeCode);
  const r = await http.get(`/api/categories/${categoryId}/products/?${qs.toString()}`);
  const items = r.data?.items || [];
  // normalize for UI
  return items.map(p => ({
    ...p,
    image_url: p.image_url || "",
    unit_price: p.unit_price ?? null,
    old_price: p.old_price ?? null,
    percent: p.percent ?? null,
  }));
}

export async function debts(telegramId) {
  const r = await http.get(`/api/miniapp/debts/?telegram_id=${telegramId}`);
  return r.data;
}
