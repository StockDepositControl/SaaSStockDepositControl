// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import React from "react";
import UsersPage from "./page";
import { UserRole, MockUser, Branch } from "@/lib/types/domain";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/users",
}));

const mockUseDataClient = vi.fn();
vi.mock("@/lib/hooks/useDataClient", () => ({
  useDataClient: () => mockUseDataClient(),
}));

afterEach(cleanup);

describe("UsersPage (Exclusive System Administrator Management)", () => {
  const mockSysAdminUser: MockUser = {
    id: "1",
    username: "sysadmin",
    email: "sysadmin@example.com",
    name: "SysAdmin User",
    role: UserRole.ADMINISTRADOR_SISTEMA,
    is_active: true,
    tenant_id: 1,
    branch_id: 1,
  };

  const mockBranches: Branch[] = [
    { id_branch: 1, tenant_id: 1, description: "Sucursal Centro" },
    { id_branch: 2, tenant_id: 1, description: "Sucursal Norte" },
  ];

  const mockUsersList: MockUser[] = [
    mockSysAdminUser,
    {
      id: "2",
      username: "auditor1",
      email: "",
      name: "auditor1",
      role: UserRole.AUDITOR,
      is_active: true,
      tenant_id: 1,
      branch_id: 1,
    },
    {
      id: "3",
      username: "jdoe_pending",
      email: "",
      name: "jdoe_pending",
      role: UserRole.AUDITOR,
      is_active: false,
      tenant_id: 1,
      branch_id: null,
    },
  ];

  let mockClient: {
    getUsers: ReturnType<typeof vi.fn>;
    getBranches: ReturnType<typeof vi.fn>;
    updateUserStatus: ReturnType<typeof vi.fn>;
    updateUserRole: ReturnType<typeof vi.fn>;
    updateUserBranch: ReturnType<typeof vi.fn>;
    createUser: ReturnType<typeof vi.fn>;
  };

  beforeEach(() => {
    vi.clearAllMocks();
    mockClient = {
      getUsers: vi.fn().mockResolvedValue(mockUsersList),
      getBranches: vi.fn().mockResolvedValue(mockBranches),
      updateUserStatus: vi.fn().mockResolvedValue({}),
      updateUserRole: vi.fn().mockResolvedValue({}),
      updateUserBranch: vi.fn().mockResolvedValue({}),
      createUser: vi.fn().mockResolvedValue({}),
    };
  });

  it.each([UserRole.ADMINISTRADOR, UserRole.SUPERVISOR, UserRole.AUDITOR])(
    "renders 'Acceso Restringido' when user role is %s",
    (role) => {
      mockUseDataClient.mockReturnValue({
        currentUser: { id: "2", username: "non_sys", role, name: "Non SysAdmin" },
        currentRole: role,
        client: mockClient,
      });

      render(<UsersPage />);

      expect(screen.getByText("Acceso Restringido")).toBeDefined();
      expect(mockClient.getUsers).not.toHaveBeenCalled();
    }
  );

  it("renders locked SysAdmin badge, hides sysadmin from role dropdown, and allows assigning branch", async () => {
    mockUseDataClient.mockReturnValue({
      currentUser: mockSysAdminUser,
      currentRole: UserRole.ADMINISTRADOR_SISTEMA,
      client: mockClient,
    });

    render(<UsersPage />);

    await waitFor(() => {
      expect(screen.getByText("jdoe_pending")).toBeDefined();
    });

    expect(screen.getByText("Tú")).toBeDefined();
    // SysAdmin row has locked badge instead of editable role select
    expect(screen.queryByLabelText("Rol para sysadmin")).toBeNull();
    expect(screen.getAllByText(/Administrador de sistema/i).length).toBeGreaterThan(0);

    // Other users' role dropdown does NOT offer ADMINISTRADOR_SISTEMA
    const auditorRoleSelect = screen.getByLabelText("Rol para auditor1") as HTMLSelectElement;
    const optionValues = Array.from(auditorRoleSelect.options).map((o) => o.value);
    expect(optionValues).not.toContain(UserRole.ADMINISTRADOR_SISTEMA);
    expect(optionValues).toEqual([
      UserRole.ADMINISTRADOR,
      UserRole.SUPERVISOR,
      UserRole.AUDITOR,
    ]);

    // Assign branch to pending user
    const branchSelect = screen.getByLabelText(
      "Sucursal para jdoe_pending"
    ) as HTMLSelectElement;
    fireEvent.change(branchSelect, { target: { value: "2" } });
    expect(mockClient.updateUserBranch).toHaveBeenCalledWith("3", 2);

    // Self deactivation disabled
    const selfDeactivateBtn = screen.getByLabelText(
      "Desactivar usuario sysadmin"
    ) as HTMLButtonElement;
    expect(selfDeactivateBtn.disabled).toBe(true);
  });

  it("handles status toggle rollback and surfaces error alert on failure", async () => {
    mockClient.updateUserStatus.mockRejectedValueOnce(
      new Error("Branch assignment is required before activating a supervisor or auditor")
    );

    mockUseDataClient.mockReturnValue({
      currentUser: mockSysAdminUser,
      currentRole: UserRole.ADMINISTRADOR_SISTEMA,
      client: mockClient,
    });

    render(<UsersPage />);

    await waitFor(() => {
      expect(screen.getByText("jdoe_pending")).toBeDefined();
    });

    fireEvent.click(screen.getByLabelText("Reactivar usuario jdoe_pending"));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeDefined();
      expect(screen.getByText(/Branch assignment is required/i)).toBeDefined();
    });
  });
});
