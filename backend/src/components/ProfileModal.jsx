import React from "react";

function fmt(n){
  const x = Number(n||0);
  return x.toString().replace(/\B(?=(\d{3})+(?!\d))/g," ") + " so'm";
}

function niceDate(iso){
  try { return new Date(iso).toLocaleString(); }
  catch(e){ return iso; }
}

export default function ProfileModal({ open, onClose, orders = [] }) {
  if (!open) return null;

  return (
    <div className="pmOverlay" onClick={onClose}>
      <div className="pmSheet" onClick={(e) => e.stopPropagation()}>
        <div className="pmTop">
          <div className="pmTitle">Profil</div>
          <button className="pmClose" onClick={onClose}>×</button>
        </div>

        <div className="pmBody">
          <div className="pmCard">
            <div className="pmRow">
              <div className="pmLabel">Buyurtmalar soni</div>
              <div className="pmValue">{orders.length}</div>
            </div>
          </div>

          <div className="pmSectionTitle">Buyurtmalar tarixi</div>

          {orders.length === 0 ? (
            <div className="pmEmpty">Hozircha buyurtmalar yo‘q.</div>
          ) : (
            orders.map((o) => (
              <div className="pmOrder" key={o.id}>
                <div className="pmOrderTop">
                  <div className="pmOrderId">{o.id}</div>
                  <div className="pmOrderDate">{niceDate(o.created_at)}</div>
                </div>

                <div className="pmOrderItems">
                  {(o.items || []).slice(0, 3).map((it) => (
                    <div className="pmItem" key={it.id}>
                      <img className="pmItemImg" src={it.image_url || "/miniapp/ui/product1.png?v=1"} alt="" />
                      <div className="pmItemName">{it.name}</div>
                    </div>
                  ))}
                  {(o.items || []).length > 3 ? (
                    <div className="pmMore">+{(o.items || []).length - 3} ta</div>
                  ) : null}
                </div>

                <div className="pmOrderSum">Jami: {fmt(o.totalNum)}</div>
              </div>
            ))
          )}

          <div className="pmSectionTitle">Tezkor</div>
          <button className="pmActionBtn" type="button">Support (Telegram)</button>
          <button className="pmActionBtn" type="button">Manzillar</button>
          <button className="pmActionBtn" type="button">To‘lov usuli</button>
        </div>
      </div>
    </div>
  );
}
