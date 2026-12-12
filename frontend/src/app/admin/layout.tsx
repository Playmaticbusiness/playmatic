"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Building2,
  Loader2,
  LogOut,
  Shield,
} from "lucide-react";
import { playmaticApi } from "@/lib/api";
import { DashboardContext } from "@/lib/dashboardContext";
import type { AuthenticatedUserDTO, TenantRead } from "@/types/api";
import { Logo } from "@/components/ui/Logo";

export default function AdminLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<AuthenticatedUserDTO | null>(null);
  const [tenant, setTenant] = useState<TenantRead | null>(null);
  const [isInitializing, setIsInitializing] = useState(true);

  const loadSession = useCallback(async () => {
    try {
      const [meData, tenantData] = await Promise.all([
        playmaticApi.auth.getMe(),
        playmaticApi.settings.getTenant(),
      ]);
      setUser(meData);
      setTenant(tenantData);
    } catch {
      router.replace("/login");
    } finally {
      setIsInitializing(false);
    }
  }, [router]);

  useEffect(() => {
    loadSession();
  }, [loadSession]);

  const handleLogout = async () => {
    await playmaticApi.auth.logout();
    router.replace("/login");
  };

  if (isInitializing || !user) {
    return (
      <div className="flex h-screen w-full flex-col items-center justify-center bg-[#121316] playmatic-tech-grid text-white">
        <Logo variant="full" size="lg" />
        <Loader2
          className="mt-6 h-6 w-6 animate-spin text-[#00f2fe]"
          aria-label="Cargando"
        />
      </div>
    );
  }

  return (
    <DashboardContext.Provider
      value={{
        user,
        tenant,
        realtimeStatus: "CONNECTED",
        refreshTenant: async () => {
          const updated = await playmaticApi.settings.getTenant();
          setTenant(updated);
        },
      }}
    >
      <div className="relative flex h-screen w-full overflow-hidden bg-[#121316] playmatic-tech-grid text-white">
        {/* Ambient Glows */}
        <div
          aria-hidden="true"
          className="pointer-events-none fixed inset-0 overflow-hidden z-0"
        >
          <div className="absolute -top-40 -left-40 h-[520px] w-[520px] rounded-full bg-[#00f2fe]/8 blur-[130px]" />
          <div className="absolute -bottom-40 -right-40 h-[520px] w-[520px] rounded-full bg-[#7b2cbf]/10 blur-[140px]" />
        </div>

        {/* Dedicated Super-Admin Sidebar (Isolated from Restaurant Venue Panel) */}
        <aside className="z-20 flex h-screen w-64 shrink-0 flex-col border-r border-white/8 bg-[#0d0e11]/95 text-zinc-300 backdrop-blur-xl">
          <div className="flex h-14 shrink-0 items-center justify-between border-b border-white/8 px-4">
            <Link href="/admin/clients" className="focus:outline-none">
              <Logo variant="full" size="md" badgeText="ADMIN" />
            </Link>
          </div>

          <div className="shrink-0 px-4 pt-4 pb-1">
            <p className="font-display text-[10px] font-bold uppercase tracking-[0.2em] text-[#00f2fe]">
              Consola Central Playmatic
            </p>
          </div>

          <nav className="flex-1 space-y-1 px-3 py-2">
            <Link
              href="/admin/clients"
              className={`group relative flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition-all ${
                pathname?.startsWith("/admin")
                  ? "bg-[#00f2fe]/10 text-[#00f2fe] shadow-[0_0_20px_rgba(0,242,254,0.08)] ring-1 ring-[#00f2fe]/30"
                  : "text-zinc-400 hover:bg-white/5 hover:text-white"
              }`}
            >
              <span
                aria-hidden="true"
                className="absolute left-0 top-2 bottom-2 w-1 rounded-r-full bg-[#00f2fe] shadow-[0_0_10px_#00f2fe]"
              />
              <Building2 className="h-5 w-5 text-[#00f2fe]" />
              <span>Cartera de Clientes</span>
            </Link>
          </nav>

          <div className="shrink-0 border-t border-white/8 p-3 space-y-2.5">
            <div className="rounded-xl border border-white/8 bg-[#16181d] p-3">
              <div className="flex items-center gap-2">
                <Shield className="h-4 w-4 text-[#00f2fe]" />
                <span className="text-xs font-bold text-white truncate">
                  {user.full_name}
                </span>
              </div>
              <p className="mt-0.5 text-[11px] font-mono text-zinc-400 truncate">
                {user.email}
              </p>
              <span className="mt-2 inline-block rounded-md border border-[#00f2fe]/30 bg-[#00f2fe]/10 px-2 py-0.5 text-[10px] font-bold uppercase text-[#00f2fe]">
                Super-Admin Playmatic
              </span>
            </div>

            <button
              type="button"
              onClick={handleLogout}
              className="flex w-full items-center justify-center gap-2 rounded-xl border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs font-semibold text-rose-300 transition-colors hover:bg-rose-500/20"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span>Cerrar sesión Admin</span>
            </button>
          </div>
        </aside>

        {/* Main Content Area */}
        <div className="relative z-10 flex h-screen flex-1 flex-col min-w-0 min-h-0 overflow-hidden">
          <header className="flex h-14 shrink-0 items-center justify-between border-b border-white/8 bg-[#0d0e11]/95 px-6 backdrop-blur-xl">
            <div className="flex items-center gap-2.5">
              <span className="font-display text-xs font-bold uppercase tracking-widest text-[#00f2fe]">
                PLAYMATIC HQ
              </span>
              <span className="text-zinc-600">/</span>
              <span className="font-display text-xs font-bold uppercase tracking-wider text-white sm:text-sm">
                Administración de Restaurantes Clientes
              </span>
            </div>

            <div className="flex items-center gap-3">
              <span className="rounded-full border border-[#00f2fe]/30 bg-[#00f2fe]/10 px-3 py-1 text-xs font-semibold text-[#00f2fe]">
                Entorno Aislado de Plataforma
              </span>
            </div>
          </header>

          <main className="flex-1 min-h-0 overflow-y-auto p-4 sm:p-6">
            {children}
          </main>
        </div>
      </div>
    </DashboardContext.Provider>
  );
}
