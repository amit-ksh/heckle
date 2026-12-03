import { Eyebrow } from "@heckle/ui";

interface Props {
  index?: string;
  eyebrow: string;
  title: string;
  description?: string;
  /** Right-hand slot: buttons, status, badges. */
  actions?: React.ReactNode;
}

/** Page title block used by every app route. */
export function PageHeader({ index, eyebrow, title, description, actions }: Props) {
  return (
    <header className="pagehead">
      <div className="pagehead__text">
        <Eyebrow index={index}>{eyebrow}</Eyebrow>
        <h1 className="pagehead__title">{title}</h1>
        {description ? <p className="pagehead__desc">{description}</p> : null}
      </div>
      {actions ? <div className="pagehead__actions">{actions}</div> : null}
    </header>
  );
}
