// Telegram reports system insets and its own overlay insets separately.
// Keep the document flow below both without moving individual headers.
(() => {
  const root = document.documentElement;
  let bound = null;
  let retry;
  const events = ['safeAreaChanged', 'contentSafeAreaChanged', 'fullscreenChanged', 'viewportChanged'];
  const px = value => Number.isFinite(Number(value)) && Number(value) >= 0 ? Number(value) : 0;
  function update() {
    const app = window.Telegram?.WebApp;
    if (!app) return;
    root.style.setProperty('--mobicom-device-safe-top', `${px(app.safeAreaInset?.top)}px`);
    root.style.setProperty('--mobicom-content-safe-top', `${px(app.contentSafeAreaInset?.top)}px`);
    const compactHome = app.isFullscreen === true && px(app.contentSafeAreaInset?.top) > 0;
    root.style.setProperty('--mobicom-home-header-lift', compactHome ? '18px' : '0px');
  }
  function bind() {
    const app = window.Telegram?.WebApp;
    if (!app) return;
    if (app !== bound) {
      if (bound?.offEvent) events.forEach(name => bound.offEvent(name, update));
      bound = app;
      if (app.onEvent) events.forEach(name => app.onEvent(name, update));
    }
    update();
    if (retry) { clearInterval(retry); retry = null; }
  }
  bind();
  if (!bound) {
    retry = setInterval(bind, 250);
    setTimeout(() => { if (retry) { clearInterval(retry); retry = null; } }, 30000);
  }
  // The authentication code loads Telegram's SDK asynchronously.
  document.addEventListener('load', event => {
    if (event.target?.tagName === 'SCRIPT' && event.target.src?.includes('telegram-web-app.js')) bind();
  }, true);
  window.addEventListener('pageshow', bind);
  window.addEventListener('resize', bind);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) bind(); });
})();
