import type { FieldProps } from "./types";
import { Icon } from "./icon";
import { cx } from "./utils";

export function Field({ label, hint, error, id, mono, className, ...rest }: FieldProps) {
  const fieldId = id || `hk-f-${String(label || "field").toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
  return (
    <label className={cx("hk-field", error && "has-error", className)} htmlFor={fieldId}>
      {label ? <span className="hk-field__label">{label}</span> : null}
      <input id={fieldId} className={cx("hk-input", mono && "hk-input--mono")} aria-invalid={error ? true : undefined} {...rest} />
      {error ? (
        <span className="hk-field__error">
          <Icon name="alert" size={14} />
          {error}
        </span>
      ) : hint ? (
        <span className="hk-field__hint">{hint}</span>
      ) : null}
    </label>
  );
}
