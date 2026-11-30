export function getTelegramId() {
  const tg = window.Telegram?.WebApp;
  const id = tg?.initDataUnsafe?.user?.id;
  return id || null;
}

export function withTelegramId(url) {
  const tgid = getTelegramId() || 6796723486; // dev fallback
  const u = new URL(url, window.location.origin);
  if (!u.searchParams.get("telegram_id")) u.searchParams.set("telegram_id", String(tgid));
  return u.pathname + (u.search ? u.search : "");
}
