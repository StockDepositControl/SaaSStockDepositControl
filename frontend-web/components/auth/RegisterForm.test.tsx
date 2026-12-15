// @vitest-environment jsdom
import React from "react";
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { RegisterForm } from "./RegisterForm";
import { UserRole } from "@/lib/types/domain";

const mockRegister = vi.fn();

vi.mock("@/lib/hooks/useDataClient", () => ({
  useDataClient: () => ({
    client: {
      register: mockRegister,
    },
  }),
}));

beforeEach(() => {
  mockRegister.mockReset();
});

afterEach(() => {
  cleanup();
});

describe("RegisterForm", () => {
  it("blocks submit with inline error when passwords do not match", async () => {
    render(<RegisterForm />);
    fireEvent.change(screen.getByLabelText(/Nombre de usuario/i), {
      target: { value: "jdoe" },
    });
    fireEvent.change(screen.getByLabelText(/^Contraseña$/), {
      target: { value: "Password123" },
    });
    fireEvent.change(screen.getByLabelText(/Confirmar contraseña/i), {
      target: { value: "Different123" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Crear cuenta/i }));

    expect(await screen.findByText(/Las contraseñas no coinciden/i)).toBeTruthy();
    expect(mockRegister).not.toHaveBeenCalled();
  });

  it("submits valid registration and displays pending-activation confirmation", async () => {
    mockRegister.mockResolvedValueOnce({
      user_id: 50,
      username: "jdoe",
      roles: [UserRole.AUDITOR],
      is_active: false,
      branch_id: null,
      message: "Pending activation",
    });

    render(<RegisterForm />);
    fireEvent.change(screen.getByLabelText(/Nombre de usuario/i), {
      target: { value: "jdoe" },
    });
    fireEvent.change(screen.getByLabelText(/^Contraseña$/), {
      target: { value: "Password123" },
    });
    fireEvent.change(screen.getByLabelText(/Confirmar contraseña/i), {
      target: { value: "Password123" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Crear cuenta/i }));

    await waitFor(() =>
      expect(mockRegister).toHaveBeenCalledWith({
        username: "jdoe",
        password: "Password123",
        confirm_password: "Password123",
      })
    );

    expect(await screen.findByText(/Auditor/i)).toBeTruthy();
    expect(screen.getByText(/Administrador de sistema/i)).toBeTruthy();
    expect(
      screen.getByRole("link", { name: /Ir a Iniciar sesión/i }).getAttribute("href")
    ).toBe("/login");
  });
});
