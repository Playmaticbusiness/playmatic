"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  Ban,
  Calendar,
  CheckCircle2,
  Clock,
  GitMerge,
  Layers,
  Loader2,
  MapPin,
  Phone,
  Power,
  Radio,
  RefreshCw,
  Sparkles,
  UserPlus,
  Users,
  Utensils,
  X,
  XCircle,
} from "lucide-react";
import { ApiClientError, playmaticApi } from "@/lib/api";
import { useRealtimeStream } from "@/lib/useRealtime";
import type {
  ReservationEventData,
  ReservationStatus,
  TableLiveStatusItem,
  TableLiveStatusResponse,
  TableOccupancyState,
} from "@/types/api";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Modal } from "@/components/ui/Modal";
import { useDashboardContext } from "@/lib/dashboardContext";

interface OccupancyVisualTheme {
  label: string;
  shortLabel: string;
  dotColor: string;
  cardBorder: string;
  cardBg: string;
  tableSurface: string;
  chairColor: string;
  badgeVariant: "success" | "warning" | "danger" | "default";
}

const OCCUPANCY_THEMES: Record<TableOccupancyState, OccupancyVisualTheme> = {
  VACANT: {
    label: "Libre · Disponible",
    shortLabel: "Libre",
    dotColor: "bg-emerald-400",
    cardBorder: "border-emerald-500/35 hover:border-emerald-400",
    cardBg: "bg-[#16181d]/90 hover:bg-emerald-500/8",
    tableSurface:
      "border-emerald-400/70 bg-emerald-500/12 text-emerald-200 shadow-[0_0_20px_rgba(16,185,129,0.1)]",
    chairColor: "bg-emerald-400/70",
    badgeVariant: "success",
  },
  RESERVED: {
    label: "Reservada · Próxima",
    shortLabel: "Reservada",
    dotColor: "bg-amber-400",
    cardBorder: "border-amber-500/40 hover:border-amber-400",
    cardBg: "bg-[#16181d]/90 hover:bg-amber-500/8",
    tableSurface:
      "border-amber-400 bg-amber-500/15 text-amber-200 shadow-[0_0_20px_rgba(245,158,11,0.1)]",
    chairColor: "bg-amber-400/80",
    badgeVariant: "warning",
  },
  OCCUPIED: {
    label: "Ocupada · En Mesa",
    shortLabel: "Ocupada",
    dotColor: "bg-rose-400",
    cardBorder: "border-rose-500/40 hover:border-rose-400",
    cardBg: "bg-[#16181d]/90 hover:bg-rose-500/8",
    tableSurface:
      "border-rose-400 bg-rose-500/15 text-rose-200 shadow-[0_0_20px_rgba(244,63,94,0.1)]",
    chairColor: "bg-rose-400/80",
    badgeVariant: "danger",
  },
  INACTIVE: {
    label: "Bloqueada / Inactiva",
    shortLabel: "Bloqueada",
    dotColor: "bg-zinc-500",
    cardBorder: "border-white/10 hover:border-white/20",
    cardBg: "bg-[#121316]/70 opacity-65",
    tableSurface: "border-white/15 bg-white/5 text-zinc-400",
    chairColor: "bg-zinc-600",
    badgeVariant: "default",
  },
};

const SHIFT_QUICK_PRESETS = [
  { label: "Comida · 14:00", time: "14:00" },
  { label: "Comida · 15:00", time: "15:00" },
  { label: "Cena · 21:00", time: "21:00" },
  { label: "Cena · 22:00", time: "22:00" },
];

function getTodayLocalISO(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function getCurrentTimeHHMM(): string {
  const now = new Date();
  const h = String(now.getHours()).padStart(2, "0");
  const min = String(now.getMinutes()).padStart(2, "0");
  return `${h}:${min}`;
}

function formatLocalTime(isoUtc: string | null, timezone = "Europe/Madrid"): string {
  if (!isoUtc) return "--:--";
  try {
    return new Intl.DateTimeFormat("es-ES", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: timezone,
    }).format(new Date(isoUtc));
  } catch {
    return isoUtc.slice(11, 16);
  }
}

/**
 * Interactive Visual Representation of a Restaurant Table with surrounding chairs
 */
