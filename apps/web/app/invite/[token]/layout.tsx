import { AuthProvider } from "@/components/auth/auth-provider";
import { QueryProvider } from "@/lib/query-provider";
import { MswProvider } from "@/lib/mocks/msw-provider";

/** Invite links are public (the page asks you to sign in itself), so there is no app shell. */
export default function InviteLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthProvider>
      <MswProvider>
        <QueryProvider>{children}</QueryProvider>
      </MswProvider>
    </AuthProvider>
  );
}
