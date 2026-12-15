"use client";

import React, { useState, useEffect, useMemo } from "react";
import { useDataClient } from "@/lib/hooks/useDataClient";
import { DemoShell } from "@/components/layout/DemoShell";
import { UserRole, MockUser, CreateUserInput, Branch } from "@/lib/types/domain";
import { CreateUserModal } from "@/components/users/CreateUserModal";
import {
  AlertCircle,
  Plus,
  MinusCircle,
  Check,
  Info,
  AlertTriangle,
  X,
  ShieldCheck,
} from "lucide-react";

export default function UsersPage() {
  const { currentRole, currentUser, client } = useDataClient();
  const isSysAdmin = currentRole === UserRole.ADMINISTRADOR_SISTEMA;

  const [users, setUsers] = useState<MockUser[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [actionError, setActionError] = useState<string | null>(null);
  const [isCreateModalOpen, setIsCreateModalOpen] = useState<boolean>(false);

  useEffect(() => {
    if (!isSysAdmin) return;
    const tenantId = currentUser?.tenant_id ?? 1;
    const fetchBranches = client.getBranches
      ? client.getBranches(tenantId).catch(() => [] as Branch[])
      : Promise.resolve([] as Branch[]);

    Promise.all([client.getUsers(true), fetchBranches])
      .then(([loadedUsers, loadedBranches]) => {
        setUsers(loadedUsers);
        setBranches(loadedBranches);
      })
      .catch((err: unknown) => {
        const message =
          err instanceof Error ? err.message : "Error al cargar la lista de usuarios";
        setActionError(message);
      })
      .finally(() => setLoading(false));
  }, [client, isSysAdmin, currentUser?.tenant_id]);

  const totalUsers = users.length;
  const activeUsers = useMemo(
    () => users.filter((u) => u.is_active !== false).length,
    [users]
  );
  const inactiveUsers = useMemo(
    () => users.filter((u) => u.is_active === false).length,
    [users]
  );
  const auditors = useMemo(
    () => users.filter((u) => u.role === UserRole.AUDITOR).length,
    [users]
  );
  const supervisors = useMemo(
    () => users.filter((u) => u.role === UserRole.SUPERVISOR).length,
    [users]
  );
  const administrators = useMemo(
    () => users.filter((u) => u.role === UserRole.ADMINISTRADOR).length,
    [users]
  );

  const handleToggleStatus = async (userId: string) => {
    const targetUser = users.find((u) => u.id === userId);
    if (!targetUser) return;

    const previousStatus = targetUser.is_active !== false;
    const newStatus = !previousStatus;

    setUsers((prev) =>
      prev.map((u) => (u.id === userId ? { ...u, is_active: newStatus } : u))
    );
    setActionError(null);

    try {
      await client.updateUserStatus(userId, newStatus);
    } catch (err: unknown) {
      setUsers((prev) =>
        prev.map((u) => (u.id === userId ? { ...u, is_active: previousStatus } : u))
      );
      const msg =
        err instanceof Error ? err.message : "No se pudo actualizar el estado del usuario";
      setActionError(msg);
    }
  };

  const handleRoleChange = async (userId: string, newRole: UserRole) => {
    const targetUser = users.find((u) => u.id === userId);
    if (!targetUser || targetUser.role === newRole) return;

    const previousRole = targetUser.role;

    setUsers((prev) =>
      prev.map((u) => (u.id === userId ? { ...u, role: newRole } : u))
    );
    setActionError(null);

    try {
      await client.updateUserRole(userId, newRole);
    } catch (err: unknown) {
      setUsers((prev) =>
        prev.map((u) => (u.id === userId ? { ...u, role: previousRole } : u))
      );
      const msg =
        err instanceof Error ? err.message : "No se pudo actualizar el rol del usuario";
      setActionError(msg);
    }
  };

  const handleBranchChange = async (userId: string, rawBranchValue: string) => {
    const targetUser = users.find((u) => u.id === userId);
    if (!targetUser || !client.updateUserBranch) return;

    const previousBranch = targetUser.branch_id ?? null;
    const nextBranch = rawBranchValue === "" ? null : Number(rawBranchValue);
    if (previousBranch === nextBranch) return;

    setUsers((prev) =>
      prev.map((u) => (u.id === userId ? { ...u, branch_id: nextBranch } : u))
    );
    setActionError(null);

    try {
      await client.updateUserBranch(userId, nextBranch);
    } catch (err: unknown) {
      setUsers((prev) =>
        prev.map((u) => (u.id === userId ? { ...u, branch_id: previousBranch } : u))
      );
      const msg =
        err instanceof Error
          ? err.message
          : "No se pudo asignar la sucursal del usuario";
      setActionError(msg);
    }
  };

  const getInitials = (label?: string) => {
    if (!label) return "US";
    return label
      .split(" ")
      .map((n) => n[0])
      .join("")
      .substring(0, 2)
      .toUpperCase();
  };

  const handleCreateUser = async (input: CreateUserInput): Promise<MockUser> => {
    const created = await client.createUser(input);
    const refreshed = await client.getUsers(true);
    setUsers(refreshed);
    return created;
  };

  return (
    <DemoShell>
      <div className="max-w-[1060px] mx-auto py-8">
        <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-6 mb-8">
          <div>
            <h1 className="text-3xl font-bold text-slate-900 tracking-tight">
              Gestión de Personal
            </h1>
            <p className="text-sm text-slate-500 mt-1">
              Habilite cuentas, asigne sucursales y administre roles de acceso para Audit Global
            </p>
          </div>
          {isSysAdmin && (
            <button
              type="button"
              onClick={() => setIsCreateModalOpen(true)}
              className="flex items-center gap-2 bg-[#1a56db] hover:bg-blue-700 text-white px-5 py-2.5 rounded-xl text-sm font-medium transition-colors shadow-sm"
            >
              <Plus className="w-5 h-5" />
              <span>Nuevo Usuario</span>
            </button>
          )}
        </div>

        <CreateUserModal
          isOpen={isCreateModalOpen}
          onClose={() => setIsCreateModalOpen(false)}
          onCreate={handleCreateUser}
        />

        {actionError && (
          <div
            role="alert"
            className="flex items-center justify-between gap-3 p-4 mb-6 rounded-xl bg-red-50 border border-red-200 text-red-800 text-sm animate-in fade-in duration-200"
          >
            <div className="flex items-center gap-3">
              <AlertTriangle className="w-5 h-5 shrink-0 text-red-600" />
              <span>{actionError}</span>
            </div>
            <button
              onClick={() => setActionError(null)}
              className="text-red-500 hover:text-red-700 p-1"
              aria-label="Cerrar notificación"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        )}

        {isSysAdmin ? (
          <>
            {/* KPI Strip */}
            <div className="bg-white border border-slate-200 rounded-xl px-4 sm:px-6 lg:px-8 py-4 sm:py-5 flex flex-wrap items-center gap-x-6 gap-y-3 lg:flex-nowrap lg:justify-between lg:gap-0 mb-6 shadow-sm">
              <div className="flex items-baseline gap-2 shrink-0 lg:pr-6">
                <span className="text-2xl font-bold text-slate-900">{totalUsers}</span>
                <span className="text-sm text-slate-500 font-medium">usuarios totales</span>
              </div>
              <div className="hidden lg:block h-8 w-px bg-slate-200 shrink-0"></div>
              <div className="flex items-baseline gap-2 shrink-0 lg:px-6">
                <span className="text-2xl font-bold text-emerald-600">{activeUsers}</span>
                <span className="text-sm text-slate-500 font-medium">activos</span>
              </div>
              <div className="hidden lg:block h-8 w-px bg-slate-200 shrink-0"></div>
              <div className="flex items-baseline gap-2 shrink-0 lg:px-6">
                <span className="text-2xl font-bold text-red-600">{inactiveUsers}</span>
                <span className="text-sm text-slate-500 font-medium">inactivos</span>
              </div>
              <div className="hidden lg:block h-8 w-px bg-slate-200 shrink-0"></div>
              <div className="flex items-baseline gap-2 shrink-0 lg:px-6">
                <span className="text-2xl font-bold text-[#1a56db]">{auditors}</span>
                <span className="text-sm text-slate-500 font-medium">auditores</span>
              </div>
              <div className="hidden lg:block h-8 w-px bg-slate-200 shrink-0"></div>
              <div className="flex items-baseline gap-2 shrink-0 lg:px-6">
                <span className="text-2xl font-bold text-amber-600">{supervisors}</span>
                <span className="text-sm text-slate-500 font-medium">supervisores</span>
              </div>
              <div className="hidden lg:block h-8 w-px bg-slate-200 shrink-0"></div>
              <div className="flex items-baseline gap-2 shrink-0 lg:pl-6">
                <span className="text-2xl font-bold text-slate-900">{administrators}</span>
                <span className="text-sm text-slate-500 font-medium">administradores</span>
              </div>
            </div>

            {/* Data Table */}
            <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm text-slate-600 min-w-[840px]">
                  <thead className="bg-white border-b border-slate-200 text-[11px] font-bold text-slate-400 uppercase tracking-widest">
                    <tr>
                      <th className="px-6 py-4">USUARIO</th>
                      <th className="px-6 py-4">SUCURSAL</th>
                      <th className="px-6 py-4">ROL</th>
                      <th className="px-6 py-4">ESTADO</th>
                      <th className="px-6 py-4 text-right">ACCIONES</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {loading ? (
                      <tr>
                        <td colSpan={5} className="px-6 py-12 text-center text-slate-400">
                          Cargando usuarios...
                        </td>
                      </tr>
                    ) : users.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="px-6 py-12 text-center text-slate-400">
                          No se encontraron usuarios en la organización.
                        </td>
                      </tr>
                    ) : (
                      users.map((u) => {
                        const isMe = currentUser?.id === u.id;
                        const isActive = u.is_active !== false;
                        const isTargetSysAdmin = u.role === UserRole.ADMINISTRADOR_SISTEMA;
                        const usernameLabel = u.username || u.name;
                        const opacityClass = isActive ? "opacity-100" : "opacity-70";

                        return (
                          <tr key={u.id} className="hover:bg-slate-50/50 transition-colors">
                            <td className="px-6 py-4">
                              <div className={`flex items-center gap-4 ${opacityClass}`}>
                                <div
                                  className={`w-10 h-10 rounded-full flex items-center justify-center text-sm font-bold shrink-0 ${
                                    isActive
                                      ? "bg-[#1a56db] text-white"
                                      : "bg-slate-200 text-slate-500"
                                  }`}
                                >
                                  {getInitials(usernameLabel)}
                                </div>
                                <div>
                                  <div className="flex items-center">
                                    <span
                                      className={`font-bold font-mono ${
                                        isActive ? "text-slate-900" : "text-slate-600"
                                      }`}
                                    >
                                      {usernameLabel}
                                    </span>
                                    {isMe && (
                                      <span className="ml-2 bg-blue-50 text-blue-700 border border-blue-200 text-[10px] font-bold px-2 py-0.5 rounded-full">
                                        Tú
                                      </span>
                                    )}
                                  </div>
                                  {u.email && (
                                    <div className="text-xs text-slate-400 mt-0.5">
                                      {u.email}
                                    </div>
                                  )}
                                </div>
                              </div>
                            </td>

                            <td className={`px-6 py-4 ${opacityClass}`}>
                              <select
                                aria-label={`Sucursal para ${usernameLabel}`}
                                value={u.branch_id != null ? String(u.branch_id) : ""}
                                onChange={(e) => handleBranchChange(u.id, e.target.value)}
                                className="text-xs font-medium rounded-lg px-2.5 py-1.5 border border-slate-200 bg-white text-slate-700 outline-none focus:ring-2 focus:ring-blue-500"
                              >
                                <option value="">Sin asignar</option>
                                {branches.map((b) => (
                                  <option key={b.id_branch} value={String(b.id_branch)}>
                                    {b.description} (#{b.id_branch})
                                  </option>
                                ))}
                                {u.branch_id != null &&
                                  !branches.some((b) => b.id_branch === u.branch_id) && (
                                    <option value={String(u.branch_id)}>
                                      Sucursal #{u.branch_id}
                                    </option>
                                  )}
                              </select>
                            </td>

                            <td className={`px-6 py-4 ${opacityClass}`}>
                              {isTargetSysAdmin ? (
                                <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-950 text-indigo-100 text-[11px] font-bold uppercase tracking-wider">
                                  <ShieldCheck className="w-3.5 h-3.5 text-indigo-300" />
                                  Administrador de sistema
                                </span>
                              ) : (
                                <select
                                  aria-label={`Rol para ${usernameLabel}`}
                                  value={u.role}
                                  onChange={(e) =>
                                    handleRoleChange(u.id, e.target.value as UserRole)
                                  }
                                  className={`text-[11px] font-bold uppercase tracking-wider rounded-lg px-2.5 py-1.5 border transition-colors cursor-pointer outline-none focus:ring-2 focus:ring-blue-500 ${
                                    u.role === UserRole.ADMINISTRADOR
                                      ? "bg-slate-900 text-white border-slate-800"
                                      : u.role === UserRole.SUPERVISOR
                                      ? "bg-amber-50 text-amber-700 border-amber-200"
                                      : "bg-blue-50 text-blue-700 border-blue-200"
                                  }`}
                                >
                                  <option
                                    value={UserRole.ADMINISTRADOR}
                                    className="bg-white text-slate-900"
                                  >
                                    ADMINISTRADOR
                                  </option>
                                  <option
                                    value={UserRole.SUPERVISOR}
                                    className="bg-white text-slate-900"
                                  >
                                    SUPERVISOR
                                  </option>
                                  <option
                                    value={UserRole.AUDITOR}
                                    className="bg-white text-slate-900"
                                  >
                                    AUDITOR
                                  </option>
                                </select>
                              )}
                            </td>

                            <td className="px-6 py-4">
                              {isActive ? (
                                <span className="inline-flex items-center gap-1.5 bg-emerald-50 text-emerald-700 px-3 py-1.5 rounded-full text-[10px] font-bold uppercase tracking-widest">
                                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>
                                  ACTIVO
                                </span>
                              ) : (
                                <span className="inline-flex items-center gap-1.5 bg-red-50 text-red-600 px-3 py-1.5 rounded-full text-[10px] font-bold uppercase tracking-widest">
                                  <span className="w-1.5 h-1.5 rounded-full bg-red-500"></span>
                                  INACTIVO
                                </span>
                              )}
                            </td>

                            <td className="px-6 py-4 text-right">
                              {isActive ? (
                                <button
                                  onClick={() => handleToggleStatus(u.id)}
                                  disabled={isMe}
                                  aria-label={`Desactivar usuario ${usernameLabel}`}
                                  className={`inline-flex items-center gap-1.5 text-sm font-medium ${
                                    isMe
                                      ? "text-slate-300 pointer-events-none cursor-not-allowed"
                                      : "text-red-500 hover:text-red-700"
                                  } transition-colors`}
                                >
                                  <MinusCircle className="w-4 h-4" />
                                  <span>Desactivar</span>
                                </button>
                              ) : (
                                <button
                                  onClick={() => handleToggleStatus(u.id)}
                                  aria-label={`Reactivar usuario ${usernameLabel}`}
                                  className="inline-flex items-center gap-1.5 text-sm font-medium text-emerald-600 hover:text-emerald-700 transition-colors"
                                >
                                  <Check className="w-4 h-4" />
                                  <span>Habilitar</span>
                                </button>
                              )}
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>

              {/* Footer Note */}
              <div className="bg-slate-50/80 border-t border-slate-200 p-4 flex items-center gap-2 text-sm text-slate-500 font-medium">
                <Info className="w-4 h-4 shrink-0 text-slate-400" />
                <span>
                  Asigne una sucursal antes de habilitar auditores o supervisores registrados. La desactivación preserva la trazabilidad de auditorías.
                </span>
              </div>
            </div>
          </>
        ) : (
          <div className="flex flex-col items-center justify-center py-20 px-6 bg-white rounded-3xl border border-slate-200 border-dashed text-center mt-6">
            <AlertCircle className="w-16 h-16 text-slate-300 mb-6" />
            <h2 className="text-xl font-bold text-slate-900 mb-2">Acceso Restringido</h2>
            <p className="text-sm text-slate-500 max-w-sm">
              Esta sección está restringida al Administrador de sistema.
            </p>
          </div>
        )}
      </div>
    </DemoShell>
  );
}
