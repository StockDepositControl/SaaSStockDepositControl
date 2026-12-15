// @vitest-environment jsdom
import React from "react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import ProfilePage from "./page";
import { UserRole } from "@/lib/types/domain";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/profile",
}));

const mockGetProfile = vi.fn();
const mockUpdateProfileCredentials = vi.fn();
const mockLogout = vi.fn();

vi.mock("@/lib/hooks/useDataClient", () => ({
  useDataClient: () => ({
    currentUser: {
      id: "10",
      username: "jdoe",
      name: "jdoe",
      email: "",
      role: UserRole.AUDITOR,
      branch_id: 2,
      is_active: true,
    },
    currentRole: UserRole.AUDITOR,
    client: {
      getProfile: mockGetProfile,
      updateProfileCredentials: mockUpdateProfileCredentials,
    },
    logout: mockLogout,
  }),
}));

beforeEach(() => {
  vi.clearAllMocks();
  mockGetProfile.mockResolvedValue({
    id: "10",
    username: "jdoe",
    name: "jdoe",
    email: "",
    role: UserRole.AUDITOR,
    branch_id: 2,
    is_active: true,
  });
});

afterEach(cleanup);

describe("ProfilePage (/profile)", () => {
  it("loads and displays current username, role, and branch", async () => {
    render(<ProfilePage />);
    await waitFor(() => {
      expect(mockGetProfile).toHaveBeenCalledTimes(1);
    });
    expect(screen.getAllByText("jdoe").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Auditor/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/Sucursal #2/i)).toBeTruthy();
  });

  it("updates credentials and surfaces errors without logging out", async () => {
    mockUpdateProfileCredentials
      .mockRejectedValueOnce(new Error("Invalid current password"))
      .mockResolvedValueOnce({
        id: "10",
        username: "jdoe_new",
        name: "jdoe_new",
        email: "",
        role: UserRole.AUDITOR,
        branch_id: 2,
        is_active: true,
      });

    render(<ProfilePage />);
    await waitFor(() => expect(mockGetProfile).toHaveBeenCalled());

    fireEvent.change(screen.getByLabelText(/Contraseña actual/i), {
      target: { value: "WrongPass" },
    });
    fireEvent.change(screen.getByLabelText(/Nuevo nombre de usuario/i), {
      target: { value: "jdoe_new" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Guardar cambios/i }));

    expect(await screen.findByText(/Invalid current password/i)).toBeTruthy();
    expect(mockLogout).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(/Contraseña actual/i), {
      target: { value: "CorrectPass1" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Guardar cambios/i }));

    await waitFor(() =>
      expect(mockUpdateProfileCredentials).toHaveBeenLastCalledWith({
        current_password: "CorrectPass1",
        username: "jdoe_new",
      })
    );
    expect(await screen.findByText(/Datos de acceso actualizados/i)).toBeTruthy();
    expect(mockLogout).not.toHaveBeenCalled();
  });
});
