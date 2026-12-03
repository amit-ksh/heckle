/** Normalise user input to E.164 (+, country code, up to 15 digits), or null if invalid. */
export function toE164(input: string): string | null {
  const cleaned = input.replace(/[\s().-]/g, "");
  return /^\+[1-9]\d{6,14}$/.test(cleaned) ? cleaned : null;
}
