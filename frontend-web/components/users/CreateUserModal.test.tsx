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

    fireEvent.change(screen.getByLabelText(/Nombre/i), { target: { value: "Lucia" } });
    fireEvent.change(screen.getByLabelText(/Apellido/i), { target: { value: "Gomez" } });
    fireEvent.change(screen.getByLabelText(/Correo electrónico/i), {
      target: { value: "lucia@farmacia.com" },
    });
    fireEvent.change(screen.getByLabelText(/Contraseña/i), { target: { value: "1234" } });
    fireEvent.click(screen.getByRole("button", { name: /Crear Usuario/i }));

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/al menos 8 caracteres/i);
    expect(onCreate).not.toHaveBeenCalled();
  });

  it("submits valid payload and surfaces duplicate email error cleanly", async () => {
    const onCreate = vi
      .fn()
      .mockRejectedValueOnce(new Error("A user with email 'dup@farmacia.com' already exists"))
      .mockResolvedValueOnce({
        id: "9",
        name: "Lucia Gomez",
        email: "lucia@farmacia.com",
        role: UserRole.AUDITOR,
        is_active: true,
      });
    const onClose = vi.fn();

    render(<CreateUserModal isOpen={true} onClose={onClose} onCreate={onCreate} />);

    fireEvent.change(screen.getByLabelText(/Nombre/i), { target: { value: "Lucia" } });
    fireEvent.change(screen.getByLabelText(/Apellido/i), { target: { value: "Gomez" } });
    fireEvent.change(screen.getByLabelText(/Correo electrónico/i), {
      target: { value: "dup@farmacia.com" },
    });
    fireEvent.change(screen.getByLabelText(/Contraseña/i), {
      target: { value: "Password123!" },
    });
    fireEvent.change(screen.getByLabelText(/Rol/i), {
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
