import { LoginForm, type DemoAccount } from "@/components/auth/LoginForm";

// Read DEMO_MODE per request so the same production image can enable demo
// quick-login at runtime without a rebuild.
export const dynamic = "force-dynamic";

// Server-only: these seeded demo credentials reach the client exclusively as
// props when DEMO_MODE=true, never through the client bundle.
const DEMO_ACCOUNTS: DemoAccount[] = [
  { label: "Auditor", email: "auditor@globalmedica.com", password: "123456" },
  { label: "Supervisor", email: "supervisor@globalmedica.com", password: "123456" },
  { label: "Administrador", email: "admin@globalmedica.com", password: "123456" },
];

export default function LoginPage() {
  const demoAccounts = process.env.DEMO_MODE === "true" ? DEMO_ACCOUNTS : undefined;
  return <LoginForm demoAccounts={demoAccounts} />;
}
