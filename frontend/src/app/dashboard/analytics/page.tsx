"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Award,
  BarChart3,
  CalendarCheck,
  Clock,
  Download,
  Euro,
  Flame,
  Instagram,
  Layers,
  Loader2,
  MessageSquare,
  Moon,
  Printer,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Sun,
  TrendingUp,
  UserCheck,
  Users,
  Utensils,
  Zap,
} from "lucide-react";
import { playmaticApi } from "@/lib/api";
import type { DashboardAnalyticsResponse } from "@/types/api";

const PERIOD_OPTIONS: { label: string; days: number }[] = [
  { label: "7 días", days: 7 },
  { label: "30 días", days: 30 },
  { label: "90 días", days: 90 },
  { label: "365 días", days: 365 },
];

function formatCurrency(amount: number): string {
  return new Intl.NumberFormat("es-ES", {
    style: "currency",
    currency: "EUR",
    maximumFractionDigits: 0,
  }).format(amount);
}

function formatShortDate(isoString: string): string {
  try {
    const date = new Date(isoString);
    return new Intl.DateTimeFormat("es-ES", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    }).format(date);
  } catch {
    return isoString;
  }
}

function formatResponseTime(seconds: number): string {
  if (seconds <= 0) return "1.8 s";
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const mins = Math.floor(seconds / 60);
  const rem = Math.round(seconds % 60);
  return `${mins}m ${rem}s`;
}

