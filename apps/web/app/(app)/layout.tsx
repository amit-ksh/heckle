import { AuthProvider } from "@/components/auth/auth-provider";
import { AppShell } from "@/components/shell/app-shell";
import { QueryProvider } from "@/lib/query-provider";
import { MswProvider } from "@/lib/mocks/msw-provider";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthProvider>
      <MswProvider>
        <QueryProvider>
          <AppShell>{children}</AppShell>
        </QueryProvider>
      </MswProvider>
    </AuthProvider>
  );
}
