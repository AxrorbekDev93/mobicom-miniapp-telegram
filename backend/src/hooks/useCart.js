import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";

// Cart state format backendga bog'liq. Biz flexible tutamiz.
export function useCart() {
  const [ready, setReady] = useState(false);
  const [loading, setLoading] = useState(false);
  const [cart, setCart] = useState(null);
  const [lastError, setLastError] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setLastError("");
    try {
      const c = await api.cart();
      setCart(c);
    } catch (e) {
      setLastError(String(e?.message || e));
    } finally {
      setLoading(false);
    }
  }, []);

  // Init: Telegram bootstrap -> cart load
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        await api.bootstrapTelegram(); // brauzerda no_initData bo'lsa ham yiqilmaydi
      } catch (e) {}
      if (!alive) return;
      await refresh();
      if (!alive) return;
      setReady(true);
    })();
    return () => { alive = false; };
  }, [refresh]);

  const add = useCallback(async (payload) => {
    setLoading(true);
    setLastError("");
    try {
      await api.cartAdd(payload);
      await refresh();
      return true;
    } catch (e) {
      setLastError(String(e?.message || e));
      return false;
    } finally {
      setLoading(false);
    }
  }, [refresh]);

  const update = useCallback(async ({ product_id, qty }) => {
    setLoading(true);
    setLastError("");
    try {
      await api.cartUpdate({ product_id, qty });
      await refresh();
      return true;
    } catch (e) {
      setLastError(String(e?.message || e));
      return false;
    } finally {
      setLoading(false);
    }
  }, [refresh]);

  const remove = useCallback(async ({ product_id }) => {
    setLoading(true);
    setLastError("");
    try {
      await api.cartRemove({ product_id });
      await refresh();
      return true;
    } catch (e) {
      setLastError(String(e?.message || e));
      return false;
    } finally {
      setLoading(false);
    }
  }, [refresh]);

  const clear = useCallback(async () => {
    setLoading(true);
    setLastError("");
    try {
      await api.cartClear();
      await refresh();
      return true;
    } catch (e) {
      setLastError(String(e?.message || e));
      return false;
    } finally {
      setLoading(false);
    }
  }, [refresh]);

  const preview = useCallback(async (payload = {}) => {
    setLoading(true);
    setLastError("");
    try {
      const r = await api.checkoutPreview(payload);
      return r;
    } catch (e) {
      setLastError(String(e?.message || e));
      throw e;
    } finally {
      setLoading(false);
    }
  }, []);

  const confirm = useCallback(async (payload = {}) => {
    setLoading(true);
    setLastError("");
    try {
      const r = await api.checkoutConfirm(payload);
      await refresh();
      return r;
    } catch (e) {
      setLastError(String(e?.message || e));
      throw e;
    } finally {
      setLoading(false);
    }
  }, [refresh]);

  // Cart count (moslashuvchan)
  const count = useMemo(() => {
    if (!cart) return 0;
    const items = cart.items || cart.lines || cart.positions || [];
    if (Array.isArray(items)) {
      return items.reduce((s, it) => s + Number(it.qty || it.quantity || 0), 0);
    }
    return 0;
  }, [cart]);

  return {
    ready,
    loading,
    cart,
    count,
    lastError,
    refresh,
    add,
    update,
    remove,
    clear,
    preview,
    confirm,
  };
}
