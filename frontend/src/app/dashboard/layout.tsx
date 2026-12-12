"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  BarChart3,
  CalendarCheck2,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Globe,
  Instagram,
  LayoutGrid,
  Loader2,
  LogOut,
  Menu,
  MessageSquare,
  Radio,
  Settings,
  Shield,
  SlidersHorizontal,
  Store,
  User as UserIcon,
  UtensilsCrossed,
  WifiOff,
  X,
} from "lucide-react";
import { playmaticApi } from "@/lib/api";
import { DashboardContext } from "@/lib/dashboardContext";
import { useRealtimeStream } from "@/lib/useRealtime";
import type {
  AuthenticatedUserDTO,
  ConversationStatusChangedEventData,
  MessageEventData,
  MetaChannelReadDTO,
  ReservationEventData,
  TenantRead,
} from "@/types/api";
import { Logo } from "@/components/ui/Logo";

interface NavItem {
  id: string;
  label: string;
  shortLabel: string;
  description: string;
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  badgeKey?: "reservationsToday" | "conversationsAlert";
}

const NAV_ITEMS: NavItem[] = [
  {
    id: "reservations",
    label: "Reservas",
    shortLabel: "Reservas",
    description: "Libro de reservas y gestión de mesas",
    href: "/dashboard/reservations",
    icon: CalendarCheck2,
    badgeKey: "reservationsToday",
  },
  {
    id: "conversations",
    label: "Mensajes",
    shortLabel: "Mensajes",
    description: "Conversaciones de Instagram Direct y WhatsApp",
    href: "/dashboard/conversations",
    icon: MessageSquare,
    badgeKey: "conversationsAlert",
  },
  {
    id: "menu",
    label: "Carta y Alérgenos",
    shortLabel: "Carta",
    description: "Platos, ingredientes y control de alérgenos",
    href: "/dashboard/menu",
    icon: UtensilsCrossed,
  },
  {
    id: "tables",
    label: "Plano de Sala",
    shortLabel: "Mesas",
    description: "Estado en vivo de mesas y zonas del local",
    href: "/dashboard/tables",
    icon: LayoutGrid,
  },
  {
    id: "analytics",
    label: "Métricas",
    shortLabel: "Métricas",
    description: "Rendimiento comercial, ocupación por turno y recurrencia",
    href: "/dashboard/analytics",
    icon: BarChart3,
  },
  {
    id: "settings",
    label: "Configuración",
    shortLabel: "Ajustes",
    description: "Horarios de cocina, aforo y canales conectados",
    href: "/dashboard/settings",
    icon: Settings,
  },
];

