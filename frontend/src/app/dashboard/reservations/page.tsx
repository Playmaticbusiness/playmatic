"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  AlertTriangle,
  Bot,
  Calendar as CalendarIcon,
  CheckCircle2,
  Clock,
  ExternalLink,
  Filter,
  Instagram,
  Loader2,
  MapPin,
  Moon,
  PauseCircle,
  Phone,
  PlayCircle,
  Plus,
  Printer,
  RefreshCw,
  Sparkles,
  Sun,
  UserCheck,
  Users,
  XCircle,
} from "lucide-react";
import { ApiClientError, playmaticApi } from "@/lib/api";
import { useRealtimeStream } from "@/lib/useRealtime";
import type {
  DiningAreaRead,
  ReservationEventData,
  ReservationRead,
  ReservationStatus,
} from "@/types/api";
import { Badge, getReservationStatusBadgeMeta } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Modal } from "@/components/ui/Modal";
import { useDashboardContext } from "@/lib/dashboardContext";

function formatLocalISODate(offsetDays = 0): string {
  const date = new Date();
  date.setDate(date.getDate() + offsetDays);
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function formatReservationTime(
  isoUtcString: string,
  timezone = "Europe/Madrid"
): string {
  try {
    const dt = new Date(isoUtcString);
    return new Intl.DateTimeFormat("es-ES", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: timezone,
    }).format(dt);
  } catch {
    return isoUtcString.slice(11, 16);
  }
}

function formatReservationDateShort(
  isoUtcString: string,
  timezone = "Europe/Madrid"
): string {
  try {
    const dt = new Date(isoUtcString);
    return new Intl.DateTimeFormat("es-ES", {
      day: "2-digit",
      month: "short",
      timeZone: timezone,
    }).format(dt);
  } catch {
    return isoUtcString.slice(0, 10);
  }
}

function getReservationLocalDate(
  isoUtcString: string,
  timezone = "Europe/Madrid"
): string {
  try {
    const dt = new Date(isoUtcString);
    const parts = new Intl.DateTimeFormat("en-CA", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      timeZone: timezone,
    }).formatToParts(dt);
    const year = parts.find((p) => p.type === "year")?.value;
    const month = parts.find((p) => p.type === "month")?.value;
    const day = parts.find((p) => p.type === "day")?.value;
    if (year && month && day) {
      return `${year}-${month}-${day}`;
    }
  } catch {
    // Fallback to UTC date prefix
  }
  return isoUtcString.slice(0, 10);
}

