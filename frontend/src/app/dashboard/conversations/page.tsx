"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowDown,
  ArrowLeft,
  Award,
  CalendarCheck2,
  CheckCircle2,
  Clock,
  Instagram,
  Loader2,
  MapPin,
  MessageSquare,
  PanelRightClose,
  PanelRightOpen,
  Pause,
  Phone,
  Play,
  Search,
  Send,
  Users,
  X,
} from "lucide-react";
import { playmaticApi } from "@/lib/api";
import { useDashboardContext } from "@/lib/dashboardContext";
import { useRealtimeStream } from "@/lib/useRealtime";
import type {
  ConversationRead,
  ConversationStatus,
  ConversationStatusChangedEventData,
  MessageEventData,
  MessageRead,
  ReservationEventData,
  ReservationRead,
} from "@/types/api";
import { Badge, getReservationStatusBadgeMeta } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";

function formatLocalTime(isoUtcString: string, timezone = "Europe/Madrid"): string {
  try {
    return new Intl.DateTimeFormat("es-ES", {
      hour: "2-digit",
      minute: "2-digit",
      day: "2-digit",
      month: "short",
      timeZone: timezone,
    }).format(new Date(isoUtcString));
  } catch {
    return isoUtcString.slice(11, 16);
  }
}

function formatMessageHour(isoUtcString: string, timezone = "Europe/Madrid"): string {
  try {
    return new Intl.DateTimeFormat("es-ES", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: timezone,
    }).format(new Date(isoUtcString));
  } catch {
    return isoUtcString.slice(11, 16);
  }
}

function slugifyHandle(input: string): string {
  return input
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9._]+/g, ".")
    .replace(/^\.+|\.+$/g, "");
}

interface CustomerIdentity {
  handle: string;
  displayName: string | null;
  phone: string | null;
  initials: string;
}

function resolveCustomerIdentity(
  conv: ConversationRead,
  linkedReservation: ReservationRead | null
): CustomerIdentity {
  const ctx = (conv.context_state || {}) as Record<string, unknown>;
  const ctxUsername =
    typeof ctx.instagram_username === "string" ? ctx.instagram_username.trim() : "";
  const ctxCustomerName =
    typeof ctx.customer_name === "string" ? ctx.customer_name.trim() : "";
  const ctxPhone =
    typeof ctx.customer_phone === "string" ? ctx.customer_phone.trim() : "";

  const rawExternal = (conv.external_user_name || "").trim();
  const isRawNumeric = /^\d{6,}$/.test(rawExternal);
  const cleanExternal = isRawNumeric ? "" : rawExternal;

  const reservationName = (linkedReservation?.customer_name || "").trim();
  const phone = linkedReservation?.customer_phone || ctxPhone || null;

  let handle = "";
  let displayName: string | null = null;

  if (cleanExternal.startsWith("@")) {
    handle = cleanExternal.toLowerCase();
    displayName = reservationName || ctxCustomerName || null;
  } else if (ctxUsername) {
    handle = ctxUsername.startsWith("@")
      ? ctxUsername.toLowerCase()
      : `@${ctxUsername.toLowerCase()}`;
    displayName = cleanExternal || reservationName || ctxCustomerName || null;
  } else if (cleanExternal && !cleanExternal.includes(" ")) {
    handle = `@${cleanExternal.toLowerCase()}`;
    displayName = reservationName || ctxCustomerName || null;
  } else if (cleanExternal) {
    const slug = slugifyHandle(cleanExternal);
    handle = slug ? `@${slug}` : `@cliente.${conv.external_user_id.slice(-4)}`;
    displayName = cleanExternal;
  } else if (reservationName) {
    const slug = slugifyHandle(reservationName);
    handle = slug ? `@${slug}` : `@cliente.${conv.external_user_id.slice(-4)}`;
    displayName = reservationName;
  } else if (ctxCustomerName) {
    const slug = slugifyHandle(ctxCustomerName);
    handle = slug ? `@${slug}` : `@cliente.${conv.external_user_id.slice(-4)}`;
    displayName = ctxCustomerName;
  } else {
    handle = `@usuario_${conv.external_user_id.slice(-4)}`;
    displayName = null;
  }

  const cleanForInitials = (displayName || handle.replace(/^@/, "")).trim();
  const initials = cleanForInitials
    ? cleanForInitials.slice(0, 2).toUpperCase()
    : "IG";

  return {
    handle,
    displayName,
    phone,
    initials,
  };
}

