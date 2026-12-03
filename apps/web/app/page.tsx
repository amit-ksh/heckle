import Link from "next/link";
import { Eyebrow, Icon, Logo } from "@heckle/ui";

export default function Home() {
  return (
    <main className="page">
      <Logo size={32} />
      <Eyebrow index="001">Voice agent QA</Eyebrow>
      <h1 className="page__title">
        Get heckled <span className="hk-serif">before</span> your customers do.
      </h1>
      <p className="page__lede">The product UI is on its way. The design system is ready to browse.</p>
      <div>
        <Link href="/ui" className="hk-btn hk-btn--primary hk-btn--m" style={{ textDecoration: "none" }}>
          <span>Open the UI showcase</span>
          <span className="hk-btn__arrow" style={{ display: "inline-flex" }}>
            <Icon name="arrow" />
          </span>
        </Link>
      </div>
    </main>
  );
}
