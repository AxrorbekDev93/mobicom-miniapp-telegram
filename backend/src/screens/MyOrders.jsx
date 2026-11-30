import React from "react";
import "../styles/ui.css";
import Navbar from "../components/Navbar";
import CartPill from "../components/CartPill";

function fmt(n){
  const x = Number(n||0);
  return x.toString().replace(/\B(?=(\d{3})+(?!\d))/g," ") + " so'm";
}
function niceDate(iso){
  try { return new Date(iso).toLocaleString(); }
  catch(e){ return iso; }
}

export default function MyOrders({ setTab, orders = [], totalText }) {
  return (
    <div className="page myOrdersPage">
      <div className="header">
        <div style={{ fontWeight: 900, fontSize: 22 }}>Buyurtmalarim</div>
        <button className="profileBtn" type="button" onClick={() => setTab("profile")}>←</button>
      </div>

      <div style={{ padding: "12px 16px 120px" }}>
        {orders.length === 0 ? (
          <div style={{ opacity: 0.7 }}>Hozircha buyurtmalar yo‘q.</div>
        ) : (
          orders.map((o) => (
            <div key={o.id} className="pmOrderWide">
              <div className="pmOrderTop">
                <div className="pmOrderId">{o.id}</div>
                <div className="pmOrderDate">{niceDate(o.created_at)}</div>
              </div>

              <div className="pmOrderMeta">
                Do‘kon: <b>{o.store_name || "Toshkent (Markaz)"}</b>
              </div>

              <div className="pmOrderItems">
                {(o.items || []).map((it) => (
                  <div className="pmItem" key={it.id}>
                    <img className="pmItemImg" src={it.image_url || "/miniapp/ui/product1.png?v=1"} alt="" />
                    <div className="pmItemName">{it.name}</div>
                  </div>
                ))}
              </div>

              <div className="pmOrderSum">Jami: {fmt(o.totalNum)}</div>
            </div>
          ))
        )}
      </div>

      <CartPill setTab={setTab} totalText={totalText} />
      <Navbar tab="profile" setTab={setTab} />
    </div>
  );
}
