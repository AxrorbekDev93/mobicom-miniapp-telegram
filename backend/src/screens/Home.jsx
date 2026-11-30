import React, { useEffect, useMemo, useState } from "react";
import "../styles/ui.css";
import Navbar from "../components/Navbar";
import CartPill from "../components/CartPill";
import SearchBar from "../components/SearchBar";

// ===== helpers (AUTO) =====
const fmt = (n) => (Number(n) || 0).toLocaleString("ru-RU") + " so'm";

const getPriceText = (p) => {
  const price = Number(p?.unit_price || 0);
  return price > 0 ? fmt(price) : "Narx kiritilmagan";
};

const getStockText = (p) => {
  const l = Number(p?.local_qty || 0);
  const w = Number(p?.warehouse_qty || 0);
  return `Local: ${l} • Ombor: ${w}`;
};


const getVariant = (p) => {
  const dt = String(p?.discount_type || "NONE").toUpperCase();
  if (dt === "PERSONAL") return "personal";
  if (dt === "GLOBAL") return "global";
  if (Number(p?.percent || 0) > 0 && Number(p?.old_price || 0) > 0) return "global";
  return "normal";
};

const hasGlobalDiscount = (p) =>
  (p?.discount_type && p.discount_type !== "NONE") && Number(p?.percent || 0) > 0;
// ==========================


