/**
 * Playmatic Multi-Tenant Dashboard API Type Definitions
 * Mirrors Pydantic v2 schemas from `backend/app/schemas/`
 */

export type UserRole = "OWNER" | "MANAGER" | "STAFF";

export type ChannelType = "WHATSAPP" | "INSTAGRAM";

export type ConversationStatus =
  | "BOT_ACTIVE"
  | "HUMAN_HANDOFF"
  | "RESOLVED"
  | "ARCHIVED";

export type MessageSenderType = "CUSTOMER" | "BOT" | "HUMAN_AGENT" | "SYSTEM";

export type MessageDeliveryStatus =
  | "RECEIVED"
  | "QUEUED"
  | "SENT"
  | "DELIVERED"
  | "READ"
  | "FAILED";

export type ReservationStatus =
  | "PENDING_CONFIRMATION"
  | "CONFIRMED"
  | "CANCELLED"
  | "COMPLETED"
  | "NO_SHOW";

export interface AuthenticatedUserDTO {
  id: string;
  tenant_id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
}

/**
 * Session response as seen by the browser. The BFF proxy strips the token
 * fields; the session itself lives in HttpOnly cookies.
 */
export interface AuthSessionResponse {
  token_type: string;
  expires_in: number;
  user: AuthenticatedUserDTO;
}

export interface LoginRequest {
  email: string;
  password: string;
  tenant_slug?: string;
}

export interface TenantRead {
  id: string;
  name: string;
  slug: string;
  timezone: string;
  contact_email: string | null;
  contact_phone: string | null;
  is_active: boolean;
  settings: Record<string, unknown>;
  system_prompt_override: string | null;
  created_at: string;
  updated_at: string;
}

export interface DiningAreaRead {
  id: string;
  tenant_id: string;
  name: string;
  description: string | null;
  max_capacity: number | null;
  is_active: boolean;
}

export interface OperatingHoursRead {
  id: string;
  tenant_id: string;
  day_of_week: number;
  shift_name: string;
  open_time: string;
  close_time: string;
  is_closed: boolean;
}

export interface OperatingHoursUpsertItem {
  day_of_week: number;
  shift_name: string;
  open_time: string;
  close_time: string;
  is_closed: boolean;
}

export interface RestaurantTableRead {
  id: string;
  tenant_id: string;
  area_id: string;
  table_number: string;
  capacity_min: number;
  capacity_max: number;
  is_combinable: boolean;
  is_active: boolean;
}

export type TableOccupancyState =
  | "VACANT"
  | "RESERVED"
  | "OCCUPIED"
  | "INACTIVE";

export interface TableLiveStatusItem {
  id: string;
  tenant_id: string;
  area_id: string;
  area_name: string;
  table_number: string;
  capacity_min: number;
  capacity_max: number;
  is_combinable: boolean;
  is_active: boolean;
  occupancy_state: TableOccupancyState;
  active_reservation: ReservationRead | null;
  next_reservation: ReservationRead | null;
  remaining_minutes: number | null;
  minutes_until_reservation: number | null;
  estimated_release_time: string | null;
}

export interface FloorPlanSummaryStats {
  total_tables: number;
  active_tables: number;
  vacant_tables: number;
  reserved_tables: number;
  occupied_tables: number;
  inactive_tables: number;
  total_capacity_pax: number;
  occupied_or_reserved_pax: number;
  seated_pax: number;
  occupancy_percentage: number;
}

export interface TableLiveStatusResponse {
  evaluated_at_utc: string;
  evaluated_at_local_iso: string;
  timezone: string;
  shift_name: string | null;
  is_within_operating_hours: boolean;
  summary: FloorPlanSummaryStats;
  areas: DiningAreaRead[];
  tables: TableLiveStatusItem[];
}

export interface ReservationRead {
  id: string;
  reservation_code?: string;
  management_url?: string;
  tenant_id: string;
  conversation_id: string | null;
  table_id: string | null;
  table_number: string | null;
  area_name: string | null;
  customer_name: string;
  customer_phone: string;
  customer_email: string | null;
  party_size: number;
  reservation_time: string;
  duration_minutes: number;
  status: ReservationStatus;
  special_requests: string | null;
  created_at: string;
}

export interface PaginatedReservationsResponse {
  total: number;
  limit: number;
  offset: number;
  target_date: string | null;
  items: ReservationRead[];
}

export interface DashboardReservationCreateRequest {
  customer_name: string;
  customer_phone: string;
  customer_email?: string | null;
  party_size: number;
  reservation_time: string;
  duration_minutes?: number | null;
  area_id?: string | null;
  table_id?: string | null;
  special_requests?: string | null;
}

export interface DashboardReservationUpdateRequest {
  status?: ReservationStatus;
  table_id?: string | null;
  party_size?: number;
  special_requests?: string | null;
}

