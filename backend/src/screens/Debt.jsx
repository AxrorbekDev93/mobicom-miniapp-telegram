import { useEffect, useState } from "react";
import "../styles/ui.css";
import Navbar from "../components/Navbar";
import CartPill from "../components/CartPill";
import { debts } from "../lib/api";

function fmt(v) {
  return new Intl.NumberFormat("ru-RU").format(Number(v || 0));
}

export default function Debt({ setTab, totalText, telegramId }) {
  const [loading, setLoading] = useState(true);
  const [data, setData] = useState(null);

  useEffect(() => {
    let mounted = true;

    async function load() {
      try {
        const res = await debts(telegramId);
        if (mounted) setData(res);
      } catch (e) {
        console.error(e);
      } finally {
        if (mounted) setLoading(false);
      }
    }

    if (telegramId) load();

    return () => {
      mounted = false;
    };
  }, [telegramId]);

  const summary = data?.summary || {};
  const activeDebts = data?.active_debts || [];
  const closedDebts = data?.closed_debts || [];

  return (
    <div className="page">
      <div className="header">
        <div style={{ fontWeight: 900, fontSize: 22 }}>
          Qarzdorlik
        </div>

        <button
          className="profileBtn"
          type="button"
          onClick={() => setTab("home")}
        >
          ×
        </button>
      </div>

      <div style={{ padding: "12px 16px 120px" }}>
        <div
          style={{
            background: "#111",
            color: "#fff",
            borderRadius: 18,
            padding: 18,
            marginBottom: 18,
          }}
        >
          <div style={{ opacity: 0.7, fontSize: 13 }}>
            Umumiy qarzdorlik
          </div>

          <div
            style={{
              fontSize: 30,
              fontWeight: 900,
              marginTop: 4,
            }}
          >
            ${fmt(summary.total_debt)}
          </div>

          <div
            style={{
              marginTop: 14,
              opacity: 0.8,
              fontSize: 13,
            }}
          >
            Yaqin to‘lov: ${fmt(summary.upcoming_payment)}
          </div>
        </div>

        {loading ? (
          <div>Yuklanmoqda...</div>
        ) : (
          <>
            <div
              style={{
                fontWeight: 800,
                marginBottom: 12,
                fontSize: 16,
              }}
            >
              Aktiv qarzlar
            </div>

            {activeDebts.length === 0 ? (
              <div style={{ opacity: 0.7, marginBottom: 24 }}>
                Aktiv qarzdorlik mavjud emas
              </div>
            ) : (
              activeDebts.map((d, i) => (
                <div
                  key={i}
                  style={{
                    border: "1px solid #eee",
                    borderRadius: 16,
                    padding: 14,
                    marginBottom: 12,
                    background: "#fff",
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      marginBottom: 8,
                    }}
                  >
                    <div style={{ fontWeight: 700 }}>
                      {d.store || "Mobicom"}
                    </div>

                    <div
                      style={{
                        color: "#e53935",
                        fontWeight: 800,
                      }}
                    >
                      ${fmt(d.remaining)}
                    </div>
                  </div>

                  <div style={{ fontSize: 13, opacity: 0.7 }}>
                    Muddat: {d.due_date || "-"}
                  </div>
                </div>
              ))
            )}

            {closedDebts.length > 0 && (
              <>
                <div
                  style={{
                    fontWeight: 800,
                    marginTop: 28,
                    marginBottom: 12,
                    fontSize: 16,
                  }}
                >
                  Yopilgan qarzlar
                </div>

                {closedDebts.map((d, i) => (
                  <div
                    key={i}
                    style={{
                      border: "1px solid #eee",
                      borderRadius: 16,
                      padding: 14,
                      marginBottom: 12,
                      background: "#fafafa",
                      opacity: 0.75,
                    }}
                  >
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                      }}
                    >
                      <div style={{ fontWeight: 700 }}>
                        {d.store || "Mobicom"}
                      </div>

                      <div
                        style={{
                          color: "#43a047",
                          fontWeight: 800,
                        }}
                      >
                        To‘langan
                      </div>
                    </div>
                  </div>
                ))}
              </>
            )}
          </>
        )}
      </div>

      <CartPill setTab={setTab} totalText={totalText} />
      <Navbar tab="debt" setTab={setTab} />
    </div>
  );
}
