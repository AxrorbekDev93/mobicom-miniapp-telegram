import React from "react";
import "../styles/ui.css";
import Navbar from "../components/Navbar";
import CartPill from "../components/CartPill";

export default function Profile({ setTab, totalText }) {
  return (
    <div className="page profilePage">
      <div className="header">
        <div style={{ fontWeight: 900, fontSize: 22 }}>Profil</div>
        <button className="profileBtn" type="button" onClick={() => setTab("home")}>×</button>
      </div>

      <div style={{ padding: "12px 16px 120px" }}>
        <div className="plistCard">
          {/* Uje brali olib tashlandi */}

          <button className="plistItem" type="button" onClick={() => setTab("myorders")}>
            <span className="plistIcon">🧾</span>
            <span className="plistText">Buyurtmalarim</span>
            <span className="plistArrow">›</span>
          </button>
        </div>

        <div className="plistSectionTitle">Bog‘lanish</div>

        <div className="plistCard">
          <div className="plistInfoRow">
            <span className="plistIcon">📞</span>
            <span className="plistText">78 113 63 63</span>
          </div>

          <div className="plistDivider" />

          <div className="plistInfoRow">
            <span className="plistIcon">🌐</span>
            <span className="plistText">www.mobicom.uz</span>
          </div>
        </div>
      </div>

      {/* Pasdagi savatcha — tegmaymiz */}
      <CartPill setTab={setTab} totalText={totalText} />
      <Navbar tab="profile" setTab={setTab} />
    </div>
  );
}
