// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import { Sidebar } from "./Sidebar";
import { UserRole } from "@/lib/types/domain";

let mockRole: UserRole = UserRole.AUDITOR;

vi.mock("@/lib/hooks/useDataClient", () => ({
  useDataClient: () => ({
    currentUser: { id: "U1", username: "testuser", name: "Test User", role: mockRole },
    currentRole: mockRole,
    logout: vi.fn(),
  }),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/dashboard",
}));

afterEach(cleanup);

describe("Sidebar role-based navigation", () => {
  it("hides audit & users for ADMINISTRADOR, shows Reportes and Perfil", () => {
    mockRole = UserRole.ADMINISTRADOR;
    render(<Sidebar />);
    expect(screen.queryByText("Auditoría de Stock")).toBeNull();
    expect(screen.queryByText("Gestión Usuarios")).toBeNull();
    expect(screen.getByText("Reportes")).toBeTruthy();
    expect(screen.getByText("Perfil")).toBeTruthy();
  });

  it("shows Gestión Usuarios & Perfil for ADMINISTRADOR_SISTEMA, hides Audit & Reportes", () => {
    mockRole = UserRole.ADMINISTRADOR_SISTEMA;
    render(<Sidebar />);
    expect(screen.queryByText("Auditoría de Stock")).toBeNull();
    expect(screen.queryByText("Reportes")).toBeNull();
    expect(screen.getByText("Gestión Usuarios")).toBeTruthy();
    expect(screen.getByText("Perfil")).toBeTruthy();
    expect(screen.getByText("Administrador de sistema")).toBeTruthy();
  });

  it.each([UserRole.SUPERVISOR, UserRole.AUDITOR])(
    "shows audit & Perfil and hides Reportes & Gestión Usuarios for %s",
    (role) => {
      mockRole = role;
      render(<Sidebar />);
      expect(screen.getByText("Auditoría de Stock")).toBeTruthy();
      expect(screen.getByText("Perfil")).toBeTruthy();
      expect(screen.queryByText("Reportes")).toBeNull();
      expect(screen.queryByText("Gestión Usuarios")).toBeNull();
    }
  );
});
