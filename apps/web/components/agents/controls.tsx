import { forwardRef, useId } from "react";
import { Icon } from "@heckle/ui";

interface Shared {
  label: string;
  hint?: string;
  error?: string;
}

function Wrap({ label, hint, error, id, children }: Shared & { id: string; children: React.ReactNode }) {
  return (
    <div className={`hk-field${error ? " has-error" : ""}`}>
      <label className="hk-field__label" htmlFor={id}>
        {label}
      </label>
      {children}
      {error ? (
        <span className="hk-field__error" id={`${id}-msg`} role="alert">
          <Icon name="alert" size={14} />
          {error}
        </span>
      ) : hint ? (
        <span className="hk-field__hint" id={`${id}-msg`}>
          {hint}
        </span>
      ) : null}
    </div>
  );
}

/** Textarea styled like @heckle/ui's Field (the library has no multi-line field). */
export const TextAreaField = forwardRef<HTMLTextAreaElement, Shared & React.TextareaHTMLAttributes<HTMLTextAreaElement>>(function TextAreaField(
  { label, hint, error, rows = 4, ...rest },
  ref,
) {
  const id = useId();
  return (
    <Wrap label={label} hint={hint} error={error} id={id}>
      <textarea
        ref={ref}
        id={id}
        rows={rows}
        className="hk-input hk-textarea"
        aria-invalid={error ? true : undefined}
        aria-describedby={error || hint ? `${id}-msg` : undefined}
        {...rest}
      />
    </Wrap>
  );
});

export function SelectField({ label, hint, error, children, ...rest }: Shared & React.SelectHTMLAttributes<HTMLSelectElement>) {
  const id = useId();
  return (
    <Wrap label={label} hint={hint} error={error} id={id}>
      <select id={id} className="hk-input hk-select" aria-describedby={error || hint ? `${id}-msg` : undefined} {...rest}>
        {children}
      </select>
    </Wrap>
  );
}

/** One entry per non-empty line. */
export function lines(value: string): string[] {
  return value
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
}
