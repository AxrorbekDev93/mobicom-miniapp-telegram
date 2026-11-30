import Debt from "../screens/Debt";

export default function Home() {
  const tg = window.Telegram?.WebApp;
  const telegramId =
    tg?.initDataUnsafe?.user?.id ||
    new URLSearchParams(window.location.search).get("telegram_id") ||
    "";

  return (
    <Debt
      setTab={() => {}}
      totalText=""
      telegramId={telegramId}
    />
  );
}
