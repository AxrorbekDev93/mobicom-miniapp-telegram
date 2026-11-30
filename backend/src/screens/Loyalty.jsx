import "../styles/ui.css";
import Navbar from "../components/Navbar";
import CartPill from "../components/CartPill";

export default function Loyalty({ setTab, totalText }) {
  return (
    <div className="page">
      <div className="header">
        <div style={{ fontWeight: 900, fontSize: 22 }}>Loyalty</div>
        <button className="profileBtn" type="button" onClick={() => setTab("home")}>×</button>
      </div>

      <div style={{ padding: "40px 16px 120px", textAlign: "center" }}>
        <div style={{ fontWeight: 900, fontSize: 16, marginBottom: 8 }}>
          Tez kunda
        </div>
        <div style={{ opacity: 0.7, lineHeight: 1.4 }}>
          Bu yerda ballaringizni ko‘rishingiz mumkin bo‘ladi.
        </div>
      </div>

      <CartPill setTab={setTab} totalText={totalText} />
      <Navbar tab="loyalty" setTab={setTab} />
    </div>
  );
}
