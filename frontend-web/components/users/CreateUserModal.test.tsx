// @vitest-environment jsdom
import React from "react";
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { CreateUserModal } from "./CreateUserModal";
import { UserRole } from "@/lib/types/domain";

afterEach(cleanup);

describe("CreateUserModal", () => {
  it("validates password length >= 8 before submitting", async () => {
    const onCreate = vi.fn();
    render(<CreateUserModal isOpen={true} onClose={vi.fn()} onCreate={onCreate} />);

    fireEvent.change(screen.getByLabelText(/Nombre de usuario/i), {
      target: { value: "lucia" },
    });
    fireEvent.change(screen.getByLabelText(/Contraseña/i), { target: { value: "1234" } });
    fireEvent.click(screen.getByRole("button", { name: /Crear Usuario/i }));

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/al menos 8 caracteres/i);
    expect(onCreate).not.toHaveBeenCalled();
  });

  it("submits username payload, omits sysadmin role option, and surfaces conflict error", async () => {
    const onCreate = vi
      .fn()
      .mockRejectedValueOnce(new Error("Username already exists"))
      .mockResolvedValueOnce({
        id: "9",
        username: "lucia",
        name: "Lucia Gomez",
        email: "lucia@farmacia.com",
        role: UserRole.SUPERVISOR,
        is_active: true,
      });
    const onClose = vi.fn();

    render(<CreateUserModal isOpen={true} onClose={onClose} onCreate={onCreate} />);

    const roleSelect = screen.getByLabelText(/Rol/i) as HTMLSelectElement;
    const roleValues = Array.from(roleSelect.options).map((o) => o.value);
    expect(roleValues).not.toContain(UserRole.ADMINISTRADOR_SISTEMA);

    fireEvent.change(screen.getByLabelText(/Nombre de usuario/i), {
      target: { value: "lucia" },
    });
    fireEvent.change(screen.getByLabelText(/Contraseña/i), {
      target: { value: "Password123!" },
    });
    fireEvent.change(roleSelect, {
      target: { value: UserRole.SUPERVISOR },
    });
    fireEvent.click(screen.getByRole("button", { name: /Crear Usuario/i }));

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/already exists/i);
    expect(onClose).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /Crear Usuario/i }));
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
  });
});
