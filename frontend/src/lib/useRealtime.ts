"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { getBaseApiUrl, tryRefreshAccessToken } from "@/lib/api";
import type {
  ConversationStatusChangedEventData,
  MessageEventData,
  RealtimeConnectionStatus,
  RealtimeEventEnvelope,
  RealtimeEventType,
  ReservationEventData,
} from "@/types/api";

const ALL_EVENT_TYPES: RealtimeEventType[] = [
  "MESSAGE_RECEIVED",
  "MESSAGE_SENT",
  "CONVERSATION_STATUS_CHANGED",
  "STATUS_CHANGED",
  "RESERVATION_CREATED",
  "RESERVATION_STATUS_UPDATED",
];

const INITIAL_BACKOFF_MS = 1000;
const MAX_BACKOFF_MS = 30000;
const MAX_SEEN_EVENT_IDS = 250;

export interface UseRealtimeStreamOptions {
  enabled?: boolean;
  onEvent?: (envelope: RealtimeEventEnvelope) => void;
  onMessageReceived?: (
    data: MessageEventData,
    envelope: RealtimeEventEnvelope<MessageEventData>
  ) => void;
  onMessageSent?: (
    data: MessageEventData,
    envelope: RealtimeEventEnvelope<MessageEventData>
  ) => void;
  onConversationStatusChanged?: (
    data: ConversationStatusChangedEventData,
    envelope: RealtimeEventEnvelope<ConversationStatusChangedEventData>
  ) => void;
  onReservationCreated?: (
    data: ReservationEventData,
    envelope: RealtimeEventEnvelope<ReservationEventData>
  ) => void;
  onReservationStatusUpdated?: (
    data: ReservationEventData,
    envelope: RealtimeEventEnvelope<ReservationEventData>
  ) => void;
}

export interface UseRealtimeStreamResult {
  status: RealtimeConnectionStatus;
  lastHeartbeatAt: string | null;
  reconnectAttempt: number;
  reconnectNow: () => void;
}

interface StreamSubscriber {
  onStateChange: (
    status: RealtimeConnectionStatus,
    lastHeartbeatAt: string | null,
    attempt: number
  ) => void;
  onEnvelope: (envelope: RealtimeEventEnvelope) => void;
}

/**
 * Shared multiplexer so `DashboardLayout`, `ConversationsPage`, and `ReservationsPage`
 * share a single multiplexed `EventSource` connection per browser tab.
 */
class RealtimeStreamManager {
  private subscribers = new Set<StreamSubscriber>();
  private eventSource: EventSource | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private status: RealtimeConnectionStatus = "DISCONNECTED";
  private lastHeartbeatAt: string | null = null;
  private attemptCount = 0;
  private seenEventIds = new Set<string>();
  private isConnecting = false;

  public subscribe(sub: StreamSubscriber): () => void {
    this.subscribers.add(sub);
    sub.onStateChange(this.status, this.lastHeartbeatAt, this.attemptCount);

    if (this.subscribers.size === 1 && !this.eventSource && !this.isConnecting) {
      void this.connect(false);
    }

    return () => {
      this.subscribers.delete(sub);
      if (this.subscribers.size === 0) {
        this.teardown();
      }
    };
  }

  public forceReconnect(): void {
    this.attemptCount = 0;
    void this.connect(true);
  }

  private notifyState(): void {
    this.subscribers.forEach((sub) => {
      sub.onStateChange(this.status, this.lastHeartbeatAt, this.attemptCount);
    });
  }

