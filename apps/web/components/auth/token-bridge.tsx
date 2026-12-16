"use client";

import { useEffect } from "react";
import { setTokenGetter } from "@/lib/api/client";
import { useAppAuth } from "@/lib/auth/use-app-auth";

/** Gives the API client access to the current session token. Renders nothing. */
export function TokenBridge() {
  const { getToken } = useAppAuth();
  useEffect(() => {
    setTokenGetter(getToken);
  }, [getToken]);
  return null;
}
