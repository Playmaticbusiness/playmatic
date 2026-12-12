"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  Bot,
  CheckCircle2,
  Clock,
  ExternalLink,
  Instagram,
  MessageCircle,
  Save,
  ShieldCheck,
  Users,
} from "lucide-react";
import { ApiClientError, playmaticApi } from "@/lib/api";
import { useDashboardContext } from "@/lib/dashboardContext";
import type {
  MyChannelsConfigResponse,
  OperatingHoursRead,
  OperatingHoursUpsertItem,
} from "@/types/api";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";

const DAY_NAMES = [
  "Lunes",
  "Martes",
  "Miércoles",
  "Jueves",
  "Viernes",
  "Sábado",
  "Domingo",
];

export default function SettingsPage() {
  const { tenant, refreshTenant } = useDashboardContext();

  const [name, setName] = useState(tenant?.name || "");
  const [timezone, setTimezone] = useState(tenant?.timezone || "Europe/Madrid");
  const [contactEmail, setContactEmail] = useState(tenant?.contact_email || "");
  const [contactPhone, setContactPhone] = useState(tenant?.contact_phone || "");
  const [systemPrompt, setSystemPrompt] = useState(
    tenant?.system_prompt_override || ""
  );

  // Operational rules stored in tenant.settings JSONB
  const [botGloballyEnabled, setBotGloballyEnabled] = useState<boolean>(
    tenant?.settings?.bot_globally_enabled !== false
  );
  const [maxConcurrentPax, setMaxConcurrentPax] = useState<number>(
    Number(tenant?.settings?.max_concurrent_party_size || 60)
  );
  const [defaultDurationMin, setDefaultDurationMin] = useState<number>(
    Number(tenant?.settings?.default_reservation_duration_minutes || 90)
  );
  const [postCloseGraceMin, setPostCloseGraceMin] = useState<number>(
    Number(tenant?.settings?.post_close_grace_minutes ?? 30)
  );

  // Operating hours read from backend
  const [operatingHours, setOperatingHours] = useState<OperatingHoursRead[]>(
    []
  );

  // Read-only connected Meta Channels managed by Playmatic Admin
  const [channelsConfig, setChannelsConfig] =
    useState<MyChannelsConfigResponse | null>(null);

  const [isSaving, setIsSaving] = useState(false);
  const [savedSuccess, setSavedSuccess] = useState(false);

  const [isSavingHours, setIsSavingHours] = useState(false);
  const [hoursSavedSuccess, setHoursSavedSuccess] = useState(false);
  const [hoursError, setHoursError] = useState<string | null>(null);

  const loadChannels = useCallback(async () => {
    try {
      const cfg = await playmaticApi.clients.getMyChannels();
      setChannelsConfig(cfg);
    } catch {
      // Non-blocking
    }
  }, []);

  useEffect(() => {
    playmaticApi.settings
      .listOperatingHours()
      .then((hours) => setOperatingHours(hours))
      .catch(() => {
        // Non-blocking
      });
    loadChannels();
  }, [loadChannels]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (
        event.data &&
        typeof event.data === "object" &&
        event.data.type === "PLAYMATIC_META_OAUTH_SUCCESS"
      ) {
        void loadChannels();
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [loadChannels]);

  const handleConnectInstagramOAuth = async () => {
    try {
      const redirectUri = `${window.location.origin}/oauth/meta/callback`;
      const res = await playmaticApi.clients.getMetaOAuthUrl({
        redirect_uri: redirectUri,
        tenant_id: tenant?.id,
      });
      window.open(
        res.authorization_url,
        "PlaymaticMetaOAuth",
        "width=620,height=740,menubar=no,toolbar=no,location=no,status=no"
      );
    } catch {
      // Non-blocking
    }
  };

  const updateOperatingHour = (
    shiftId: string,
    patch: Partial<
      Pick<OperatingHoursRead, "open_time" | "close_time" | "is_closed">
    >
  ) => {
    setOperatingHours((prev) =>
      prev.map((shift) =>
        shift.id === shiftId ? { ...shift, ...patch } : shift
      )
    );
    setHoursSavedSuccess(false);
    setHoursError(null);
  };

  const handleSaveOperatingHours = async () => {
    setHoursSavedSuccess(false);
    setHoursError(null);

    const invalidShift = operatingHours.find(
      (shift) => !shift.is_closed && (!shift.open_time || !shift.close_time)
    );
    if (invalidShift) {
      const dayLabel =
        DAY_NAMES[invalidShift.day_of_week] || `Día ${invalidShift.day_of_week}`;
      setHoursError(
        `Indica hora de apertura y cierre para ${dayLabel} (${invalidShift.shift_name}).`
      );
      return;
    }

    setIsSavingHours(true);
    try {
      const payload: OperatingHoursUpsertItem[] = operatingHours.map(
        (shift) => ({
          day_of_week: shift.day_of_week,
          shift_name: shift.shift_name,
          open_time: String(shift.open_time || "00:00").slice(0, 5),
          close_time: String(shift.close_time || "00:00").slice(0, 5),
          is_closed: shift.is_closed,
        })
      );
      const updated = await playmaticApi.settings.upsertOperatingHours(payload);
      setOperatingHours(updated);
      setHoursSavedSuccess(true);
      setTimeout(() => setHoursSavedSuccess(false), 4000);
    } catch (err) {
      setHoursError(
        err instanceof ApiClientError
          ? err.message
          : "No se pudieron guardar los horarios de cocina. Inténtalo de nuevo."
      );
    } finally {
      setIsSavingHours(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSaving(true);
    setSavedSuccess(false);
    try {
      await playmaticApi.settings.updateTenant({
        name,
        timezone,
        contact_email: contactEmail || null,
        contact_phone: contactPhone || null,
        system_prompt_override: systemPrompt || null,
        settings: {
          ...(tenant?.settings || {}),
          bot_globally_enabled: botGloballyEnabled,
          max_concurrent_party_size: Number(maxConcurrentPax),
          default_reservation_duration_minutes: Number(defaultDurationMin),
          post_close_grace_minutes: Number(postCloseGraceMin),
        },
      });
      await refreshTenant();
      setSavedSuccess(true);
      setTimeout(() => setSavedSuccess(false), 4000);
    } finally {
      setIsSaving(false);
    }
  };

  const igChannel = channelsConfig?.channels.find(
    (c) => c.channel_type === "INSTAGRAM"
  );
  const waChannel = channelsConfig?.channels.find(
    (c) => c.channel_type === "WHATSAPP"
  );

  return (
    <div className="max-w-4xl space-y-6">
      <div>
        <h1 className="font-display text-lg font-extrabold uppercase tracking-wider text-white sm:text-2xl">
          Configuración del Local
        </h1>
        <p className="mt-1 text-sm text-zinc-400">
          Gestiona la recepción automática, las reglas de aforo, los turnos de
          cocina y consulta tus canales oficiales conectados por Playmatic.
        </p>
      </div>

      {savedSuccess && (
        <div className="flex items-center gap-2.5 rounded-2xl border border-emerald-500/35 bg-emerald-500/12 px-4 py-3 text-xs font-semibold text-emerald-300">
          <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
          <span>
            Configuración del restaurante y reglas operativas guardadas
            correctamente.
          </span>
        </div>
      )}

      {/* 1. Master AI Bot Toggle (#bot-toggle) */}
      <div
        id="bot-toggle"
        className="playmatic-glass flex flex-col justify-between gap-4 rounded-2xl p-6 sm:flex-row sm:items-center"
      >
        <div className="flex items-start gap-3.5">
          <div
            className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border ${
              botGloballyEnabled
                ? "border-[#00f2fe]/35 bg-[#00f2fe]/10 text-[#00f2fe]"
                : "border-amber-500/35 bg-amber-500/10 text-amber-400"
            }`}
          >
            <Bot className="h-6 w-6" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="font-display text-sm font-bold uppercase tracking-wider text-white">
                Recepción Automática de Reservas
              </h2>
              <Badge
                variant={botGloballyEnabled ? "success" : "warning"}
                dot
              >
                {botGloballyEnabled ? "Activa" : "En Pausa"}
              </Badge>
            </div>
            <p className="mt-1 text-xs text-zinc-400">
              Cuando está activa, se atienden las consultas y reservas en
              Instagram Direct y WhatsApp salvo en conversaciones en modo manual.
            </p>
          </div>
        </div>

        <button
          type="button"
          role="switch"
          aria-checked={botGloballyEnabled}
          onClick={() => setBotGloballyEnabled((prev) => !prev)}
          className={`relative inline-flex h-7 w-13 shrink-0 cursor-pointer items-center rounded-full transition-colors duration-200 focus:outline-none focus:ring-2 focus:ring-[#00f2fe] ${
            botGloballyEnabled ? "bg-[#00f2fe]" : "bg-zinc-700"
          }`}
        >
          <span
            className={`inline-block h-5 w-5 transform rounded-full bg-[#08090c] shadow-sm transition-transform duration-200 ${
              botGloballyEnabled ? "translate-x-7" : "translate-x-1"
            }`}
          />
        </button>
      </div>

      {/* 2. Connected Omnichannel Integrations (Managed by Playmatic Admin, Read-Only for Venue) */}
      <div className="playmatic-glass rounded-2xl p-6 space-y-4">
        <div className="flex flex-col justify-between gap-2 sm:flex-row sm:items-center">
          <div>
            <h2 className="font-display text-sm font-bold uppercase tracking-wider text-white">
              Canales Oficiales Conectados (Gestionados por Playmatic)
            </h2>
            <p className="mt-1 text-xs text-zinc-400">
              La conexión técnica y los tokens de Meta de tu restaurante son
              gestionados directamente por el equipo de soporte de Playmatic.
            </p>
          </div>
          <span className="inline-flex items-center gap-1.5 self-start rounded-full border border-[#00f2fe]/30 bg-[#00f2fe]/10 px-3 py-1 text-[11px] font-semibold text-[#00f2fe] sm:self-auto">
            <ShieldCheck className="h-3.5 w-3.5" />
            <span>Conexión Gestionada</span>
          </span>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {/* Instagram Direct Status Card */}
          <div className="flex items-start justify-between gap-3 rounded-xl border border-white/10 bg-[#121316]/80 p-4">
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-tr from-amber-500 via-pink-500 to-purple-600 text-white shadow-xs">
                <Instagram className="h-5 w-5" />
              </div>
              <div>
                <p className="text-sm font-bold text-white">Instagram Direct</p>
                {igChannel ? (
                  <>
                    <p className="text-xs text-zinc-300">
                      Cuenta vinculada:{" "}
                      <strong className="text-[#00f2fe]">
                        {igChannel.display_identifier || "Instagram Business"}
                      </strong>
                    </p>
                    <p className="mt-0.5 font-mono text-[11px] text-zinc-500">
                      ID: {igChannel.external_account_id}
                    </p>
                    <button
                      type="button"
                      onClick={handleConnectInstagramOAuth}
                      className="mt-2 inline-flex items-center gap-1 text-[11px] font-semibold text-pink-300 hover:underline"
                    >
                      <ExternalLink className="h-3 w-3" />
                      <span>Reconectar / Cambiar cuenta de Instagram</span>
                    </button>
                  </>
                ) : (
                  <>
                    <p className="mt-0.5 text-xs text-zinc-400">
                      Conecta la cuenta oficial de Instagram de tu restaurante en
                      1 clic o solicítalo a soporte de Playmatic.
                    </p>
                    <button
                      type="button"
                      onClick={handleConnectInstagramOAuth}
                      className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-pink-500/40 bg-pink-500/15 px-3 py-1.5 text-xs font-semibold text-pink-200 transition-colors hover:bg-pink-500/25"
                    >
                      <ExternalLink className="h-3.5 w-3.5 text-pink-400" />
                      <span>Conectar mi Instagram (1 Clic)</span>
                    </button>
                  </>
                )}
              </div>
            </div>
            <Badge variant={igChannel ? "success" : "warning"} dot>
              {igChannel ? "Conectado" : "Pendiente"}
            </Badge>
          </div>

          {/* WhatsApp Cloud API Status Card */}
          <div className="flex items-start justify-between gap-3 rounded-xl border border-white/10 bg-[#121316]/80 p-4">
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-600 text-white shadow-xs">
                <MessageCircle className="h-5 w-5" />
              </div>
              <div>
                <p className="text-sm font-bold text-white">
                  WhatsApp Business
                </p>
                {waChannel ? (
                  <>
                    <p className="text-xs text-zinc-300">
                      Cuenta vinculada:{" "}
                      <strong className="text-emerald-400">
                        {waChannel.display_identifier || "WhatsApp Oficial"}
                      </strong>
                    </p>
                    <p className="mt-0.5 font-mono text-[11px] text-zinc-500">
                      ID: {waChannel.external_account_id}
                    </p>
                  </>
                ) : (
                  <p className="mt-0.5 text-xs text-zinc-400">
                    Canal opcional (solicita su activación a soporte Playmatic).
                  </p>
                )}
              </div>
            </div>
            <Badge variant={waChannel ? "success" : "default"} dot>
              {waChannel ? "Conectado" : "No activo"}
            </Badge>
          </div>
        </div>
      </div>

      {/* 3. Main Form: Restaurant Info, Capacity & Duration Rules, and AI Prompt */}
      <form
        onSubmit={handleSave}
        className="playmatic-glass space-y-6 rounded-2xl p-6"
      >
        <div>
          <h2 className="font-display text-sm font-bold uppercase tracking-wider text-white">
            Reglas de Aforo, Turnos y Duración de Mesa
          </h2>
          <p className="mt-1 text-xs text-zinc-400">
            Parámetros aplicados de forma determinista por{" "}
            <code className="rounded bg-white/10 px-1.5 py-0.5 font-mono text-[11px] text-[#00f2fe]">
              ReservationService
            </code>{" "}
            antes de confirmar cualquier reserva en Instagram.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Input
            label="Aforo simultáneo máx. (PAX)"
            type="number"
            min={4}
            max={500}
            required
            value={maxConcurrentPax}
            onChange={(e) => setMaxConcurrentPax(Number(e.target.value))}
            leftIcon={<Users className="h-4 w-4 text-[#00f2fe]" />}
            helperText="Capacidad máxima en la misma franja."
          />
          <Input
            label="Duración estándar de mesa (min)"
            type="number"
            min={30}
            max={240}
            required
            value={defaultDurationMin}
            onChange={(e) => setDefaultDurationMin(Number(e.target.value))}
            leftIcon={<Clock className="h-4 w-4 text-[#00f2fe]" />}
            helperText="Por defecto 90 minutos por reserva."
          />
          <Input
            label="Margen post-cierre cocina (min)"
            type="number"
            min={0}
            max={120}
            required
            value={postCloseGraceMin}
            onChange={(e) => setPostCloseGraceMin(Number(e.target.value))}
            leftIcon={<Clock className="h-4 w-4 text-[#00f2fe]" />}
            helperText="Tiempo extra permitido tras cierre de turno."
          />
        </div>

        {/* Operating Hours Editor */}
        {operatingHours.length > 0 && (
          <div className="space-y-3 rounded-xl border border-white/10 bg-[#121316]/80 p-4">
            <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
              <div>
                <h3 className="font-display text-[10px] font-bold uppercase tracking-wider text-zinc-400">
                  Turnos Semanales de Cocina Configurados
                </h3>
                <p className="mt-0.5 text-xs text-zinc-500">
                  Modifica los horarios de apertura y cierre o marca un turno
                  como cerrado.
                </p>
              </div>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                isLoading={isSavingHours}
                onClick={handleSaveOperatingHours}
                leftIcon={<Save className="h-3.5 w-3.5" />}
              >
                Guardar horarios
              </Button>
            </div>

            {hoursSavedSuccess && (
              <div className="flex items-center gap-2.5 rounded-xl border border-emerald-500/35 bg-emerald-500/12 px-3.5 py-2.5 text-xs font-semibold text-emerald-300">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                <span>Horarios de cocina guardados correctamente.</span>
              </div>
            )}

            {hoursError && (
              <div className="flex items-center gap-2.5 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs font-semibold text-rose-300">
                <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
                <span>{hoursError}</span>
              </div>
            )}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {operatingHours.map((shift) => (
                <div
                  key={shift.id}
                  className={`space-y-2.5 rounded-xl border px-3 py-2.5 text-xs transition-colors ${
                    shift.is_closed
                      ? "border-rose-500/20 bg-[#16181d]/60"
                      : "border-white/8 bg-[#16181d]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <span className="font-semibold text-white">
                        {DAY_NAMES[shift.day_of_week] ||
                          `Día ${shift.day_of_week}`}
                      </span>
                      <span className="ml-1.5 text-zinc-400">
                        ({shift.shift_name})
                      </span>
                    </div>
                    <label className="inline-flex cursor-pointer select-none items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={shift.is_closed}
                        onChange={(e) =>
                          updateOperatingHour(shift.id, {
                            is_closed: e.target.checked,
                          })
                        }
                        className="h-3.5 w-3.5 rounded border-white/20 bg-[#121316] accent-rose-500 focus:ring-[#00f2fe]"
                      />
                      <span
                        className={
                          shift.is_closed
                            ? "font-semibold text-rose-300"
                            : "text-zinc-400"
                        }
                      >
                        Cerrado
                      </span>
                    </label>
                  </div>

                  <div className="flex items-end gap-2">
                    <div className="flex-1">
                      <label
                        htmlFor={`open-${shift.id}`}
                        className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-zinc-500"
                      >
                        Apertura
                      </label>
                      <input
                        id={`open-${shift.id}`}
                        type="time"
                        value={String(shift.open_time).slice(0, 5)}
                        disabled={shift.is_closed}
                        onChange={(e) =>
                          updateOperatingHour(shift.id, {
                            open_time: e.target.value,
                          })
                        }
                        className="w-full rounded-lg border border-white/10 bg-[#121316] px-2.5 py-1.5 font-mono text-xs text-[#00f2fe] [color-scheme:dark] focus:border-[#00f2fe] focus:outline-none disabled:cursor-not-allowed disabled:opacity-40"
                      />
                    </div>
                    <span className="pb-1.5 text-zinc-500">–</span>
                    <div className="flex-1">
                      <label
                        htmlFor={`close-${shift.id}`}
                        className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-zinc-500"
                      >
                        Cierre
                      </label>
                      <input
                        id={`close-${shift.id}`}
                        type="time"
                        value={String(shift.close_time).slice(0, 5)}
                        disabled={shift.is_closed}
                        onChange={(e) =>
                          updateOperatingHour(shift.id, {
                            close_time: e.target.value,
                          })
                        }
                        className="w-full rounded-lg border border-white/10 bg-[#121316] px-2.5 py-1.5 font-mono text-xs text-[#00f2fe] [color-scheme:dark] focus:border-[#00f2fe] focus:outline-none disabled:cursor-not-allowed disabled:opacity-40"
                      />
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="border-t border-white/10 pt-5">
          <h2 className="font-display text-sm font-bold uppercase tracking-wider text-white">
            Datos del Restaurante y Notas de Atención
          </h2>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Input
            label="Nombre comercial del restaurante"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <Input
            label="Zona horaria (IANA Timezone)"
            required
            value={timezone}
            onChange={(e) => setTimezone(e.target.value)}
          />
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Input
            label="Email de contacto y notificaciones"
            type="email"
            value={contactEmail}
            onChange={(e) => setContactEmail(e.target.value)}
          />
          <Input
            label="Teléfono de recepción del local"
            value={contactPhone}
            onChange={(e) => setContactPhone(e.target.value)}
          />
        </div>

        <div className="space-y-1.5">
          <label className="block text-xs font-semibold uppercase tracking-wider text-zinc-300">
            Directrices de atención al cliente
          </label>
          <textarea
            rows={4}
            value={systemPrompt}
            onChange={(e) => setSystemPrompt(e.target.value)}
            placeholder="Ej. Recuerda ofrecer siempre nuestra terraza climatizada y preguntar si hay algún comensal celíaco..."
            className="block w-full rounded-xl border border-white/10 bg-[#121316] px-3.5 py-2.5 text-sm text-white placeholder:text-zinc-500 focus:border-[#00f2fe] focus:outline-none"
          />
        </div>

        <div className="flex justify-end border-t border-white/10 pt-4">
          <Button
            type="submit"
            isLoading={isSaving}
            leftIcon={<Save className="h-4 w-4" />}
          >
            Guardar configuración del local
          </Button>
        </div>
      </form>
    </div>
  );
}
