import type { Metadata } from "next";
import { Geist_Mono, Instrument_Sans, Instrument_Serif } from "next/font/google";
import "@heckle/ui/tokens.css";
import "@heckle/ui/ui.css";
import "./globals.css";
import { MswProvider } from "@/lib/mocks/msw-provider";
import { THEME_INIT_SCRIPT, ThemeProvider } from "@/components/theme-provider";

const sans = Instrument_Sans({ subsets: ["latin"], weight: ["400", "500", "600", "700"], variable: "--font-sans", display: "swap" });
const serif = Instrument_Serif({ subsets: ["latin"], weight: "400", style: ["normal", "italic"], variable: "--font-serif", display: "swap" });
const mono = Geist_Mono({ subsets: ["latin"], weight: ["400", "500"], variable: "--font-mono", display: "swap" });

export const metadata: Metadata = {
  title: { default: "Heckle", template: "%s · Heckle" },
  description: "Heckle sends AI callers to break your voice agent, then proves every failure with receipts.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="light" className={`${sans.variable} ${serif.variable} ${mono.variable}`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body>
        <ThemeProvider>
          <MswProvider>{children}</MswProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