export interface ConversationRead {
  id: string;
  tenant_id: string;
  channel_credential_id: string | null;
  channel_type: ChannelType;
  external_user_id: string;
  external_user_name: string | null;
  status: ConversationStatus;
  last_message_at: string;
  context_state: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface PaginatedConversationsResponse {
  total: number;
  limit: number;
  offset: number;
  items: ConversationRead[];
}

export interface MessageRead {
  id: string;
  tenant_id: string;
  conversation_id: string;
  external_message_id: string | null;
  channel_type: ChannelType;
  sender_type: MessageSenderType;
  message_type: string;
  content: string;
  delivery_status: MessageDeliveryStatus;
  sent_at: string;
  created_at: string;
}

export interface PaginatedMessagesResponse {
  conversation_id: string;
  total: number;
  limit: number;
  offset: number;
  items: MessageRead[];
}

export interface PlaymaticErrorPayload {
  error?: {
    code?: string;
    message?: string;
    details?: Record<string, unknown>;
  };
  detail?: unknown;
}

export type RealtimeEventType =
  | "MESSAGE_RECEIVED"
  | "MESSAGE_SENT"
  | "CONVERSATION_STATUS_CHANGED"
  | "STATUS_CHANGED"
  | "RESERVATION_CREATED"
  | "RESERVATION_STATUS_UPDATED";

export type RealtimeConnectionStatus =
  | "CONNECTING"
  | "CONNECTED"
  | "RECONNECTING"
  | "DISCONNECTED";

export interface MessageEventData {
  message: MessageRead;
  conversation: ConversationRead;
}

export interface ConversationStatusChangedEventData {
  conversation: ConversationRead;
  reason?: string | null;
}

export interface ReservationEventData {
  reservation: ReservationRead;
}

export interface RealtimeEventEnvelope<T = Record<string, unknown>> {
  event_id: string;
  event_type: RealtimeEventType;
  tenant_id: string;
  timestamp: string;
  data: T;
}

export interface TimeSlotBookingBreakdown {
  slot_key: string;
  slot_label: string;
  reservations_count: number;
  pax_count: number;
  percentage: number;
  is_after_hours_typical: boolean;
}

export interface AfterHoursMetricsDTO {
  after_hours_reservations_count: number;
  after_hours_pax: number;
  in_hours_bot_reservations_count: number;
  in_hours_bot_pax: number;
  after_hours_percentage: number;
  estimated_after_hours_revenue_eur: number;
  time_slot_breakdown: TimeSlotBookingBreakdown[];
}

export interface BotImpactMetricsDTO {
  total_bot_reservations: number;
  total_bot_pax: number;
  seated_bot_pax: number;
  upcoming_confirmed_bot_pax: number;
  manual_reception_reservations: number;
  manual_reception_pax: number;
  total_restaurant_reservations: number;
  total_restaurant_pax: number;
  bot_share_percentage: number;
  avg_party_size_bot: number;
  avg_party_size_manual: number;
  estimated_bot_revenue_eur: number;
}

export interface ChannelActivityItemDTO {
  channel_type: string;
  conversations_count: number;
  customer_messages_count: number;
  bot_replies_count: number;
  reservations_count: number;
  pax_count: number;
  share_percentage: number;
}

export interface ResponseTimeMetricsDTO {
  avg_response_seconds: number;
  median_response_seconds: number;
  p95_response_seconds: number;
  under_5s_percentage: number;
  total_bot_replies: number;
  total_customer_messages: number;
  total_conversations: number;
  autonomous_resolution_rate: number;
  handoff_conversations_count: number;
  booking_conversion_rate: number;
  channel_breakdown: ChannelActivityItemDTO[];
}

export interface ShiftOccupancyItemDTO {
  shift_key: string;
  shift_name: string;
  time_range_label: string;
  reservations_count: number;
  total_pax: number;
  bot_pax: number;
  active_days_count: number;
  avg_daily_pax: number;
  peak_shift_pax: number;
  shift_capacity: number;
  avg_occupancy_percentage: number;
  peak_occupancy_percentage: number;
  share_of_total_pax_percentage: number;
}

export interface AreaOccupancyItemDTO {
  area_id: string;
  area_name: string;
  tables_count: number;
  area_capacity: number;
  reservations_count: number;
  total_pax: number;
  avg_occupancy_percentage: number;
  peak_occupancy_percentage: number;
  share_of_total_pax_percentage: number;
}

export interface RecurringCustomerItemDTO {
  customer_key: string;
  customer_name: string;
  customer_contact: string;
  visits_count: number;
  total_pax: number;
  avg_party_size: number;
  bot_visits_count: number;
  last_reservation_at: string;
  preferred_shift: string;
  preferred_area: string;
}

export interface CustomerRecurrenceMetricsDTO {
  unique_customers_count: number;
  recurring_customers_count: number;
  one_time_customers_count: number;
  recurrence_rate_percentage: number;
  recurring_pax_share_percentage: number;
  avg_visits_per_customer: number;
  no_show_count: number;
  no_show_rate_percentage: number;
  cancelled_count: number;
  cancellation_rate_percentage: number;
  attendance_fulfillment_rate: number;
  top_recurring_customers: RecurringCustomerItemDTO[];
}

export interface UnmetDemandMetricsDTO {
  unconverted_booking_intents_count: number;
  large_group_escalations_count: number;
  estimated_unmet_pax: number;
  estimated_unmet_revenue_eur: number;
}

export interface ConsultedTopicItemDTO {
  topic_label: string;
  category: string;
  mentions_count: number;
  share_percentage: number;
}

export interface DashboardAnalyticsResponse {
  tenant_id: string;
  tenant_name: string;
  timezone: string;
  period_days: number | null;
  avg_ticket_eur: number;
  total_venue_capacity: number;
  generated_at: string;
  after_hours_metrics: AfterHoursMetricsDTO;
  bot_impact_metrics: BotImpactMetricsDTO;
  response_time_metrics: ResponseTimeMetricsDTO;
  shift_occupancy_metrics: ShiftOccupancyItemDTO[];
  area_occupancy_metrics: AreaOccupancyItemDTO[];
  customer_recurrence_metrics: CustomerRecurrenceMetricsDTO;
  unmet_demand_metrics: UnmetDemandMetricsDTO;
  top_consulted_topics: ConsultedTopicItemDTO[];
}

export interface ClientUserItemDTO {
  id: string;
  tenant_id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface MetaChannelReadDTO {
  id: string;
  tenant_id: string;
  channel_type: ChannelType;
  external_account_id: string;
  phone_number_id: string | null;
  display_identifier: string | null;
  masked_access_token: string;
  uses_master_token?: boolean;
  verify_token: string | null;
  has_custom_app_secret: boolean;
  is_active: boolean;
  updated_at: string;
}

export interface ClientTenantSummaryDTO {
  id: string;
  name: string;
  slug: string;
  timezone: string;
  contact_email: string | null;
  contact_phone: string | null;
  is_active: boolean;
  max_concurrent_party_size: number;
  bot_globally_enabled: boolean;
  created_at: string;
  users: ClientUserItemDTO[];
  channels: MetaChannelReadDTO[];
  reservations_count: number;
  conversations_count: number;
  tables_count: number;
}

export interface ClientOnboardingCreateRequest {
  restaurant_name: string;
  slug?: string | null;
  timezone?: string;
  contact_email?: string | null;
  contact_phone?: string | null;
  max_concurrent_party_size?: number;
  seed_default_schedule_and_tables?: boolean;
  owner_full_name: string;
  owner_email: string;
  owner_password: string;
  meta_channel_type?: ChannelType | null;
  meta_display_identifier?: string | null;
  meta_external_account_id?: string | null;
  meta_phone_number_id?: string | null;
  meta_access_token?: string | null;
  meta_verify_token?: string | null;
  meta_app_secret?: string | null;
}

export interface ClientTenantUpdateRequest {
  name?: string;
  contact_email?: string | null;
  contact_phone?: string | null;
  timezone?: string;
  is_active?: boolean;
  max_concurrent_party_size?: number;
  bot_globally_enabled?: boolean;
}

export interface ClientUserUpsertRequest {
  user_id?: string | null;
  full_name: string;
  email: string;
  password: string;
  role?: UserRole;
  is_active?: boolean;
}

export interface MetaChannelUpsertRequest {
  channel_type: ChannelType;
  display_identifier: string;
  external_account_id: string;
  phone_number_id?: string | null;
  access_token?: string | null;
  verify_token?: string | null;
  app_secret?: string | null;
  is_active?: boolean;
}

export interface MyChannelsConfigResponse {
  tenant_id: string;
  tenant_name: string;
  webhook_callback_path: string;
  master_verify_token: string;
  channels: MetaChannelReadDTO[];
}

export interface DiscoveredMetaAssetDTO {
  page_id: string;
  page_name: string;
  page_access_token: string;
  instagram_business_account_id: string | null;
  instagram_username: string | null;
  instagram_name: string | null;
}

export interface MetaTokenInspectResponse {
  valid: boolean;
  uses_master_token?: boolean;
  assets: DiscoveredMetaAssetDTO[];
  message: string;
}

export interface MetaTokensRefreshResponse {
  total_channels: number;
  master_managed_channels: number;
  refreshed_custom_channels: number;
  message: string;
}

export interface MetaOAuthUrlResponse {
  authorization_url: string;
  state: string;
  tenant_id: string;
  tenant_name: string;
  app_id: string;
}

export interface MetaOAuthExchangeRequest {
  state: string;
  code?: string | null;
  access_token?: string | null;
  redirect_uri?: string | null;
  selected_page_id?: string | null;
}

export interface MetaOAuthExchangeResponse {
  linked: boolean;
  tenant_id: string;
  tenant_name: string;
  linked_channel: MetaChannelReadDTO | null;
  assets: DiscoveredMetaAssetDTO[];
  exchanged_token?: string | null;
  message: string;
}
