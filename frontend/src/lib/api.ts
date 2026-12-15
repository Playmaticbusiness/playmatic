import type {
  AuthenticatedUserDTO,
  ClientOnboardingCreateRequest,
  ClientTenantSummaryDTO,
  ClientTenantUpdateRequest,
  ClientUserItemDTO,
  ClientUserUpsertRequest,
  ConversationRead,
  ConversationStatus,
  DashboardAnalyticsResponse,
  DashboardReservationCreateRequest,
  DashboardReservationUpdateRequest,
  DiningAreaRead,
  LoginRequest,
  MessageRead,
  MetaChannelReadDTO,
  MetaChannelUpsertRequest,
  MetaOAuthExchangeRequest,
  MetaOAuthExchangeResponse,
  MetaOAuthUrlResponse,
  MetaTokenInspectResponse,
  MetaTokensRefreshResponse,
  MyChannelsConfigResponse,
  OperatingHoursRead,
  OperatingHoursUpsertItem,
  PaginatedConversationsResponse,
  PaginatedMessagesResponse,
  PaginatedReservationsResponse,
  PlaymaticErrorPayload,
  ReservationRead,
  ReservationStatus,
  RestaurantTableRead,
  TableLiveStatusResponse,
  AuthSessionResponse,
  TenantRead,
} from "@/types/api";

/**
 * The browser only talks to the panel origin. `/api/v1/*` is served by the
 * Next.js BFF proxy (`src/app/api/v1/[...path]/route.ts`), which forwards to
 * FastAPI server-side and keeps the session in HttpOnly cookies. No session
 * token is ever exposed to JavaScript or persisted in localStorage.
 */
export function getBaseApiUrl(): string {
  if (typeof window !== "undefined") {
    return `${window.location.origin}/api/v1`;
  }
  return "/api/v1";
}

export const BASE_API_URL = "/api/v1";

/** Legacy localStorage keys from the pre-cookie session; purged on sight. */
const LEGACY_TOKEN_STORAGE_KEYS = [
  "playmatic_access_token",
  "playmatic_refresh_token",
];

export function clearLegacyTokenStorage(): void {
  if (typeof window === "undefined") return;
  for (const key of LEGACY_TOKEN_STORAGE_KEYS) {
    window.localStorage.removeItem(key);
  }
}

export class ApiClientError extends Error {
  public readonly statusCode: number;
  public readonly code: string;
  public readonly details: Record<string, unknown>;

  constructor(
    message: string,
    statusCode: number,
    code = "API_ERROR",
    details: Record<string, unknown> = {}
  ) {
    super(message);
    this.name = "ApiClientError";
    this.statusCode = statusCode;
    this.code = code;
    this.details = details;
  }
}

let activeRefreshPromise: Promise<boolean> | null = null;

/**
 * Renew the session via the HttpOnly refresh cookie (`/auth/refresh`).
 * The backend rotates both cookies; JavaScript never sees the tokens.
 * Deduplicates concurrent 401 refresh calls using a shared promise.
 */