function formatTodayLocalISO(): string {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<AuthenticatedUserDTO | null>(null);
  const [tenant, setTenant] = useState<TenantRead | null>(null);
  const [isInitializing, setIsInitializing] = useState(true);
  const [isCollapsed, setIsCollapsed] = useState(false);
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);

  // Header dropdowns
  const [isTenantMenuOpen, setIsTenantMenuOpen] = useState(false);
  const [isUserMenuOpen, setIsUserMenuOpen] = useState(false);
  const tenantDropdownRef = useRef<HTMLDivElement | null>(null);
  const userDropdownRef = useRef<HTMLDivElement | null>(null);

  // Live navigation counters & connected Meta channels for this specific restaurant
  const [todayReservationsCount, setTodayReservationsCount] =
    useState<number>(0);
  const [handoffConversationsCount, setHandoffConversationsCount] =
    useState<number>(0);
  const [connectedChannels, setConnectedChannels] = useState<
    MetaChannelReadDTO[]
  >([]);

  const fetchNavCounters = useCallback(async () => {
    try {
      const todayStr = formatTodayLocalISO();
      const [resToday, convHandoff, myChannelsRes] = await Promise.all([
        playmaticApi.reservations.list({
          target_date: todayStr,
          limit: 100,
          offset: 0,
        }),
        playmaticApi.conversations.list({
          status: "HUMAN_HANDOFF",
          limit: 50,
          offset: 0,
        }),
        playmaticApi.clients.getMyChannels().catch(() => null),
      ]);
      const activeToday = resToday.items.filter(
        (r) =>
          r.status === "CONFIRMED" ||
          r.status === "PENDING_CONFIRMATION" ||
          r.status === "COMPLETED"
      ).length;
      setTodayReservationsCount(activeToday);
      setHandoffConversationsCount(convHandoff.total);
      if (myChannelsRes) {
        setConnectedChannels(myChannelsRes.channels);
      }
    } catch {
      // Non-blocking for navigation badges
    }
  }, []);

  const handleRealtimeReservation = useCallback(
    (_data: ReservationEventData) => {
      fetchNavCounters();
    },
    [fetchNavCounters]
  );

  const handleRealtimeMessage = useCallback(
    (_data: MessageEventData) => {
      fetchNavCounters();
    },
    [fetchNavCounters]
  );

  const handleRealtimeConvStatus = useCallback(
    (_data: ConversationStatusChangedEventData) => {
      fetchNavCounters();
    },
    [fetchNavCounters]
  );

  const {
    status: realtimeStatus,
    reconnectAttempt,
    reconnectNow,
  } = useRealtimeStream({
    enabled: Boolean(user),
    onReservationCreated: handleRealtimeReservation,
    onReservationStatusUpdated: handleRealtimeReservation,
    onMessageReceived: handleRealtimeMessage,
    onConversationStatusChanged: handleRealtimeConvStatus,
  });

  const loadSessionAndTenant = useCallback(async () => {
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
    loadSessionAndTenant();
  }, [loadSessionAndTenant]);

  useEffect(() => {
    if (user) {
      fetchNavCounters();
    }
  }, [user, fetchNavCounters]);

  // Close header menus on outside click
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (
        tenantDropdownRef.current &&
        !tenantDropdownRef.current.contains(event.target as Node)
      ) {
        setIsTenantMenuOpen(false);
      }
      if (
        userDropdownRef.current &&
        !userDropdownRef.current.contains(event.target as Node)
      ) {
        setIsUserMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const handleLogout = async () => {
    await playmaticApi.auth.logout();
    router.replace("/login");
  };

  const activeNavItem = useMemo<NavItem>(() => {
    return (
      NAV_ITEMS.find(
        (item) =>
          pathname === item.href || pathname.startsWith(`${item.href}/`)
      ) ?? {
        id: "reservations",
        label: "Reservas",
        shortLabel: "Reservas",
        description: "Libro de reservas y gestión de mesas",
        href: "/dashboard/reservations",
        icon: CalendarCheck2,
      }
    );
  }, [pathname]);

  const isBotGloballyEnabled = useMemo(() => {
    if (!tenant) return true;
    if (tenant.is_active === false) return false;
    const settingsFlag = tenant.settings?.bot_globally_enabled;
    return settingsFlag !== false;
  }, [tenant]);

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
        realtimeStatus,
        refreshTenant: async () => {
          const updated = await playmaticApi.settings.getTenant();
          setTenant(updated);
        },
      }}
    >
      <div className="relative flex h-screen w-full overflow-hidden bg-[#121316] playmatic-tech-grid text-white">
        {/* Subtle Ambient Cyan & Violet Background Glows (playmatic.es aesthetic) */}
        <div
          aria-hidden="true"
          className="pointer-events-none fixed inset-0 overflow-hidden z-0"
        >
          <div className="absolute -top-40 -left-40 h-[520px] w-[520px] rounded-full bg-[#00f2fe]/8 blur-[130px]" />
          <div className="absolute -bottom-40 -right-40 h-[520px] w-[520px] rounded-full bg-[#7b2cbf]/10 blur-[140px]" />
        </div>

        {/* Mobile Sidebar Drawer Backdrop */}
        {isMobileMenuOpen && (
          <div
            className="fixed inset-0 z-40 bg-black/70 backdrop-blur-xs transition-opacity lg:hidden"
            onClick={() => setIsMobileMenuOpen(false)}
          />
        )}

        {/* Sidebar Navigation (Locked to 100% viewport height so footer never requires scrolling) */}
        <aside
          aria-label="Navegación principal del panel"
          className={`fixed inset-y-0 left-0 z-50 flex h-screen shrink-0 flex-col border-r border-white/8 bg-[#0d0e11]/95 text-zinc-300 backdrop-blur-xl transition-all duration-200 ease-in-out lg:static ${
            isCollapsed ? "w-20" : "w-64"
          } ${
            isMobileMenuOpen
              ? "translate-x-0"
              : "-translate-x-full lg:translate-x-0"
          }`}
        >
          {/* Top-Left Playmatic Official Brand Identity */}
          <div
            className={`flex h-14 shrink-0 items-center border-b border-white/8 px-4 ${
              isCollapsed ? "justify-center" : "justify-between"
            }`}
          >
            <Link
              href="/dashboard/reservations"
              onClick={() => setIsMobileMenuOpen(false)}
              className="group focus:outline-none"
            >
              <Logo
                variant={isCollapsed ? "icon" : "full"}
                size="md"
              />
            </Link>

            <button
              type="button"
              onClick={() => setIsMobileMenuOpen(false)}
              className="rounded-xl p-1.5 text-zinc-400 transition-colors hover:bg-white/8 hover:text-white lg:hidden"
              aria-label="Cerrar menú lateral"
            >
              <X className="h-5 w-5" />
            </button>
          </div>

          {/* Section Label */}
          {!isCollapsed && (
            <div className="shrink-0 px-4 pt-3.5 pb-1">
              <p className="font-display text-[10px] font-bold uppercase tracking-[0.2em] text-zinc-500">
                Control Operativo
              </p>
            </div>
          )}

          {/* Primary Navigation Items */}
          <nav className="flex-1 min-h-0 space-y-1 px-3 py-2 overflow-y-auto">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const isActive =
                pathname === item.href || pathname.startsWith(`${item.href}/`);

              const badgeCount =
                item.badgeKey === "reservationsToday"
                  ? todayReservationsCount
                  : item.badgeKey === "conversationsAlert"
                  ? handoffConversationsCount
                  : 0;

              const isAlertBadge =
                item.badgeKey === "conversationsAlert" && badgeCount > 0;

              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setIsMobileMenuOpen(false)}
                  title={
                    isCollapsed
                      ? `${item.label}${
                          badgeCount > 0 ? ` (${badgeCount})` : ""
                        }`
                      : undefined
                  }
                  className={`group relative flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition-all duration-150 ${
                    isActive
                      ? "bg-[#00f2fe]/10 text-[#00f2fe] shadow-[0_0_20px_rgba(0,242,254,0.08)] ring-1 ring-[#00f2fe]/30"
                      : "text-zinc-400 hover:bg-white/5 hover:text-white"
                  } ${isCollapsed ? "justify-center px-2" : ""}`}
                >
                  {/* Active left neon cyan bar */}
                  {isActive && (
                    <span
                      aria-hidden="true"
                      className="absolute left-0 top-2 bottom-2 w-1 rounded-r-full bg-[#00f2fe] shadow-[0_0_10px_#00f2fe]"
                    />
                  )}

                  <div className="relative flex shrink-0 items-center justify-center">
                    <Icon
                      className={`h-5 w-5 transition-colors ${
                        isActive
                          ? "text-[#00f2fe]"
                          : "text-zinc-400 group-hover:text-white"
                      }`}
                    />
                    {isCollapsed && badgeCount > 0 && (
                      <span
                        className={`absolute -top-1.5 -right-1.5 flex h-4 min-w-4 items-center justify-center rounded-full px-1 text-[10px] font-bold ${
                          isAlertBadge
                            ? "bg-amber-400 text-black"
                            : "bg-[#00f2fe] text-black"
                        }`}
                      >
                        {badgeCount}
                      </span>
                    )}
                  </div>

                  {!isCollapsed && (
                    <div className="flex flex-1 items-center justify-between min-w-0">
                      <span
                        className={`truncate ${
                          isActive ? "font-semibold text-white" : ""
                        }`}
                      >
                        {item.label}
                      </span>

                      {item.badgeKey === "reservationsToday" && (
                        <span
                          title="Reservas activas para hoy"
                          className={`ml-2 inline-flex h-5 min-w-5 items-center justify-center rounded-full px-1.5 text-[11px] font-bold transition-colors ${
                            isActive
                              ? "bg-[#00f2fe]/20 text-[#00f2fe] ring-1 ring-[#00f2fe]/40"
                              : "bg-white/8 text-zinc-300"
                          }`}
                        >
                          {todayReservationsCount}
                        </span>
                      )}

                      {item.badgeKey === "conversationsAlert" &&
                        handoffConversationsCount > 0 && (
                          <span
                            title="Conversaciones en atención manual (Handoff)"
                            className="ml-2 inline-flex items-center gap-1 rounded-full bg-amber-500/20 px-2 py-0.5 text-[11px] font-semibold text-amber-300 ring-1 ring-amber-400/30"
                          >
                            <span className="h-1.5 w-1.5 rounded-full bg-amber-400 animate-pulse" />
                            {handoffConversationsCount}
                          </span>
                        )}
                    </div>
                  )}
                </Link>
              );
            })}
          </nav>

          {/* Sidebar Footer: Active Meta Channel Card & Collapse Toggle */}
          <div className="shrink-0 border-t border-white/8 p-2.5 space-y-2">
            {!isCollapsed && (
              <div className="rounded-xl border border-white/8 bg-[#16181d]/90 px-3 py-2">
                {(() => {
                  const primaryChannel =
                    connectedChannels.find(
                      (c) => c.channel_type === "INSTAGRAM" && c.is_active
                    ) ||
                    connectedChannels.find((c) => c.is_active) ||
                    connectedChannels[0];
                  if (primaryChannel) {
                    return (
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex items-center gap-1.5 font-display text-[10px] font-bold uppercase tracking-wider text-zinc-300 truncate">
                          <Instagram className="h-3.5 w-3.5 shrink-0 text-[#00f2fe]" />
                          <span className="truncate">
                            {primaryChannel.display_identifier ||
                              primaryChannel.external_account_id}
                          </span>
                        </span>
                        <span className="inline-flex shrink-0 items-center gap-1 text-[10px] font-semibold text-emerald-400">
                          <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                          Activo
                        </span>
                      </div>
                    );
                  }
                  return (
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-1.5 font-display text-[10px] font-bold uppercase tracking-wider text-zinc-500 truncate">
                        <Instagram className="h-3.5 w-3.5 shrink-0 text-zinc-500" />
                        <span className="truncate">Meta sin vincular</span>
                      </span>
                      <span className="inline-flex shrink-0 items-center gap-1 text-[10px] font-semibold text-amber-400">
                        <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
                        Pendiente
                      </span>
                    </div>
                  );
                })()}
              </div>
            )}

            <button
              type="button"
              onClick={() => setIsCollapsed((prev) => !prev)}
              className="hidden w-full items-center justify-center gap-2 rounded-xl border border-white/8 bg-white/4 px-3 py-2 text-xs font-medium text-zinc-400 transition-colors hover:border-[#00f2fe]/35 hover:bg-white/8 hover:text-white lg:flex"
              title={
                isCollapsed
                  ? "Expandir menú lateral"
                  : "Contraer menú lateral"
              }
            >
              {isCollapsed ? (
                <ChevronRight className="h-4 w-4" />
              ) : (
                <>
                  <ChevronLeft className="h-4 w-4" />
                  <span>Contraer panel</span>
                </>
              )}
            </button>
          </div>
        </aside>

        {/* Main Content Area */}
        <div className="relative z-10 flex h-screen flex-1 flex-col min-w-0 min-h-0 overflow-hidden">
          {/* Top Header (relative z-40 ensures dropdowns render above main content stacking contexts) */}
          <header className="relative z-40 flex h-14 shrink-0 items-center justify-between border-b border-white/8 bg-[#0d0e11]/95 px-4 backdrop-blur-xl sm:px-6">
            {/* Left: Hamburger + Contextual Breadcrumbs */}
            <div className="flex items-center gap-3 min-w-0">
              <button
                type="button"
                onClick={() => setIsMobileMenuOpen(true)}
                className="rounded-xl border border-white/10 p-2 text-zinc-300 transition-colors hover:bg-white/8 hover:text-white lg:hidden"
                aria-label="Abrir menú de navegación"
              >
                <Menu className="h-5 w-5" />
              </button>

              <nav
                aria-label="Breadcrumb"
                className="flex items-center gap-2 text-sm min-w-0"
              >
                <Link
                  href="/dashboard/reservations"
                  className="hidden font-display text-xs font-bold uppercase tracking-widest text-zinc-500 transition-colors hover:text-[#00f2fe] sm:inline"
                >
                  PLAYMATIC
                </Link>
                <ChevronRight className="hidden h-4 w-4 shrink-0 text-zinc-600 sm:inline" />
                <div className="flex items-center gap-2 truncate">
                  <span className="truncate font-display text-xs font-bold uppercase tracking-wider text-white sm:text-sm">
                    {activeNavItem.label}
                  </span>
                </div>
              </nav>
            </div>

            {/* Right: System AI Status Pill, Stream Indicator, Tenant Selector & User Menu */}
            <div className="flex items-center gap-2.5 sm:gap-3">
              {/* System Status Pill */}
              <Link
                href="/dashboard/settings#bot-toggle"
                title="Configurar estado de recepción automática"
                className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-semibold transition-all ${
                  isBotGloballyEnabled
                    ? "border-emerald-500/35 bg-emerald-500/12 text-emerald-300 hover:bg-emerald-500/20 shadow-[0_0_16px_rgba(16,185,129,0.15)]"
                    : "border-amber-500/35 bg-amber-500/12 text-amber-300 hover:bg-amber-500/20"
                }`}
              >
                <span className="relative flex h-2 w-2">
                  {isBotGloballyEnabled && (
                    <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
                  )}
                  <span
                    className={`relative inline-flex h-2 w-2 rounded-full ${
                      isBotGloballyEnabled ? "bg-emerald-400" : "bg-amber-400"
                    }`}
                  />
                </span>
                <span>
                  {isBotGloballyEnabled ? "Recepción Activa" : "En Pausa"}
                </span>
                <SlidersHorizontal className="hidden h-3 w-3 opacity-70 sm:inline" />
              </Link>

              {/* SSE Stream Status Indicator */}
              {realtimeStatus === "CONNECTED" ? (
                <div
                  className="hidden xl:inline-flex items-center gap-1.5 rounded-full border border-[#00f2fe]/25 bg-[#00f2fe]/8 px-2.5 py-1 text-[11px] font-medium text-[#00f2fe]"
                  title="Conectado al bus de eventos en tiempo real (Redis Pub/Sub SSE)"
                >
                  <Radio className="h-3.5 w-3.5 text-[#00f2fe]" />
                  <span>Tiempo Real</span>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={reconnectNow}
                  className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/35 bg-amber-500/12 px-2.5 py-1 text-xs font-medium text-amber-300 transition-colors hover:bg-amber-500/20"
                  title="Reconectar stream en tiempo real"
                >
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-amber-400" />
                  <WifiOff className="hidden h-3.5 w-3.5 text-amber-400 sm:inline" />
                  <span className="hidden sm:inline">
                    Reconectando
                    {reconnectAttempt > 1 ? ` (${reconnectAttempt})` : "..."}
                  </span>
                </button>
              )}

              {/* Tenant / Restaurant Selector */}
              <div className="relative" ref={tenantDropdownRef}>
                <button
                  type="button"
                  onClick={() => {
                    setIsTenantMenuOpen((prev) => !prev);
                    setIsUserMenuOpen(false);
                  }}
                  className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-[#16181d] px-3 py-1.5 text-xs font-medium text-zinc-200 transition-colors hover:border-[#00f2fe]/40 hover:text-white"
                  aria-expanded={isTenantMenuOpen}
                  aria-haspopup="true"
                >
                  <Store className="h-4 w-4 text-[#00f2fe] shrink-0" />
                  <span className="max-w-[150px] truncate font-semibold text-white sm:max-w-[240px] xl:max-w-[320px]">
                    {tenant?.name || "Restaurante Activo"}
                  </span>
                  <ChevronDown
                    className={`h-3.5 w-3.5 shrink-0 text-zinc-400 transition-transform ${
                      isTenantMenuOpen ? "rotate-180 text-[#00f2fe]" : ""
                    }`}
                  />
                </button>

                {isTenantMenuOpen && (
                  <div className="absolute right-0 top-full mt-2 w-80 origin-top-right rounded-2xl border border-white/15 bg-[#16181d] p-2.5 shadow-[0_20px_50px_rgba(0,0,0,0.85)] z-[100]">
                    <div className="px-3 py-2 border-b border-white/8">
                      <p className="font-display text-[10px] font-bold uppercase tracking-wider text-zinc-400">
                        Local Seleccionado
                      </p>
                    </div>
                    <div className="p-1.5">
                      <div className="flex items-start justify-between gap-2 rounded-xl border border-[#00f2fe]/25 bg-[#00f2fe]/8 p-3 text-xs">
                        <div className="min-w-0 flex-1">
                          <p className="font-semibold text-white leading-snug break-words">
                            {tenant?.name || "Playmatic Restaurante"}
                          </p>
                          <p className="mt-1 flex items-center gap-1 text-[11px] text-zinc-400">
                            <Globe className="h-3 w-3 shrink-0 text-[#00f2fe]" />
                            <span>{tenant?.timezone || "Europe/Madrid"}</span>
                          </p>
                          {tenant?.slug && (
                            <p className="mt-0.5 font-mono text-[10px] text-zinc-500 break-all">
                              slug: {tenant.slug}
                            </p>
                          )}
                        </div>
                        <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#00f2fe] text-black">
                          <Check className="h-3 w-3" />
                        </span>
                      </div>
                    </div>
                    <div className="border-t border-white/8 pt-1.5 px-1.5 pb-1">
                      <Link
                        href="/dashboard/settings"
                        onClick={() => setIsTenantMenuOpen(false)}
                        className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-xs font-medium text-zinc-300 transition-colors hover:bg-white/8 hover:text-white"
                      >
                        <Settings className="h-3.5 w-3.5 shrink-0 text-[#00f2fe]" />
                        <span>Configurar horarios, aforo y canales</span>
                      </Link>
                    </div>
                  </div>
                )}
              </div>

              {/* User Profile Dropdown */}
              <div className="relative" ref={userDropdownRef}>
                <button
                  type="button"
                  onClick={() => {
                    setIsUserMenuOpen((prev) => !prev);
                    setIsTenantMenuOpen(false);
                  }}
                  className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-[#16181d] p-1.5 pr-2.5 text-left transition-colors hover:border-[#00f2fe]/40"
                  aria-expanded={isUserMenuOpen}
                  aria-haspopup="true"
                >
                  <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-playmatic-gradient text-xs font-extrabold text-[#08090c]">
                    {user.full_name
                      ? user.full_name.charAt(0).toUpperCase()
                      : "U"}
                  </div>
                  <div className="hidden md:block max-w-[180px] xl:max-w-[240px]">
                    <p className="truncate text-xs font-semibold text-white leading-tight">
                      {user.full_name}
                    </p>
                    <p className="text-[10px] font-medium text-zinc-400 leading-tight">
                      {user.role}
                    </p>
                  </div>
                  <ChevronDown
                    className={`h-3.5 w-3.5 shrink-0 text-zinc-400 transition-transform ${
                      isUserMenuOpen ? "rotate-180 text-[#00f2fe]" : ""
                    }`}
                  />
                </button>

                {isUserMenuOpen && (
                  <div className="absolute right-0 top-full mt-2 w-72 origin-top-right rounded-2xl border border-white/15 bg-[#16181d] p-2.5 shadow-[0_20px_50px_rgba(0,0,0,0.85)] z-[100]">
                    <div className="border-b border-white/8 px-3 py-2.5">
                      <p className="text-xs font-semibold text-white leading-snug break-words">
                        {user.full_name}
                      </p>
                      <p className="mt-0.5 text-[11px] text-zinc-400 break-all">
                        {user.email}
                      </p>
                      <div className="mt-2 inline-flex items-center gap-1 rounded-md border border-[#00f2fe]/25 bg-[#00f2fe]/10 px-2 py-0.5 text-[10px] font-semibold text-[#00f2fe]">
                        <Shield className="h-3 w-3 shrink-0" />
                        <span>Rol: {user.role}</span>
                      </div>
                    </div>

                    <div className="py-1">
                      <Link
                        href="/dashboard/settings"
                        onClick={() => setIsUserMenuOpen(false)}
                        className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-zinc-300 transition-colors hover:bg-white/8 hover:text-white"
                      >
                        <UserIcon className="h-3.5 w-3.5 text-zinc-400" />
                        <span>Preferencias de cuenta y local</span>
                      </Link>
                    </div>

                    <div className="border-t border-white/8 pt-1">
                      <button
                        type="button"
                        onClick={handleLogout}
                        className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-semibold text-rose-400 transition-colors hover:bg-rose-500/15"
                      >
                        <LogOut className="h-3.5 w-3.5" />
                        <span>Cerrar sesión segura</span>
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </header>

          {/* Page Content */}
          <main
            className={
              pathname?.startsWith("/dashboard/conversations")
                ? "flex flex-1 flex-col min-h-0 overflow-hidden p-3 sm:p-4"
                : "flex-1 min-h-0 overflow-y-auto p-4 sm:p-6"
            }
          >
            {children}
          </main>
        </div>
      </div>
    </DashboardContext.Provider>
  );
}