export default function Home({ setTab, products, onOpenProduct, totalText, branchName, onOpenBranchPicker, onQuickAdd }) {
  const [q, setQ] = useState("");
  const [heroImage, setHeroImage] = useState("/miniapp/ui/hero.png?v=1");
  const query = q.trim().toLowerCase();

  useEffect(() => {
    let cancelled = false;

    const loadHero = async () => {
      try {
        const initData = window?.Telegram?.WebApp?.initData || "";

        const response = await fetch("/api/hero-banner/", {
          headers: initData
            ? { Authorization: `Bearer ${initData}` }
            : {},
          cache: "no-store",
        });

        if (!response.ok) {
          throw new Error(`Hero API: ${response.status}`);
        }

        const data = await response.json();

        const image =
          data?.mobile_image_url ||
          data?.image_url ||
          "/miniapp/ui/hero.png?v=1";

        if (!cancelled) {
          setHeroImage(image);
        }
      } catch (err) {
        console.error("Hero banner yuklanmadi:", err);
      }
    };

    loadHero();

    return () => {
      cancelled = true;
    };
  }, []);

  const personalList = useMemo(() => (products || []).filter((p) => p?.personal?.enabled), [products]);
  const saleList = useMemo(() => (products || []).filter((p) => p?.sale?.enabled && !p?.personal?.enabled), [products]);

  const newList = useMemo(
    () => (products || []).filter((p) => p?.is_new && !p?.personal?.enabled),
    [products]
  );

  // Home grid: personal ko‘rinmaydi
  const baseList = useMemo(() => (products || []).filter((p) => !p?.personal?.enabled), [products]);

  const list = useMemo(() => {
    if (!query) return baseList;
    return baseList.filter((p) => String(p.name || "").toLowerCase().includes(query));
  }, [query, baseList]);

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
        <SearchBar value={q} onChange={setQ} placeholder="Qidirish..." />
      </div>

      <div className="heroWrap">
        <img
          className="heroImg"
          src="/api/hero-banner/image/"
          alt="Hero"
          onError={(e) => {
            e.currentTarget.src = "/miniapp/ui/hero.png?v=1";
          }}
        />
      </div>

      {/* chips */}
      <div className="tabsWrap">
        <div className="pill"><img className="pillImg" src="/miniapp/ui/tab_lenyes.png?v=3" alt="Lenyes" /></div>
        <div className="pill"><img className="pillImg" src="/miniapp/ui/tab_borofone.png?v=3" alt="Borofone" /></div>
        <div className="pill"><img className="pillImg" src="/miniapp/ui/tab_green.png?v=3" alt="Green" /></div>
      </div>

      {/* ===== Personal section ===== */}
      {personalList.length ? (
        <div className="dealSection">
          <div className="dealHeader" onClick={() => setTab?.("catalog")} role="button" tabIndex={0}>
            <div className="dealHeaderLeft">
              <div className="dealHit">%</div>
              <div>
                <div className="dealTitle">Faqat siz uchun chegirma</div>
                <div className="dealSub">Eng yaxshi takliflar</div>
              </div>
            </div>
            <button className="dealGo" type="button" onClick={() => setTab?.("catalog")}>›</button>
          </div>

          <div className="dealScroll">
            {personalList.map((p) => {
              const newP = p.personal?.price_local_new || p.price_local;
              const oldP = p.personal?.price_local_old || p.price_local;
              return (
                <div className="dealCard" key={p.id} onClick={() => onOpenProduct?.(p)} role="button" tabIndex={0}>
                  <div className="dealImg"><img src={p.image_url} onError={(e)=>{e.currentTarget.src="/img/placeholder.png"}} alt="" /></div>
                  <div className="dealPriceNew">{newP}</div>
                  <div className="dealPriceOld">{oldP}</div>
                  <div className="dealName">{p.name}
          {getVariant(p)==="personal" ? (<div className="pBadge">Faqat siz uchun</div>) : null}
          {getVariant(p)==="global" ? (<div className="pBadge">Aksiya</div>) : null}
            <div className="pPrice">{getPriceText(p)}</div>
            <div className="pStock">{getStockText(p)}</div>
            {hasGlobalDiscount(p) ? (<div className="pBadge">-{Number(p.percent)}%</div>) : null}</div>
                </div>
              );
            })}
          </div>
        </div>
      ) : null}

      {/* ===== AKSIYA section ===== */}
      {saleList.length ? (
        <div className="dealSection">
          <div className="dealHeader" onClick={() => setTab?.("catalog")} role="button" tabIndex={0}>
            <div className="dealHeaderLeft">
              <div className="dealHit">%</div>
              <div>
                <div className="dealTitle">Aksiya</div>
                <div className="dealSub">Eng foydali narxlar</div>
              </div>
            </div>
            <button className="dealGo" type="button" onClick={() => setTab?.("catalog")}>›</button>
          </div>

          <div className="dealScroll">
            {saleList.map((p) => {
              const newP = p.sale?.price_local_new || p.price_local;
              const oldP = p.sale?.price_local_old || p.price_local;
              return (
                <div className="dealCard" key={p.id} onClick={() => onOpenProduct?.(p)} role="button" tabIndex={0}>
                  <div className="dealImg"><img src={p.image_url} alt="" /></div>
                  <div className="dealPriceNew">{newP}</div>
                  <div className="dealPriceOld">{oldP}</div>
                  <div className="dealName">{p.name}</div>
                </div>
              );
            })}
          </div>
        </div>
      ) : null}


      {/* ===== YANGILIK section ===== */}
      {newList.length ? (
        <div className="dealSection">
          <div className="dealHeader" onClick={() => setTab?.("catalog")} role="button" tabIndex={0}>
            <div className="dealHeaderLeft">
              <div className="dealHit">🆕</div>
              <div>
                <div className="dealTitle">Yangilik</div>
                <div className="dealSub">Yangi kelgan mahsulotlar</div>
              </div>
            </div>
            <button className="dealGo" type="button" onClick={() => setTab?.("catalog")}>›</button>
          </div>

          <div className="dealScroll">
            {newList.map((p) => (
              <div
                className="dealCard"
                key={p.id}
                onClick={() => onOpenProduct?.(p)}
                role="button"
                tabIndex={0}
              >
                <div className="dealImg">
                  <img
                    src={p.image_url}
                    onError={(e)=>{e.currentTarget.src="/img/placeholder.png"}}
                    alt=""
                  />
                </div>

                <div className="dealPriceNew">
                  {p.price_local}
                </div>

                <div className="dealName">
                  {p.name}

                  <div className="pBadge">
                    Yangi
                  </div>

                  <div className="pPrice">
                    {getPriceText(p)}
                  </div>

                  <div className="pStock">
                    {getStockText(p)}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {/* GRID */}

            <div className="grid">
        {list.map((p) => {
          const hasSale = !!p?.sale?.enabled && !p?.personal?.enabled;

          const newPrice = hasSale ? (p.sale.price_local_new || p.price_local) : p.price_local;
          const oldPrice = hasSale ? (p.sale.price_local_old || p.price_local) : null;

          return (
            <div
              className={`card ${hasSale ? "saleCard" : ""}`}
              key={p.id}
              onClick={() => onOpenProduct?.(p)}
              role="button"
              tabIndex={0}
            >
              {hasSale ? (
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

              <div className="imgBox">
                <img className="prodImg" src={p.image_url} alt="" />
              </div>

              <button
                className="plusBtnX"
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onQuickAdd?.(p.id);
                }}
              >
                +
              </button>

              {hasSale ? (
                <div className="priceWrap">
                  <div className="price priceNew">{newPrice}</div>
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

      <CartPill setTab={setTab} totalText={totalText} />
      <Navbar tab="home" setTab={setTab} />
    </div>
  );
}


/* AUTO price-stock: add CSS for .pPrice .pStock .pBadge if needed */
