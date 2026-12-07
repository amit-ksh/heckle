import { Fragment } from "react";

/** Tokens the redactor leaves behind, e.g. [PHONE], [EMAIL], [CARD]. */
const TOKEN = /(\[[A-Z][A-Z_]{1,20}\])/g;

/** Text with each redaction token drawn as a quiet chip, so it's clear that something was removed on purpose. */
export function Redacted({ text }: { text: string }) {
  return (
    <>
      {text.split(TOKEN).map((part, i) =>
        i % 2 === 1 ? (
          <span key={i} className="rd-chip" data-testid="redaction" title="Personal data, redacted before analysis">
            {part}
          </span>
        ) : (
          <Fragment key={i}>{part}</Fragment>
        ),
      )}
    </>
  );
}
