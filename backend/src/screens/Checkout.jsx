import React, { useMemo, useState } from "react";
import "../styles/ui.css";
import Navbar from "../components/Navbar";
import MapPicker from "../components/MapPicker";
import { trackEvent } from "../lib/tracking";

export default function Checkout({ setTab, totalText, onConfirmOrder, branchName }) {
  const [payment, setPayment] = useState("cash");
  const [comment, setComment] = useState("");

  const [mapOpen, setMapOpen] = useState(false);
  const [coords, setCoords] = useState(null);
  const [storeName, setStoreName] = useState("—");

  const stores = useMemo(() => ([
    { id: "navoi", name: "Filial Navoiy", lat: 40.1030, lng: 65.3680 },
    { id: "tosh", name: "Toshkent (Markaz)", lat: 41.3111, lng: 69.2797 },
    { id: "qoqon", name: "Qo‘qon", lat: 40.5286, lng: 70.9428 },
  ]), []);

  return (
    <div className="page checkoutPage">
      <div className="header">
        <div style={{ fontWeight: 900, fontSize: 22 }}>Adres va to‘lov</div>
        <button className="profileBtn" type="button" onClick={() => setTab("cart")}>←</button>
      </div>

      <div style={{ padding: "12px 16px 170px" }}>
        <div className="chkCardWide">
          <div className="chkRow">
            <div className="chkIcon">📍</div>
            <div className="chkText">
              <div className="chkTitle">Manzil</div>
              <div className="chkSub">
                {coords ? `Tanlandi: ${coords.lat.toFixed(5)}, ${coords.lng.toFixed(5)}` : "Manzilni tanlang"}
              </div>

              <div className="chkStoreLine">
                Buyurtma: <b>{branchName || storeName}</b> do‘konidan chiqariladi
              </div>

              <button className="chkMapBtn" type="button" onClick={() => setMapOpen(true)}>
                Xaritada tanlash
              </button>
            </div>
            <div className="chkArrow">›</div>
          </div>

          <div className="chkRow">
            <div className="chkIcon">💬</div>
            <div className="chkText">
              <div className="chkTitle">Izoh</div>
              <textarea
                className="chkTextarea"
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder="Izoh yozing..."
                rows={3}
              />
            </div>
            <div className="chkArrow">›</div>
          </div>

          <div className="chkRow">
            <div className="chkIcon">💳</div>
            <div className="chkText">
              <div className="chkTitle">To‘lov</div>
              <div className="chkSub">Usulni tanlang</div>

              <div className="payToggle">
                <button
                  type="button"
                  className={`payBtn ${payment === "cash" ? "active" : ""}`}
                  onClick={() => setPayment("cash")}
                >
                  Naqd
                </button>
                <button
                  type="button"
                  className={`payBtn ${payment === "card" ? "active" : ""}`}
                  onClick={() => setPayment("card")}
                >
                  Karta
                </button>
              </div>
            </div>
            <div className="chkArrow">›</div>
          </div>
        </div>

        <div className="chkNote">
          Yetkazib berish xizmati kompaniya tarafdan amalga oshirilmaydi.
        </div>
      </div>

      <button
        className="chkBottomWideBtn"
        type="button"
        onClick={async () => {
          await trackEvent("order_created", {
            meta: { total: totalText },
          });
          onConfirmOrder?.();
        }}
      >
        <span className="chkBottomText">Buyurtmani tasdiqlash</span>
        <span className="chkBottomPrice">{totalText}</span>
      </button>

      <MapPicker
        open={mapOpen}
        onClose={() => setMapOpen(false)}
        stores={stores}
        onConfirm={({ picked, nearest }) => {
          setCoords(picked);
          setStoreName(nearest?.name || "—");
          setMapOpen(false);
        }}
      />

      <Navbar tab="cart" setTab={setTab} />
    </div>
  );
}
