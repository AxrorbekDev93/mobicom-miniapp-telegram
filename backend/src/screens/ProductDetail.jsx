import React, { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { trackEvent } from "../lib/tracking";

// AUTO_STOCK_MAP_V1
const getLocalStock = (p) => Number(p?.local_stock ?? p?.local_qty ?? p?.localQty ?? p?.stock_local ?? 0);
const getWarehouseStock = (p) => Number(p?.tashkent_stock ?? p?.warehouse_qty ?? p?.warehouseQty ?? p?.stock_warehouse ?? p?.warehouse_stock ?? p?.stock_tashkent ?? 0);
const getUnitPrice = (p) => Number(p?.unit_price ?? p?.price ?? 0);


function parsePriceToNumber(priceText) {
  const s = String(priceText ?? "");
  const digits = s.replace(/[^\d]/g, "");
  return digits ? Number(digits) : 0;
}

function formatSom(n) {
  const x = Number(n || 0);
  const spaced = x.toString().replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  return `${spaced} so'm`;
}

export default function ProductDetail({ product, onClose, onAddToCart }) {
  useEffect(() => {
    if (!product?.sap_id) return;

    trackEvent("product_view", {
      product_sap_id: product.sap_id,
      meta: {
        product_name: product.name || "",
        source: "product_link_click",
      },
    });
  }, [product?.sap_id]);
  // AUTO_DETAIL_IN_MODAL_V1
  const [detail, setDetail] = useState(null);

  useEffect(() => {
    let alive = true;
    const id = product?.id ?? product?.product_id ?? null;
    if (!id) return;
    (async () => {
      try {
        const d = await api.product(id);
        if (!alive) return;
        setDetail(d);
      } catch (e) {
        // ignore
      }
    })();
    return () => { alive = false; };
  }, [product?.id, product?.product_id]);

  const pData = detail || product || {};
  // AUTO_STOCK_FINAL_V1
  const p = product || {};
  const localStock = Number(p.local_qty || 0);
  const tashStock = Number(p.warehouse_qty || 0);
  const unitPrice = Number(p.unit_price || 0);
  const stockLocal = getLocalStock(pData);
  const stockTash = getWarehouseStock(pData);

  const [localQty, setLocalQty] = useState(0);
  const [tashQty, setTashQty] = useState(0);

  const hasPersonal = !!product?.personal?.enabled;
  const hasSale = !!product?.sale?.enabled && !hasPersonal;

  const label = product?.personal?.label || "";
  const saleLabel = product?.sale?.label || "";

  // Badge text:
  // - Personal: "Faqat siz uchun -7%"
  // - Sale: "-15%"
  const badgeText = hasPersonal ? `Faqat siz uchun ${label}` : (hasSale ? `${saleLabel}` : "");

  // Toshkent faqat Mahalliy to'liq tugagandan keyin ochiladi
  const tashEnabled = stockLocal <= 0 || localQty >= stockLocal;

  useEffect(() => {
    if (!tashEnabled && tashQty > 0) setTashQty(0);
  }, [tashEnabled, tashQty]);

  useEffect(() => {
    if (localQty > stockLocal) setLocalQty(stockLocal);
    if (tashQty > stockTash) setTashQty(stockTash);
    if (localQty < 0) setLocalQty(0);
    if (tashQty < 0) setTashQty(0);
  }, [localQty, tashQty, stockLocal, stockTash]);

  const incLocal = () => { if (localQty < stockLocal) setLocalQty(localQty + 1); };
  const decLocal = () => { if (localQty > 0) setLocalQty(localQty - 1); };

  const incTash = () => { if (tashEnabled && tashQty < stockTash) setTashQty(tashQty + 1); };
  const decTash = () => { if (tashQty > 0) setTashQty(tashQty - 1); };

  const totalQty = localQty + tashQty;

  // NEW prices (personal > sale > normal)
  const unitLocalNew = useMemo(() => {
    if (hasPersonal) return product.personal.price_local_new || product.price_local;
    if (hasSale) return product.sale.price_local_new || product.price_local;
    return getUnitPrice(pData);
  }, [hasPersonal, hasSale, product]);

  const unitTashNew = useMemo(() => {
    if (hasPersonal) return product.personal.price_tashkent_new || product.price_tashkent;
    if (hasSale) return product.sale.price_tashkent_new || product.price_tashkent;
    return getUnitPrice(pData);
  }, [hasPersonal, hasSale, product]);

  // OLD prices (personal/sale only)
  const unitLocalOld = useMemo(() => {
    if (hasPersonal) return product.personal.price_local_old || product.price_local;
    if (hasSale) return product.sale.price_local_old || product.price_local;
    return null;
  }, [hasPersonal, hasSale, product]);

  const unitTashOld = useMemo(() => {
    if (hasPersonal) return product.personal.price_tashkent_old || product.price_tashkent;
    if (hasSale) return product.sale.price_tashkent_old || product.price_tashkent;
    return null;
  }, [hasPersonal, hasSale, product]);

  const totalNewNum = useMemo(() => {
    return localQty * parsePriceToNumber(unitLocalNew) + tashQty * parsePriceToNumber(unitTashNew);
  }, [localQty, tashQty, unitLocalNew, unitTashNew]);

  const totalOldNum = useMemo(() => {
    if (!hasPersonal && !hasSale) return 0;
    return localQty * parsePriceToNumber(unitLocalOld) + tashQty * parsePriceToNumber(unitTashOld);
  }, [hasPersonal, hasSale, localQty, tashQty, unitLocalOld, unitTashOld]);

  const totalNewText = useMemo(() => {
    if (totalQty <= 0) return formatSom(parsePriceToNumber(unitLocalNew));
    return formatSom(totalNewNum);
  }, [totalQty, totalNewNum, unitLocalNew]);

  // Old text when qty>0
  const totalOldText = useMemo(() => {
    if ((!hasPersonal && !hasSale) || totalQty <= 0) return "";
    return formatSom(totalOldNum);
  }, [hasPersonal, hasSale, totalQty, totalOldNum]);

  // Old preview when qty=0
  const oldPreviewText = useMemo(() => {
    if (!hasPersonal && !hasSale) return "";
    if (unitLocalOld) return formatSom(parsePriceToNumber(unitLocalOld));
    if (unitTashOld) return formatSom(parsePriceToNumber(unitTashOld));
    return "";
  }, [hasPersonal, hasSale, unitLocalOld, unitTashOld]);

  const canAdd = totalQty > 0;

  const handleAdd = () => {
    if (!canAdd) return;
    onAddToCart?.(product.id, localQty, tashQty);
  };

  return (
    <div className="pdPage" onClick={onClose}>
      <div className="pdCard" onClick={(e) => e.stopPropagation()}>
        <div className="pdTopBtns">
          <button className="pdIconBtn" aria-label="Favorite">♡</button>
          <button className="pdIconBtn" onClick={onClose} aria-label="Close">×</button>
        </div>

        <div className="pdImgWrap">
          <img className="pdImg" src={pData.image_url} onError={(e)=>{e.currentTarget.src="/img/placeholder.png"}} alt="" />
        </div>

        <div className="pdBody">
          <div className="pdTitle">{product.name}</div>

          {badgeText ? (
            <div className="pdPersonalBadge">
              <span className="pdDot" />{badgeText}
            </div>
          ) : null}


          <div className="pdRow">
            <div className="pdRowLeft">
              <div className="pdRowTitle">Mahalliy</div>
              <div className="pdRowSub">Stock: {stockLocal}</div>
            </div>

            <div className="pdRowRight">
              <button className="pdQtyBtn" onClick={decLocal} disabled={localQty <= 0}>-</button>
              <div className="pdQty">{localQty}</div>
              <button className="pdQtyBtn" onClick={incLocal} disabled={localQty >= stockLocal || stockLocal <= 0}>+</button>
            </div>
          </div>

          <div className={`pdRow ${tashEnabled ? "" : "disabledRow"}`}>
            <div className="pdRowLeft">
              <div className="pdRowTitle">Toshkent</div>
              <div className="pdRowSub">Stock: {stockTash}</div>
            </div>

            <div className="pdRowRight">
              <button className="pdQtyBtn" onClick={decTash} disabled={!tashEnabled || tashQty <= 0}>-</button>
              <div className="pdQty">{tashQty}</div>
              <button className="pdQtyBtn" onClick={incTash} disabled={!tashEnabled || tashQty >= stockTash || stockTash <= 0}>+</button>
            </div>
          </div>

          {typeof pData.description === "string" && pData.description.trim() && <div className="pdDesc">{pData.description}</div>}
          {pData.warranty && [pData.warranty.period,pData.warranty.return_condition,pData.warranty.note].some(v=>typeof v==="string"&&v.trim()) && <section aria-label="Qaytarish va kafolat" style={{marginTop:16,marginBottom:16,padding:14,borderRadius:14,background:'#f3f6f4'}}>
            <h2 style={{fontSize:16,fontWeight:700,margin:'0 0 10px'}}>Qaytarish va kafolat</h2>
            {pData.warranty.period?.trim() && <p>{pData.warranty.period}</p>}
            {pData.warranty.return_condition?.trim() && <p>{pData.warranty.return_condition}</p>}
            {pData.warranty.note?.trim() && <p>{pData.warranty.note}</p>}
          </section>}
          <div className="pdPicked">
            Tanlangan: <b>{totalQty}</b> dona
          </div>
        </div>

        <div className="pdBottomWrap">
          <div className="pdBottom" style={{ background: "#111", color: "#fff" }}>
            <div className="pdPriceCol">
              <div className="pdPriceNew">{totalNewText}</div>

              {(hasPersonal || hasSale) ? (
                <div className="pdPriceOldRow">
                  <div className="pdPriceOld">{totalQty > 0 ? totalOldText : oldPreviewText}</div>
                </div>
              ) : null}
            </div>

            <button className="pdAddBtn" onClick={handleAdd} disabled={!canAdd} style={{ opacity: canAdd ? 1 : 0.5 }}>
              Savatga
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