function TableFloorCard({
  table,
  timezone,
  isSelected,
  isHighlighted,
  onSelect,
}: {
  table: TableLiveStatusItem;
  timezone: string;
  isSelected: boolean;
  isHighlighted: boolean;
  onSelect: (table: TableLiveStatusItem) => void;
}) {
  const theme = OCCUPANCY_THEMES[table.occupancy_state];
  const res = table.active_reservation || table.next_reservation;
  const hasAllergensOrNotes = Boolean(
    table.active_reservation?.special_requests?.trim()
  );

  // Compute visual chair distribution around the table
  const chairCount = Math.min(Math.max(table.capacity_max, 2), 10);
  const topChairs = Math.ceil((chairCount - 2) / 2);
  const bottomChairs = Math.max(0, chairCount - 2 - topChairs);

  return (
    <button
      type="button"
      onClick={() => onSelect(table)}
      className={`group relative flex flex-col justify-between rounded-2xl border-2 p-4 text-left transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-blue-500 ${
        theme.cardBorder
      } ${theme.cardBg} ${
        isSelected ? "ring-2 ring-blue-600 shadow-md scale-[1.01]" : "shadow-2xs"
      } ${isHighlighted ? "animate-pulse ring-2 ring-emerald-500" : ""}`}
    >
      {/* Top Row: Table Code + Status Badge */}
      <div className="flex w-full items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <span className="font-display text-base font-extrabold tracking-tight text-white">
            {table.table_number}
          </span>
          {table.is_combinable && (
            <span
              title="Mesa combinable"
              className="inline-flex items-center rounded bg-white/10 px-1.5 py-0.5 text-[10px] font-medium text-zinc-300"
            >
              <GitMerge className="h-3 w-3" />
            </span>
          )}
        </div>
        <Badge variant={theme.badgeVariant} dot>
          {theme.shortLabel}
        </Badge>
      </div>

      {/* Center Architectural Table + Chairs Graphic */}
      <div className="my-4 flex flex-col items-center justify-center py-1">
        {/* Top Chairs */}
        {topChairs > 0 && (
          <div className="mb-1.5 flex items-center justify-center gap-2">
            {Array.from({ length: topChairs }).map((_, idx) => (
              <span
                key={`top-${idx}`}
                className={`h-2 w-6 rounded-t-full transition-transform group-hover:scale-105 ${theme.chairColor}`}
              />
            ))}
          </div>
        )}

        <div className="flex items-center justify-center gap-1.5">
          {/* Left Chair */}
          <span
            className={`h-7 w-2 rounded-l-full transition-transform group-hover:scale-105 ${theme.chairColor}`}
          />

          {/* Table Top Surface */}
          <div
            className={`flex min-h-[3.5rem] min-w-[6.75rem] flex-col items-center justify-center rounded-xl border-2 px-3 py-1.5 shadow-xs transition-transform group-hover:scale-[1.02] ${
              table.capacity_max <= 2 ? "rounded-full min-w-[4.75rem]" : ""
            } ${theme.tableSurface}`}
          >
            <div className="flex items-center gap-1 text-xs font-bold">
              <Users className="h-3.5 w-3.5 opacity-80" />
              <span>
                {table.capacity_min === table.capacity_max
                  ? `${table.capacity_max} PAX`
                  : `${table.capacity_min}-${table.capacity_max} PAX`}
              </span>
            </div>
            <span className="mt-0.5 text-[10px] font-medium opacity-75">
              {table.area_name}
            </span>
          </div>

          {/* Right Chair */}
          <span
            className={`h-7 w-2 rounded-r-full transition-transform group-hover:scale-105 ${theme.chairColor}`}
          />
        </div>

        {/* Bottom Chairs */}
        {bottomChairs > 0 && (
          <div className="mt-1.5 flex items-center justify-center gap-2">
            {Array.from({ length: bottomChairs }).map((_, idx) => (
              <span
                key={`bot-${idx}`}
                className={`h-2 w-6 rounded-b-full transition-transform group-hover:scale-105 ${theme.chairColor}`}
              />
            ))}
          </div>
        )}
      </div>

      {/* Bottom Info Footer: Customer / Time / Allergen Alert */}
      <div className="w-full border-t border-white/10 pt-2.5">
        {table.occupancy_state === "INACTIVE" ? (
          <div className="flex items-center justify-between text-xs text-zinc-500">
            <span>Fuera de servicio</span>
            <Ban className="h-3.5 w-3.5 text-zinc-500" />
          </div>
        ) : table.active_reservation ? (
          <div className="space-y-1">
            <div className="flex items-center justify-between gap-1">
              <span className="truncate text-xs font-bold text-white">
                {table.active_reservation.customer_name}
              </span>
              <span className="shrink-0 rounded bg-white/10 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[#00f2fe]">
                {formatLocalTime(
                  table.active_reservation.reservation_time,
                  timezone
                )}
              </span>
            </div>

            <div className="flex items-center justify-between text-[11px] text-zinc-400">
              <span>{table.active_reservation.party_size} comensales</span>
              {table.occupancy_state === "OCCUPIED" &&
              table.remaining_minutes !== null ? (
                <span className="font-semibold text-rose-400">
                  Libera en {table.remaining_minutes} min
                </span>
              ) : table.minutes_until_reservation !== null ? (
                <span className="font-semibold text-amber-300">
                  En {table.minutes_until_reservation} min
                </span>
              ) : null}
            </div>

            {hasAllergensOrNotes && (
              <div className="mt-1.5 flex items-center gap-1 rounded-md border border-amber-500/35 bg-amber-500/15 px-2 py-1 text-[11px] font-semibold text-amber-200">
                <AlertTriangle className="h-3 w-3 shrink-0 text-amber-400" />
                <span className="truncate">
                  {table.active_reservation.special_requests}
                </span>
              </div>
            )}
          </div>
        ) : (
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-emerald-400">
              Disponible para sentar
            </span>
            {res && (
              <span
                className="font-mono text-[11px] text-zinc-400"
                title={`Próxima reserva: ${res.customer_name}`}
              >
                Próx: {formatLocalTime(res.reservation_time, timezone)}
              </span>
            )}
          </div>
        )}
      </div>
    </button>
  );
}