export default function ReservationsPage() {
  const { tenant, refreshTenant } = useDashboardContext();
  const tenantTimezone = tenant?.timezone || "Europe/Madrid";

  const todayStr = useMemo(() => formatLocalISODate(0), []);
  const tomorrowStr = useMemo(() => formatLocalISODate(1), []);

  const [targetDate, setTargetDate] = useState<string>(todayStr);
  const [statusFilter, setStatusFilter] = useState<ReservationStatus | "">("");
  const [areaFilter, setAreaFilter] = useState<string>("");
  const [sourceFilter, setSourceFilter] = useState<"ALL" | "BOT" | "MANUAL">(
    "ALL"
  );
  const [shiftFilter, setShiftFilter] = useState<"ALL" | "COMIDA" | "CENA">(
    "ALL"
  );
  const [isBriefingOpen, setIsBriefingOpen] = useState<boolean>(false);
  const [isTogglingPause, setIsTogglingPause] = useState<boolean>(false);

  const isEmergencyPausedToday = useMemo(() => {
    const rawPause = tenant?.settings?.emergency_booking_pause as
      | { enabled?: boolean; date?: string }
      | undefined;
    if (!rawPause || rawPause.enabled !== true) return false;
    return !rawPause.date || rawPause.date === (targetDate || todayStr);
  }, [tenant?.settings?.emergency_booking_pause, targetDate, todayStr]);

  const handleToggleEmergencyPause = async () => {
    setIsTogglingPause(true);
    try {
      const nextEnabled = !isEmergencyPausedToday;
      await playmaticApi.settings.updateTenant({
        settings: {
          ...(tenant?.settings || {}),
          emergency_booking_pause: {
            enabled: nextEnabled,
            date: targetDate || todayStr,
            shift: shiftFilter === "COMIDA" ? "comida" : shiftFilter === "CENA" ? "cena" : "all",
            updated_at: new Date().toISOString(),
          },
        },
      });
      await refreshTenant();
    } catch {
      setErrorMsg("No se pudo actualizar el estado de admisión del turno.");
    } finally {
      setIsTogglingPause(false);
    }
  };

  const [areas, setAreas] = useState<DiningAreaRead[]>([]);
  const [reservations, setReservations] = useState<ReservationRead[]>([]);
  const [totalCount, setTotalCount] = useState<number>(0);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [updatingId, setUpdatingId] = useState<string | null>(null);
  const [highlightedId, setHighlightedId] = useState<string | null>(null);

  // Selected reservation for inspecting Bot parameters
  const [inspectedRes, setInspectedRes] = useState<ReservationRead | null>(
    null
  );
  const [editPartySize, setEditPartySize] = useState<number>(2);
  const [editSpecialRequests, setEditSpecialRequests] = useState<string>("");
  const [isSavingInspect, setIsSavingInspect] = useState<boolean>(false);

  // New Reservation Modal State
  const [isNewModalOpen, setIsNewModalOpen] = useState(false);
  const [newCustomerName, setNewCustomerName] = useState("");
  const [newCustomerPhone, setNewCustomerPhone] = useState("+34");
  const [newCustomerEmail, setNewCustomerEmail] = useState("");
  const [newPartySize, setNewPartySize] = useState(2);
  const [newTimeSlot, setNewTimeSlot] = useState("21:00");
  const [newAreaId, setNewAreaId] = useState("");
  const [newSpecialRequests, setNewSpecialRequests] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const fetchAreas = useCallback(async () => {
    try {
      const list = await playmaticApi.settings.listAreas();
      setAreas(list);
    } catch {
      // Non-blocking
    }
  }, []);

  const fetchReservations = useCallback(async () => {
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const response = await playmaticApi.reservations.list({
        target_date: targetDate || undefined,
        status: statusFilter || undefined,
        area_id: areaFilter || undefined,
        limit: 100,
        offset: 0,
      });
      setReservations(response.items);
      setTotalCount(response.total);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg("Error al cargar el libro de reservas.");
      }
    } finally {
      setIsLoading(false);
    }
  }, [targetDate, statusFilter, areaFilter]);

  useEffect(() => {
    fetchAreas();
  }, [fetchAreas]);

  useEffect(() => {
    fetchReservations();
  }, [fetchReservations]);

  const matchesCurrentFilters = useCallback(
    (res: ReservationRead): boolean => {
      if (targetDate) {
        const resLocalDate = getReservationLocalDate(
          res.reservation_time,
          tenantTimezone
        );
        if (resLocalDate !== targetDate) {
          return false;
        }
      }
      if (statusFilter && res.status !== statusFilter) {
        return false;
      }
      if (areaFilter) {
        const selectedAreaObj = areas.find((a) => a.id === areaFilter);
        if (selectedAreaObj && res.area_name !== selectedAreaObj.name) {
          return false;
        }
      }
      return true;
    },
    [targetDate, tenantTimezone, statusFilter, areaFilter, areas]
  );

  const handleRealtimeReservationEvent = useCallback(
    (data: ReservationEventData) => {
      const incoming = data?.reservation;
      if (!incoming) return;

      const matches = matchesCurrentFilters(incoming);

      setReservations((prev) => {
        const exists = prev.some((r) => r.id === incoming.id);
        if (!matches) {
          if (exists) {
            setTotalCount((c) => Math.max(0, c - 1));
            return prev.filter((r) => r.id !== incoming.id);
          }
          return prev;
        }

        if (exists) {
          return prev
            .map((r) => (r.id === incoming.id ? incoming : r))
            .sort((a, b) =>
              a.reservation_time.localeCompare(b.reservation_time)
            );
        }

        setTotalCount((c) => c + 1);
        return [...prev, incoming].sort((a, b) =>
          a.reservation_time.localeCompare(b.reservation_time)
        );
      });

      setInspectedRes((curr) => (curr?.id === incoming.id ? incoming : curr));
      setHighlightedId(incoming.id);
      setTimeout(() => {
        setHighlightedId((curr) => (curr === incoming.id ? null : curr));
      }, 3500);
    },
    [matchesCurrentFilters]
  );

  useRealtimeStream({
    onReservationCreated: handleRealtimeReservationEvent,
    onReservationStatusUpdated: handleRealtimeReservationEvent,
  });

  const handleQuickStatusUpdate = async (
    reservationId: string,
    newStatus: ReservationStatus
  ) => {
    setUpdatingId(reservationId);
    setErrorMsg(null);
    try {
      const updated = await playmaticApi.reservations.update(reservationId, {
        status: newStatus,
      });
      setReservations((prev) =>
        prev.map((item) => (item.id === reservationId ? updated : item))
      );
      setInspectedRes((curr) => (curr?.id === reservationId ? updated : curr));
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg("No se pudo actualizar el estado de la reserva.");
      }
    } finally {
      setUpdatingId(null);
    }
  };

  const openInspectModal = (res: ReservationRead) => {
    setInspectedRes(res);
    setEditPartySize(res.party_size);
    setEditSpecialRequests(res.special_requests || "");
  };

  const handleSaveInspectedParameters = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inspectedRes) return;
    setIsSavingInspect(true);
    try {
      const updated = await playmaticApi.reservations.update(inspectedRes.id, {
        party_size: Number(editPartySize),
        special_requests: editSpecialRequests.trim() || null,
      });
      setReservations((prev) =>
        prev.map((item) => (item.id === updated.id ? updated : item))
      );
      setInspectedRes(updated);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      }
    } finally {
      setIsSavingInspect(false);
    }
  };

  const handleCreateManualReservation = async (
    e: React.FormEvent<HTMLFormElement>
  ) => {
    e.preventDefault();
    setCreateError(null);
    setIsCreating(true);

    try {
      const datePart = targetDate || todayStr;
      const isoDateTime = `${datePart}T${newTimeSlot}:00`;
      const created = await playmaticApi.reservations.create({
        customer_name: newCustomerName.trim(),
        customer_phone: newCustomerPhone.trim(),
        customer_email: newCustomerEmail.trim() || null,
        party_size: Number(newPartySize),
        reservation_time: isoDateTime,
        area_id: newAreaId || null,
        special_requests: newSpecialRequests.trim() || null,
      });

      setReservations((prev) =>
        [...prev, created].sort((a, b) =>
          a.reservation_time.localeCompare(b.reservation_time)
        )
      );
      setTotalCount((c) => c + 1);
      setIsNewModalOpen(false);
      setNewCustomerName("");
      setNewCustomerPhone("+34");
      setNewCustomerEmail("");
      setNewSpecialRequests("");
    } catch (err) {
      if (err instanceof ApiClientError) {
        setCreateError(err.message);
      } else {
        setCreateError(
          "No se pudo crear la reserva. Verifica la disponibilidad."
        );
      }
    } finally {
      setIsCreating(false);
    }
  };

  const visibleReservations = useMemo(() => {
    return reservations.filter((r) => {
      if (sourceFilter === "BOT" && !r.conversation_id) return false;
      if (sourceFilter === "MANUAL" && Boolean(r.conversation_id)) return false;
      if (shiftFilter !== "ALL") {
        const hhmm = formatReservationTime(r.reservation_time, tenantTimezone);
        const isComida = hhmm < "17:30";
        if (shiftFilter === "COMIDA" && !isComida) return false;
        if (shiftFilter === "CENA" && isComida) return false;
      }
      return true;
    });
  }, [reservations, sourceFilter, shiftFilter, tenantTimezone]);

  const stats = useMemo(() => {
    const active = reservations.filter(
      (r) => r.status === "CONFIRMED" || r.status === "PENDING_CONFIRMATION"
    );
    const totalCovers = active.reduce((acc, r) => acc + r.party_size, 0);
    const botCapturedCount = reservations.filter((r) =>
      Boolean(r.conversation_id)
    ).length;
    const completed = reservations.filter(
      (r) => r.status === "COMPLETED"
    ).length;
    return {
      activeCount: active.length,
      totalCovers,
      botCapturedCount,
      completed,
    };
  }, [reservations]);

  return (
    <div className="space-y-6">
      {/* Page Title & Action Bar */}
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="font-display text-lg font-extrabold uppercase tracking-wider text-white sm:text-2xl">
              Reservas
            </h1>
          </div>
          <p className="mt-1 text-sm text-zinc-400">
            Libro de reservas y gestión de mesas desde{" "}
            <span className="font-semibold text-[#00f2fe]">@playmaticteam</span>{" "}
            y recepción
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            disabled={isTogglingPause}
            onClick={handleToggleEmergencyPause}
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold transition-all ${
              isEmergencyPausedToday
                ? "border-rose-500/45 bg-rose-500/15 text-rose-200 hover:bg-rose-500/25"
                : "border-white/12 bg-white/[0.03] text-zinc-300 hover:border-amber-400/40 hover:text-amber-200"
            }`}
            title="Pausa o reabre inmediatamente las reservas automáticas para la fecha seleccionada"
          >
            {isEmergencyPausedToday ? (
              <>
                <PlayCircle className="h-4 w-4 text-rose-400" />
                <span>Turno Cerrado (Reabrir Reservas)</span>
              </>
            ) : (
              <>
                <PauseCircle className="h-4 w-4 text-amber-400" />
                <span>Cerrar Admisión Hoy</span>
              </>
            )}
          </button>

          <Button
            variant="outline"
            size="md"
            onClick={() => setIsBriefingOpen(true)}
            leftIcon={<Printer className="h-4 w-4 text-[#00f2fe]" />}
          >
            Hoja de Sala / Cocina
          </Button>

          <Button
            variant="outline"
            size="md"
            onClick={fetchReservations}
            leftIcon={<RefreshCw className="h-4 w-4 text-[#00f2fe]" />}
          >
            Sincronizar
          </Button>
          <Button
            variant="primary"
            size="md"
            onClick={() => {
              setCreateError(null);
              setIsNewModalOpen(true);
            }}
            leftIcon={<Plus className="h-4 w-4" />}
          >
            Nueva Reserva Manual
          </Button>
        </div>
      </div>

      {/* KPI Summary Cards (Playmatic Glassmorphic Scorecards) */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <div className="playmatic-glass playmatic-glass-interactive rounded-2xl p-5">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
              Reservas Activas
            </p>
            <CalendarIcon className="h-4 w-4 text-[#00f2fe]" />
          </div>
          <p className="mt-2 font-display text-3xl font-extrabold tracking-tight text-white">
            {stats.activeCount}
          </p>
          <p className="mt-1 text-[11px] text-zinc-500">
            Turnos confirmados en sala
          </p>
        </div>

        <div className="playmatic-glass playmatic-glass-interactive rounded-2xl p-5">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
              Comensales (PAX)
            </p>
            <Users className="h-4 w-4 text-[#00f2fe]" />
          </div>
          <p className="mt-2 font-display text-3xl font-extrabold tracking-tight text-[#00f2fe]">
            {stats.totalCovers}
          </p>
          <p className="mt-1 text-[11px] text-zinc-500">
            Aforo reservado en la fecha
          </p>
        </div>

        <div className="playmatic-glass playmatic-glass-interactive rounded-2xl p-5">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
              Vía Instagram
            </p>
            <Instagram className="h-4 w-4 text-[#8b5cf6]" />
          </div>
          <p className="mt-2 font-display text-3xl font-extrabold tracking-tight text-purple-300">
            {stats.botCapturedCount}
          </p>
          <p className="mt-1 text-[11px] text-zinc-500">
            Reservas automáticas
          </p>
        </div>

        <div className="playmatic-glass playmatic-glass-interactive rounded-2xl p-5">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
              Sentadas en Mesa
            </p>
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
          </div>
          <p className="mt-2 font-display text-3xl font-extrabold tracking-tight text-emerald-400">
            {stats.completed}
          </p>
          <p className="mt-1 text-[11px] text-zinc-500">
            Clientes atendidos hoy
          </p>
        </div>
      </div>

      {/* Filters Toolbar */}
      <div className="playmatic-glass rounded-2xl p-4">
        <div className="flex flex-col gap-4 xl:flex-row xl:items-center xl:justify-between">
          {/* Date Selector & Quick Shortcuts */}
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="inline-flex rounded-xl border border-white/10 bg-[#121316] p-1">
              <button
                type="button"
                onClick={() => setTargetDate(todayStr)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                  targetDate === todayStr
                    ? "bg-[#00f2fe]/15 text-[#00f2fe] ring-1 ring-[#00f2fe]/35"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                Hoy
              </button>
              <button
                type="button"
                onClick={() => setTargetDate(tomorrowStr)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                  targetDate === tomorrowStr
                    ? "bg-[#00f2fe]/15 text-[#00f2fe] ring-1 ring-[#00f2fe]/35"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                Mañana
              </button>
              <button
                type="button"
                onClick={() => setTargetDate("")}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                  targetDate === ""
                    ? "bg-[#00f2fe]/15 text-[#00f2fe] ring-1 ring-[#00f2fe]/35"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                Todas las fechas
              </button>
            </div>

            <div className="relative flex items-center">
              <CalendarIcon className="pointer-events-none absolute left-3 h-4 w-4 text-[#00f2fe]" />
              <input
                type="date"
                value={targetDate}
                onChange={(e) => setTargetDate(e.target.value)}
                aria-label="Seleccionar fecha de reserva"
                className="h-9 rounded-xl border border-white/10 bg-[#121316] pl-9 pr-3 text-xs font-medium text-white focus:border-[#00f2fe] focus:outline-none"
              />
            </div>

            {/* Channel Source Filter */}
            <div className="inline-flex rounded-xl border border-white/10 bg-[#121316] p-1">
              <button
                type="button"
                onClick={() => setSourceFilter("ALL")}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-all ${
                  sourceFilter === "ALL"
                    ? "bg-white/10 text-white"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                Todos los orígenes
              </button>
              <button
                type="button"
                onClick={() => setSourceFilter("BOT")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-all ${
                  sourceFilter === "BOT"
                    ? "bg-[#8b5cf6]/25 text-purple-200 ring-1 ring-[#8b5cf6]/40"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                <Instagram className="h-3.5 w-3.5 text-[#00f2fe]" />
                <span>Instagram</span>
              </button>
              <button
                type="button"
                onClick={() => setSourceFilter("MANUAL")}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-all ${
                  sourceFilter === "MANUAL"
                    ? "bg-white/10 text-white"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                Recepción
              </button>
            </div>

            {/* Shift Quick Filter: Todos / Comida / Cena */}
            <div className="inline-flex rounded-xl border border-white/10 bg-[#121316] p-1">
              <button
                type="button"
                onClick={() => setShiftFilter("ALL")}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-all ${
                  shiftFilter === "ALL"
                    ? "bg-white/10 text-white"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                Todos los turnos
              </button>
              <button
                type="button"
                onClick={() => setShiftFilter("COMIDA")}
                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-all ${
                  shiftFilter === "COMIDA"
                    ? "bg-amber-500/20 text-amber-200 ring-1 ring-amber-400/40"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                <Sun className="h-3.5 w-3.5 text-amber-400" />
                <span>Comida</span>
              </button>
              <button
                type="button"
                onClick={() => setShiftFilter("CENA")}
                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-all ${
                  shiftFilter === "CENA"
                    ? "bg-[#00f2fe]/15 text-[#00f2fe] ring-1 ring-[#00f2fe]/40"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                <Moon className="h-3.5 w-3.5 text-[#00f2fe]" />
                <span>Cena</span>
              </button>
            </div>
          </div>

          {/* Status & Area Dropdowns */}
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
              <Filter className="h-4 w-4 text-zinc-400" />
              <select
                value={statusFilter}
                onChange={(e) =>
                  setStatusFilter(e.target.value as ReservationStatus | "")
                }
                aria-label="Filtrar por estado"
                className="h-9 rounded-xl border border-white/10 bg-[#121316] px-3 text-xs font-medium text-zinc-200 focus:border-[#00f2fe] focus:outline-none"
              >
                <option value="">Todos los estados</option>
                <option value="CONFIRMED">Confirmadas</option>
                <option value="PENDING_CONFIRMATION">Pendientes</option>
                <option value="COMPLETED">En Mesa / Completadas</option>
                <option value="NO_SHOW">No Show</option>
                <option value="CANCELLED">Canceladas</option>
              </select>
            </div>

            <div className="flex items-center gap-2">
              <MapPin className="h-4 w-4 text-zinc-400" />
              <select
                value={areaFilter}
                onChange={(e) => setAreaFilter(e.target.value)}
                aria-label="Filtrar por zona"
                className="h-9 rounded-xl border border-white/10 bg-[#121316] px-3 text-xs font-medium text-zinc-200 focus:border-[#00f2fe] focus:outline-none"
              >
                <option value="">Todas las zonas</option>
                {areas.map((area) => (
                  <option key={area.id} value={area.id}>
                    {area.name}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>
      </div>

      {/* Error Banner */}
      {errorMsg && (
        <div
          role="alert"
          className="flex items-center gap-3 rounded-2xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300"
        >
          <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Reservations & Bot Parameters Table */}
      <div className="playmatic-glass overflow-hidden rounded-2xl">
        {isLoading ? (
          <div className="flex flex-col items-center justify-center py-16">
            <Loader2 className="h-7 w-7 animate-spin text-[#00f2fe]" />
            <p className="mt-2.5 text-sm text-zinc-400">
              Sincronizando reservas y parámetros del bot...
            </p>
          </div>
        ) : visibleReservations.length === 0 ? (
          <div className="flex flex-col items-center justify-center px-4 py-16 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-white/10 bg-white/5 text-[#00f2fe]">
              <CalendarIcon className="h-6 w-6" />
            </div>
            <h3 className="mt-3 font-display text-sm font-bold uppercase tracking-wider text-white">
              Sin reservas para este filtro
            </h3>
            <p className="mt-1 max-w-md text-xs text-zinc-400">
              En cuanto un cliente confirme mesa por Instagram Direct (
              <span className="text-[#00f2fe]">@playmaticteam</span>) o WhatsApp,
              los parámetros recogidos por el bot aparecerán aquí al instante.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-white/8 bg-[#121316]/70 font-display text-[10px] font-bold uppercase tracking-wider text-zinc-400">
                  <th className="px-5 py-3.5">Hora &amp; Turno</th>
                  <th className="px-5 py-3.5">Origen / Canal</th>
                  <th className="px-5 py-3.5">Cliente &amp; Teléfono (Bot)</th>
                  <th className="px-5 py-3.5">PAX &amp; Mesa</th>
                  <th className="px-5 py-3.5">Parámetros / Alérgenos</th>
                  <th className="px-5 py-3.5">Estado</th>
                  <th className="px-5 py-3.5 text-right">Gestión</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/6 text-sm">
                {visibleReservations.map((res) => {
                  const statusMeta = getReservationStatusBadgeMeta(res.status);
                  const isRowUpdating = updatingId === res.id;
                  const isHighlighted = highlightedId === res.id;
                  const isFromBot = Boolean(res.conversation_id);

                  return (
                    <tr
                      key={res.id}
                      onClick={() => openInspectModal(res)}
                      className={`cursor-pointer transition-colors ${
                        isHighlighted
                          ? "bg-[#00f2fe]/15"
                          : "hover:bg-white/[0.04]"
                      }`}
                    >
                      {/* Hora & Fecha */}
                      <td className="whitespace-nowrap px-5 py-4">
                        <div className="flex items-center gap-2 font-display text-sm font-bold text-white">
                          <Clock className="h-4 w-4 text-[#00f2fe]" />
                          <span>
                            {formatReservationTime(
                              res.reservation_time,
                              tenantTimezone
                            )}
                          </span>
                        </div>
                        <span className="text-[11px] text-zinc-400">
                          {formatReservationDateShort(
                            res.reservation_time,
                            tenantTimezone
                          )}{" "}
                          · {res.duration_minutes} min
                        </span>
                      </td>

                      {/* Origen / Canal */}
                      <td className="whitespace-nowrap px-5 py-4">
                        {isFromBot ? (
                          <div className="inline-flex items-center gap-1.5 rounded-full border border-[#8b5cf6]/35 bg-[#8b5cf6]/15 px-2.5 py-1 text-xs font-semibold text-purple-200">
                            <Instagram className="h-3.5 w-3.5 text-[#00f2fe]" />
                            <span>Instagram</span>
                          </div>
                        ) : (
                          <div className="inline-flex items-center gap-1.5 rounded-full border border-white/12 bg-white/6 px-2.5 py-1 text-xs font-medium text-zinc-300">
                            <UserCheck className="h-3.5 w-3.5 text-zinc-400" />
                            <span>Recepción</span>
                          </div>
                        )}
                      </td>

                      {/* Cliente & Contacto */}
                      <td className="px-5 py-4">
                        <div className="flex items-center gap-2">
                          <p className="font-semibold text-white">
                            {res.customer_name}
                          </p>
                          {res.reservation_code && (
                            <span className="rounded-md border border-[#00f2fe]/30 bg-[#00f2fe]/10 px-1.5 py-0.5 font-mono text-[11px] font-bold text-[#00f2fe]">
                              {res.reservation_code}
                            </span>
                          )}
                        </div>
                        <div className="mt-1 flex items-center gap-1.5 text-xs text-zinc-400">
                          <Phone className="h-3 w-3 text-[#00f2fe]" />
                          <span className="font-mono">{res.customer_phone}</span>
                        </div>
                      </td>

                      {/* Comensales & Mesa */}
                      <td className="whitespace-nowrap px-5 py-4">
                        <div className="flex items-center gap-2">
                          <span className="inline-flex items-center gap-1 rounded-lg border border-[#00f2fe]/25 bg-[#00f2fe]/10 px-2 py-0.5 text-xs font-bold text-[#00f2fe]">
                            <Users className="h-3.5 w-3.5" />
                            {res.party_size} PAX
                          </span>
                          <span className="rounded-lg border border-white/10 bg-white/5 px-2 py-0.5 font-mono text-xs font-semibold text-white">
                            Mesa {res.table_number || "Auto"}
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] text-zinc-400">
                          {res.area_name || "Salón Principal"}
                        </p>
                      </td>

                      {/* Parámetros / Alérgenos */}
                      <td className="max-w-xs px-5 py-4">
                        {res.special_requests ? (
                          <div className="inline-flex items-start gap-1.5 rounded-xl border border-amber-500/35 bg-amber-500/12 px-2.5 py-1 text-xs text-amber-200">
                            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                            <span className="line-clamp-2">
                              {res.special_requests}
                            </span>
                          </div>
                        ) : (
                          <span className="text-xs text-zinc-500">
                            Sin alergias ni notas
                          </span>
                        )}
                      </td>

                      {/* Estado */}
                      <td className="whitespace-nowrap px-5 py-4">
                        <Badge variant={statusMeta.variant} dot>
                          {statusMeta.label}
                        </Badge>
                      </td>

                      {/* Acciones Rápidas */}
                      <td
                        className="whitespace-nowrap px-5 py-4 text-right"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="inline-flex items-center justify-end gap-1.5">
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={
                              isRowUpdating || res.status === "COMPLETED"
                            }
                            onClick={() =>
                              handleQuickStatusUpdate(res.id, "COMPLETED")
                            }
                            leftIcon={
                              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                            }
                            title="Sentar mesa / Marcar completada"
                          >
                            Sentar
                          </Button>

                          <Button
                            variant="outline"
                            size="sm"
                            disabled={isRowUpdating || res.status === "NO_SHOW"}
                            onClick={() =>
                              handleQuickStatusUpdate(res.id, "NO_SHOW")
                            }
                            leftIcon={
                              <XCircle className="h-3.5 w-3.5 text-rose-400" />
                            }
                            title="Marcar como No Show"
                          >
                            No Show
                          </Button>

                          <Button
                            variant="outline"
                            size="sm"
                            disabled={
                              isRowUpdating || res.status === "CANCELLED"
                            }
                            onClick={() =>
                              handleQuickStatusUpdate(res.id, "CANCELLED")
                            }
                            title="Cancelar reserva en 1 clic"
                          >
                            Cancelar
                          </Button>

                          <select
                            aria-label="Cambiar estado de reserva"
                            disabled={isRowUpdating}
                            value={res.status}
                            onChange={(e) =>
                              handleQuickStatusUpdate(
                                res.id,
                                e.target.value as ReservationStatus
                              )
                            }
                            className="h-8 rounded-xl border border-white/12 bg-[#121316] px-2.5 text-xs text-zinc-200 focus:border-[#00f2fe] focus:outline-none"
                          >
                            <option value="CONFIRMED">Confirmada</option>
                            <option value="PENDING_CONFIRMATION">
                              Pendiente
                            </option>
                            <option value="COMPLETED">Completada</option>
                            <option value="NO_SHOW">No Show</option>
                            <option value="CANCELLED">Cancelada</option>
                          </select>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Footer Count */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/8 bg-[#121316]/60 px-5 py-3 text-xs text-zinc-400">
          <span>
            Mostrando <strong className="text-white">{visibleReservations.length}</strong> de{" "}
            <strong className="text-white">{totalCount}</strong> reservas · Haz
            clic en cualquier fila para inspeccionar o editar los parámetros del
            bot
          </span>
          <span>Zona horaria: {tenantTimezone}</span>
        </div>
      </div>

      {/* Modal: Inspector de Reserva */}
      <Modal
        isOpen={Boolean(inspectedRes)}
        onClose={() => setInspectedRes(null)}
        title="Detalles de la Reserva"
        description="Revisa o ajusta los datos de la reserva del cliente."
        maxWidthClass="max-w-xl"
      >
        {inspectedRes && (
          <form onSubmit={handleSaveInspectedParameters} className="space-y-4">
            <div className="grid grid-cols-2 gap-3 rounded-xl border border-white/10 bg-[#121316] p-4 text-xs sm:grid-cols-3">
              <div>
                <span className="text-zinc-400">Localizador Playmatic</span>
                <p className="mt-1 font-mono text-sm font-bold text-[#00f2fe]">
                  {inspectedRes.reservation_code || "PLM-0000"}
                </p>
              </div>
              <div>
                <span className="text-zinc-400">Origen</span>
                <p className="mt-1 flex items-center gap-1.5 font-semibold text-white">
                  {inspectedRes.conversation_id ? (
                    <>
                      <Instagram className="h-3.5 w-3.5 text-[#00f2fe]" />
                      <span>Instagram</span>
                    </>
                  ) : (
                    <span>Recepción</span>
                  )}
                </p>
              </div>
              <div>
                <span className="text-zinc-400">Mesa &amp; Zona</span>
                <p className="mt-1 font-semibold text-white">
                  Mesa {inspectedRes.table_number || "Auto"} ·{" "}
                  {inspectedRes.area_name || "Salón"}
                </p>
              </div>
              <div>
                <span className="text-zinc-400">Nombre del Comensal</span>
                <p className="mt-1 font-semibold text-white">
                  {inspectedRes.customer_name}
                </p>
              </div>
              <div>
                <span className="text-zinc-400">Teléfono Verificado</span>
                <p className="mt-1 font-mono font-semibold text-white">
                  {inspectedRes.customer_phone}
                </p>
              </div>
              <div>
                <span className="text-zinc-400">Turno &amp; Duración</span>
                <p className="mt-1 font-semibold text-white">
                  {formatReservationTime(
                    inspectedRes.reservation_time,
                    tenantTimezone
                  )}{" "}
                  ({inspectedRes.duration_minutes}m)
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Input
                label="Número de Comensales (PAX)"
                type="number"
                min={1}
                max={50}
                value={editPartySize}
                onChange={(e) => setEditPartySize(Number(e.target.value))}
              />
              <div className="space-y-1.5">
                <label className="block text-xs font-semibold uppercase tracking-wider text-zinc-300">
                  Estado de la Reserva
                </label>
                <select
                  value={inspectedRes.status}
                  onChange={(e) =>
                    handleQuickStatusUpdate(
                      inspectedRes.id,
                      e.target.value as ReservationStatus
                    )
                  }
                  className="block w-full rounded-xl border border-white/10 bg-[#121316] px-3.5 py-2.5 text-sm text-white focus:border-[#00f2fe] focus:outline-none"
                >
                  <option value="CONFIRMED">Confirmada</option>
                  <option value="PENDING_CONFIRMATION">Pendiente</option>
                  <option value="COMPLETED">En Mesa / Completada</option>
                  <option value="NO_SHOW">No Show</option>
                  <option value="CANCELLED">Cancelada</option>
                </select>
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="block text-xs font-semibold uppercase tracking-wider text-zinc-300">
                Alergias, Intolerancias o Peticiones Recogidas por el Bot
              </label>
              <textarea
                rows={3}
                value={editSpecialRequests}
                onChange={(e) => setEditSpecialRequests(e.target.value)}
                placeholder="Sin observaciones registradas..."
                className="block w-full rounded-xl border border-white/10 bg-[#121316] px-3.5 py-2.5 text-sm text-white placeholder:text-zinc-500 focus:border-[#00f2fe] focus:outline-none"
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-white/10 pt-4">
              {inspectedRes.conversation_id ? (
                <Link
                  href="/dashboard/conversations"
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#00f2fe] hover:underline"
                >
                  <Instagram className="h-4 w-4" />
                  <span>Abrir conversación de Instagram asociada</span>
                  <ExternalLink className="h-3.5 w-3.5" />
                </Link>
              ) : (
                <span className="text-xs text-zinc-500">
                  Reserva creada desde el panel de recepción
                </span>
              )}

              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setInspectedRes(null)}
                >
                  Cerrar
                </Button>
                <Button
                  type="submit"
                  variant="primary"
                  isLoading={isSavingInspect}
                >
                  Guardar Parámetros
                </Button>
              </div>
            </div>
          </form>
        )}
      </Modal>

      {/* Modal: Nueva Reserva Manual desde Recepción */}
      <Modal
        isOpen={isNewModalOpen}
        onClose={() => setIsNewModalOpen(false)}
        title="Nueva Reserva Manual desde Recepción"
        description="Valida disponibilidad real de cocina/aforo y bloquea mesa atómicamente."
      >
        <form onSubmit={handleCreateManualReservation} className="space-y-4">
          {createError && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs font-medium text-rose-300">
              {createError}
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Input
              label="Nombre completo del cliente"
              required
              placeholder="Ej. Carlos Ruiz"
              value={newCustomerName}
              onChange={(e) => setNewCustomerName(e.target.value)}
            />
            <Input
              label="Teléfono de contacto"
              required
              placeholder="+34600112233"
              value={newCustomerPhone}
              onChange={(e) => setNewCustomerPhone(e.target.value)}
            />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <Input
              label="Hora (Local)"
              type="time"
              required
              value={newTimeSlot}
              onChange={(e) => setNewTimeSlot(e.target.value)}
            />
            <Input
              label="Comensales (PAX)"
              type="number"
              min={1}
              max={50}
              required
              value={newPartySize}
              onChange={(e) => setNewPartySize(Number(e.target.value))}
            />
            <div className="space-y-1.5">
              <label className="block text-xs font-semibold uppercase tracking-wider text-zinc-300">
                Zona preferida
              </label>
              <select
                value={newAreaId}
                onChange={(e) => setNewAreaId(e.target.value)}
                className="block w-full rounded-xl border border-white/10 bg-[#121316] px-3 py-2.5 text-sm text-white focus:border-[#00f2fe] focus:outline-none"
              >
                <option value="">Asignación automática</option>
                {areas.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <Input
            label="Email del cliente (Opcional)"
            type="email"
            placeholder="cliente@ejemplo.com"
            value={newCustomerEmail}
            onChange={(e) => setNewCustomerEmail(e.target.value)}
          />

          <Input
            label="Alérgenos / Notas especiales"
            placeholder="Ej. 1 celíaco, carrito de bebé, mesa tranquila"
            value={newSpecialRequests}
            onChange={(e) => setNewSpecialRequests(e.target.value)}
          />

          <div className="flex items-center justify-end gap-2.5 border-t border-white/10 pt-4">
            <Button
              type="button"
              variant="outline"
              onClick={() => setIsNewModalOpen(false)}
            >
              Cancelar
            </Button>
            <Button type="submit" variant="primary" isLoading={isCreating}>
              Confirmar y Asignar Mesa
            </Button>
          </div>
        </form>
      </Modal>

      {/* Modal: Hoja de Sala y Briefing de Cocina */}
      <Modal
        isOpen={isBriefingOpen}
        onClose={() => setIsBriefingOpen(false)}
        title={`Hoja de Sala y Cocina (${targetDate || "Todas las fechas"})`}
        description="Resumen operativo listo para imprimir o consultar en cocina antes del servicio."
        maxWidthClass="max-w-3xl"
      >
        <div className="space-y-4">
          <div className="grid grid-cols-3 gap-3 rounded-xl border border-white/10 bg-[#121316] p-3.5 text-center text-xs">
            <div>
              <p className="text-zinc-400">Reservas en Lista</p>
              <p className="mt-1 font-mono text-lg font-bold text-white">
                {visibleReservations.length}
              </p>
            </div>
            <div>
              <p className="text-zinc-400">Comensales Totales</p>
              <p className="mt-1 font-mono text-lg font-bold text-[#00f2fe]">
                {visibleReservations.reduce((acc, r) => acc + r.party_size, 0)}{" "}
                PAX
              </p>
            </div>
            <div>
              <p className="text-zinc-400">Mesas con Alergias / Notas</p>
              <p className="mt-1 font-mono text-lg font-bold text-amber-400">
                {
                  visibleReservations.filter((r) => Boolean(r.special_requests))
                    .length
                }
              </p>
            </div>
          </div>

          <div className="max-h-[55vh] overflow-y-auto rounded-xl border border-white/10">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-[#121316] text-[10px] uppercase tracking-wider text-zinc-400">
                <tr className="border-b border-white/10">
                  <th className="px-3.5 py-2.5">Hora</th>
                  <th className="px-3.5 py-2.5">Mesa / Zona</th>
                  <th className="px-3.5 py-2.5">Cliente</th>
                  <th className="px-3.5 py-2.5 text-center">PAX</th>
                  <th className="px-3.5 py-2.5">
                    Alergias / Notas de Cocina y Sala
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/6">
                {visibleReservations.map((r) => (
                  <tr key={r.id}>
                    <td className="px-3.5 py-2.5 font-mono font-bold text-white">
                      {formatReservationTime(
                        r.reservation_time,
                        tenantTimezone
                      )}
                    </td>
                    <td className="px-3.5 py-2.5 text-zinc-200">
                      <strong>Mesa {r.table_number || "Auto"}</strong> ·{" "}
                      {r.area_name || "Salón"}
                    </td>
                    <td className="px-3.5 py-2.5">
                      <p className="font-semibold text-white">
                        {r.customer_name}
                      </p>
                      <p className="font-mono text-[10px] text-zinc-400">
                        {r.customer_phone}
                      </p>
                    </td>
                    <td className="px-3.5 py-2.5 text-center font-mono font-bold text-[#00f2fe]">
                      {r.party_size}
                    </td>
                    <td className="px-3.5 py-2.5">
                      {r.special_requests ? (
                        <span className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 font-medium text-amber-200">
                          <AlertTriangle className="h-3 w-3 text-amber-400" />
                          {r.special_requests}
                        </span>
                      ) : (
                        <span className="text-zinc-500">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-end gap-2.5 border-t border-white/10 pt-3">
            <Button
              type="button"
              variant="outline"
              onClick={() => setIsBriefingOpen(false)}
            >
              Cerrar
            </Button>
            <Button
              type="button"
              variant="primary"
              leftIcon={<Printer className="h-4 w-4" />}
              onClick={() => window.print()}
            >
              Imprimir Hoja de Sala
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