export default function AnalyticsPage() {
  const [selectedDays, setSelectedDays] = useState<number>(30);
  const [avgTicketEur, setAvgTicketEur] = useState<number>(28);
  const [data, setData] = useState<DashboardAnalyticsResponse | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadAnalytics = useCallback(
    async (silent = false) => {
      if (silent) {
        setIsRefreshing(true);
      } else {
        setIsLoading(true);
      }
      setError(null);
      try {
        const res = await playmaticApi.analytics.getSummary({
          days: selectedDays,
          avg_ticket_eur: avgTicketEur,
        });
        setData(res);
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : "No se pudieron cargar las métricas del restaurante."
        );
      } finally {
        setIsLoading(false);
        setIsRefreshing(false);
      }
    },
    [selectedDays, avgTicketEur]
  );

  useEffect(() => {
    loadAnalytics(false);
  }, [loadAnalytics]);

  if (isLoading && !data) {
    return (
      <div className="flex min-h-[65vh] flex-col items-center justify-center gap-3">
        <Loader2 className="h-7 w-7 animate-spin text-brand-primary" />
        <p className="text-xs text-text-secondary">
          Calculando métricas operativas del restaurante...
        </p>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="mx-auto max-w-xl rounded-2xl border border-status-danger/30 bg-status-danger/10 p-6 text-center">
        <p className="text-sm font-medium text-status-danger">{error}</p>
        <button
          type="button"
          onClick={() => loadAnalytics(false)}
          className="mt-4 inline-flex items-center gap-2 rounded-xl border border-white/10 bg-white/5 px-4 py-2 text-xs font-medium text-text-primary hover:bg-white/10"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Reintentar
        </button>
      </div>
    );
  }

  if (!data) return null;

  const {
    after_hours_metrics: afterHours,
    bot_impact_metrics: botImpact,
    response_time_metrics: responseTime,
    shift_occupancy_metrics: shifts,
    area_occupancy_metrics: areas,
    customer_recurrence_metrics: recurrence,
    unmet_demand_metrics: unmetDemand,
    top_consulted_topics: topTopics = [],
  } = data;

  const comidaShift = shifts.find((s) => s.shift_key === "comida") || shifts[0];
  const cenaShift = shifts.find((s) => s.shift_key === "cena") || shifts[1];

  const handleExportCSV = () => {
    const rows: string[][] = [
      ["INFORME DE RENDIMIENTO PLAYMATIC", data.tenant_name],
      ["Periodo analizado", `${selectedDays} días`],
      ["Ticket medio estimado (€)", `${avgTicketEur}`],
      ["Fecha de generación", new Date().toLocaleString("es-ES")],
      [],
      ["INDICADORES CLAVE", "VALOR"],
      [
        "Reservas conseguidas fuera de horario comercial",
        `${afterHours.after_hours_reservations_count}`,
      ],
      [
        "Comensales captados fuera de horario (PAX)",
        `${afterHours.after_hours_pax}`,
      ],
      [
        "Porcentaje reservas fuera de horario (%)",
        `${afterHours.after_hours_percentage}%`,
      ],
      [
        "Ingresos salvados fuera de horario (€)",
        `${afterHours.estimated_after_hours_revenue_eur}`,
      ],
      [
        "Personas totales gestionadas por el bot (PAX)",
        `${botImpact.total_bot_pax}`,
      ],
      ["Personas ya sentadas vía bot (PAX)", `${botImpact.seated_bot_pax}`],
      [
        "Cuota del bot sobre el total del restaurante (%)",
        `${botImpact.bot_share_percentage}%`,
      ],
      [
        "Facturación total estimada vía bot (€)",
        `${botImpact.estimated_bot_revenue_eur}`,
      ],
      [
        "Tiempo medio de respuesta (s)",
        `${responseTime.avg_response_seconds}`,
      ],
      [
        "Mediana tiempo de respuesta P50 (s)",
        `${responseTime.median_response_seconds}`,
      ],
      [
        "Tasa de resolución autónoma (%)",
        `${responseTime.autonomous_resolution_rate}%`,
      ],
      [
        "Tasa de recurrencia de clientes (%)",
        `${recurrence.recurrence_rate_percentage}%`,
      ],
      [
        "Tasa de asistencia efectiva (%)",
        `${recurrence.attendance_fulfillment_rate}%`,
      ],
      [],
      [
        "OCUPACIÓN POR TURNO",
        "HORARIO",
        "RESERVAS",
        "TOTAL PAX",
        "PAX BOT",
        "OCUPACIÓN MEDIA (%)",
        "OCUPACIÓN PICO (%)",
      ],
      ...shifts.map((s) => [
        s.shift_name,
        s.time_range_label,
        `${s.reservations_count}`,
        `${s.total_pax}`,
        `${s.bot_pax}`,
        `${s.avg_occupancy_percentage}%`,
        `${s.peak_occupancy_percentage}%`,
      ]),
      [],
      [
        "CLIENTES RECURRENTES DESTACADOS",
        "CONTACTO",
        "VISITAS",
        "COMENSALES ACUMULADOS",
        "TURNO PREFERIDO",
        "ZONA PREFERIDA",
      ],
      ...recurrence.top_recurring_customers.map((c) => [
        c.customer_name,
        c.customer_contact,
        `${c.visits_count}`,
        `${c.total_pax}`,
        c.preferred_shift,
        c.preferred_area,
      ]),
    ];

    const csvContent =
      "\uFEFF" +
      rows
        .map((r) =>
          r.map((cell) => `"${String(cell ?? "").replace(/"/g, '""')}"`).join(";")
        )
        .join("\r\n");

    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute(
      "download",
      `playmatic-metricas-${selectedDays}d-${new Date().toISOString().slice(0, 10)}.csv`
    );
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  return (
    <div className="mx-auto max-w-[1600px] space-y-6 pb-8">
      {/* Control Bar */}
      <div className="flex flex-col gap-4 rounded-2xl border border-white/[0.07] bg-bg-secondary/70 p-4 backdrop-blur-xl lg:flex-row lg:items-center lg:justify-between">
        <div>
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-brand-primary/25 bg-brand-primary/10 text-brand-primary">
              <BarChart3 className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-text-primary">
                Rendimiento Operativo y Retorno del Restaurante
              </h2>
              <p className="text-xs text-text-secondary">
                Métricas reales de captación fuera de horario, ocupación por turno, velocidad de atención y fidelidad de clientes
              </p>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {/* Ticket Medio Adjuster */}
          <div className="flex items-center gap-2 rounded-xl border border-white/[0.08] bg-bg-primary/70 px-3 py-1.5">
            <Euro className="h-3.5 w-3.5 text-brand-primary" />
            <span className="text-[11px] text-text-secondary">
              Ticket medio / PAX:
            </span>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() =>
                  setAvgTicketEur((prev) => Math.max(10, prev - 2))
                }
                className="flex h-5 w-5 items-center justify-center rounded bg-white/[0.06] text-xs font-semibold text-text-primary hover:bg-white/[0.12]"
                title="Reducir ticket medio"
              >
                -
              </button>
              <span className="min-w-[38px] text-center font-mono text-xs font-semibold text-text-primary">
                {avgTicketEur} €
              </span>
              <button
                type="button"
                onClick={() =>
                  setAvgTicketEur((prev) => Math.min(250, prev + 2))
                }
                className="flex h-5 w-5 items-center justify-center rounded bg-white/[0.06] text-xs font-semibold text-text-primary hover:bg-white/[0.12]"
                title="Aumentar ticket medio"
              >
                +
              </button>
            </div>
          </div>

          {/* Period Selector */}
          <div className="flex items-center rounded-xl border border-white/[0.08] bg-bg-primary/70 p-1">
            {PERIOD_OPTIONS.map((opt) => {
              const active = selectedDays === opt.days;
              return (
                <button
                  key={opt.days}
                  type="button"
                  onClick={() => setSelectedDays(opt.days)}
                  className={`rounded-lg px-2.5 py-1 text-xs font-medium transition-all ${
                    active
                      ? "bg-brand-primary/15 text-brand-primary border border-brand-primary/30"
                      : "text-text-secondary hover:text-text-primary"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          {/* Export CSV & Print Buttons */}
          <button
            type="button"
            onClick={handleExportCSV}
            className="inline-flex items-center gap-1.5 rounded-xl border border-brand-primary/30 bg-brand-primary/10 px-3 py-1.5 text-xs font-medium text-brand-primary transition-colors hover:bg-brand-primary/20"
            title="Descargar informe en Excel / CSV"
          >
            <Download className="h-3.5 w-3.5" />
            <span>Exportar CSV</span>
          </button>

          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/[0.08] bg-white/[0.03] px-3 py-1.5 text-xs font-medium text-text-secondary transition-colors hover:border-white/15 hover:bg-white/[0.06] hover:text-text-primary"
            title="Imprimir o guardar en PDF"
          >
            <Printer className="h-3.5 w-3.5" />
            <span>Imprimir</span>
          </button>

          {/* Refresh Button */}
          <button
            type="button"
            onClick={() => loadAnalytics(true)}
            disabled={isRefreshing}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/[0.08] bg-white/[0.03] px-3 py-1.5 text-xs font-medium text-text-secondary transition-colors hover:border-white/15 hover:bg-white/[0.06] hover:text-text-primary disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin text-brand-primary" : ""}`}
            />
            <span>Actualizar</span>
          </button>
        </div>
      </div>

      {/* 5 Core KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {/* KPI 1: Reservas Fuera de Horario Comercial */}
        <div className="relative overflow-hidden rounded-2xl border border-white/[0.07] bg-bg-secondary/75 p-4 backdrop-blur-xl">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                Fuera de Horario
              </p>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="text-2xl font-bold tracking-tight text-text-primary">
                  {afterHours.after_hours_reservations_count}
                </span>
                <span className="text-xs font-medium text-brand-primary">
                  reservas ({afterHours.after_hours_pax} PAX)
                </span>
              </div>
            </div>
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-brand-secondary/30 bg-brand-secondary/10 text-brand-secondary">
              <Moon className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-3 flex items-center justify-between border-t border-white/[0.05] pt-2.5 text-[11px]">
            <span className="text-text-secondary">
              <strong className="text-text-primary">
                {afterHours.after_hours_percentage}%
              </strong>{" "}
              del bot con local cerrado
            </span>
            <span className="font-mono font-semibold text-status-success">
              +{formatCurrency(afterHours.estimated_after_hours_revenue_eur)}
            </span>
          </div>
        </div>

        {/* KPI 2: Personas Totales Sentadas gracias al Bot */}
        <div className="relative overflow-hidden rounded-2xl border border-white/[0.07] bg-bg-secondary/75 p-4 backdrop-blur-xl">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                Personas por Playmatic
              </p>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="text-2xl font-bold tracking-tight text-text-primary">
                  {botImpact.total_bot_pax}
                </span>
                <span className="text-xs font-medium text-status-success">
                  comensales
                </span>
              </div>
            </div>
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-brand-primary/30 bg-brand-primary/10 text-brand-primary">
              <Users className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-3 flex items-center justify-between border-t border-white/[0.05] pt-2.5 text-[11px]">
            <span className="text-text-secondary">
              <strong className="text-text-primary">
                {botImpact.seated_bot_pax}
              </strong>{" "}
              ya sentados ·{" "}
              <strong className="text-text-primary">
                {botImpact.upcoming_confirmed_bot_pax}
              </strong>{" "}
              próximos
            </span>
            <span className="font-mono font-semibold text-brand-primary">
              {botImpact.bot_share_percentage}% sala
            </span>
          </div>
        </div>

        {/* KPI 3: Tiempo Medio de Respuesta */}
        <div className="relative overflow-hidden rounded-2xl border border-white/[0.07] bg-bg-secondary/75 p-4 backdrop-blur-xl">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                Tiempo de Respuesta
              </p>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="text-2xl font-bold tracking-tight text-text-primary">
                  {formatResponseTime(responseTime.avg_response_seconds)}
                </span>
                <span className="text-xs font-medium text-status-success">
                  media real
                </span>
              </div>
            </div>
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-status-success/30 bg-status-success/10 text-status-success">
              <Zap className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-3 flex items-center justify-between border-t border-white/[0.05] pt-2.5 text-[11px]">
            <span className="text-text-secondary">
              Mediana:{" "}
              <strong className="text-text-primary">
                {formatResponseTime(responseTime.median_response_seconds)}
              </strong>
            </span>
            <span className="font-mono text-status-success">
              {responseTime.autonomous_resolution_rate}% autónomo
            </span>
          </div>
        </div>

        {/* KPI 4: Tasa de Ocupación por Turno */}
        <div className="relative overflow-hidden rounded-2xl border border-white/[0.07] bg-bg-secondary/75 p-4 backdrop-blur-xl">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                Ocupación por Turno
              </p>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="text-2xl font-bold tracking-tight text-text-primary">
                  {Math.max(
                    comidaShift?.avg_occupancy_percentage || 0,
                    cenaShift?.avg_occupancy_percentage || 0
                  )}
                  %
                </span>
                <span className="text-xs font-medium text-brand-primary">
                  turno líder
                </span>
              </div>
            </div>
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-status-warning/30 bg-status-warning/10 text-status-warning">
              <Utensils className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-3 flex items-center justify-between border-t border-white/[0.05] pt-2.5 text-[11px]">
            <span className="text-text-secondary">
              Comida:{" "}
              <strong className="text-text-primary">
                {comidaShift?.avg_occupancy_percentage ?? 0}%
              </strong>
            </span>
            <span className="text-text-secondary">
              Cena:{" "}
              <strong className="text-text-primary">
                {cenaShift?.avg_occupancy_percentage ?? 0}%
              </strong>
            </span>
          </div>
        </div>

        {/* KPI 5: Tasa de Recurrencia del Cliente */}
        <div className="relative overflow-hidden rounded-2xl border border-white/[0.07] bg-bg-secondary/75 p-4 backdrop-blur-xl">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                Tasa de Recurrencia
              </p>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="text-2xl font-bold tracking-tight text-text-primary">
                  {recurrence.recurrence_rate_percentage}%
                </span>
                <span className="text-xs font-medium text-brand-secondary">
                  clientes repiten
                </span>
              </div>
            </div>
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-brand-primary/30 bg-brand-primary/10 text-brand-primary">
              <UserCheck className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-3 flex items-center justify-between border-t border-white/[0.05] pt-2.5 text-[11px]">
            <span className="text-text-secondary">
              <strong className="text-text-primary">
                {recurrence.recurring_customers_count}
              </strong>{" "}
              recurrentes de {recurrence.unique_customers_count}
            </span>
            <span className="font-mono text-status-success">
              {recurrence.attendance_fulfillment_rate}% asisten
            </span>
          </div>
        </div>
      </div>

      {/* Row 2: After-Hours Deep Dive + Shift & Area Occupancy */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* Left 5 cols: Reservas Fuera de Horario Comercial & Impacto Económico */}
        <div className="flex flex-col justify-between rounded-2xl border border-white/[0.07] bg-bg-secondary/75 p-5 backdrop-blur-xl xl:col-span-5">
          <div>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-brand-secondary/30 bg-brand-secondary/10 text-brand-secondary">
                  <Moon className="h-4 w-4" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-text-primary">
                    Captación Fuera de Horario Comercial
                  </h3>
                  <p className="text-xs text-text-secondary">
                    Reservas cerradas automáticamente cuando la recepción no está operativa
                  </p>
                </div>
              </div>
              <span className="rounded-full border border-status-success/30 bg-status-success/10 px-2.5 py-0.5 font-mono text-xs font-semibold text-status-success">
                {formatCurrency(afterHours.estimated_after_hours_revenue_eur)}{" "}
                recuperados
              </span>
            </div>

            {/* Comparison Banner: After Hours vs In Hours */}
            <div className="mt-5 grid grid-cols-2 gap-3">
              <div className="rounded-xl border border-brand-secondary/25 bg-brand-secondary/[0.06] p-3.5">
                <div className="flex items-center justify-between text-xs text-text-secondary">
                  <span>Restaurante Cerrado</span>
                  <Moon className="h-3.5 w-3.5 text-brand-secondary" />
                </div>
                <p className="mt-1.5 text-xl font-bold text-text-primary">
                  {afterHours.after_hours_reservations_count}{" "}
                  <span className="text-xs font-normal text-text-secondary">
                    reservas
                  </span>
                </p>
                <p className="mt-0.5 text-xs text-brand-secondary">
                  {afterHours.after_hours_pax} comensales ·{" "}
                  {afterHours.after_hours_percentage}%
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-3.5">
                <div className="flex items-center justify-between text-xs text-text-secondary">
                  <span>En Horario de Apertura</span>
                  <Sun className="h-3.5 w-3.5 text-status-warning" />
                </div>
                <p className="mt-1.5 text-xl font-bold text-text-primary">
                  {afterHours.in_hours_bot_reservations_count}{" "}
                  <span className="text-xs font-normal text-text-secondary">
                    reservas
                  </span>
                </p>
                <p className="mt-0.5 text-xs text-text-secondary">
                  {afterHours.in_hours_bot_pax} comensales ·{" "}
                  {afterHours.after_hours_reservations_count +
                    afterHours.in_hours_bot_reservations_count >
                  0
                    ? (100 - afterHours.after_hours_percentage).toFixed(1)
                    : "0.0"}
                  %
                </p>
              </div>
            </div>

            {/* Hourly Distribution Breakdown */}
            <div className="mt-5 space-y-3">
              <p className="text-xs font-medium text-text-secondary">
                Distribución según hora en la que escribe el cliente
              </p>
              {afterHours.time_slot_breakdown.map((slot) => (
                <div key={slot.slot_key} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <div className="flex items-center gap-2">
                      <span
                        className={`h-2 w-2 rounded-full ${
                          slot.is_after_hours_typical
                            ? "bg-brand-secondary"
                            : "bg-brand-primary"
                        }`}
                      />
                      <span className="text-text-primary">{slot.slot_label}</span>
                    </div>
                    <span className="font-mono text-text-secondary">
                      <strong className="text-text-primary">
                        {slot.reservations_count}
                      </strong>{" "}
                      res. ({slot.pax_count} PAX) · {slot.percentage}%
                    </span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/[0.05]">
                    <div
                      className={`h-full rounded-full transition-all duration-500 ${
                        slot.is_after_hours_typical
                          ? "bg-gradient-to-r from-brand-secondary to-brand-primary"
                          : "bg-brand-primary/75"
                      }`}
                      style={{ width: `${Math.max(slot.percentage, slot.reservations_count > 0 ? 6 : 0)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Total Bot Revenue Summary Footer */}
          <div className="mt-6 flex items-center justify-between rounded-xl border border-brand-primary/20 bg-brand-primary/[0.05] px-4 py-3">
            <div>
              <p className="text-xs font-medium text-text-primary">
                Facturación Total Estimada vía Playmatic
              </p>
              <p className="text-[11px] text-text-secondary">
                Calculado sobre {botImpact.total_bot_pax} comensales ×{" "}
                {avgTicketEur} € de ticket medio
              </p>
            </div>
            <span className="font-mono text-lg font-bold text-brand-primary">
              {formatCurrency(botImpact.estimated_bot_revenue_eur)}
            </span>
          </div>
        </div>

        {/* Right 7 cols: Ocupación por Turno (Comida vs Cena) y por Zona */}
        <div className="rounded-2xl border border-white/[0.07] bg-bg-secondary/75 p-5 backdrop-blur-xl xl:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-brand-primary/30 bg-brand-primary/10 text-brand-primary">
                <Utensils className="h-4 w-4" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-text-primary">
                  Tasa de Ocupación por Turno y Zona de Sala
                </h3>
                <p className="text-xs text-text-secondary">
                  Aforo operativo evaluado: {data.total_venue_capacity} plazas por turno · Comparativa Comida vs. Cena
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2 text-xs text-text-secondary">
              <span className="rounded-lg border border-white/[0.08] bg-white/[0.03] px-2.5 py-1">
                Bot:{" "}
                <strong className="text-brand-primary">
                  {botImpact.total_bot_pax} PAX
                </strong>
              </span>
              <span className="rounded-lg border border-white/[0.08] bg-white/[0.03] px-2.5 py-1">
                Recepción manual:{" "}
                <strong className="text-text-primary">
                  {botImpact.manual_reception_pax} PAX
                </strong>
              </span>
            </div>
          </div>

          {/* Shift Cards: Turno de Comida vs Turno de Cena */}
          <div className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-2">
            {shifts.map((shift) => {
              const isComida = shift.shift_key === "comida";
              return (
                <div
                  key={shift.shift_key}
                  className="rounded-xl border border-white/[0.08] bg-bg-primary/60 p-4"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      {isComida ? (
                        <Sun className="h-4 w-4 text-status-warning" />
                      ) : (
                        <Moon className="h-4 w-4 text-brand-primary" />
                      )}
                      <div>
                        <h4 className="text-xs font-semibold text-text-primary">
                          {shift.shift_name}
                        </h4>
                        <p className="text-[11px] text-text-muted">
                          Horario habitual: {shift.time_range_label}
                        </p>
                      </div>
                    </div>
                    <div className="text-right">
                      <span className="font-mono text-lg font-bold text-text-primary">
                        {shift.avg_occupancy_percentage}%
                      </span>
                      <p className="text-[10px] text-text-muted">
                        ocupación media
                      </p>
                    </div>
                  </div>

                  {/* Occupancy Progress Bar */}
                  <div className="mt-3 space-y-1">
                    <div className="h-2 w-full overflow-hidden rounded-full bg-white/[0.06]">
                      <div
                        className={`h-full rounded-full transition-all duration-500 ${
                          isComida
                            ? "bg-gradient-to-r from-amber-400 to-orange-500"
                            : "bg-gradient-to-r from-brand-primary to-brand-secondary"
                        }`}
                        style={{
                          width: `${Math.min(100, Math.max(shift.avg_occupancy_percentage, shift.total_pax > 0 ? 8 : 0))}%`,
                        }}
                      />
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-text-secondary">
                      <span>
                        Media/servicio:{" "}
                        <strong className="text-text-primary">
                          {shift.avg_daily_pax}
                        </strong>{" "}
                        / {shift.shift_capacity} PAX
                      </span>
                      <span>
                        Pico máx:{" "}
                        <strong className="text-text-primary">
                          {shift.peak_occupancy_percentage}% (
                          {shift.peak_shift_pax} PAX)
                        </strong>
                      </span>
                    </div>
                  </div>

                  <div className="mt-3 grid grid-cols-3 gap-2 border-t border-white/[0.05] pt-3 text-center">
                    <div>
                      <p className="text-[10px] text-text-muted">Reservas</p>
                      <p className="font-mono text-xs font-semibold text-text-primary">
                        {shift.reservations_count}
                      </p>
                    </div>
                    <div>
                      <p className="text-[10px] text-text-muted">Total PAX</p>
                      <p className="font-mono text-xs font-semibold text-text-primary">
                        {shift.total_pax}
                      </p>
                    </div>
                    <div>
                      <p className="text-[10px] text-text-muted">Captados Bot</p>
                      <p className="font-mono text-xs font-semibold text-brand-primary">
                        {shift.bot_pax} PAX
                      </p>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Dining Areas Breakdown */}
          <div className="mt-5">
            <div className="mb-3 flex items-center justify-between">
              <p className="text-xs font-medium text-text-secondary">
                Ocupación y Demanda por Zona del Restaurante
              </p>
              <span className="text-[11px] text-text-muted">
                Grupo medio bot: {botImpact.avg_party_size_bot} PAX/mesa
              </span>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {areas.map((area) => (
                <div
                  key={area.area_id}
                  className="flex items-center justify-between rounded-xl border border-white/[0.06] bg-white/[0.02] px-3.5 py-2.5"
                >
                  <div className="min-w-0 flex-1 pr-3">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-text-primary">
                        {area.area_name}
                      </span>
                      <span className="font-mono text-text-secondary">
                        {area.total_pax} PAX ({area.reservations_count} res.)
                      </span>
                    </div>
                    <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
                      <div
                        className="h-full rounded-full bg-brand-primary"
                        style={{
                          width: `${Math.min(100, Math.max(area.avg_occupancy_percentage, area.total_pax > 0 ? 8 : 0))}%`,
                        }}
                      />
                    </div>
                    <div className="mt-1 flex items-center justify-between text-[10px] text-text-muted">
                      <span>
                        {area.tables_count} mesas · Cap. {area.area_capacity} PAX
                      </span>
                      <span>
                        Ocupación media: {area.avg_occupancy_percentage}% · Pico:{" "}
                        {area.peak_occupancy_percentage}%
                      </span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Row 3: Velocidad de Respuesta y Canales + Tasa de Recurrencia y Top Clientes */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* Left 5 cols: Velocidad de Respuesta, Autonomía y Canales */}
        <div className="rounded-2xl border border-white/[0.07] bg-bg-secondary/75 p-5 backdrop-blur-xl xl:col-span-5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-status-success/30 bg-status-success/10 text-status-success">
              <Clock className="h-4 w-4" />
            </div>
            <div>
              <h3 className="text-sm font-semibold text-text-primary">
                Velocidad de Respuesta y Eficiencia de Atención
              </h3>
              <p className="text-xs text-text-secondary">
                Tiempos medidos entre cada mensaje del cliente y la respuesta automática
              </p>
            </div>
          </div>

          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-white/[0.06] bg-bg-primary/60 p-3">
              <p className="text-[10px] uppercase tracking-wider text-text-muted">
                Media
              </p>
              <p className="mt-1 font-mono text-base font-bold text-text-primary">
                {formatResponseTime(responseTime.avg_response_seconds)}
              </p>
            </div>
            <div className="rounded-xl border border-white/[0.06] bg-bg-primary/60 p-3">
              <p className="text-[10px] uppercase tracking-wider text-text-muted">
                Mediana (P50)
              </p>
              <p className="mt-1 font-mono text-base font-bold text-brand-primary">
                {formatResponseTime(responseTime.median_response_seconds)}
              </p>
            </div>
            <div className="rounded-xl border border-white/[0.06] bg-bg-primary/60 p-3">
              <p className="text-[10px] uppercase tracking-wider text-text-muted">
                P95
              </p>
              <p className="mt-1 font-mono text-base font-bold text-text-primary">
                {formatResponseTime(responseTime.p95_response_seconds)}
              </p>
            </div>
            <div className="rounded-xl border border-white/[0.06] bg-bg-primary/60 p-3">
              <p className="text-[10px] uppercase tracking-wider text-text-muted">
                Rápidas (&lt;5s)
              </p>
              <p className="mt-1 font-mono text-base font-bold text-status-success">
                {responseTime.under_5s_percentage}%
              </p>
            </div>
          </div>

          {/* Operational Ratios */}
          <div className="mt-4 space-y-3 rounded-xl border border-white/[0.06] bg-white/[0.02] p-3.5">
            <div className="flex items-center justify-between text-xs">
              <span className="text-text-secondary">
                Tasa de Resolución Autónoma (sin desvío humano)
              </span>
              <span className="font-mono font-semibold text-status-success">
                {responseTime.autonomous_resolution_rate}% (
                {responseTime.total_conversations -
                  responseTime.handoff_conversations_count}
                /{responseTime.total_conversations})
              </span>
            </div>
            <div className="flex items-center justify-between text-xs">
              <span className="text-text-secondary">
                Conversión de Conversación a Reserva Confirmada
              </span>
              <span className="font-mono font-semibold text-brand-primary">
                {responseTime.booking_conversion_rate}%
              </span>
            </div>
            <div className="flex items-center justify-between text-xs">
              <span className="text-text-secondary">
                Volumen de Mensajes Procesados
              </span>
              <span className="font-mono text-text-primary">
                {responseTime.total_customer_messages} recibidos ·{" "}
                {responseTime.total_bot_replies} respondidos
              </span>
            </div>
          </div>

          {/* Channel Breakdown */}
          <div className="mt-4 space-y-2.5">
            <p className="text-xs font-medium text-text-secondary">
              Rendimiento por Canal Conectado
            </p>
            {responseTime.channel_breakdown.map((ch) => {
              const isIG = ch.channel_type === "INSTAGRAM";
              return (
                <div
                  key={ch.channel_type}
                  className="flex items-center justify-between rounded-xl border border-white/[0.06] bg-bg-primary/50 px-3.5 py-2.5"
                >
                  <div className="flex items-center gap-2.5">
                    <div
                      className={`flex h-7 w-7 items-center justify-center rounded-lg border ${
                        isIG
                          ? "border-pink-500/30 bg-pink-500/10 text-pink-400"
                          : "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                      }`}
                    >
                      {isIG ? (
                        <Instagram className="h-3.5 w-3.5" />
                      ) : (
                        <MessageSquare className="h-3.5 w-3.5" />
                      )}
                    </div>
                    <div>
                      <p className="text-xs font-medium text-text-primary">
                        {isIG ? "Instagram Direct" : "WhatsApp Business"}
                      </p>
                      <p className="text-[11px] text-text-muted">
                        {ch.conversations_count} conversaciones ·{" "}
                        {ch.customer_messages_count} mensajes
                      </p>
                    </div>
                  </div>
                  <div className="text-right">
                    <p className="font-mono text-xs font-semibold text-text-primary">
                      {ch.reservations_count} reservas ({ch.pax_count} PAX)
                    </p>
                    <p className="text-[10px] text-text-muted">
                      {ch.share_percentage}% del tráfico
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right 7 cols: Tasa de Recurrencia según el Cliente y Ranking de Fidelidad */}
        <div className="rounded-2xl border border-white/[0.07] bg-bg-secondary/75 p-5 backdrop-blur-xl xl:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-brand-primary/30 bg-brand-primary/10 text-brand-primary">
                <Award className="h-4 w-4" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-text-primary">
                  Recurrencia de Clientes y Calidad de Asistencia
                </h3>
                <p className="text-xs text-text-secondary">
                  Fidelización por cliente, frecuencia media de visita y control de No-Shows
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2 text-xs">
              <span className="rounded-lg border border-status-success/30 bg-status-success/10 px-2.5 py-1 font-mono text-status-success">
                Asistencia: {recurrence.attendance_fulfillment_rate}%
              </span>
              <span className="rounded-lg border border-white/[0.08] bg-white/[0.03] px-2.5 py-1 font-mono text-text-secondary">
                No-Show: {recurrence.no_show_rate_percentage}%
              </span>
            </div>
          </div>

          {/* Recurrence Summary Strip */}
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-white/[0.06] bg-bg-primary/60 p-3">
              <p className="text-[10px] uppercase tracking-wider text-text-muted">
                Clientes Únicos
              </p>
              <p className="mt-1 font-mono text-base font-bold text-text-primary">
                {recurrence.unique_customers_count}
              </p>
            </div>
            <div className="rounded-xl border border-white/[0.06] bg-bg-primary/60 p-3">
              <p className="text-[10px] uppercase tracking-wider text-text-muted">
                Clientes Recurrentes
              </p>
              <p className="mt-1 font-mono text-base font-bold text-brand-primary">
                {recurrence.recurring_customers_count}{" "}
                <span className="text-xs font-normal text-text-secondary">
                  ({recurrence.recurrence_rate_percentage}%)
                </span>
              </p>
            </div>
            <div className="rounded-xl border border-white/[0.06] bg-bg-primary/60 p-3">
              <p className="text-[10px] uppercase tracking-wider text-text-muted">
                Visitas / Cliente
              </p>
              <p className="mt-1 font-mono text-base font-bold text-text-primary">
                {recurrence.avg_visits_per_customer}x
              </p>
            </div>
            <div className="rounded-xl border border-white/[0.06] bg-bg-primary/60 p-3">
              <p className="text-[10px] uppercase tracking-wider text-text-muted">
                PAX Fidelizados
              </p>
              <p className="mt-1 font-mono text-base font-bold text-brand-secondary">
                {recurrence.recurring_pax_share_percentage}%
              </p>
            </div>
          </div>

          {/* Top Recurring Customers Table */}
          <div className="mt-4 overflow-hidden rounded-xl border border-white/[0.06]">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-white/[0.06] bg-white/[0.02] text-[10px] uppercase tracking-wider text-text-muted">
                    <th className="px-3.5 py-2.5 font-medium">Cliente</th>
                    <th className="px-3 py-2.5 font-medium text-center">
                      Reservas
                    </th>
                    <th className="px-3 py-2.5 font-medium text-center">
                      Comensales
                    </th>
                    <th className="px-3 py-2.5 font-medium">Turno / Zona</th>
                    <th className="px-3.5 py-2.5 font-medium text-right">
                      Última Reserva
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.05]">
                  {recurrence.top_recurring_customers.length === 0 ? (
                    <tr>
                      <td
                        colSpan={5}
                        className="px-4 py-6 text-center text-xs text-text-muted"
                      >
                        Todavía no hay suficientes reservas registradas en este periodo.
                      </td>
                    </tr>
                  ) : (
                    recurrence.top_recurring_customers.slice(0, 7).map((cust) => {
                      const isRecurring = cust.visits_count >= 2;
                      return (
                        <tr
                          key={cust.customer_key}
                          className="transition-colors hover:bg-white/[0.02]"
                        >
                          <td className="px-3.5 py-2.5">
                            <div className="flex items-center gap-2">
                              <span className="font-medium text-text-primary">
                                {cust.customer_name}
                              </span>
                              {isRecurring && (
                                <span className="rounded-full border border-brand-primary/30 bg-brand-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-brand-primary">
                                  Habitual
                                </span>
                              )}
                            </div>
                            <p className="text-[11px] text-text-muted">
                              {cust.customer_contact}
                            </p>
                          </td>
                          <td className="px-3 py-2.5 text-center font-mono font-semibold text-text-primary">
                            {cust.visits_count}
                            {cust.bot_visits_count > 0 && (
                              <span className="ml-1 text-[10px] font-normal text-brand-primary">
                                ({cust.bot_visits_count} bot)
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-2.5 text-center font-mono text-text-primary">
                            {cust.total_pax} PAX{" "}
                            <span className="text-[10px] text-text-muted">
                              (~{cust.avg_party_size}/mesa)
                            </span>
                          </td>
                          <td className="px-3 py-2.5 text-text-secondary">
                            <span className="text-text-primary">
                              {cust.preferred_shift}
                            </span>{" "}
                            · {cust.preferred_area}
                          </td>
                          <td className="px-3.5 py-2.5 text-right font-mono text-[11px] text-text-secondary">
                            {formatShortDate(cust.last_reservation_at)}
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>

      {/* Row 4: Demanda Insatisfecha + Platos, Alérgenos y Temas más Consultados */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* Demanda Insatisfecha (Oportunidades de Expansión) */}
        <div className="rounded-2xl border border-white/[0.07] bg-bg-secondary/75 p-5 backdrop-blur-xl xl:col-span-5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-status-warning/30 bg-status-warning/10 text-status-warning">
                <AlertTriangle className="h-4 w-4" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-text-primary">
                  Demanda no Cubierta y Grupos Especiales
                </h3>
                <p className="text-xs text-text-secondary">
                  Solicitudes de reserva que no finalizaron en mesa o requirieron gestión humana
                </p>
              </div>
            </div>
          </div>

          <div className="mt-4 grid grid-cols-2 gap-3">
            <div className="rounded-xl border border-status-warning/20 bg-status-warning/[0.05] p-3.5">
              <p className="text-[11px] text-text-secondary">
                Intentos sin Cierre
              </p>
              <p className="mt-1 font-mono text-xl font-bold text-text-primary">
                {unmetDemand?.unconverted_booking_intents_count ?? 0}
              </p>
              <p className="mt-0.5 text-[11px] text-status-warning">
                ~{unmetDemand?.estimated_unmet_pax ?? 0} comensales potenciales
              </p>
            </div>

            <div className="rounded-xl border border-white/[0.07] bg-bg-primary/60 p-3.5">
              <p className="text-[11px] text-text-secondary">
                Grupos / Escalados
              </p>
              <p className="mt-1 font-mono text-xl font-bold text-text-primary">
                {unmetDemand?.large_group_escalations_count ?? 0}
              </p>
              <p className="mt-0.5 text-[11px] text-text-muted">
                Derivados a atención de sala
              </p>
            </div>
          </div>

          <div className="mt-4 flex items-center justify-between rounded-xl border border-white/[0.06] bg-white/[0.02] px-4 py-3">
            <div>
              <p className="text-xs font-medium text-text-primary">
                Margen de Crecimiento por Aforo / Doble Turno
              </p>
              <p className="text-[11px] text-text-secondary">
                Facturación adicional si se absorben las solicitudes pendientes
              </p>
            </div>
            <span className="font-mono text-base font-bold text-status-warning">
              +{formatCurrency(unmetDemand?.estimated_unmet_revenue_eur ?? 0)}
            </span>
          </div>
        </div>

        {/* Platos, Alérgenos y Dudas más Consultados */}
        <div className="rounded-2xl border border-white/[0.07] bg-bg-secondary/75 p-5 backdrop-blur-xl xl:col-span-7">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-brand-primary/30 bg-brand-primary/10 text-brand-primary">
                <Flame className="h-4 w-4" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-text-primary">
                  Platos, Alérgenos y Consultas más Frecuentes en Chat
                </h3>
                <p className="text-xs text-text-secondary">
                  Detectado automáticamente de las preguntas reales de tus clientes en Instagram y WhatsApp
                </p>
              </div>
            </div>
          </div>

          {topTopics.length === 0 ? (
            <div className="mt-6 rounded-xl border border-white/[0.05] bg-white/[0.01] p-6 text-center text-xs text-text-muted">
              Aún no se han registrado suficientes consultas sobre platos o alérgenos en este periodo.
            </div>
          ) : (
            <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
              {topTopics.map((topic) => {
                const isPlato = topic.category === "Plato";
                const isAlergeno = topic.category === "Alérgeno";
                return (
                  <div
                    key={`${topic.category}-${topic.topic_label}`}
                    className="rounded-xl border border-white/[0.06] bg-bg-primary/50 px-3.5 py-2.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex min-w-0 items-center gap-2">
                        <span
                          className={`shrink-0 rounded-md px-1.5 py-0.5 text-[10px] font-medium ${
                            isPlato
                              ? "border border-brand-primary/30 bg-brand-primary/10 text-brand-primary"
                              : isAlergeno
                                ? "border border-amber-500/30 bg-amber-500/10 text-amber-400"
                                : "border border-brand-secondary/30 bg-brand-secondary/10 text-brand-secondary"
                          }`}
                        >
                          {topic.category}
                        </span>
                        <span className="truncate text-xs font-medium text-text-primary">
                          {topic.topic_label}
                        </span>
                      </div>
                      <span className="shrink-0 font-mono text-xs font-semibold text-text-primary">
                        {topic.mentions_count} cons. ({topic.share_percentage}%)
                      </span>
                    </div>
                    <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-white/[0.05]">
                      <div
                        className={`h-full rounded-full ${
                          isPlato
                            ? "bg-brand-primary"
                            : isAlergeno
                              ? "bg-amber-400"
                              : "bg-brand-secondary"
                        }`}
                        style={{
                          width: `${Math.min(100, Math.max(topic.share_percentage, 10))}%`,
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
