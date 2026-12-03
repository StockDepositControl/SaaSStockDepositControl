// @vitest-environment jsdom
import React from "react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { LoginForm, type DemoAccount } from "./LoginForm";
import LoginPage, { dynamic } from "@/app/login/page";

const mockPush = vi.fn();
const mockLogin = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush }),
}));

vi.mock("@/lib/hooks/useDataClient", () => ({
  useDataClient: () => ({ login: mockLogin }),
}));

const ACCOUNTS: DemoAccount[] = [
  { label: "Auditor", email: "auditor@example.test", password: "pw-a" },
  { label: "Supervisor", email: "supervisor@example.test", password: "pw-s" },
  { label: "Administrador", email: "admin@example.test", password: "pw-x" },
];

const DEMO_LABELS = /^(Auditor|Supervisor|Administrador)$/;

beforeEach(() => {
  mockPush.mockReset();
  mockLogin.mockReset();
});

afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
});

describe("LoginForm without demo accounts", () => {
  it.each([undefined, []])("renders no demo buttons for %s", (accounts) => {
    render(<LoginForm demoAccounts={accounts} />);
    expect(screen.queryAllByRole("button", { name: DEMO_LABELS })).toHaveLength(0);
    expect(screen.queryByText(/acceso rápido/i)).toBeNull();
    expect(screen.getByRole("button", { name: /Iniciar Sesión/i })).toBeTruthy();
  });

  it("ships no demo credential literals in the client component source", () => {
    const source = readFileSync(join(__dirname, "LoginForm.tsx"), "utf-8");
    expect(source).not.toMatch(/(auditor|supervisor|admin)@globalmedica\.com/);
    expect(source).not.toMatch(/123456/);
  });

  it("submits typed credentials and redirects", async () => {
    mockLogin.mockResolvedValueOnce(undefined);
    render(<LoginForm />);
    fireEvent.change(screen.getByLabelText(/Correo electrónico/i), {
      target: { value: "user@example.test" },
    });
    fireEvent.change(screen.getByLabelText(/^Contraseña$/), { target: { value: "secret" } });
    fireEvent.click(screen.getByRole("button", { name: /Iniciar Sesión/i }));
    await waitFor(() => expect(mockPush).toHaveBeenCalledWith("/dashboard"));
    expect(mockLogin).toHaveBeenCalledWith("user@example.test", "secret");
  });
});

describe("LoginForm with demo accounts", () => {
  it("renders one quick-login button per role", () => {
    render(<LoginForm demoAccounts={ACCOUNTS} />);
    const buttons = screen.getAllByRole("button", { name: DEMO_LABELS });
    expect(buttons.map((b) => b.textContent)).toEqual([
      "Auditor",
      "Supervisor",
      "Administrador",
    ]);
  });

  it("logs in with the selected account and redirects to /dashboard", async () => {
    mockLogin.mockResolvedValueOnce(undefined);
    render(<LoginForm demoAccounts={ACCOUNTS} />);
    fireEvent.click(screen.getByRole("button", { name: "Supervisor" }));
    await waitFor(() => expect(mockPush).toHaveBeenCalledWith("/dashboard"));
    expect(mockLogin).toHaveBeenCalledWith("supervisor@example.test", "pw-s");
  });

  it("shows the error banner and stays on /login when login fails", async () => {
    mockLogin.mockRejectedValueOnce(new Error("Credenciales inválidas"));
    render(<LoginForm demoAccounts={ACCOUNTS} />);
    fireEvent.click(screen.getByRole("button", { name: "Auditor" }));
    expect(await screen.findByText("Credenciales inválidas")).toBeTruthy();
    expect(mockPush).not.toHaveBeenCalled();
    expect(mockLogin).toHaveBeenCalledWith("auditor@example.test", "pw-a");
  });

  it("stacks demo quick-access buttons on narrow mobile viewports", () => {
    render(<LoginForm demoAccounts={ACCOUNTS} />);
    const adminButton = screen.getByRole("button", { name: "Administrador" });
    expect(adminButton.parentElement?.className).toContain("grid-cols-1");
    expect(adminButton.parentElement?.className).toContain("sm:grid-cols-3");
  });
});

describe("/login Server Component", () => {
  it("is rendered dynamically so DEMO_MODE is read at runtime", () => {
    expect(dynamic).toBe("force-dynamic");
  });

  it.each([undefined, "", "false", "TRUE", "1"])(
    "passes no demo accounts when DEMO_MODE=%s",
    (value) => {
      if (value === undefined) vi.stubEnv("DEMO_MODE", undefined as unknown as string);
      else vi.stubEnv("DEMO_MODE", value);
      const element = LoginPage() as React.ReactElement<{ demoAccounts?: DemoAccount[] }>;
      expect(element.type).toBe(LoginForm);
      expect(element.props.demoAccounts).toBeUndefined();
    },
  );

  it("passes the three seeded demo accounts when DEMO_MODE=true", () => {
    vi.stubEnv("DEMO_MODE", "true");
    const element = LoginPage() as React.ReactElement<{ demoAccounts?: DemoAccount[] }>;
    expect(element.props.demoAccounts).toEqual([
      { label: "Auditor", email: "auditor@globalmedica.com", password: "123456" },
      { label: "Supervisor", email: "supervisor@globalmedica.com", password: "123456" },
      { label: "Administrador", email: "admin@globalmedica.com", password: "123456" },
    ]);
  });
});
