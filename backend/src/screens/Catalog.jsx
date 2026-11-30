import React, { useMemo, useState } from "react";
import "../styles/ui.css";
import Navbar from "../components/Navbar";
import CartPill from "../components/CartPill";
import SearchBar from "../components/SearchBar";

const BASE_CATS = [
  { key: "ear", title: "Quloqchinlar" },
  { key: "holder", title: "Avto holder" },
  { key: "case", title: "Chexollar" },
  { key: "cable", title: "Kabellar" },
];

export default function Catalog({
  setTab,
  products,
  onOpenProduct,
  totalText,
  branchName,
  onOpenBranchPicker,
  onQuickAdd,
}) {
  const [activeCat, setActiveCat] = useState(null);
  const [q, setQ] = useState("");
  const s = q.trim().toLowerCase();

  const personalList = useMemo(() => (products || []).filter((p) => p?.personal?.enabled), [products]);
  const saleList = useMemo(() => (products || []).filter((p) => p?.sale?.enabled && !p?.personal?.enabled), [products]);

  const cats = useMemo(() => {
    const personalCat = personalList.length ? [{ key: "personal", title: "Faqat siz uchun" }] : [];
    const saleCat = saleList.length ? [{ key: "sale", title: "Aksiya" }] : [];
    const all = [...personalCat, ...saleCat, ...BASE_CATS];
    if (!s) return all;
    return all.filter((c) => c.title.toLowerCase().includes(s));
  }, [s, personalList.length, saleList.length]);

  const list = useMemo(() => {
    if (!activeCat) return [];

    if (activeCat === "personal") {
      if (!s) return personalList;
      return personalList.filter((p) => String(p.name || "").toLowerCase().includes(s));
    }

    if (activeCat === "sale") {
      if (!s) return saleList;
      return saleList.filter((p) => String(p.name || "").toLowerCase().includes(s));
    }

    const inCat = (products || []).filter((p) => p.cat === activeCat);
    if (!s) return inCat;
    return inCat.filter((p) => String(p.name || "").toLowerCase().includes(s));
  }, [activeCat, products, personalList, saleList, s]);

  const countForCat = (key) => {
    if (key === "personal") return personalList.length;
    if (key === "sale") return saleList.length;
    return (products || []).filter((p) => p.cat === key).length;
  };

  return (
    <div className="page">
      <div className="header">
        <img className="logoImg" src="/miniapp/ui/logo.svg?v=1" alt="Mobicom" />

        <div className="headerRight">
          <button className="profileBtn" type="button" onClick={() => setTab?.("profile")}>
            <img className="profileImg" src="/miniapp/ui/profile.png?v=1" alt="" />
          </button>
        </div>

        <div className="branchRow" onClick={() => onOpenBranchPicker?.()} role="button" tabIndex={0}>
          <button className="branchBtn" type="button">
            <span className="branchPin"></span>
            <span className="branchText">{branchName || "Filial Navoiy"}</span>
          </button>
        </div>
      </div>

      <div className="searchWrap">
        <SearchBar value={q} onChange={setQ} placeholder={activeCat ? "Qidirish..." : "Kategoriya qidirish..."} />
      </div>

      {!activeCat ? (
        <div className="catGrid">
          {cats.map((c) => (
            <div className="catPill" key={c.key} onClick={() => setActiveCat(c.key)} role="button" tabIndex={0}>
              {c.key === "personal" ? (
                <div className="catPersonalWrap">
                  <div className="catPersonalIcon">%</div>
                  <div className="catPersonalText">Faqat siz uchun</div>
                </div>
              ) : c.key === "sale" ? (
                <div className="catPersonalWrap">
                  <div className="catPersonalIcon">%</div>
                  <div className="catPersonalText">Aksiya</div>
                </div>
              ) : (
                <div className="catTitle">{c.title}</div>
              )}

              <div className="catSub">{countForCat(c.key)} ta mahsulot</div>
            </div>
          ))}
        </div>
      ) : (
        <>
          <div style={{ padding: "12px 16px", display: "flex", justifyContent: "flex-start" }}>
            <button className="pdAddBtn" onClick={() => setActiveCat(null)}>← Orqaga</button>
          </div>

          <div className="grid">
            {list.map((p) => {
              const hasPersonal = !!p?.personal?.enabled;
              const hasSale = !!p?.sale?.enabled && !hasPersonal;

              const tier = p?.personal?.tier || "silver";

              const newPrice = hasPersonal
                ? (p.personal.price_local_new || p.price_local)
                : hasSale
                  ? (p.sale.price_local_new || p.price_local)
                  : p.price_local;

              const oldPrice = hasPersonal
                ? (p.personal.price_local_old || p.price_local)
                : hasSale
                  ? (p.sale.price_local_old || p.price_local)
                  : null;

              return (
                <div
                  className={`card ${hasPersonal ? `cardPersonal cardPersonal--${tier}` : ""}`}
                  key={p.id}
                  onClick={() => onOpenProduct?.(p)}
                  role="button"
                  tabIndex={0}
                >
                  {/* Badge */}
                  {hasPersonal ? (
                    <div className="personalBadge">
                      <span className="personalBadgeDot" />
                      <span className="personalBadgeText">Faqat siz uchun</span>
                    </div>
                  ) : hasSale ? (
                    <div className="personalBadge">
                      <span className="personalBadgeDot" />
                      <span className="personalBadgeText">Chegirmada</span>
                    </div>
                  ) : p?.is_new ? (
                    <div className="personalBadge">
                      <span className="personalBadgeDot" />
                      <span className="personalBadgeText">Yangi</span>
                    </div>
                  ) : null}

                  <div className="imgBox"><img className="prodImg" src={p.image_url || "/miniapp/ui/product1.png?v=1"} alt="" /></div>

                  <button className="plusBtnX" type="button" onClick={(e) => { e.stopPropagation(); onQuickAdd?.(p.id); }}>+</button>

                  {/* Price */}
                  {(hasPersonal || hasSale) ? (
                    <div className="priceWrap">
                      <div className={`price priceNew`}>{newPrice}</div>
                      <div className="priceOld">{oldPrice}</div>
                    </div>
                  ) : (
                    <div className="price">{newPrice}</div>
                  )}

                  <div className="name">{p.name}</div>
                </div>
              );
            })}
          </div>
        </>
      )}

      <CartPill setTab={setTab} totalText={totalText} />
      <Navbar tab="catalog" setTab={setTab} />
    </div>
  );
}