  private dispatchRawPayload(rawJson: string): void {
    let envelope: RealtimeEventEnvelope;
    try {
      envelope = JSON.parse(rawJson) as RealtimeEventEnvelope;
    } catch {
      return;
    }

    if (!envelope || !envelope.event_type) {
      return;
    }

    if (envelope.event_id) {
      if (this.seenEventIds.has(envelope.event_id)) {
        return;
      }
      this.seenEventIds.add(envelope.event_id);
      if (this.seenEventIds.size > MAX_SEEN_EVENT_IDS) {
        const oldest = this.seenEventIds.values().next().value;
        if (oldest) {
          this.seenEventIds.delete(oldest);
        }
      }
    }

    this.subscribers.forEach((sub) => {
      sub.onEnvelope(envelope);
    });
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  private closeEventSource(): void {
    if (this.eventSource !== null) {
      this.eventSource.close();
      this.eventSource = null;
    }
  }

  public teardown(): void {
    this.clearReconnectTimer();
    this.closeEventSource();
    this.isConnecting = false;
    this.attemptCount = 0;
    this.status = "DISCONNECTED";
  }

  private async connect(isRetry: boolean): Promise<void> {
    if (typeof window === "undefined" || this.subscribers.size === 0) {
      return;
    }

    this.isConnecting = true;
    this.clearReconnectTimer();
    this.closeEventSource();

    this.status = isRetry ? "RECONNECTING" : "CONNECTING";
    this.notifyState();

    if (isRetry) {
      // The access cookie may have expired while disconnected; renew the
      // session through the HttpOnly refresh cookie before reconnecting.
      await tryRefreshAccessToken();
    }

    if (this.subscribers.size === 0) {
      this.isConnecting = false;
      return;
    }

    // Same-origin stream through the BFF proxy; the HttpOnly access cookie
    // authenticates it, so no token travels in the URL.
    const streamUrl = new URL(`${getBaseApiUrl()}/realtime/stream`);

    const es = new EventSource(streamUrl.toString(), {
      withCredentials: true,
    });
    this.eventSource = es;
    this.isConnecting = false;

    const markConnected = () => {
      this.attemptCount = 0;
      this.status = "CONNECTED";
      this.lastHeartbeatAt = new Date().toISOString();
      this.notifyState();
    };

    es.onopen = () => {
      markConnected();
    };

    es.addEventListener("connected", () => {
      markConnected();
    });

    es.addEventListener("ping", () => {
      this.status = "CONNECTED";
      this.lastHeartbeatAt = new Date().toISOString();
      this.notifyState();
    });

    ALL_EVENT_TYPES.forEach((eventType) => {
      es.addEventListener(eventType, (evt: MessageEvent) => {
        this.lastHeartbeatAt = new Date().toISOString();
        this.notifyState();
        if (typeof evt.data === "string") {
          this.dispatchRawPayload(evt.data);
        }
      });
    });

    es.onmessage = (evt: MessageEvent) => {
      this.lastHeartbeatAt = new Date().toISOString();
      this.notifyState();
      if (typeof evt.data === "string") {
        this.dispatchRawPayload(evt.data);
      }
    };

    es.onerror = () => {
      this.closeEventSource();
      if (this.subscribers.size === 0) {
        return;
      }

      this.attemptCount += 1;
      this.status = "RECONNECTING";
      this.notifyState();

      const expDelay = Math.min(
        INITIAL_BACKOFF_MS * Math.pow(2, this.attemptCount - 1),
        MAX_BACKOFF_MS
      );
      const jitter = Math.floor(Math.random() * 400);
      const waitMs = expDelay + jitter;

      this.reconnectTimer = setTimeout(() => {
        void this.connect(true);
      }, waitMs);
    };
  }
}

const sharedStreamManager = new RealtimeStreamManager();

/**
 * React hook for subscribing to Playmatic's tenant-isolated Server-Sent Events stream
 * (`/api/v1/realtime/stream`) with automatic token refresh, exponential backoff,
 * and strict listener cleanup on unmount.
 */
export function useRealtimeStream(
  options: UseRealtimeStreamOptions = {}
): UseRealtimeStreamResult {
  const { enabled = true } = options;

  const [status, setStatus] = useState<RealtimeConnectionStatus>(
    enabled ? "CONNECTING" : "DISCONNECTED"
  );
  const [lastHeartbeatAt, setLastHeartbeatAt] = useState<string | null>(null);
  const [reconnectAttempt, setReconnectAttempt] = useState<number>(0);

  const callbacksRef = useRef<UseRealtimeStreamOptions>(options);
  useEffect(() => {
    callbacksRef.current = options;
  }, [options]);

  useEffect(() => {
    if (!enabled) {
      setStatus("DISCONNECTED");
      return;
    }

    const unsubscribe = sharedStreamManager.subscribe({
      onStateChange: (nextStatus, nextHeartbeat, nextAttempt) => {
        setStatus(nextStatus);
        setLastHeartbeatAt(nextHeartbeat);
        setReconnectAttempt(nextAttempt);
      },
      onEnvelope: (envelope) => {
        const cbs = callbacksRef.current;
        cbs.onEvent?.(envelope);

        switch (envelope.event_type) {
          case "MESSAGE_RECEIVED":
            cbs.onMessageReceived?.(
              envelope.data as unknown as MessageEventData,
              envelope as unknown as RealtimeEventEnvelope<MessageEventData>
            );
            break;
          case "MESSAGE_SENT":
            cbs.onMessageSent?.(
              envelope.data as unknown as MessageEventData,
              envelope as unknown as RealtimeEventEnvelope<MessageEventData>
            );
            break;
          case "CONVERSATION_STATUS_CHANGED":
          case "STATUS_CHANGED":
            cbs.onConversationStatusChanged?.(
              envelope.data as unknown as ConversationStatusChangedEventData,
              envelope as unknown as RealtimeEventEnvelope<ConversationStatusChangedEventData>
            );
            break;
          case "RESERVATION_CREATED":
            cbs.onReservationCreated?.(
              envelope.data as unknown as ReservationEventData,
              envelope as unknown as RealtimeEventEnvelope<ReservationEventData>
            );
            break;
          case "RESERVATION_STATUS_UPDATED":
            cbs.onReservationStatusUpdated?.(
              envelope.data as unknown as ReservationEventData,
              envelope as unknown as RealtimeEventEnvelope<ReservationEventData>
            );
            break;
        }
      },
    });

    return () => {
      unsubscribe();
    };
  }, [enabled]);

  const reconnectNow = useCallback(() => {
    sharedStreamManager.forceReconnect();
  }, []);

  return {
    status,
    lastHeartbeatAt,
    reconnectAttempt,
    reconnectNow,
  };
}

export const useTenantEvents = useRealtimeStream;
