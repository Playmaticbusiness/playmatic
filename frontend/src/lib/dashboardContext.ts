"use client";

import { createContext, useContext } from "react";
import type {
  AuthenticatedUserDTO,
  RealtimeConnectionStatus,
  TenantRead,
} from "@/types/api";

export interface DashboardContextValue {
  user: AuthenticatedUserDTO;
  tenant: TenantRead | null;
  realtimeStatus: RealtimeConnectionStatus;
  refreshTenant: () => Promise<void>;
}

export const DashboardContext = createContext<DashboardContextValue | null>(
  null
);

export function useDashboardContext(): DashboardContextValue {
  const ctx = useContext(DashboardContext);
  if (!ctx) {
    throw new Error(
      "useDashboardContext must be used within DashboardLayout."
    );
  }
  return ctx;
}
