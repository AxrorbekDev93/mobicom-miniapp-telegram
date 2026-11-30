import React from "react";

export default function StorePickerModal({ open, onClose, onPick, title = "Qayerdan zakaz qilamiz?" }) {
  if (!open) return null;

  return (
    <div className="spOverlay" onClick={onClose}>
      <div className="spSheet" onClick={(e) => e.stopPropagation()}>
        <div className="spTop">
          <div className="spTitle">{title}</div>
          <button className="spClose" onClick={onClose}>×</button>
        </div>

        <div className="spBtns">
          <button className="spBtn" onClick={() => onPick?.("local")}>
            Mahalliy (filial)
          </button>
          <button className="spBtn" onClick={() => onPick?.("tashkent")}>
            Toshkent (markaz)
          </button>
        </div>
      </div>
    </div>
  );
}
