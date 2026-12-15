"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowRight,
  Building2,
  Lock,
  Mail,
  ShieldCheck,
  Store,
} from "lucide-react";
import {
  ApiClientError,
  clearLegacyTokenStorage,
  playmaticApi,
  tryRefreshAccessToken,
} from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Logo } from "@/components/ui/Logo";

export default function LoginPage() {
  const router = useRouter();
  const [loginMode, setLoginMode] = useState<"RESTAURANT" | "ADMIN">(
    "RESTAURANT"
  );
  const [email, setEmail] = useState("admin@playmatic.es");
  const [password, setPassword] = useState("");
  const [tenantSlug, setTenantSlug] = useState("");
  const [showTenantSlug, setShowTenantSlug] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // If the access cookie expired but the HttpOnly refresh cookie is still
  // valid, renew the session silently instead of asking for credentials.
  useEffect(() => {
    clearLegacyTokenStorage();
    let cancelled = false;
    void (async () => {
      const refreshed = await tryRefreshAccessToken();
      if (!refreshed || cancelled) return;
      const redirect = new URLSearchParams(window.location.search).get(
        "redirect"
      );
      const target =
        redirect && redirect.startsWith("/") && !redirect.startsWith("//")
          ? redirect
          : "/dashboard/reservations";
      router.replace(target);
    })();
    return () => {
      cancelled = true;
    };
  }, [router]);

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setErrorMessage(null);
    setIsLoading(true);

    try {
      await playmaticApi.auth.login({
        email: email.trim(),
        password,
        tenant_slug:
          loginMode === "RESTAURANT" && tenantSlug.trim()
            ? tenantSlug.trim()
            : undefined,
      });
      if (loginMode === "ADMIN") {
        router.replace("/admin/clients");
      } else {
        router.replace("/dashboard/reservations");
      }
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage(
          "No se pudo conectar con el servidor de Playmatic. Comprueba que la API está activa en el puerto 8000."
        );
      }
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="relative flex min-h-screen flex-col justify-center overflow-hidden bg-[#121316] playmatic-tech-grid px-4 py-12 sm:px-6 lg:px-8">
      {/* Ambient Playmatic Cyan & Violet Glows */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 overflow-hidden"
      >
        <div className="absolute -top-36 left-1/3 h-[420px] w-[420px] -translate-x-1/2 rounded-full bg-[#00f2fe]/12 blur-[120px]" />
        <div className="absolute bottom-0 right-1/4 h-[380px] w-[380px] rounded-full bg-[#7b2cbf]/15 blur-[130px]" />
      </div>

      <div className="relative sm:mx-auto sm:w-full sm:max-w-md flex flex-col items-center">
        <Logo
          variant="full"
          size="lg"
          badgeText={loginMode === "ADMIN" ? "ADMIN" : "OS"}
        />
        <p className="mt-3 text-center text-sm text-zinc-400">
          {loginMode === "ADMIN"
            ? "Consola Central de Administración de Clientes Playmatic"
            : "Panel de Gestión Operativa del Restaurante"}
        </p>
      </div>

      <div className="relative mt-8 sm:mx-auto sm:w-full sm:max-w-md">
        <div className="playmatic-glass rounded-2xl px-6 py-8 sm:px-10">
          {/* Isolated Portal Selector */}
          <div className="mb-6 grid grid-cols-2 gap-2 rounded-xl border border-white/10 bg-[#121316] p-1">
            <button
              type="button"
              onClick={() => setLoginMode("RESTAURANT")}
              className={`flex items-center justify-center gap-2 rounded-lg py-2 text-xs font-bold transition-all ${
                loginMode === "RESTAURANT"
                  ? "bg-[#00f2fe]/15 text-[#00f2fe] ring-1 ring-[#00f2fe]/40"
                  : "text-zinc-400 hover:text-white"
              }`}
            >
              <Store className="h-3.5 w-3.5" />
              <span>Acceso Restaurante</span>
            </button>
            <button
              type="button"
              onClick={() => setLoginMode("ADMIN")}
              className={`flex items-center justify-center gap-2 rounded-lg py-2 text-xs font-bold transition-all ${
                loginMode === "ADMIN"
                  ? "bg-[#00f2fe]/15 text-[#00f2fe] ring-1 ring-[#00f2fe]/40"
                  : "text-zinc-400 hover:text-white"
              }`}
            >
              <Building2 className="h-3.5 w-3.5" />
              <span>Admin Clientes</span>
            </button>
          </div>

          {errorMessage && (
            <div
              role="alert"
              className="mb-6 flex items-start gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 p-3.5 text-sm text-rose-300"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
              <span>{errorMessage}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-5">
            <Input
              label="Correo electrónico"
              type="email"
              name="email"
              autoComplete="email"
              required
              placeholder="admin@playmatic.es"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              leftIcon={<Mail className="h-4 w-4" />}
            />

            <Input
              label="Contraseña"
              type="password"
              name="password"
              autoComplete="current-password"
              required
              placeholder="••••••••••••"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              leftIcon={<Lock className="h-4 w-4" />}
            />

            {loginMode === "RESTAURANT" &&
              (showTenantSlug ? (
                <Input
                  label="Identificador del local (Slug opcional)"
                  type="text"
                  name="tenant_slug"
                  placeholder="la-mafia-malaga-centro"
                  value={tenantSlug}
                  onChange={(e) => setTenantSlug(e.target.value)}
                  leftIcon={<Store className="h-4 w-4" />}
                  helperText="Solo necesario si tu correo gestiona varios restaurantes."
                />
              ) : (
                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={() => setShowTenantSlug(true)}
                    className="text-xs font-medium text-[#00f2fe] transition-colors hover:text-[#38bdf8]"
                  >
                    ¿Gestionas varios locales? Especificar código de local
                  </button>
                </div>
              ))}

            <Button
              type="submit"
              size="lg"
              isLoading={isLoading}
              className="w-full"
              rightIcon={<ArrowRight className="h-4 w-4" />}
            >
              {loginMode === "ADMIN"
                ? "Entrar a Administración de Clientes"
                : "Entrar al Panel del Restaurante"}
            </Button>
          </form>

          <div className="mt-6 border-t border-white/10 pt-5">
            <div className="rounded-xl border border-white/8 bg-[#121316]/80 p-3.5 text-xs text-zinc-400">
              <div className="flex items-center gap-1.5 font-semibold text-white">
                <ShieldCheck className="h-4 w-4 text-[#00f2fe]" />
                <span>Credenciales Demo (Seed):</span>
              </div>
              <p className="mt-1.5 font-mono">
                Email: <span className="text-[#00f2fe]">admin@playmatic.es</span>
              </p>
              <p className="font-mono">
                Pass: <span className="text-white">PlaymaticAdmin2026!</span>
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
