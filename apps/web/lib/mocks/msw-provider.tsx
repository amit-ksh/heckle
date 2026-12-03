"use client";

import { useEffect, useState } from "react";

const ENABLED = process.env.NEXT_PUBLIC_USE_MOCKS === "true";

/** Starts the MSW service worker when NEXT_PUBLIC_USE_MOCKS=true, and holds rendering until it is ready. */
export function MswProvider({ children }: { children: React.ReactNode }) {
  const [ready, setReady] = useState(!ENABLED);

  useEffect(() => {
    if (!ENABLED) return;
    let cancelled = false;
    import("./browser")
      .then(({ worker }) => worker.start({ onUnhandledRequest: "bypass" }))
      .finally(() => {
        if (!cancelled) setReady(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return ready ? <>{children}</> : null;
}
