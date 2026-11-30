const TRACK_URL = "/api/tracking/events/track/";

function getTelegramInitData() {
  try {
    return window?.Telegram?.WebApp?.initData || "";
  } catch {
    return "";
  }
}

export function getOrCreateSessionId() {
  const key = "miniapp_session_id";
  let sessionId = localStorage.getItem(key);

  if (!sessionId) {
    sessionId =
      "sess_" +
      Date.now() +
      "_" +
      Math.random().toString(36).slice(2, 10);
    localStorage.setItem(key, sessionId);
  }

  return sessionId;
}

export async function trackEvent(eventType, payload = {}) {
  try {
    const initData = getTelegramInitData();
    const sessionId = getOrCreateSessionId();

    const body = {
      event_type: eventType,
      session_id: sessionId,
      path: window.location.pathname + window.location.search,
      product_sap_id: payload.product_sap_id || "",
      order_number: payload.order_number || "",
      meta: payload.meta || {},
    };

    if (payload.telegram_id) {
      body.telegram_id = payload.telegram_id;
    }

    await fetch(TRACK_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(initData ? { Authorization: `Bearer ${initData}` } : {}),
      },
      body: JSON.stringify(body),
      keepalive: true,
      credentials: "same-origin",
    });
  } catch (err) {
    console.error("trackEvent error:", err);
  }
}

let heartbeatTimer = null;

export function startHeartbeat(intervalMs = 30000) {
  if (heartbeatTimer) return;

  heartbeatTimer = setInterval(() => {
    trackEvent("heartbeat", {
      meta: {
        ts: new Date().toISOString(),
      },
    });
  }, intervalMs);
}

export function stopHeartbeat() {
  if (heartbeatTimer) {
    clearInterval(heartbeatTimer);
    heartbeatTimer = null;
  }
}
