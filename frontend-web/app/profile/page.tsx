"use client";

import React, { useState, useEffect } from "react";
import { DemoShell } from "@/components/layout/DemoShell";
import { useDataClient } from "@/lib/hooks/useDataClient";
import { MockUser, UserRole } from "@/lib/types/domain";
import { AlertCircle, CheckCircle2, KeyRound, Shield, UserCircle2 } from "lucide-react";

function formatRoleLabel(role: UserRole | null | undefined): string {
  switch (role) {
    case UserRole.ADMINISTRADOR_SISTEMA:
      return "Administrador de sistema";
    case UserRole.ADMINISTRADOR:
      return "Administrador";
    case UserRole.SUPERVISOR:
      return "Supervisor";
    case UserRole.AUDITOR:
    default:
      return "Auditor";
  }
}

export default function ProfilePage() {
  const { currentUser, currentRole, client } = useDataClient();
  const [profile, setProfile] = useState<MockUser | null>(currentUser);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newUsername, setNewUsername] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [formSuccess, setFormSuccess] = useState<string | null>(null);

  useEffect(() => {
    if (!client.getProfile) {
      setProfile(currentUser);
      setLoading(false);
      return;
    }

    let cancelled = false;
    client
      .getProfile()
      .then((fresh) => {
        if (!cancelled) {
          setProfile(fresh);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setLoadError(
            err instanceof Error ? err.message : "No se pudo cargar tu perfil."
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [client, currentUser]);

  const effectiveUser = profile ?? currentUser;
  const effectiveRole = effectiveUser?.role ?? currentRole;
  const displayedUsername = effectiveUser?.username || effectiveUser?.name || "—";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setFormSuccess(null);

    if (!currentPassword) {
      setFormError("Ingresá tu contraseña actual para confirmar los cambios.");
      return;
    }

    const trimmedUsername = newUsername.trim();
    if (!trimmedUsername && !newPassword) {
      setFormError("Ingresá un nuevo nombre de usuario y/o una nueva contraseña.");
      return;
    }

    if (newPassword) {
      if (newPassword.length < 8) {
        setFormError("La nueva contraseña debe tener al menos 8 caracteres.");
        return;
      }
      if (newPassword !== confirmNewPassword) {
        setFormError("Las nuevas contraseñas no coinciden.");
        return;
      }
    }

    if (!client.updateProfileCredentials) {
      setFormError("La actualización de credenciales no está disponible.");
      return;
    }

    setSubmitting(true);
    try {
      const payload: {
        current_password: string;
        username?: string;
        new_password?: string;
        confirm_new_password?: string;
      } = {
        current_password: currentPassword,
      };
      if (trimmedUsername) payload.username = trimmedUsername;
      if (newPassword) {
        payload.new_password = newPassword;
        payload.confirm_new_password = confirmNewPassword;
      }

      const updated = await client.updateProfileCredentials(payload);
      setProfile(updated);
      setCurrentPassword("");
      setNewUsername("");
      setNewPassword("");
      setConfirmNewPassword("");
      setFormSuccess("Datos de acceso actualizados correctamente.");
    } catch (err: unknown) {
      setFormError(
        err instanceof Error ? err.message : "No se pudieron actualizar tus credenciales."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <DemoShell>
      <div className="max-w-[780px] mx-auto py-8 space-y-6">
        <div>
          <h1 className="text-3xl font-bold text-slate-900 tracking-tight">Mi Perfil</h1>
          <p className="text-sm text-slate-500 mt-1">
            Consultá tu rol y nombre de usuario, y actualizá tus credenciales de inicio de sesión.
          </p>
        </div>

        {loadError && (
          <div
            role="alert"
            className="flex items-center gap-3 p-4 rounded-xl bg-red-50 border border-red-200 text-red-800 text-sm"
          >
            <AlertCircle className="w-5 h-5 shrink-0 text-red-600" />
            <span>{loadError}</span>
          </div>
        )}

        {/* Identity Summary Card */}
        <section className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm">
          <div className="flex items-center gap-3 mb-5">
            <UserCircle2 className="w-5 h-5 text-[#1a56db]" />
            <h2 className="text-base font-bold text-slate-900">Información de la cuenta</h2>
          </div>

          {loading && !effectiveUser ? (
            <p className="text-sm text-slate-400">Cargando perfil...</p>
          ) : (
            <dl className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm">
              <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-100">
                <dt className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Nombre de usuario
                </dt>
                <dd className="mt-1 font-mono font-bold text-slate-900">
                  {displayedUsername}
                </dd>
              </div>
              <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-100">
                <dt className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Rol asignado
                </dt>
                <dd className="mt-1 inline-flex items-center gap-1.5 font-semibold text-slate-900">
                  <Shield className="w-4 h-4 text-[#1a56db]" />
                  <span>{formatRoleLabel(effectiveRole)}</span>
                </dd>
              </div>
              <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-100">
                <dt className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Sucursal
                </dt>
                <dd className="mt-1 font-semibold text-slate-900">
                  {effectiveUser?.branch_id != null
                    ? `Sucursal #${effectiveUser.branch_id}`
                    : "Sin sucursal asignada"}
                </dd>
              </div>
            </dl>
          )}
        </section>

        {/* Credentials Update Form */}
        <section className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm">
          <div className="flex items-center gap-3 mb-5">
            <KeyRound className="w-5 h-5 text-[#1a56db]" />
            <h2 className="text-base font-bold text-slate-900">
              Modificar datos de inicio de sesión
            </h2>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {formError && (
              <div
                role="alert"
                className="flex items-center gap-2.5 p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-sm"
              >
                <AlertCircle className="w-5 h-5 shrink-0" />
                <span>{formError}</span>
              </div>
            )}

            {formSuccess && (
              <div
                role="status"
                className="flex items-center gap-2.5 p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-700 text-sm"
              >
                <CheckCircle2 className="w-5 h-5 shrink-0" />
                <span>{formSuccess}</span>
              </div>
            )}

            <div>
              <label
                htmlFor="profile-current-password"
                className="block text-sm font-medium text-slate-700 mb-1"
              >
                Contraseña actual
              </label>
              <input
                id="profile-current-password"
                type="password"
                autoComplete="current-password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                placeholder="Requerida para guardar cambios"
                className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-[#1a56db]"
              />
            </div>

            <div>
              <label
                htmlFor="profile-new-username"
                className="block text-sm font-medium text-slate-700 mb-1"
              >
                Nuevo nombre de usuario (opcional)
              </label>
              <input
                id="profile-new-username"
                type="text"
                autoComplete="username"
                value={newUsername}
                onChange={(e) => setNewUsername(e.target.value)}
                placeholder={displayedUsername}
                className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-[#1a56db]"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label
                  htmlFor="profile-new-password"
                  className="block text-sm font-medium text-slate-700 mb-1"
                >
                  Nueva contraseña (opcional)
                </label>
                <input
                  id="profile-new-password"
                  type="password"
                  autoComplete="new-password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="Mínimo 8 caracteres"
                  className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-[#1a56db]"
                />
              </div>

              <div>
                <label
                  htmlFor="profile-confirm-new-password"
                  className="block text-sm font-medium text-slate-700 mb-1"
                >
                  Confirmar nueva contraseña
                </label>
                <input
                  id="profile-confirm-new-password"
                  type="password"
                  autoComplete="new-password"
                  value={confirmNewPassword}
                  onChange={(e) => setConfirmNewPassword(e.target.value)}
                  placeholder="Repetí la nueva contraseña"
                  className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-[#1a56db]"
                />
              </div>
            </div>

            <div className="pt-2 flex justify-end">
              <button
                type="submit"
                disabled={submitting}
                className="px-5 py-2.5 rounded-xl bg-[#1a56db] hover:bg-blue-700 disabled:opacity-60 text-white text-sm font-medium transition-colors shadow-sm"
              >
                {submitting ? "Guardando..." : "Guardar cambios"}
              </button>
            </div>
          </form>
        </section>
      </div>
    </DemoShell>
  );
}
