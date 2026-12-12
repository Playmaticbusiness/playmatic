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
  TenantRead,
  TokenResponse,
} from "@/types/api";

const RAW_CONFIGURED_API_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1"
).replace(/\/$/, "");

export function getBaseApiUrl(): string {
  if (typeof window !== "undefined") {
    const host = window.location.hostname;
    const isRemoteHost = host !== "localhost" && host !== "127.0.0.1";
    const pointsToLocalBackend =
      RAW_CONFIGURED_API_URL.includes("localhost:") ||
      RAW_CONFIGURED_API_URL.includes("127.0.0.1:");
    if (isRemoteHost && pointsToLocalBackend) {
      return `${window.location.origin}/api/v1`;
    }
  }
  return RAW_CONFIGURED_API_URL;
}

export const BASE_API_URL = RAW_CONFIGURED_API_URL;

const ACCESS_TOKEN_STORAGE_KEY = "playmatic_access_token";
const REFRESH_TOKEN_STORAGE_KEY = "playmatic_refresh_token";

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

let inMemoryAccessToken: string | null = null;
let inMemoryRefreshToken: string | null = null;
let activeRefreshPromise: Promise<string | null> | null = null;

export const tokenStorage = {
  getAccessToken(): string | null {
    if (inMemoryAccessToken) return inMemoryAccessToken;
    if (typeof window !== "undefined") {
      return window.localStorage.getItem(ACCESS_TOKEN_STORAGE_KEY);
    }
    return null;
  },

  getRefreshToken(): string | null {
    if (inMemoryRefreshToken) return inMemoryRefreshToken;
    if (typeof window !== "undefined") {
      return window.localStorage.getItem(REFRESH_TOKEN_STORAGE_KEY);
    }
    return null;
  },

  setTokens(accessToken: string, refreshToken: string): void {
    inMemoryAccessToken = accessToken;
    inMemoryRefreshToken = refreshToken;
    if (typeof window !== "undefined") {
      window.localStorage.setItem(ACCESS_TOKEN_STORAGE_KEY, accessToken);
      window.localStorage.setItem(REFRESH_TOKEN_STORAGE_KEY, refreshToken);
      const secureFlag =
        window.location.protocol === "https:" ? "; Secure" : "";
      document.cookie = `${ACCESS_TOKEN_STORAGE_KEY}=${encodeURIComponent(
        accessToken
      )}; Path=/; Max-Age=3600; SameSite=Lax${secureFlag}`;
    }
  },

  clearTokens(): void {
    inMemoryAccessToken = null;
    inMemoryRefreshToken = null;
    if (typeof window !== "undefined") {
      window.localStorage.removeItem(ACCESS_TOKEN_STORAGE_KEY);
      window.localStorage.removeItem(REFRESH_TOKEN_STORAGE_KEY);
      document.cookie = `${ACCESS_TOKEN_STORAGE_KEY}=; Path=/; Max-Age=0; SameSite=Lax`;
    }
  },
};

/**
 * Attempt to refresh the JWT session using `/auth/refresh` (via HttpOnly cookie or stored refresh_token).
 * Deduplicates concurrent 401 refresh calls using a shared promise.
 */
export async function tryRefreshAccessToken(): Promise<string | null> {
  if (activeRefreshPromise) {
    return activeRefreshPromise;
  }

  activeRefreshPromise = (async () => {
    try {
      const storedRefresh = tokenStorage.getRefreshToken();
      const response = await fetch(`${getBaseApiUrl()}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify(
          storedRefresh ? { refresh_token: storedRefresh } : {}
        ),
      });

      if (!response.ok) {
        tokenStorage.clearTokens();
        return null;
      }

      const data = (await response.json()) as TokenResponse;
      tokenStorage.setTokens(data.access_token, data.refresh_token);
      return data.access_token;
    } catch {
      tokenStorage.clearTokens();
      return null;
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
 * - Automatic `credentials: 'include'` for HttpOnly cookies + `Authorization: Bearer <token>` header fallback
 * - Transparent 401 token refresh and retry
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

  const buildHeaders = (tokenOverride?: string | null): HeadersInit => {
    const reqHeaders: Record<string, string> = {
      Accept: "application/json",
      ...(headers as Record<string, string>),
    };
    if (body !== undefined) {
      reqHeaders["Content-Type"] = "application/json";
    }
    const token =
      tokenOverride !== undefined
        ? tokenOverride
        : tokenStorage.getAccessToken();
    if (token) {
      reqHeaders["Authorization"] = `Bearer ${token}`;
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
    const newAccessToken = await tryRefreshAccessToken();
    if (newAccessToken) {
      response = await fetch(url.toString(), {
        ...restInit,
        credentials: "include",
        headers: buildHeaders(newAccessToken),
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
    async login(credentials: LoginRequest): Promise<TokenResponse> {
      const data = await apiRequest<TokenResponse>("/auth/login", {
        method: "POST",
        body: credentials,
        skipAuthRefresh: true,
      });
      tokenStorage.setTokens(data.access_token, data.refresh_token);
      return data;
    },

    async logout(): Promise<void> {
      try {
        await apiRequest<void>("/auth/logout", {
          method: "POST",
          skipAuthRefresh: true,
        });
      } finally {
        tokenStorage.clearTokens();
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

    async switchToClient(tenantId: string): Promise<TokenResponse> {
      const data = await apiRequest<TokenResponse>(
        `/dashboard/clients/${tenantId}/switch`,
        {
          method: "POST",
        }
      );
      tokenStorage.setTokens(data.access_token, data.refresh_token);
      return data;
    },
  },
};
