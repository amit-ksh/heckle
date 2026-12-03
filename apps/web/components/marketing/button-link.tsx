import Link from "next/link";
import type { ComponentProps } from "react";
import { Icon, type ButtonProps } from "@heckle/ui";

type Props = Pick<ButtonProps, "variant" | "size" | "icon" | "arrow"> & Omit<ComponentProps<typeof Link>, "className">;

/** Link that carries the @heckle/ui Button classes (Button has no href support yet). */
export function ButtonLink({ variant = "primary", size = "l", icon, arrow, children, ...rest }: Props) {
  return (
    <Link {...rest} className={`hk-btn hk-btn--${variant} hk-btn--${size}`} style={{ textDecoration: "none" }}>
      {icon ? (
        <span style={{ display: "inline-flex" }}>
          <Icon name={icon} />
        </span>
      ) : null}
      <span>{children}</span>
      {arrow ? (
        <span className="hk-btn__arrow" style={{ display: "inline-flex" }}>
          <Icon name="arrow" />
        </span>
      ) : null}
    </Link>
  );
}
