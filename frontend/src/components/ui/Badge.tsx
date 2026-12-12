import React from "react";
import type { ReservationStatus } from "@/types/api";

export type BadgeVariant =
  | "default"
  | "success"
  | "warning"
  | "danger"
  | "info"
  | "purple";

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant;
  dot?: boolean;
}

const BADGE_VARIANTS: Record<BadgeVariant, string> = {
  default: "bg-white/6 text-zinc-300 border-white/12",
  success: "bg-emerald-500/12 text-emerald-300 border-emerald-500/30",
  warning: "bg-amber-500/12 text-amber-300 border-amber-500/30",
  danger: "bg-rose-500/12 text-rose-300 border-rose-500/30",
  info: "bg-[#00f2fe]/12 text-[#00f2fe] border-[#00f2fe]/30",
  purple: "bg-[#8b5cf6]/15 text-purple-300 border-[#8b5cf6]/35",
};

const DOT_COLORS: Record<BadgeVariant, string> = {
  default: "bg-zinc-400",
  success: "bg-emerald-400",
  warning: "bg-amber-400",
  danger: "bg-rose-400",
  info: "bg-[#00f2fe]",
  purple: "bg-[#8b5cf6]",
};

export function Badge({
  variant = "default",
  dot = false,
  className = "",
  children,
  ...props
}: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold tracking-wide ${BADGE_VARIANTS[variant]} ${className}`}
      {...props}
    >
      {dot && (
        <span
          className={`h-1.5 w-1.5 rounded-full ${DOT_COLORS[variant]}`}
          aria-hidden="true"
        />
      )}
      {children}
    </span>
  );
}

export function getReservationStatusBadgeMeta(status: ReservationStatus): {
  label: string;
  variant: BadgeVariant;
} {
  switch (status) {
    case "CONFIRMED":
      return { label: "Confirmada", variant: "success" };
    case "PENDING_CONFIRMATION":
      return { label: "Pendiente", variant: "warning" };
    case "COMPLETED":
      return { label: "En Mesa / Completada", variant: "info" };
    case "CANCELLED":
      return { label: "Cancelada", variant: "default" };
    case "NO_SHOW":
      return { label: "No Show", variant: "danger" };
  }
}
