"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useDataClient } from "@/lib/hooks/useDataClient";
import { ClipboardCheck, AlertCircle, CheckCircle2, Eye, EyeOff } from "lucide-react";

export function RegisterForm() {
  const { client } = useDataClient();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [registeredUsername, setRegisteredUsername] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const trimmedUsername = username.trim();
    if (trimmedUsername.length < 3) {
      setError("El nombre de usuario debe tener al menos 3 caracteres.");
      return;
    }
    if (password.length < 8) {
      setError("La contraseña debe tener al menos 8 caracteres.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Las contraseñas no coinciden.");
      return;
    }
    if (!client.register) {
      setError("El registro no está disponible en este modo.");
      return;
    }

    setIsLoading(true);
    try {
      const result = await client.register({
        username: trimmedUsername,
        password,
        confirm_password: confirmPassword,
      });
      setRegisteredUsername(result.username);
    } catch (err: unknown) {
      if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("No se pudo completar el registro.");
      }
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50 p-6 relative">
      <div className="w-full max-w-[440px] z-10">
        <div className="bg-white rounded-2xl shadow-lg border border-slate-100 overflow-hidden relative">
          <div className="absolute top-0 left-0 w-full h-1.5 bg-[#1a56db]" />

          <div className="p-8 sm:p-10 pb-8">
            <div className="flex flex-col items-center mb-8">
              <div className="w-14 h-14 rounded-full border-2 border-[#1a56db] flex items-center justify-center mb-5 text-[#1a56db]">
                <ClipboardCheck className="w-6 h-6" strokeWidth={2} />
              </div>
              <div className="text-center">
                <h1 className="text-2xl font-bold text-slate-900 mb-2">
                  Crear Cuenta
                </h1>
                <p className="text-slate-500 text-sm">
                  Registro simple de usuario para Audit Global
                </p>
              </div>
            </div>

            {registeredUsername ? (
              <div className="space-y-5 text-center">
                <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm flex flex-col items-center gap-2">
                  <CheckCircle2 className="w-8 h-8 text-emerald-600" />
                  <p className="font-semibold">
                    Cuenta <span className="font-mono">{registeredUsername}</span> registrada con éxito
                  </p>
                  <p className="text-xs text-emerald-700">
                    Tu cuenta fue creada con rol <strong>Auditor</strong> en estado{" "}
                    <strong>inactivo</strong>. El <strong>Administrador de sistema</strong> deberá
                    habilitarla y asignarte una sucursal antes de que puedas iniciar sesión.
                  </p>
                </div>
                <Link
                  href="/login"
                  className="inline-flex w-full items-center justify-center py-2.5 rounded-lg bg-[#1a56db] hover:bg-blue-700 text-white font-medium text-sm transition-all"
                >
                  Ir a Iniciar sesión
                </Link>
              </div>
            ) : (
              <form onSubmit={handleSubmit} className="space-y-5">
                {error && (
                  <div
                    role="alert"
                    className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-600 text-sm flex items-start gap-2.5"
                  >
                    <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" />
                    <span>{error}</span>
                  </div>
                )}

                <div className="space-y-4">
                  <div className="space-y-1.5">
                    <label
                      htmlFor="register-username"
                      className="block text-sm font-medium text-slate-900"
                    >
                      Nombre de usuario
                    </label>
                    <input
                      id="register-username"
                      type="text"
                      autoComplete="username"
                      required
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      placeholder="ej. jperez"
                      className="w-full bg-white border border-slate-200 rounded-lg px-4 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-[#1a56db] focus:ring-1 focus:ring-[#1a56db] transition-all"
                    />
                  </div>

                  <div className="space-y-1.5">
                    <label
                      htmlFor="register-password"
                      className="block text-sm font-medium text-slate-900"
                    >
                      Contraseña
                    </label>
                    <div className="relative">
                      <input
                        id="register-password"
                        type={showPassword ? "text" : "password"}
                        autoComplete="new-password"
                        required
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder="Mínimo 8 caracteres"
                        className="w-full bg-white border border-slate-200 rounded-lg pl-4 pr-10 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-[#1a56db] focus:ring-1 focus:ring-[#1a56db] transition-all"
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword(!showPassword)}
                        aria-label={showPassword ? "Ocultar contraseña" : "Mostrar contraseña"}
                        className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                      >
                        {showPassword ? (
                          <EyeOff className="w-5 h-5" />
                        ) : (
                          <Eye className="w-5 h-5" />
                        )}
                      </button>
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <label
                      htmlFor="register-confirm-password"
                      className="block text-sm font-medium text-slate-900"
                    >
                      Confirmar contraseña
                    </label>
                    <input
                      id="register-confirm-password"
                      type={showPassword ? "text" : "password"}
                      autoComplete="new-password"
                      required
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      placeholder="Repetí tu contraseña"
                      className="w-full bg-white border border-slate-200 rounded-lg px-4 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-[#1a56db] focus:ring-1 focus:ring-[#1a56db] transition-all"
                    />
                  </div>
                </div>

                <button
                  type="submit"
                  disabled={isLoading}
                  className="w-full flex items-center justify-center gap-2 py-2.5 rounded-lg bg-[#1a56db] hover:bg-blue-700 active:scale-[0.98] transition-all text-white font-medium text-sm disabled:opacity-70 disabled:cursor-not-allowed mt-2"
                >
                  {isLoading ? (
                    <span className="w-5 h-5 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                  ) : (
                    <span>Crear cuenta</span>
                  )}
                </button>
              </form>
            )}
          </div>

          <div className="bg-slate-50 border-t border-slate-100 p-6 text-center">
            <p className="text-sm text-slate-600">
              ¿Ya tenés cuenta?{" "}
              <Link
                href="/login"
                className="font-semibold text-[#1a56db] hover:underline"
              >
                Iniciar sesión
              </Link>
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
