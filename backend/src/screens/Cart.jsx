import React, { useMemo } from "react";
import "../styles/ui.css";
import Navbar from "../components/Navbar";

function parseNum(s){
  const d = String(s ?? "").replace(/[^\d]/g,"");
  return d ? Number(d) : 0;
}
function fmt(n){
  const x = Number(n||0);
  return x.toString().replace(/\B(?=(\d{3})+(?!\d))/g," ") + " so'm";
}

export default function Cart({ setTab, cartItems, totalText, onInc, onDec }) {
  const items = useMemo(() => Object.values(cartItems || {}), [cartItems]);

  const totalNum = useMemo(() => {
    let sum = 0;
    for (const it of items) {
      sum += (it.localQty || 0) * parseNum(it.price_local);
      sum += (it.tashQty || 0) * parseNum(it.price_tashkent);
    }
    return sum;
  }, [items]);

  return (
    <div className="page cartPage">
      <div className="header">
        <div style={{fontWeight:900, fontSize:22}}>Savatcha</div>
        <button className="profileBtn" type="button" onClick={() => setTab("home")}>×</button>
      </div>

      <div style={{padding:"12px 16px 180px"}}>
        {items.length === 0 ? (
          <div style={{opacity:.7}}>Savatcha bo‘sh.</div>
        ) : (
          <div className="cartList">
            {items.map((it) => {
              const qty = Number(it.localQty||0) + Number(it.tashQty||0);
              const localSum = (it.localQty || 0) * parseNum(it.price_local);
              const tashSum  = (it.tashQty  || 0) * parseNum(it.price_tashkent);
              const lineTotal = localSum + tashSum;

              const unitPrice = (it.localQty ? it.price_local : it.price_tashkent);

              return (
                <div className="cartRow" style={{ width: "100%", maxWidth: "none", margin: 0 }} key={it.id}>
                  <img className="cartRowImg" src={it.image_url || "/miniapp/ui/product1.png?v=1"} alt="" />

                  <div className="cartRowInfo">
                    <div className="cartRowTitle">{it.name}</div>
                    <div className="cartRowMeta">
                      <span className="cartRowPrice">{unitPrice}</span>
                      <span className="cartRowDot">·</span>
                      <span className="cartRowQty">{qty} dona</span>
                    </div>
                    <div className="cartRowTotal">Jami: {fmt(lineTotal)}</div>
                  </div>

                  <div className="cartQty">
                    <button className="cartQtyBtn" onClick={() => onDec?.(it.id)} disabled={qty <= 0}>-</button>
                    <div className="cartQtyNum">{qty}</div>
                    <button className="cartQtyBtn" onClick={() => onInc?.(it.id)}>+</button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* ✅ Cart ichida faqat bitta tugma: checkout pagega olib kiradi */}
      <div className="cartCheckoutSimple">
        <div className="cartCheckoutSum">{totalText}</div>
        <button
          className="cartConfirmBtn"
          onClick={() => setTab("checkout")}
          disabled={!items.length || totalNum <= 0}
          style={{opacity: (!items.length || totalNum<=0) ? 0.5 : 1}}
        >
          Buyurtmani tasdiqlash
        </button>
      </div>

      <Navbar tab="cart" setTab={setTab} />
    </div>
  );
}