export default function InteractiveFloorPlanPage() {
  const { tenant } = useDashboardContext();
  const tenantTimezone = tenant?.timezone || "Europe/Madrid";

  // Filter & Time Mode State
  const [selectedAreaId, setSelectedAreaId] = useState<string>("ALL");
  const [isLiveNowMode, setIsLiveNowMode] = useState<boolean>(true);
  const [customDate, setCustomDate] = useState<string>(getTodayLocalISO);
  const [customTime, setCustomTime] = useState<string>(getCurrentTimeHHMM);

  // Floor Plan Data State
  const [floorData, setFloorData] = useState<TableLiveStatusResponse | null>(
    null
  );
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Selected Table Drawer & Highlight State
  const [selectedTableId, setSelectedTableId] = useState<string | null>(null);
  const [highlightedTableId, setHighlightedTableId] = useState<string | null>(
    null
  );
  const [isUpdatingAction, setIsUpdatingAction] = useState<boolean>(false);

  // Walk-in / Quick Seat Modal State
  const [isWalkInModalOpen, setIsWalkInModalOpen] = useState<boolean>(false);
  const [walkInName, setWalkInName] = useState<string>("Cliente en Sala (Walk-in)");
  const [walkInPhone, setWalkInPhone] = useState<string>("+34600000000");
  const [walkInPartySize, setWalkInPartySize] = useState<number>(2);
  const [walkInNotes, setWalkInNotes] = useState<string>("");
  const [walkInError, setWalkInError] = useState<string | null>(null);
  const [isSubmittingWalkIn, setIsSubmittingWalkIn] = useState<boolean>(false);

  const buildTargetDatetimeParam = useCallback((): string | undefined => {
    if (isLiveNowMode) {
      return undefined;
    }
    return `${customDate}T${customTime}:00`;
  }, [isLiveNowMode, customDate, customTime]);

  const fetchFloorStatus = useCallback(
    async (options: { silent?: boolean } = {}) => {
      if (!options.silent) {
        setIsLoading(true);
      } else {
        setIsRefreshing(true);
      }
      setErrorMsg(null);

      try {
        const targetDt = buildTargetDatetimeParam();
        const response = await playmaticApi.tables.getLiveStatus({
          target_datetime: targetDt,
        });
        setFloorData(response);
      } catch (err) {
        if (err instanceof ApiClientError) {
          setErrorMsg(err.message);
        } else {
          setErrorMsg(
            "No se pudo sincronizar el estado en vivo del plano de sala."
          );
        }
      } finally {
        setIsLoading(false);
        setIsRefreshing(false);
      }
    },
    [buildTargetDatetimeParam]
  );

  useEffect(() => {
    void fetchFloorStatus();
  }, [fetchFloorStatus]);

  // Periodic 60s refresh when in "Turno Actual (Ahora)" mode to update remaining minutes
  useEffect(() => {
    if (!isLiveNowMode) return;
    const interval = setInterval(() => {
      void fetchFloorStatus({ silent: true });
    }, 60000);
    return () => clearInterval(interval);
  }, [isLiveNowMode, fetchFloorStatus]);

  // Real-Time SSE Subscription
  const handleRealtimeReservationChange = useCallback(
    (data: ReservationEventData) => {
      const affectedTableId = data?.reservation?.table_id || null;
      if (affectedTableId) {
        setHighlightedTableId(affectedTableId);
        setTimeout(() => {
          setHighlightedTableId((curr) =>
            curr === affectedTableId ? null : curr
          );
        }, 4000);
      }
      void fetchFloorStatus({ silent: true });
    },
    [fetchFloorStatus]
  );

  const { status: realtimeStatus } = useRealtimeStream({
    onReservationCreated: handleRealtimeReservationChange,
    onReservationStatusUpdated: handleRealtimeReservationChange,
  });

  const visibleTables = useMemo(() => {
    if (!floorData) return [];
    if (selectedAreaId === "ALL") return floorData.tables;
    return floorData.tables.filter((t) => t.area_id === selectedAreaId);
  }, [floorData, selectedAreaId]);

  const selectedTable = useMemo(() => {
    if (!floorData || !selectedTableId) return null;
    return floorData.tables.find((t) => t.id === selectedTableId) || null;
  }, [floorData, selectedTableId]);

  const visibleSummary = useMemo(() => {
    const totalTables = visibleTables.length;
    const vacant = visibleTables.filter(
      (t) => t.occupancy_state === "VACANT"
    ).length;
    const reserved = visibleTables.filter(
      (t) => t.occupancy_state === "RESERVED"
    ).length;
    const occupied = visibleTables.filter(
      (t) => t.occupancy_state === "OCCUPIED"
    ).length;
    const inactive = visibleTables.filter(
      (t) => t.occupancy_state === "INACTIVE"
    ).length;

    const totalPaxCapacity = visibleTables
      .filter((t) => t.occupancy_state !== "INACTIVE")
      .reduce((acc, t) => acc + t.capacity_max, 0);

    const assignedPax = visibleTables
      .filter(
        (t) =>
          t.occupancy_state === "OCCUPIED" || t.occupancy_state === "RESERVED"
      )
      .reduce((acc, t) => acc + (t.active_reservation?.party_size || 0), 0);

    const occupancyPct =
      totalPaxCapacity > 0
        ? Math.min(100, Math.round((assignedPax / totalPaxCapacity) * 100))
        : 0;

    return {
      totalTables,
      vacant,
      reserved,
      occupied,
      inactive,
      totalPaxCapacity,
      assignedPax,
      occupancyPct,
    };
  }, [visibleTables]);

  const handleReservationStatusAction = async (
    reservationId: string,
    targetStatus: ReservationStatus
  ) => {
    setIsUpdatingAction(true);
    setErrorMsg(null);
    try {
      await playmaticApi.reservations.update(reservationId, {
        status: targetStatus,
      });
      await fetchFloorStatus({ silent: true });
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg("No se pudo actualizar el estado de la reserva.");
      }
    } finally {
      setIsUpdatingAction(false);
    }
  };

  const handleReassignTable = async (
    reservationId: string,
    targetTableId: string
  ) => {
    if (!targetTableId) return;
    setIsUpdatingAction(true);
    setErrorMsg(null);
    try {
      await playmaticApi.reservations.update(reservationId, {
        table_id: targetTableId,
      });
      setSelectedTableId(targetTableId);
      await fetchFloorStatus({ silent: true });
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg("No se pudo mover la reserva a la mesa seleccionada.");
      }
    } finally {
      setIsUpdatingAction(false);
    }
  };

  const handleToggleTableActive = async (table: TableLiveStatusItem) => {
    setIsUpdatingAction(true);
    setErrorMsg(null);
    try {
      await playmaticApi.settings.updateTable(table.id, {
        is_active: !table.is_active,
      });
      await fetchFloorStatus({ silent: true });
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg(
          "No se pudo cambiar el estado operativo de la mesa (requiere rol OWNER o MANAGER)."
        );
      }
    } finally {
      setIsUpdatingAction(false);
    }
  };

  const openWalkInModalForTable = (table: TableLiveStatusItem) => {
    setWalkInError(null);
    setWalkInName("Cliente en Sala (Walk-in)");
    setWalkInPhone("+34600000000");
    setWalkInPartySize(Math.max(table.capacity_min, Math.min(2, table.capacity_max)));
    setWalkInNotes("");
    setIsWalkInModalOpen(true);
  };

  const handleConfirmWalkInSeat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedTable) return;
    setWalkInError(null);
    setIsSubmittingWalkIn(true);

    try {
      const targetIso = isLiveNowMode
        ? new Date().toISOString()
        : `${customDate}T${customTime}:00`;

      await playmaticApi.reservations.create({
        customer_name: walkInName.trim() || "Cliente en Sala",
        customer_phone: walkInPhone.trim() || "+34600000000",
        party_size: Number(walkInPartySize),
        reservation_time: targetIso,
        area_id: selectedTable.area_id,
        table_id: selectedTable.id,
        special_requests: walkInNotes.trim() || null,
      });

      setIsWalkInModalOpen(false);
      await fetchFloorStatus({ silent: true });
    } catch (err) {
      if (err instanceof ApiClientError) {
        setWalkInError(err.message);
      } else {
        setWalkInError("No se pudo sentar la mesa. Verifica el horario de apertura.");
      }
    } finally {
      setIsSubmittingWalkIn(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header Title & Live Status Bar */}
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="font-display text-lg font-extrabold uppercase tracking-wider text-white sm:text-2xl">
              Plano Visual Interactivo de{" "}
              <span className="playmatic-gradient-text">Sala</span>
            </h1>
            {floorData?.shift_name ? (
              <Badge variant="info" dot>
                Turno: {floorData.shift_name}
              </Badge>
            ) : floorData && !floorData.is_within_operating_hours ? (
              <Badge variant="default">Fuera de turno de cocina</Badge>
            ) : null}
          </div>
          <p className="mt-1 text-sm text-zinc-400">
            Control visual TPV en tiempo real para jefes de sala y recepción
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <div className="hidden items-center gap-1.5 rounded-full border border-white/10 bg-[#16181d] px-3 py-1.5 text-xs font-medium text-zinc-300 sm:flex">
            <Radio
              className={`h-3.5 w-3.5 ${
                realtimeStatus === "CONNECTED"
                  ? "text-[#00f2fe]"
                  : "text-amber-400"
              }`}
            />
            <span>
              {realtimeStatus === "CONNECTED"
                ? "Sala sincronizada en vivo"
                : "Reconectando..."}
            </span>
          </div>

          <Button
            variant="outline"
            size="md"
            isLoading={isRefreshing}
            onClick={() => void fetchFloorStatus({ silent: true })}
            leftIcon={<RefreshCw className="h-4 w-4 text-[#00f2fe]" />}
          >
            Sincronizar
          </Button>
        </div>
      </div>

      {/* Top Control Bar: Area Tabs + Time/Shift Selector + Visual Legend & Occupancy Meter */}
      <div className="playmatic-glass space-y-4 rounded-2xl p-4 sm:p-5">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
          {/* Dining Area Tabs */}
          <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-white/10 bg-[#121316] p-1">
            <button
              type="button"
              onClick={() => setSelectedAreaId("ALL")}
              className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition-all ${
                selectedAreaId === "ALL"
                  ? "bg-[#00f2fe]/15 text-[#00f2fe] ring-1 ring-[#00f2fe]/35"
                  : "text-zinc-400 hover:text-white"
              }`}
            >
              <Layers className="h-3.5 w-3.5" />
              <span>Todas las Zonas</span>
              <span className="rounded-full bg-white/10 px-1.5 py-0.5 text-[10px] text-white">
                {floorData?.tables.length || 0}
              </span>
            </button>

            {floorData?.areas.map((area) => {
              const count = floorData.tables.filter(
                (t) => t.area_id === area.id
              ).length;
              const isActiveTab = selectedAreaId === area.id;
              return (
                <button
                  key={area.id}
                  type="button"
                  onClick={() => setSelectedAreaId(area.id)}
                  className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition-all ${
                    isActiveTab
                      ? "bg-[#00f2fe]/15 text-[#00f2fe] ring-1 ring-[#00f2fe]/35"
                      : "text-zinc-400 hover:text-white"
                  }`}
                >
                  <MapPin className="h-3.5 w-3.5" />
                  <span>{area.name}</span>
                  <span className="rounded-full bg-white/10 px-1.5 py-0.5 text-[10px] text-white">
                    {count}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Shift & Time Selector */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setIsLiveNowMode(true)}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold transition-colors ${
                isLiveNowMode
                  ? "border-[#00f2fe]/50 bg-[#00f2fe]/15 text-[#00f2fe]"
                  : "border-white/10 bg-[#121316] text-zinc-300 hover:text-white"
              }`}
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span>Turno Actual (Ahora)</span>
            </button>

            {SHIFT_QUICK_PRESETS.map((preset) => {
              const isSelectedPreset =
                !isLiveNowMode &&
                customDate === getTodayLocalISO() &&
                customTime === preset.time;
              return (
                <button
                  key={preset.time}
                  type="button"
                  onClick={() => {
                    setCustomDate(getTodayLocalISO());
                    setCustomTime(preset.time);
                    setIsLiveNowMode(false);
                  }}
                  className={`rounded-xl border px-2.5 py-2 text-xs font-medium transition-colors ${
                    isSelectedPreset
                      ? "border-[#00f2fe]/50 bg-[#00f2fe]/15 text-[#00f2fe] font-semibold"
                      : "border-white/10 bg-[#121316] text-zinc-400 hover:text-white"
                  }`}
                >
                  {preset.label}
                </button>
              );
            })}

            <div className="flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#121316] px-2.5 py-1.5">
              <Calendar className="h-3.5 w-3.5 text-[#00f2fe]" />
              <input
                type="date"
                aria-label="Fecha del plano"
                value={customDate}
                onChange={(e) => {
                  setCustomDate(e.target.value);
                  setIsLiveNowMode(false);
                }}
                className="bg-transparent text-xs font-medium text-white focus:outline-none"
              />
              <Clock className="ml-1 h-3.5 w-3.5 text-[#00f2fe]" />
              <input
                type="time"
                aria-label="Hora del plano"
                value={customTime}
                onChange={(e) => {
                  setCustomTime(e.target.value);
                  setIsLiveNowMode(false);
                }}
                className="bg-transparent text-xs font-medium text-white focus:outline-none"
              />
            </div>
          </div>
        </div>

        {/* Visual Color Legend & Capacity Progress Bar */}
        <div className="flex flex-col justify-between gap-4 border-t border-white/8 pt-4 md:flex-row md:items-center">
          {/* 4-State Legend */}
          <div className="flex flex-wrap items-center gap-4 text-xs">
            <div className="flex items-center gap-2">
              <span className="h-3 w-3 rounded-full bg-emerald-400" />
              <span className="font-semibold text-zinc-300">
                Libre ({visibleSummary.vacant})
              </span>
            </div>
            <div className="flex items-center gap-2">
              <span className="h-3 w-3 rounded-full bg-amber-400" />
              <span className="font-semibold text-zinc-300">
                Reservada ({visibleSummary.reserved})
              </span>
            </div>
            <div className="flex items-center gap-2">
              <span className="h-3 w-3 rounded-full bg-rose-400" />
              <span className="font-semibold text-zinc-300">
                Ocupada / Sentada ({visibleSummary.occupied})
              </span>
            </div>
            <div className="flex items-center gap-2">
              <span className="h-3 w-3 rounded-full bg-zinc-500" />
              <span className="font-semibold text-zinc-400">
                Bloqueada ({visibleSummary.inactive})
              </span>
            </div>
          </div>

          {/* Capacity & Occupancy Meter */}
          <div className="flex items-center gap-3">
            <div className="text-right text-xs">
              <span className="font-bold text-white">
                {visibleSummary.assignedPax} / {visibleSummary.totalPaxCapacity}{" "}
                plazas ocupadas
              </span>
              <span className="ml-1.5 rounded border border-[#00f2fe]/30 bg-[#00f2fe]/10 px-1.5 py-0.5 font-bold text-[#00f2fe]">
                {visibleSummary.occupancyPct}% de ocupación
              </span>
            </div>
            <div className="h-2.5 w-28 overflow-hidden rounded-full bg-white/10">
              <div
                className={`h-full rounded-full transition-all duration-300 ${
                  visibleSummary.occupancyPct >= 85
                    ? "bg-rose-400"
                    : visibleSummary.occupancyPct >= 50
                    ? "bg-amber-400"
                    : "bg-emerald-400"
                }`}
                style={{ width: `${visibleSummary.occupancyPct}%` }}
              />
            </div>
          </div>
        </div>
      </div>

      {/* Error Alert */}
      {errorMsg && (
        <div
          role="alert"
          className="flex items-center gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
        >
          <AlertCircle className="h-4 w-4 shrink-0 text-red-600" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Main Content Layout: Floor Grid + Interactive Side Drawer */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Floor Grid */}
        <div
          className={`${
            selectedTable ? "lg:col-span-8" : "lg:col-span-12"
          } transition-all`}
        >
          {isLoading ? (
            <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-200 bg-white py-20">
              <Loader2 className="h-8 w-8 animate-spin text-blue-600" />
              <p className="mt-3 text-sm text-slate-500">
                Cargando plano interactivo de mesas...
              </p>
            </div>
          ) : visibleTables.length === 0 ? (
            <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-200 bg-white py-16 text-center">
              <Utensils className="h-10 w-10 text-slate-300" />
              <h3 className="mt-3 text-sm font-semibold text-slate-900">
                No hay mesas configuradas en esta zona
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                Puedes añadir nuevas zonas o mesas desde la pestaña de
                Configuración.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-4">
              {visibleTables.map((table) => (
                <TableFloorCard
                  key={table.id}
                  table={table}
                  timezone={tenantTimezone}
                  isSelected={selectedTable?.id === table.id}
                  isHighlighted={highlightedTableId === table.id}
                  onSelect={(clicked) => setSelectedTableId(clicked.id)}
                />
              ))}
            </div>
          )}
        </div>

        {/* Side Detail Drawer / Sheet when a Table is Selected */}
        {selectedTable && (
          <div className="lg:col-span-4">
            <div className="playmatic-glass sticky top-24 rounded-2xl p-5">
              {/* Drawer Header */}
              <div className="flex items-start justify-between border-b border-white/10 pb-4">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-display text-lg font-extrabold text-white">
                      Mesa {selectedTable.table_number}
                    </span>
                    <Badge
                      variant={
                        OCCUPANCY_THEMES[selectedTable.occupancy_state]
                          .badgeVariant
                      }
                      dot
                    >
                      {OCCUPANCY_THEMES[selectedTable.occupancy_state].label}
                    </Badge>
                  </div>
                  <p className="mt-1 text-xs text-zinc-400">
                    Zona: <strong className="text-white">{selectedTable.area_name}</strong> · Capacidad:{" "}
                    <strong className="text-[#00f2fe]">
                      {selectedTable.capacity_min}-{selectedTable.capacity_max}{" "}
                      PAX
                    </strong>
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() => setSelectedTableId(null)}
                  className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white"
                  aria-label="Cerrar detalle de mesa"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              {/* Technical Attributes */}
              <div className="mt-4 grid grid-cols-2 gap-2.5 rounded-xl border border-white/8 bg-[#121316] p-3 text-xs">
                <div>
                  <span className="text-zinc-400">Capacidad Mín / Máx</span>
                  <p className="mt-0.5 font-semibold text-white">
                    {selectedTable.capacity_min} a {selectedTable.capacity_max}{" "}
                    comensales
                  </p>
                </div>
                <div>
                  <span className="text-zinc-400">Unión de mesas</span>
                  <p className="mt-0.5 font-semibold text-white">
                    {selectedTable.is_combinable
                      ? "Combinable (Sí)"
                      : "Mesa Fija (No)"}
                  </p>
                </div>
              </div>

              {/* Conditional Body Based on Occupancy State */}
              <div className="mt-5 space-y-4">
                {selectedTable.occupancy_state === "VACANT" && (
                  <div className="space-y-4">
                    <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 p-3.5 text-xs text-emerald-200">
                      <p className="font-semibold text-emerald-300">
                        Mesa libre en la franja seleccionada
                      </p>
                      <p className="mt-1 text-emerald-200/80">
                        Puedes sentar comensales espontáneos (Walk-in) de forma
                        inmediata bloqueando la mesa atómicamente.
                      </p>
                    </div>

                    {selectedTable.next_reservation && (
                      <div className="rounded-xl border border-white/10 bg-[#121316] p-3 text-xs">
                        <p className="font-semibold text-zinc-300">
                          Próxima reserva programada hoy:
                        </p>
                        <p className="mt-1 text-zinc-400">
                          <strong className="text-white">
                            {selectedTable.next_reservation.customer_name}
                          </strong>{" "}
                          ({selectedTable.next_reservation.party_size} PAX) a las{" "}
                          <strong className="text-[#00f2fe]">
                            {formatLocalTime(
                              selectedTable.next_reservation.reservation_time,
                              tenantTimezone
                            )}
                          </strong>
                        </p>
                      </div>
                    )}

                    <Button
                      variant="primary"
                      className="w-full"
                      onClick={() => openWalkInModalForTable(selectedTable)}
                      leftIcon={<UserPlus className="h-4 w-4" />}
                    >
                      Sentar comensales sin reserva
                    </Button>
                  </div>
                )}

                {(selectedTable.occupancy_state === "RESERVED" ||
                  selectedTable.occupancy_state === "OCCUPIED") &&
                  selectedTable.active_reservation && (
                    <div className="space-y-4">
                      {/* Customer Details Card */}
                      <div className="rounded-xl border border-white/10 bg-[#121316] p-3.5 space-y-2.5">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-semibold uppercase text-zinc-400">
                            Titular de Reserva
                          </span>
                          <span className="rounded-md border border-[#00f2fe]/30 bg-[#00f2fe]/10 px-2 py-0.5 text-xs font-bold text-[#00f2fe]">
                            {selectedTable.active_reservation.party_size} PAX
                          </span>
                        </div>

                        <p className="text-base font-bold text-white">
                          {selectedTable.active_reservation.customer_name}
                        </p>

                        <div className="flex items-center gap-2 text-xs text-zinc-400">
                          <Phone className="h-3.5 w-3.5 text-[#00f2fe]" />
                          <a
                            href={`tel:${selectedTable.active_reservation.customer_phone}`}
                            className="font-mono font-medium text-[#00f2fe] hover:underline"
                          >
                            {selectedTable.active_reservation.customer_phone}
                          </a>
                        </div>

                        <div className="grid grid-cols-2 gap-2 border-t border-white/8 pt-2.5 text-xs">
                          <div>
                            <span className="text-zinc-400">Hora entrada</span>
                            <p className="font-mono font-bold text-white">
                              {formatLocalTime(
                                selectedTable.active_reservation
                                  .reservation_time,
                                tenantTimezone
                              )}
                            </p>
                          </div>
                          <div>
                            <span className="text-zinc-400">
                              Liberación est.
                            </span>
                            <p className="font-mono font-bold text-white">
                              {formatLocalTime(
                                selectedTable.estimated_release_time,
                                tenantTimezone
                              )}
                            </p>
                          </div>
                        </div>

                        {selectedTable.active_reservation.special_requests && (
                          <div className="rounded-lg border border-amber-500/35 bg-amber-500/12 p-2.5 text-xs text-amber-200">
                            <div className="flex items-center gap-1.5 font-bold text-amber-300">
                              <AlertTriangle className="h-3.5 w-3.5" />
                              <span>Alérgenos / Notas de Mesa:</span>
                            </div>
                            <p className="mt-1">
                              {
                                selectedTable.active_reservation
                                  .special_requests
                              }
                            </p>
                          </div>
                        )}
                      </div>

                      {/* Quick TPV Actions */}
                      <div className="space-y-2.5">
                        {/* Reassign / Move to another Vacant Table */}
                        <div className="rounded-xl border border-white/10 bg-[#121316] p-2.5">
                          <label className="block text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
                            Mover reserva a otra mesa libre
                          </label>
                          <select
                            disabled={isUpdatingAction}
                            defaultValue=""
                            onChange={(e) => {
                              const newTblId = e.target.value;
                              if (newTblId && selectedTable.active_reservation) {
                                void handleReassignTable(
                                  selectedTable.active_reservation.id,
                                  newTblId
                                );
                              }
                            }}
                            className="mt-1.5 block w-full rounded-lg border border-white/10 bg-[#16181d] px-2.5 py-1.5 text-xs text-white focus:border-[#00f2fe] focus:outline-none"
                          >
                            <option value="">
                              Seleccionar mesa libre compatible...
                            </option>
                            {(floorData?.tables || [])
                              .filter(
                                (t) =>
                                  t.occupancy_state === "VACANT" &&
                                  t.id !== selectedTable.id &&
                                  selectedTable.active_reservation &&
                                  t.capacity_min <=
                                    selectedTable.active_reservation
                                      .party_size &&
                                  t.capacity_max >=
                                    selectedTable.active_reservation.party_size
                              )
                              .map((freeTbl) => (
                                <option key={freeTbl.id} value={freeTbl.id}>
                                  Mesa {freeTbl.table_number} ·{" "}
                                  {freeTbl.area_name} ({freeTbl.capacity_min}-
                                  {freeTbl.capacity_max} PAX)
                                </option>
                              ))}
                          </select>
                        </div>

                        <Button
                          variant="primary"
                          className="w-full"
                          isLoading={isUpdatingAction}
                          onClick={() =>
                            void handleReservationStatusAction(
                              selectedTable.active_reservation!.id,
                              "COMPLETED"
                            )
                          }
                          leftIcon={<CheckCircle2 className="h-4 w-4" />}
                        >
                          Marcar Completada / Liberar Mesa
                        </Button>

                        <div className="grid grid-cols-2 gap-2">
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={isUpdatingAction}
                            onClick={() =>
                              void handleReservationStatusAction(
                                selectedTable.active_reservation!.id,
                                "NO_SHOW"
                              )
                            }
                            leftIcon={
                              <XCircle className="h-3.5 w-3.5 text-amber-400" />
                            }
                          >
                            Marcar No-Show
                          </Button>

                          <Button
                            variant="outline"
                            size="sm"
                            disabled={isUpdatingAction}
                            onClick={() =>
                              void handleReservationStatusAction(
                                selectedTable.active_reservation!.id,
                                "CANCELLED"
                              )
                            }
                            leftIcon={
                              <Ban className="h-3.5 w-3.5 text-rose-400" />
                            }
                          >
                            Cancelar Reserva
                          </Button>
                        </div>
                      </div>
                    </div>
                  )}

                {/* Block / Unblock Physical Table Toggle */}
                <div className="border-t border-white/10 pt-4">
                  <Button
                    variant="ghost"
                    size="sm"
                    className="w-full text-zinc-400"
                    disabled={isUpdatingAction}
                    onClick={() => void handleToggleTableActive(selectedTable)}
                    leftIcon={<Power className="h-3.5 w-3.5" />}
                  >
                    {selectedTable.is_active
                      ? "Bloquear mesa temporalmente (Inactiva)"
                      : "Reactivar mesa para servicio"}
                  </Button>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Modal: Sentar Comensales sin Reserva (Walk-in) */}
      <Modal
        isOpen={isWalkInModalOpen}
        onClose={() => setIsWalkInModalOpen(false)}
        title={
          selectedTable
            ? `Sentar Comensales en Mesa ${selectedTable.table_number}`
            : "Sentar Comensales sin Reserva"
        }
        description={
          selectedTable
            ? `Zona: ${selectedTable.area_name} · Capacidad: ${selectedTable.capacity_min}-${selectedTable.capacity_max} PAX`
            : undefined
        }
      >
        <form onSubmit={handleConfirmWalkInSeat} className="space-y-4">
          {walkInError && (
            <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700">
              {walkInError}
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Input
              label="Nombre o Referencia"
              required
              value={walkInName}
              onChange={(e) => setWalkInName(e.target.value)}
            />
            <Input
              label="Teléfono de contacto"
              required
              value={walkInPhone}
              onChange={(e) => setWalkInPhone(e.target.value)}
            />
          </div>

          <Input
            label={`Número de comensales (${
              selectedTable
                ? `${selectedTable.capacity_min} a ${selectedTable.capacity_max} PAX`
                : "PAX"
            })`}
            type="number"
            min={selectedTable?.capacity_min || 1}
            max={selectedTable?.capacity_max || 50}
            required
            value={walkInPartySize}
            onChange={(e) => setWalkInPartySize(Number(e.target.value))}
          />

          <Input
            label="Alérgenos / Notas de comanda"
            placeholder="Ej. Sin gluten, trona para bebé..."
            value={walkInNotes}
            onChange={(e) => setWalkInNotes(e.target.value)}
          />

          <div className="flex items-center justify-end gap-2.5 border-t border-slate-100 pt-4">
            <Button
              type="button"
              variant="outline"
              onClick={() => setIsWalkInModalOpen(false)}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              variant="primary"
              isLoading={isSubmittingWalkIn}
            >
              Ocupar Mesa Ahora
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
