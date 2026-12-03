import type { Metadata } from "next";
import { Showcase } from "./showcase";

export const metadata: Metadata = { title: "UI showcase" };

export default function UiPage() {
  return <Showcase />;
}
