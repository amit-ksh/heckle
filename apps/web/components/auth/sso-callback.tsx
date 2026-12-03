"use client";

import { HandleSSOCallback } from "@clerk/nextjs";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { BootLoader } from "@heckle/ui";
import { CLERK_KEY, HOME_PATH, SIGN_IN_PATH, SIGN_UP_PATH, safeRedirect } from "@/lib/auth/config";
import { REDIRECT_KEY } from "@/lib/auth/use-auth-flow";

function destination(): string {
  try {
    return safeRedirect(sessionStorage.getItem(REDIRECT_KEY));
  } catch {
    return HOME_PATH;
  }
}

/** Google OAuth returns here; Clerk finishes the session, then sends the user into the app. */
export function SsoCallback() {
  const router = useRouter();
  useEffect(() => {
    if (!CLERK_KEY) router.replace(HOME_PATH);
  }, [router]);

  return (
    <>
      <BootLoader label="Finishing sign-in" height={480} />
      {CLERK_KEY ? (
        <HandleSSOCallback
          navigateToApp={({ decorateUrl }) => {
            const url = decorateUrl(destination());
            if (url.startsWith("http")) window.location.href = url;
            else router.replace(url);
          }}
          navigateToSignIn={() => router.replace(SIGN_IN_PATH)}
          navigateToSignUp={() => router.replace(SIGN_UP_PATH)}
        />
      ) : null}
    </>
  );
}
