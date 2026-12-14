import * as React from "react";
import { cn } from "@/lib/utils";

export type StatusBadgeTone = "success" | "warning" | "destructive" | "info" | "primary" | "muted";

const TONE_STYLES: Record<StatusBadgeTone, { badge: string; dot: string }> = {
  success: {
    badge: "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
    dot: "bg-emerald-500",
  },
  warning: {
    badge: "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300",
    dot: "bg-amber-500",
  },
  destructive: {
    badge: "border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-300",
    dot: "bg-red-500",
  },
  info: {
    badge: "border-sky-500/30 bg-sky-500/10 text-sky-700 dark:text-sky-300",
    dot: "bg-sky-500",
  },
  primary: {
    badge: "border-violet-500/30 bg-violet-500/10 text-violet-700 dark:text-violet-300",
    dot: "bg-violet-500",
  },
  muted: {
    badge: "border-border bg-muted/60 text-muted-foreground",
    dot: "bg-muted-foreground/60",
  },
};

export interface StatusBadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  tone?: StatusBadgeTone;
  children: React.ReactNode;
}

/** Accessible Darckware status pill combining colored dot + explicit text (never color-only). */
export function StatusBadge({ tone = "muted", className, children, ...props }: StatusBadgeProps) {
  const styles = TONE_STYLES[tone];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-medium",
        styles.badge,
        className,
      )}
      {...props}
    >
      <span className={cn("h-1.5 w-1.5 shrink-0 rounded-full", styles.dot)} aria-hidden="true" />
      <span>{children}</span>
    </span>
  );
}
