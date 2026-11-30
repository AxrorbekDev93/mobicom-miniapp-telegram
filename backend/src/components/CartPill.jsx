import React from "react";

export default function CartPill({ setTab, totalText }) {
  const txt = totalText || "0 so'm";

  return (
    <button
      type="button"
      className="cartPillRight"
      onClick={() => setTab?.("cart")}
      aria-label="Savatcha"
    >
      <span className="cartPillIcon">🛒</span>
      <span className="cartPillSum">{txt}</span>
    </button>
  );
}
