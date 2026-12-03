import Link from "next/link";
import { Button, Eyebrow, Frame, Icon, type IconName } from "@heckle/ui";

interface Props {
  icon: IconName;
  title: string;
  body: string;
  action?: { label: string; href: string };
}

/** Shown wherever a list has nothing in it yet. */
export function EmptyState({ icon, title, body, action }: Props) {
  return (
    <Frame bare className="empty">
      <div className="empty__inner" data-testid="empty-state">
        <span className="empty__icon" aria-hidden="true">
          <Icon name={icon} size={28} strokeWidth={1.5} />
        </span>
        <Eyebrow>Nothing here yet</Eyebrow>
        <h2 className="empty__title">{title}</h2>
        <p className="empty__body">{body}</p>
        {action ? (
          <Button as={Link} href={action.href} variant="secondary" size="m">
            {action.label}
          </Button>
        ) : null}
      </div>
    </Frame>
  );
}