export async function tryRefreshAccessToken(): Promise<boolean> {
  if (activeRefreshPromise) {
    return activeRefreshPromise;
  }

  activeRefreshPromise = (async () => {
    try {
      const response = await fetch(`${getBaseApiUrl()}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({}),
      });
      return response.ok;
    } catch {
      return false;
    } finally {
      activeRefreshPromise = null;
    }
  })();

  return activeRefreshPromise;
}

interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  params?: Record<string, string | number | boolean | null | undefined>;
  skipAuthRefresh?: boolean;
}

/**
 * Core HTTP request wrapper with:
 * - Automatic `credentials: 'include'` so the HttpOnly session cookies ride along
 * - Transparent 401 session refresh (refresh cookie) and single retry
 * - Structured parsing of `PlaymaticError` responses
 */
export async function apiRequest<T>(
  endpoint: string,
  options: RequestOptions = {}
): Promise<T> {
  const { body, params, skipAuthRefresh = false, headers, ...restInit } = options;

  const url = new URL(
    endpoint.startsWith("http")
      ? endpoint
      : `${getBaseApiUrl()}/${endpoint.replace(/^\//, "")}`
  );

  if (params) {
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== "") {
        url.searchParams.set(key, String(value));
      }
    });
  }

  const buildHeaders = (): HeadersInit => {
    const reqHeaders: Record<string, string> = {
      Accept: "application/json",
      ...(headers as Record<string, string>),
    };
    if (body !== undefined) {
      reqHeaders["Content-Type"] = "application/json";
    }
    return reqHeaders;
  };

  let response = await fetch(url.toString(), {
    ...restInit,
    credentials: "include",
    headers: buildHeaders(),
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  // Intercept 401 Unauthorized and attempt single refresh cycle
  if (
    response.status === 401 &&
    !skipAuthRefresh &&
    !endpoint.includes("/auth/login") &&
    !endpoint.includes("/auth/refresh")
  ) {
    const refreshed = await tryRefreshAccessToken();
    if (refreshed) {
      response = await fetch(url.toString(), {
        ...restInit,
        credentials: "include",
        headers: buildHeaders(),
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
    }
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let payload: unknown = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    payload = await response.json();
  } else {
    payload = await response.text();
  }

  if (!response.ok) {
    const errPayload = (payload || {}) as PlaymaticErrorPayload;
    const message =
      errPayload.error?.message ||
      (typeof errPayload.detail === "string"
        ? errPayload.detail
        : `Error HTTP ${response.status} al comunicarse con el servidor.`);
    const code = errPayload.error?.code || `HTTP_${response.status}`;
    const details = errPayload.error?.details || {};
    throw new ApiClientError(message, response.status, code, details);
  }

  return payload as T;
}

/**
 * Typed Playmatic API Domain Client
 */
export const playmaticApi = {
  auth: {
    async login(credentials: LoginRequest): Promise<AuthSessionResponse> {
      // Purge any pre-cookie session before the HttpOnly cookies are set.
      clearLegacyTokenStorage();
      return apiRequest<AuthSessionResponse>("/auth/login", {
        method: "POST",
        body: credentials,
        skipAuthRefresh: true,
      });
    },

    async logout(): Promise<void> {
      try {
        await apiRequest<void>("/auth/logout", {
          method: "POST",
          skipAuthRefresh: true,
        });
      } finally {
        clearLegacyTokenStorage();
      }
    },

    async getMe(): Promise<AuthenticatedUserDTO> {
      return apiRequest<AuthenticatedUserDTO>("/auth/me", { method: "GET" });
    },
  },

  reservations: {
    async list(filters: {
      target_date?: string;
      status?: ReservationStatus | "";
      area_id?: string | "";
      limit?: number;
      offset?: number;
    }): Promise<PaginatedReservationsResponse> {
      return apiRequest<PaginatedReservationsResponse>(
        "/dashboard/reservations",
        {
          method: "GET",
          params: filters,
        }
      );
    },

    async create(
      payload: DashboardReservationCreateRequest
    ): Promise<ReservationRead> {
      return apiRequest<ReservationRead>("/dashboard/reservations", {
        method: "POST",
        body: payload,
      });
    },

    async update(
      reservationId: string,
      payload: DashboardReservationUpdateRequest
    ): Promise<ReservationRead> {
      return apiRequest<ReservationRead>(
        `/dashboard/reservations/${reservationId}`,
        {
          method: "PATCH",
          body: payload,
        }
      );
    },
  },

  conversations: {
    async list(filters?: {
      channel_type?: string;
      status?: ConversationStatus | "";
      limit?: number;
      offset?: number;
    }): Promise<PaginatedConversationsResponse> {
      return apiRequest<PaginatedConversationsResponse>(
        "/dashboard/conversations",
        {
          method: "GET",
          params: filters,
        }
      );
    },

    async getMessages(
      conversationId: string,
      limit = 100,
      offset = 0
    ): Promise<PaginatedMessagesResponse> {
      return apiRequest<PaginatedMessagesResponse>(
        `/dashboard/conversations/${conversationId}/messages`,
        {
          method: "GET",
          params: { limit, offset },
        }
      );
    },

    async takeover(
      conversationId: string,
      status: ConversationStatus,
      reason?: string
    ): Promise<ConversationRead> {
      return apiRequest<ConversationRead>(
        `/dashboard/conversations/${conversationId}/takeover`,
        {
          method: "POST",
          body: { status, reason },
        }
      );
    },

    async sendReply(
      conversationId: string,
      content: string,
      keepInHumanHandoff = true
    ): Promise<MessageRead> {
      return apiRequest<MessageRead>(
        `/dashboard/conversations/${conversationId}/reply`,
        {
          method: "POST",
          body: { content, keep_in_human_handoff: keepInHumanHandoff },
        }
      );
    },
  },

  settings: {
    async getTenant(): Promise<TenantRead> {
      return apiRequest<TenantRead>("/dashboard/settings/tenant", {
        method: "GET",
      });
    },

    async updateTenant(payload: Partial<TenantRead>): Promise<TenantRead> {
      return apiRequest<TenantRead>("/dashboard/settings/tenant", {
        method: "PATCH",
        body: payload,
      });
    },

    async listAreas(): Promise<DiningAreaRead[]> {
      return apiRequest<DiningAreaRead[]>("/dashboard/settings/areas", {
        method: "GET",
      });
    },

    async listOperatingHours(): Promise<OperatingHoursRead[]> {
      return apiRequest<OperatingHoursRead[]>(
        "/dashboard/settings/operating-hours",
        {
          method: "GET",
        }
      );
    },

    async upsertOperatingHours(
      items: OperatingHoursUpsertItem[]
    ): Promise<OperatingHoursRead[]> {
      return apiRequest<OperatingHoursRead[]>(
        "/dashboard/settings/operating-hours",
        {
          method: "PUT",
          body: items,
        }
      );
    },

    async listTables(areaId?: string): Promise<RestaurantTableRead[]> {
      return apiRequest<RestaurantTableRead[]>("/dashboard/settings/tables", {
        method: "GET",
        params: areaId ? { area_id: areaId } : undefined,
      });
    },

    async updateTable(
      tableId: string,
      payload: Partial<RestaurantTableRead>
    ): Promise<RestaurantTableRead> {
      return apiRequest<RestaurantTableRead>(
        `/dashboard/settings/tables/${tableId}`,
        {
          method: "PATCH",
          body: payload,
        }
      );
    },
  },

  tables: {
    async getLiveStatus(params?: {
      target_datetime?: string;
      area_id?: string;
      lookahead_minutes?: number;
    }): Promise<TableLiveStatusResponse> {
      return apiRequest<TableLiveStatusResponse>(
        "/dashboard/tables/live-status",
        {
          method: "GET",
          params,
        }
      );
    },
  },

  analytics: {
    async getSummary(params?: {
      days?: number;
      avg_ticket_eur?: number;
    }): Promise<DashboardAnalyticsResponse> {
      return apiRequest<DashboardAnalyticsResponse>("/dashboard/analytics", {
        method: "GET",
        params,
      });
    },
  },

  clients: {
    async list(): Promise<ClientTenantSummaryDTO[]> {
      return apiRequest<ClientTenantSummaryDTO[]>("/dashboard/clients", {
        method: "GET",
      });
    },

    async create(
      payload: ClientOnboardingCreateRequest
    ): Promise<ClientTenantSummaryDTO> {
      return apiRequest<ClientTenantSummaryDTO>("/dashboard/clients", {
        method: "POST",
        body: payload,
      });
    },

    async update(
      tenantId: string,
      payload: ClientTenantUpdateRequest
    ): Promise<ClientTenantSummaryDTO> {
      return apiRequest<ClientTenantSummaryDTO>(
        `/dashboard/clients/${tenantId}`,
        {
          method: "PATCH",
          body: payload,
        }
      );
    },

    async remove(tenantId: string): Promise<void> {
      return apiRequest<void>(`/dashboard/clients/${tenantId}`, {
        method: "DELETE",
      });
    },

    async upsertUserCredentials(
      tenantId: string,
      payload: ClientUserUpsertRequest
    ): Promise<ClientUserItemDTO> {
      return apiRequest<ClientUserItemDTO>(
        `/dashboard/clients/${tenantId}/users`,
        {
          method: "POST",
          body: payload,
        }
      );
    },

    async getMyChannels(): Promise<MyChannelsConfigResponse> {
      return apiRequest<MyChannelsConfigResponse>(
        "/dashboard/clients/my-channels",
        {
          method: "GET",
        }
      );
    },

    async upsertMyChannel(
      payload: MetaChannelUpsertRequest
    ): Promise<MetaChannelReadDTO> {
      return apiRequest<MetaChannelReadDTO>(
        "/dashboard/clients/my-channels",
        {
          method: "POST",
          body: payload,
        }
      );
    },

    async upsertClientChannel(
      tenantId: string,
      payload: MetaChannelUpsertRequest
    ): Promise<MetaChannelReadDTO> {
      return apiRequest<MetaChannelReadDTO>(
        `/dashboard/clients/${tenantId}/channels`,
        {
          method: "POST",
          body: payload,
        }
      );
    },

    async deleteClientChannel(
      tenantId: string,
      channelId: string
    ): Promise<void> {
      return apiRequest<void>(
        `/dashboard/clients/${tenantId}/channels/${channelId}`,
        {
          method: "DELETE",
        }
      );
    },

    async inspectMetaToken(
      accessToken?: string | null
    ): Promise<MetaTokenInspectResponse> {
      return apiRequest<MetaTokenInspectResponse>(
        "/dashboard/clients/meta/inspect-token",
        {
          method: "POST",
          body: { access_token: accessToken || null },
        }
      );
    },

    async refreshMetaTokens(): Promise<MetaTokensRefreshResponse> {
      return apiRequest<MetaTokensRefreshResponse>(
        "/dashboard/clients/meta/refresh-tokens",
        {
          method: "POST",
        }
      );
    },

    async getMetaOAuthUrl(params: {
      redirect_uri: string;
      tenant_id?: string;
      provider?: "instagram" | "facebook";
    }): Promise<MetaOAuthUrlResponse> {
      return apiRequest<MetaOAuthUrlResponse>(
        "/dashboard/clients/meta/oauth-url",
        {
          method: "GET",
          params: {
            provider: "instagram",
            ...params,
          },
        }
      );
    },

    async exchangeMetaOAuthCode(
      payload: MetaOAuthExchangeRequest
    ): Promise<MetaOAuthExchangeResponse> {
      return apiRequest<MetaOAuthExchangeResponse>(
        "/dashboard/clients/meta/oauth-exchange",
        {
          method: "POST",
          body: payload,
          skipAuthRefresh: true,
        }
      );
    },

    async switchToClient(tenantId: string): Promise<AuthSessionResponse> {
      // The backend rotates the HttpOnly session cookies to the client tenant.
      return apiRequest<AuthSessionResponse>(
        `/dashboard/clients/${tenantId}/switch`,
        {
          method: "POST",
        }
      );
    },
  },
};
