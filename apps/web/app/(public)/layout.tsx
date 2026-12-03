import { PublicNav } from "@/components/public/public-nav";
import { QueryProvider } from "@/lib/query-provider";
import { MswProvider } from "@/lib/mocks/msw-provider";
import "@/components/public/public.css";

/** Signed-out pages: no app shell, no auth provider. Only the API client and (in mock mode) MSW. */
export default function PublicLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <PublicNav />
      <MswProvider>
        <QueryProvider>{children}</QueryProvider>
      </MswProvider>
    </>
  );
}
