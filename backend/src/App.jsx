import React, { useEffect } from "react";
import Home from "./pages/Home";
import { trackEvent, startHeartbeat, stopHeartbeat } from "./lib/tracking";

export default function App() {
  useEffect(() => {
    trackEvent("miniapp_open", {
      meta: {
        userAgent: navigator.userAgent,
        openedAt: new Date().toISOString(),
      },
    });

    startHeartbeat(30000);

    return () => {
      stopHeartbeat();
    };
  }, []);

  return <Home />;
}
