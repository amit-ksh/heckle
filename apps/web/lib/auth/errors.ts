/** Plain-language messages for the Amplify auth errors people actually hit. Matches on the stable `code`. */
export function describeAuthError(err: unknown): string {
  const e = err as { code?: unknown; status?: unknown; message?: unknown; retryAfter?: unknown } | null;
  const code = typeof e?.code === "string" ? e.code.toUpperCase() : "";
  switch (code) {
    case "INVALID_EMAIL_OR_PASSWORD":
    case "INVALID_CREDENTIALS":
    case "INVALID_PASSWORD":
      return "That email and password don't match. Check them and try again.";
    case "USER_ALREADY_EXISTS_USE_ANOTHER_EMAIL":
    case "USER_ALREADY_EXISTS":
      return "An account already uses that email. Sign in instead.";
    case "PASSWORD_TOO_SHORT":
      return "That password is too short. Use at least 10 characters.";
    case "PASSWORD_TOO_LONG":
      return "That password is too long.";
    case "INVALID_EMAIL":
      return "Enter a valid email address.";
    case "INVALID_TOKEN":
    case "TOKEN_EXPIRED":
      return "This reset link has expired or was already used. Request a new one.";
    case "EMAIL_NOT_VERIFIED":
      return "Verify your email first. Check your inbox for the link we sent.";
  }
  if (e?.status === 0) return "Can't reach Heckle right now. Check your connection and try again.";
  if (e?.status === 429) {
    const wait = typeof e.retryAfter === "number" ? ` in ${e.retryAfter} seconds` : " in a minute";
    return `Too many attempts. Try again${wait}.`;
  }
  return "Something went wrong. Try again.";
}