export default function ConversationsPage() {
  const { tenant } = useDashboardContext();
  const tenantTimezone = tenant?.timezone || "Europe/Madrid";

  const [conversations, setConversations] = useState<ConversationRead[]>([]);
  const [reservations, setReservations] = useState<ReservationRead[]>([]);
  const [selectedConv, setSelectedConv] = useState<ConversationRead | null>(null);
  const [messages, setMessages] = useState<MessageRead[]>([]);
  const [replyText, setReplyText] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"ALL" | "BOT_ACTIVE" | "HUMAN_HANDOFF">("ALL");
  const [showDetailsDrawer, setShowDetailsDrawer] = useState(false);
  const [mobileShowList, setMobileShowList] = useState(true);

  const [isLoadingConvs, setIsLoadingConvs] = useState(true);
  const [isLoadingMsgs, setIsLoadingMsgs] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [isTogglingTakeover, setIsTogglingTakeover] = useState(false);
  const [isScrolledUp, setIsScrolledUp] = useState(false);

  const selectedConvIdRef = useRef<string | null>(null);
  const messagesContainerRef = useRef<HTMLDivElement | null>(null);
  const lastInitialScrolledConvIdRef = useRef<string | null>(null);

  useEffect(() => {
    selectedConvIdRef.current = selectedConv?.id || null;
  }, [selectedConv?.id]);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = "smooth") => {
    const container = messagesContainerRef.current;
    if (!container) return;
    container.scrollTo({
      top: container.scrollHeight,
      behavior,
    });
    setIsScrolledUp(false);
  }, []);

  const handleMessagesScroll = useCallback(() => {
    const container = messagesContainerRef.current;
    if (!container) return;
    const distanceFromBottom =
      container.scrollHeight - container.scrollTop - container.clientHeight;
    setIsScrolledUp(distanceFromBottom > 120);
  }, []);

  // Scroll to bottom when switching conversations, or when a new message arrives while already near the bottom
  useEffect(() => {
    if (!selectedConv?.id || isLoadingMsgs) return;
    const container = messagesContainerRef.current;
    if (!container) return;

    if (lastInitialScrolledConvIdRef.current !== selectedConv.id) {
      lastInitialScrolledConvIdRef.current = selectedConv.id;
      requestAnimationFrame(() => {
        scrollToBottom("auto");
      });
      return;
    }

    const distanceFromBottom =
      container.scrollHeight - container.scrollTop - container.clientHeight;
    if (distanceFromBottom <= 160) {
      scrollToBottom("smooth");
    }
  }, [messages.length, selectedConv?.id, isLoadingMsgs, scrollToBottom]);

  const loadConversationsAndReservations = useCallback(async () => {
    setIsLoadingConvs(true);
    try {
      const [convRes, bookRes] = await Promise.all([
        playmaticApi.conversations.list({ limit: 50 }),
        playmaticApi.reservations.list({ limit: 100 }),
      ]);
      setConversations(convRes.items);
      setReservations(bookRes.items);
      setSelectedConv((current) => current ?? convRes.items[0] ?? null);
    } finally {
      setIsLoadingConvs(false);
    }
  }, []);

  useEffect(() => {
    loadConversationsAndReservations();
  }, [loadConversationsAndReservations]);

  useEffect(() => {
    if (!selectedConv?.id) return;
    let active = true;
    setIsLoadingMsgs(true);
    playmaticApi.conversations
      .getMessages(selectedConv.id)
      .then((res) => {
        if (active) setMessages(res.items);
      })
      .finally(() => {
        if (active) setIsLoadingMsgs(false);
      });
    return () => {
      active = false;
    };
  }, [selectedConv?.id]);

  const upsertConversationInList = useCallback(
    (incomingConv: ConversationRead) => {
      setConversations((prev) => {
        const filtered = prev.filter((c) => c.id !== incomingConv.id);
        return [incomingConv, ...filtered];
      });
      setSelectedConv((prevSelected) => {
        if (!prevSelected) return incomingConv;
        if (prevSelected.id === incomingConv.id) return incomingConv;
        return prevSelected;
      });
    },
    []
  );

  const handleRealtimeMessageEvent = useCallback(
    (data: MessageEventData) => {
      if (!data?.conversation || !data?.message) return;

      upsertConversationInList(data.conversation);

      if (selectedConvIdRef.current === data.conversation.id) {
        setMessages((prev) => {
          if (prev.some((m) => m.id === data.message.id)) {
            return prev;
          }
          return [...prev, data.message];
        });
      }
    },
    [upsertConversationInList]
  );

  const handleRealtimeStatusChanged = useCallback(
    (data: ConversationStatusChangedEventData) => {
      if (!data?.conversation) return;
      upsertConversationInList(data.conversation);
    },
    [upsertConversationInList]
  );

  const handleRealtimeReservationEvent = useCallback(
    (data: ReservationEventData) => {
      const incoming = data?.reservation;
      if (!incoming) return;
      setReservations((prev) => {
        const exists = prev.some((r) => r.id === incoming.id);
        if (exists) {
          return prev.map((r) => (r.id === incoming.id ? incoming : r));
        }
        return [incoming, ...prev];
      });
    },
    []
  );

  useRealtimeStream({
    onMessageReceived: handleRealtimeMessageEvent,
    onMessageSent: handleRealtimeMessageEvent,
    onConversationStatusChanged: handleRealtimeStatusChanged,
    onReservationCreated: handleRealtimeReservationEvent,
    onReservationStatusUpdated: handleRealtimeReservationEvent,
  });

  const handleToggleTakeover = async (targetStatus: ConversationStatus) => {
    if (!selectedConv) return;
    setIsTogglingTakeover(true);
    try {
      const updated = await playmaticApi.conversations.takeover(
        selectedConv.id,
        targetStatus,
        targetStatus === "HUMAN_HANDOFF"
          ? "Respuestas automáticas pausadas desde el panel"
          : "Respuestas automáticas reactivadas desde el panel"
      );
      upsertConversationInList(updated);
    } finally {
      setIsTogglingTakeover(false);
    }
  };

  const handleSendManualReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedConv || !replyText.trim()) return;
    setIsSending(true);
    try {
      const msg = await playmaticApi.conversations.sendReply(
        selectedConv.id,
        replyText.trim(),
        true
      );
      setMessages((prev) =>
        prev.some((m) => m.id === msg.id) ? prev : [...prev, msg]
      );
      setReplyText("");
      const updatedConv: ConversationRead = {
        ...selectedConv,
        status: "HUMAN_HANDOFF",
        last_message_at: msg.sent_at,
      };
      upsertConversationInList(updatedConv);
      requestAnimationFrame(() => scrollToBottom("smooth"));
    } finally {
      setIsSending(false);
    }
  };

  // Map conversation_id -> latest ReservationRead
  const reservationByConvId = useMemo(() => {
    const map = new Map<string, ReservationRead>();
    for (const r of reservations) {
      if (r.conversation_id && !map.has(r.conversation_id)) {
        map.set(r.conversation_id, r);
      }
    }
    return map;
  }, [reservations]);

  const filteredConversations = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return conversations.filter((conv) => {
      if (statusFilter !== "ALL" && conv.status !== statusFilter) {
        return false;
      }
      if (!q) return true;
      const linked = reservationByConvId.get(conv.id) || null;
      const identity = resolveCustomerIdentity(conv, linked);
      return (
        identity.handle.toLowerCase().includes(q) ||
        (identity.displayName && identity.displayName.toLowerCase().includes(q)) ||
        (identity.phone && identity.phone.toLowerCase().includes(q)) ||
        (linked?.reservation_code &&
          linked.reservation_code.toLowerCase().includes(q))
      );
    });
  }, [conversations, reservationByConvId, searchQuery, statusFilter]);

  const selectedReservation = useMemo(() => {
    if (!selectedConv) return null;
    return reservationByConvId.get(selectedConv.id) || null;
  }, [reservationByConvId, selectedConv]);

  const selectedIdentity = useMemo(() => {
    if (!selectedConv) return null;
    return resolveCustomerIdentity(selectedConv, selectedReservation);
  }, [selectedConv, selectedReservation]);

  // Customer visit history across all loaded reservations
  const selectedCustomerHistory = useMemo(() => {
    if (!selectedConv || !selectedIdentity) {
      return { totalVisits: 0, noShows: 0, totalPax: 0 };
    }
    const cleanPhone = (selectedIdentity.phone || "").replace(/\D+/g, "").slice(-9);
    const matches = reservations.filter((r) => {
      if (r.conversation_id === selectedConv.id) return true;
      const rPhone = (r.customer_phone || "").replace(/\D+/g, "").slice(-9);
      if (cleanPhone.length >= 7 && rPhone === cleanPhone) return true;
      if (
        selectedIdentity.displayName &&
        r.customer_name.toLowerCase() === selectedIdentity.displayName.toLowerCase()
      ) {
        return true;
      }
      return false;
    });
    const validVisits = matches.filter(
      (r) =>
        r.status === "CONFIRMED" ||
        r.status === "COMPLETED" ||
        r.status === "PENDING_CONFIRMATION"
    );
    const noShows = matches.filter((r) => r.status === "NO_SHOW").length;
    const totalPax = validVisits.reduce((acc, r) => acc + r.party_size, 0);
    return {
      totalVisits: validVisits.length,
      noShows,
      totalPax,
    };
  }, [reservations, selectedConv, selectedIdentity]);

  const handleSeatLinkedReservation = async () => {
    if (!selectedReservation) return;
    try {
      const updated = await playmaticApi.reservations.update(
        selectedReservation.id,
        { status: "COMPLETED" }
      );
      setReservations((prev) =>
        prev.map((r) => (r.id === updated.id ? updated : r))
      );
    } catch {
      // Non-blocking
    }
  };

  return (
    <div className="flex flex-1 flex-col min-h-0 overflow-hidden">
      {/* Main 2-Pane Split Container filling 100% of the available viewport without outer page scrolling */}
      <div className="playmatic-glass flex flex-1 min-h-0 w-full overflow-hidden rounded-2xl">
        {/* LEFT PANE: Scrollable Customer Conversations List */}
        <aside
          className={`${
            mobileShowList ? "flex" : "hidden md:flex"
          } w-full shrink-0 flex-col border-r border-white/8 bg-[#121316]/75 md:w-80 lg:w-84 min-h-0`}
        >
          {/* Search & Filter Header (Fixed at top of left pane) */}
          <div className="shrink-0 space-y-2.5 border-b border-white/8 p-3">
            <div className="flex items-center gap-2 rounded-xl border border-white/10 bg-[#16181d] px-3 py-2 transition-colors focus-within:border-[#00f2fe]/60">
              <Search className="h-3.5 w-3.5 shrink-0 text-zinc-400" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Buscar @usuario o nombre..."
                className="w-full min-w-0 bg-transparent text-xs text-white placeholder:text-zinc-500 focus:outline-none"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery("")}
                  className="shrink-0 rounded p-0.5 text-zinc-400 hover:text-white"
                  aria-label="Limpiar búsqueda"
                >
                  <X className="h-3 w-3" />
                </button>
              )}
            </div>

            <div className="grid grid-cols-3 gap-1 rounded-xl border border-white/6 bg-[#0d0e11] p-1 text-[11px]">
              <button
                type="button"
                onClick={() => setStatusFilter("ALL")}
                className={`rounded-lg py-1 font-medium transition-colors ${
                  statusFilter === "ALL"
                    ? "bg-white/10 text-white"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                Todos ({conversations.length})
              </button>
              <button
                type="button"
                onClick={() => setStatusFilter("BOT_ACTIVE")}
                className={`rounded-lg py-1 font-medium transition-colors ${
                  statusFilter === "BOT_ACTIVE"
                    ? "bg-[#00f2fe]/15 text-[#00f2fe]"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                Auto
              </button>
              <button
                type="button"
                onClick={() => setStatusFilter("HUMAN_HANDOFF")}
                className={`rounded-lg py-1 font-medium transition-colors ${
                  statusFilter === "HUMAN_HANDOFF"
                    ? "bg-amber-500/20 text-amber-300"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                Manual
              </button>
            </div>
          </div>

          {/* Scrollable List of Customers */}
          <div className="flex-1 overflow-y-auto min-h-0 overscroll-contain">
            {isLoadingConvs ? (
              <div className="flex items-center justify-center py-12">
                <Loader2 className="h-5 w-5 animate-spin text-[#00f2fe]" />
              </div>
            ) : filteredConversations.length === 0 ? (
              <div className="p-8 text-center text-xs text-zinc-500">
                No se encontraron conversaciones.
              </div>
            ) : (
              <ul className="divide-y divide-white/6">
                {filteredConversations.map((conv) => {
                  const isSelected = selectedConv?.id === conv.id;
                  const linkedBooking = reservationByConvId.get(conv.id) || null;
                  const identity = resolveCustomerIdentity(conv, linkedBooking);
                  const isManual = conv.status === "HUMAN_HANDOFF";

                  return (
                    <li key={conv.id}>
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedConv(conv);
                          setMobileShowList(false);
                        }}
                        className={`flex w-full items-start gap-3 px-4 py-3.5 text-left transition-colors ${
                          isSelected
                            ? "bg-[#00f2fe]/10 border-l-2 border-[#00f2fe]"
                            : "hover:bg-white/[0.04]"
                        }`}
                      >
                        {/* Avatar with Initials */}
                        <div
                          className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                            isSelected
                              ? "bg-[#00f2fe] text-[#08090c]"
                              : "border border-white/10 bg-[#1a1d24] text-zinc-200"
                          }`}
                        >
                          {identity.initials}
                        </div>

                        <div className="min-w-0 flex-1">
                          <div className="flex items-center justify-between gap-2">
                            <span className="truncate text-sm font-semibold text-white">
                              {identity.handle}
                            </span>
                            <span className="shrink-0 text-[10px] text-zinc-500">
                              {formatMessageHour(
                                conv.last_message_at,
                                tenantTimezone
                              )}
                            </span>
                          </div>

                          {identity.displayName && (
                            <p className="truncate text-xs text-zinc-400">
                              {identity.displayName}
                            </p>
                          )}

                          <div className="mt-1.5 flex items-center justify-between gap-2">
                            <span
                              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                                isManual
                                  ? "bg-amber-500/15 text-amber-300"
                                  : "bg-white/6 text-zinc-400"
                              }`}
                            >
                              <span
                                className={`h-1.5 w-1.5 rounded-full ${
                                  isManual ? "bg-amber-400" : "bg-[#00f2fe]"
                                }`}
                              />
                              {isManual ? "Manual" : "Automático"}
                            </span>

                            {linkedBooking && (
                              <span className="inline-flex items-center gap-1 rounded-md bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
                                {linkedBooking.party_size} PAX ·{" "}
                                {formatMessageHour(
                                  linkedBooking.reservation_time,
                                  tenantTimezone
                                )}
                              </span>
                            )}
                          </div>
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </aside>

        {/* CENTER / RIGHT PANE: Active Conversation & Optional Compact Details */}
        <section
          className={`${
            !mobileShowList ? "flex" : "hidden md:flex"
          } flex-1 flex-col min-w-0 min-h-0 bg-[#121316]/40`}
        >
          {!selectedConv || !selectedIdentity ? (
            <div className="flex flex-1 flex-col items-center justify-center p-8 text-center text-zinc-500">
              <MessageSquare className="h-9 w-9 text-zinc-600" />
              <p className="mt-2 text-sm">
                Selecciona un cliente a la izquierda para ver la conversación
              </p>
            </div>
          ) : (
            <div className="flex flex-1 min-h-0 min-w-0">
              {/* Chat Thread Column */}
              <div className="flex flex-1 flex-col min-h-0 min-w-0">
                {/* Chat Top Bar (Fixed) */}
                <div className="shrink-0 flex items-center justify-between gap-3 border-b border-white/8 bg-[#121316]/90 px-4 py-3 sm:px-5">
                  <div className="flex items-center gap-3 min-w-0">
                    <button
                      type="button"
                      onClick={() => setMobileShowList(true)}
                      className="rounded-lg border border-white/10 p-1.5 text-zinc-300 hover:bg-white/8 md:hidden"
                      aria-label="Volver a la lista de clientes"
                    >
                      <ArrowLeft className="h-4 w-4" />
                    </button>

                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-tr from-[#00f2fe]/20 to-[#8b5cf6]/25 border border-[#00f2fe]/30 text-xs font-bold text-[#00f2fe]">
                      {selectedIdentity.initials}
                    </div>

                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="truncate text-sm font-bold text-white">
                          {selectedIdentity.handle}
                        </h2>
                        {selectedIdentity.displayName && (
                          <span className="hidden truncate text-xs text-zinc-400 sm:inline">
                            · {selectedIdentity.displayName}
                          </span>
                        )}
                        {selectedCustomerHistory.totalVisits >= 2 && (
                          <span className="inline-flex items-center gap-1 rounded-full border border-[#00f2fe]/35 bg-[#00f2fe]/12 px-2 py-0.5 text-[10px] font-semibold text-[#00f2fe]">
                            <Award className="h-3 w-3" />
                            Habitual ({selectedCustomerHistory.totalVisits} visitas)
                          </span>
                        )}
                        {selectedCustomerHistory.noShows > 0 && (
                          <span className="inline-flex items-center gap-1 rounded-full border border-rose-500/40 bg-rose-500/15 px-2 py-0.5 text-[10px] font-semibold text-rose-300">
                            <AlertTriangle className="h-3 w-3" />
                            {selectedCustomerHistory.noShows} No-Show previo
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2 text-[11px] text-zinc-400">
                        <span className="inline-flex items-center gap-1">
                          <Instagram className="h-3 w-3 text-[#00f2fe]" />
                          Instagram Direct
                        </span>
                        {selectedIdentity.phone && (
                          <span>· Tel: {selectedIdentity.phone}</span>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    {selectedConv.status === "HUMAN_HANDOFF" ? (
                      <Button
                        variant="outline"
                        size="sm"
                        isLoading={isTogglingTakeover}
                        onClick={() => handleToggleTakeover("BOT_ACTIVE")}
                        leftIcon={<Play className="h-3.5 w-3.5 text-emerald-400" />}
                      >
                        Reactivar respuestas
                      </Button>
                    ) : (
                      <Button
                        variant="secondary"
                        size="sm"
                        isLoading={isTogglingTakeover}
                        onClick={() => handleToggleTakeover("HUMAN_HANDOFF")}
                        leftIcon={<Pause className="h-3.5 w-3.5 text-[#00f2fe]" />}
                      >
                        Tomar control
                      </Button>
                    )}

                    <button
                      type="button"
                      onClick={() => setShowDetailsDrawer((prev) => !prev)}
                      title="Ver ficha de reserva"
                      className={`rounded-xl border p-2 text-xs transition-colors ${
                        showDetailsDrawer
                          ? "border-[#00f2fe]/40 bg-[#00f2fe]/12 text-[#00f2fe]"
                          : "border-white/10 bg-[#16181d] text-zinc-300 hover:text-white"
                      }`}
                    >
                      {showDetailsDrawer ? (
                        <PanelRightClose className="h-4 w-4" />
                      ) : (
                        <PanelRightOpen className="h-4 w-4" />
                      )}
                    </button>
                  </div>
                </div>

                {/* Compact Reservation Summary Strip (if a reservation exists for this chat) */}
                {selectedReservation && (
                  <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 border-b border-white/8 bg-[#16181d]/90 px-4 py-2 text-xs">
                    <div className="flex flex-wrap items-center gap-3">
                      <span className="inline-flex items-center gap-1 font-semibold text-[#00f2fe]">
                        <CalendarCheck2 className="h-3.5 w-3.5" />
                        {selectedReservation.reservation_code || "Reserva"}
                      </span>
                      <span className="inline-flex items-center gap-1 text-zinc-200">
                        <Users className="h-3.5 w-3.5 text-zinc-400" />
                        {selectedReservation.party_size} PAX
                      </span>
                      <span className="inline-flex items-center gap-1 text-zinc-200">
                        <Clock className="h-3.5 w-3.5 text-zinc-400" />
                        {formatLocalTime(
                          selectedReservation.reservation_time,
                          tenantTimezone
                        )}
                      </span>
                      <span className="inline-flex items-center gap-1 text-zinc-300">
                        <MapPin className="h-3.5 w-3.5 text-zinc-400" />
                        Mesa {selectedReservation.table_number || "Auto"} (
                        {selectedReservation.area_name || "Salón"})
                      </span>
                      {selectedReservation.special_requests && (
                        <span className="inline-flex items-center gap-1 rounded-md border border-amber-500/35 bg-amber-500/12 px-2 py-0.5 text-[11px] font-medium text-amber-200">
                          <AlertTriangle className="h-3 w-3 text-amber-400" />
                          {selectedReservation.special_requests}
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      {selectedReservation.status !== "COMPLETED" && (
                        <button
                          type="button"
                          onClick={handleSeatLinkedReservation}
                          className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/35 bg-emerald-500/12 px-2.5 py-1 text-[11px] font-semibold text-emerald-300 transition-colors hover:bg-emerald-500/20"
                        >
                          <CheckCircle2 className="h-3 w-3 text-emerald-400" />
                          <span>Sentar mesa</span>
                        </button>
                      )}
                      <Badge
                        variant={
                          getReservationStatusBadgeMeta(
                            selectedReservation.status
                          ).variant
                        }
                        dot
                      >
                        {
                          getReservationStatusBadgeMeta(
                            selectedReservation.status
                          ).label
                        }
                      </Badge>
                    </div>
                  </div>
                )}

                {/* Manual Mode Notice with Escalation Reason */}
                {selectedConv.status === "HUMAN_HANDOFF" && (
                  <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 border-b border-amber-500/25 bg-amber-500/10 px-4 py-2 text-xs text-amber-200">
                    <div className="flex items-center gap-2">
                      <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
                      <span>
                        <strong>Atención personal activa:</strong>{" "}
                        {typeof selectedConv.context_state?.handoff_reason ===
                        "string"
                          ? selectedConv.context_state.handoff_reason
                          : "Respuestas automáticas pausadas para gestión directa desde recepción."}
                      </span>
                    </div>
                  </div>
                )}

                {/* Scrollable Message Thread (min-h-0 + overflow-y-auto guarantees free upward & downward scroll) */}
                <div className="relative flex-1 min-h-0">
                  <div
                    ref={messagesContainerRef}
                    onScroll={handleMessagesScroll}
                    className="h-full overflow-y-auto overscroll-contain px-4 py-5 sm:px-6 space-y-3"
                  >
                    {isLoadingMsgs ? (
                      <div className="flex justify-center py-12">
                        <Loader2 className="h-5 w-5 animate-spin text-[#00f2fe]" />
                      </div>
                    ) : messages.length === 0 ? (
                      <div className="py-12 text-center text-xs text-zinc-500">
                        No hay mensajes registrados en esta conversación.
                      </div>
                    ) : (
                      messages.map((m) => {
                        const isCustomer = m.sender_type === "CUSTOMER";
                        const isStaff = m.sender_type === "HUMAN_AGENT";

                        return (
                          <div
                            key={m.id}
                            className={`flex ${
                              isCustomer ? "justify-start" : "justify-end"
                            }`}
                          >
                            <div
                              className={`max-w-[82%] sm:max-w-md rounded-2xl px-4 py-2.5 text-sm ${
                                isCustomer
                                  ? "border border-white/8 bg-[#1b1e25] text-white"
                                  : isStaff
                                  ? "border border-[#8b5cf6]/35 bg-[#8b5cf6]/20 text-white"
                                  : "border border-[#00f2fe]/30 bg-[#00f2fe]/12 text-white"
                              }`}
                            >
                              <div className="mb-1 flex items-center justify-between gap-3 text-[10px] text-zinc-400">
                                <span className="font-semibold text-zinc-300">
                                  {isCustomer
                                    ? selectedIdentity.handle
                                    : isStaff
                                    ? "Restaurante"
                                    : "Playmatic"}
                                </span>
                                <span>
                                  {formatMessageHour(m.sent_at, tenantTimezone)}
                                </span>
                              </div>
                              <p className="whitespace-pre-wrap leading-relaxed text-zinc-100">
                                {m.content}
                              </p>
                            </div>
                          </div>
                        );
                      })
                    )}
                  </div>

                  {/* Floating "Scroll to bottom" button when user scrolls up */}
                  {isScrolledUp && (
                    <button
                      type="button"
                      onClick={() => scrollToBottom("smooth")}
                      className="absolute bottom-4 right-5 inline-flex items-center gap-1.5 rounded-full border border-[#00f2fe]/40 bg-[#121316]/95 px-3 py-1.5 text-xs font-medium text-[#00f2fe] shadow-lg transition-transform hover:scale-105"
                    >
                      <ArrowDown className="h-3.5 w-3.5" />
                      <span>Ir al final</span>
                    </button>
                  )}
                </div>

                {/* Reply Composer (Fixed at bottom) */}
                <form
                  onSubmit={handleSendManualReply}
                  className="shrink-0 flex items-center gap-2 border-t border-white/8 bg-[#121316]/90 p-3"
                >
                  <input
                    type="text"
                    value={replyText}
                    onChange={(e) => setReplyText(e.target.value)}
                    placeholder={`Responder a ${selectedIdentity.handle}...`}
                    className="flex-1 rounded-xl border border-white/10 bg-[#16181d] px-3.5 py-2 text-sm text-white placeholder:text-zinc-500 focus:border-[#00f2fe] focus:outline-none"
                  />
                  <Button
                    type="submit"
                    isLoading={isSending}
                    leftIcon={<Send className="h-4 w-4" />}
                  >
                    Enviar
                  </Button>
                </form>
              </div>

              {/* Collapsible Right Drawer: Customer & Reservation Details */}
              {showDetailsDrawer && (
                <aside className="hidden w-72 shrink-0 flex-col overflow-y-auto border-l border-white/8 bg-[#121316]/85 p-4 lg:flex min-h-0">
                  <h3 className="font-display text-xs font-bold uppercase tracking-wider text-white">
                    Ficha del Cliente
                  </h3>

                  <div className="mt-3 space-y-3 text-xs">
                    <div className="rounded-xl border border-white/8 bg-[#16181d] p-3 space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="text-zinc-400">Instagram</span>
                        <span className="font-semibold text-[#00f2fe]">
                          {selectedIdentity.handle}
                        </span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-zinc-400">Nombre</span>
                        <span className="font-medium text-white">
                          {selectedIdentity.displayName || "Pendiente"}
                        </span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-zinc-400">Teléfono</span>
                        <span className="font-mono text-white">
                          {selectedIdentity.phone || "Pendiente"}
                        </span>
                      </div>
                    </div>

                    {selectedReservation ? (
                      <div className="rounded-xl border border-[#00f2fe]/25 bg-[#00f2fe]/6 p-3.5 space-y-2.5">
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-white">
                            Reserva activa
                          </span>
                          {selectedReservation.reservation_code && (
                            <span className="rounded border border-[#00f2fe]/35 bg-[#121316] px-1.5 py-0.5 font-mono text-[11px] font-bold text-[#00f2fe]">
                              {selectedReservation.reservation_code}
                            </span>
                          )}
                        </div>

                        <div className="space-y-1.5 border-t border-white/8 pt-2">
                          <div className="flex items-center justify-between">
                            <span className="text-zinc-400">Comensales</span>
                            <span className="font-semibold text-white">
                              {selectedReservation.party_size} PAX
                            </span>
                          </div>
                          <div className="flex items-center justify-between">
                            <span className="text-zinc-400">Fecha y hora</span>
                            <span className="font-medium text-white">
                              {formatLocalTime(
                                selectedReservation.reservation_time,
                                tenantTimezone
                              )}
                            </span>
                          </div>
                          <div className="flex items-center justify-between">
                            <span className="text-zinc-400">Ubicación</span>
                            <span className="font-medium text-white">
                              {selectedReservation.area_name || "Salón"} · Mesa{" "}
                              {selectedReservation.table_number || "Auto"}
                            </span>
                          </div>
                          <div className="flex items-center justify-between">
                            <span className="text-zinc-400">Teléfono</span>
                            <span className="font-mono text-white">
                              {selectedReservation.customer_phone}
                            </span>
                          </div>
                        </div>

                        {selectedReservation.special_requests && (
                          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-2 text-amber-200">
                            <div className="flex items-center gap-1 font-semibold text-amber-300">
                              <AlertTriangle className="h-3.5 w-3.5" />
                              <span>Notas</span>
                            </div>
                            <p className="mt-1 text-[11px]">
                              {selectedReservation.special_requests}
                            </p>
                          </div>
                        )}
                      </div>
                    ) : (
                      <div className="rounded-xl border border-white/8 bg-[#16181d] p-4 text-center text-zinc-400">
                        <Phone className="mx-auto h-5 w-5 text-zinc-500" />
                        <p className="mt-1.5 font-medium text-zinc-300">
                          Sin reserva cerrada
                        </p>
                        <p className="mt-0.5 text-[11px] text-zinc-500">
                          Los datos aparecerán aquí en cuanto se confirme la
                          mesa.
                        </p>
                      </div>
                    )}
                  </div>
                </aside>
              )}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
