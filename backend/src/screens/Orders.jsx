import React, { useMemo } from "react";
import "../styles/ui.css";
import Navbar from "../components/Navbar";
import CartPill from "../components/CartPill";

function parseNum(s){
  const d = String(s ?? "").replace(/[^\d]/g,"");
  return d ? Number(d) : 0;
}
function fmt(n){
  const x = Number(n||0);
  return x.toString().replace(/\B(?=(\d{3})+(?!\d))/g," ") + " so'm";
}

export default function Orders({ setTab, orders, totalText, products, onQuickAdd, onOpenProduct }) {
  const productsById = useMemo(() => {
    const m = {};
    for (const p of (products || [])) m[p.id] = p;
    return m;
  }, [products]);

  // Orders ichidagi itemlarni mahsulot bo'yicha birlashtiramiz
  const items = useMemo(() => {
    const map = {};
    for (const o of (orders || [])) {
      for (const it of (o.items || [])) {
        const key = it.id;
        if (!map[key]) {
          map[key] = {
            id: it.id,
            name: it.name,
            img: it.img,
            price_local: it.price_local,
            price_tashkent: it.price_tashkent,
            localQty: 0,
            tashQty: 0,
          };
        }
        map[key].localQty += Number(it.localQty || 0);
        map[key].tashQty += Number(it.tashQty || 0);
      }
    }
    return Object.values(map);
  }, [orders]);

  const quickAdd = (pid) => {
    const p = productsById[pid];
    if (!p) return;

    const localStock = Number(p.stock_local ?? 0);
    const tashStock = Number(p.stock_tashkent ?? 0);

    if (localStock > 0) return onQuickAdd?.(pid, 1, 0);
    if (tashStock > 0) return onQuickAdd?.(pid, 0, 1);
  };

  return (
    <div className="page">
      <div className="header">
        <div style={{ fontWeight: 900, fontSize: 22 }}>Harid qilinganlar</div>
        <button className="profileBtn" type="button" onClick={() => setTab("home")}>×</button>
      </div>

      <div style={{ padding: "12px 16px 120px" }}>
        {items.length === 0 ? (
          <div style={{ opacity: 0.7 }}>Hozircha harid qilingan mahsulot yo‘q.</div>
        ) : (
          <div className="grid">
            {items.map((p) => {
              const localSum = (p.localQty || 0) * parseNum(p.price_local);
              const tashSum  = (p.tashQty  || 0) * parseNum(p.price_tashkent);
              const totalSum = localSum + tashSum;

              return (
                <div
                  className="card"
                  key={p.id}
                  role="button"
                  tabIndex={0}
                  onClick={() => onOpenProduct?.(productsById[p.id] || p)}
                >
                  <div className="imgBox">
                    <img className="prodImg" src={p.image_url || "/miniapp/ui/product1.png?v=1"} alt="" />
                  </div>

                  {/* Quick add: faqat shu bosilganda savatchaga qo'shadi */}
                  <button
                    type="button"
                    className="plusBtnX"
                    onClick={(e) => { e.stopPropagation(); quickAdd(p.id); }}
                    aria-label="Savatga qo'shish"
                  >
                    +
                  </button>

                  <div className="price">{fmt(totalSum)}</div>
                  <div className="name">{p.name}</div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <CartPill setTab={setTab} totalText={totalText} />
      <Navbar tab="orders" setTab={setTab} />
    </div>
  );
}
