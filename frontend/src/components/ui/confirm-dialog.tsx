import * as React from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, Loader2, Trash2, Wrench, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import { Input } from "./input";
import { Label } from "./label";

interface ConfirmDialogProps {
  open: boolean;
  placement?: "center" | "right";
  title?: string;
  description?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  closeLabel?: string;
  /** Read-only details use one dismissal action and no confirmation. */
  readOnly?: boolean;
  variant?: "destructive" | "default";
  icon?: "trash" | "warning" | "wrench";
  loading?: boolean;
  confirmDisabled?: boolean;
  dismissDisabled?: boolean;
  /** When set, operator must type this exact text to enable the confirm button. */
  expectedText?: string;
  /** When set, displays a justification textarea for audited admin actions. */
  reasonLabel?: string;
  reasonPlaceholder?: string;
  reasonRequired?: boolean;
  error?: string | null;
  children?: React.ReactNode;
  onConfirm: (reason?: string) => void;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  placement = "center",
  title,
  description,
  confirmLabel,
  cancelLabel,
  closeLabel,
  readOnly = false,
  variant = "destructive",
  icon,
  loading = false,
  confirmDisabled = false,
  dismissDisabled = false,
  expectedText,
  reasonLabel,
  reasonPlaceholder,
  reasonRequired = false,
  error,
  children,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const { t } = useTranslation("common");
  const dialogRef = React.useRef<HTMLDivElement>(null);
  const cancelRef = React.useRef<HTMLButtonElement>(null);
  const openerRef = React.useRef<HTMLElement | null>(null);
  const titleId = React.useId();
  const descriptionId = React.useId();
  const expectedInputId = React.useId();
  const reasonInputId = React.useId();
  const [typed, setTyped] = React.useState("");
  const [reason, setReason] = React.useState("");

  React.useEffect(() => {
    setTyped("");
    setReason("");
  }, [open, expectedText, reasonLabel]);

  const expectedMismatch = Boolean(expectedText) && typed !== expectedText;
  const reasonMissing = Boolean(reasonLabel) && reasonRequired && reason.trim().length === 0;

  title ??= t("confirmDialog.defaultTitle");
  confirmLabel ??= t("confirmDialog.defaultConfirm");
  cancelLabel ??= t("cancel");
  icon ??= variant === "destructive" ? "trash" : "warning";

  React.useEffect(() => {
    if (!open) return;
    openerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const dialogElement = dialogRef.current;
    const backgroundElements = Array.from(document.body.children).filter(
      (element) => element !== dialogElement,
    );
    const inertState = backgroundElements.map((element) => ({
      element,
      wasInert: element.hasAttribute("inert"),
    }));
    const previousOverflow = document.body.style.overflow;

    backgroundElements.forEach((element) => element.setAttribute("inert", ""));
    document.body.style.overflow = "hidden";
    cancelRef.current?.focus();

    return () => {
      inertState.forEach(({ element, wasInert }) => {
        if (!wasInert) element.removeAttribute("inert");
      });
      document.body.style.overflow = previousOverflow;
      openerRef.current?.focus();
    };
  }, [open]);

  if (!open) return null;

  const dismiss = () => {
    if (!dismissDisabled) onCancel();
  };

  const onKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      dismiss();
      return;
    }
    if (event.key !== "Tab") return;

    const controls = Array.from(
      event.currentTarget.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])',
      ),
    );
    if (controls.length === 0) return;
    const first = controls[0];
    const last = controls[controls.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  return createPortal(
    <div
      ref={dialogRef}
      className={cn("fixed inset-0 z-50 flex", placement === "right" ? "items-stretch justify-end" : "items-center justify-center p-4")}
      data-placement={placement}
      aria-modal="true"
      role="dialog"
      aria-labelledby={titleId}
      aria-describedby={description ? descriptionId : undefined}
      aria-busy={loading || undefined}
      onKeyDown={onKeyDown}
    >
      <div
        className="absolute inset-0 bg-black/60 backdrop-blur-sm"
        aria-hidden="true"
        onMouseDown={dismiss}
      />

      <div
        className={cn(
          "relative z-10 w-full max-w-lg border border-border bg-card shadow-2xl",
          placement === "right" ? "flex h-dvh max-h-dvh flex-col overflow-hidden" : "max-h-[calc(100dvh-2rem)] overflow-y-auto rounded-xl",
          "motion-safe:animate-in motion-safe:fade-in-0 motion-safe:duration-150",
          placement === "center" && "motion-safe:zoom-in-95",
        )}
      >
        <div className={cn("h-1 w-full shrink-0 rounded-t-xl", variant === "destructive" ? "bg-destructive/80" : "bg-amber-500/80")} />

        <div className={cn("p-6", placement === "right" && "flex min-h-0 flex-1 flex-col")}>
          <div className="flex shrink-0 items-start gap-4">
            <div className={cn(
              "flex h-10 w-10 shrink-0 items-center justify-center rounded-full",
              variant === "destructive" ? "bg-destructive/10" : "bg-amber-500/10",
            )}>
              {icon === "trash" ? (
                <Trash2 className="h-5 w-5 text-destructive" aria-hidden="true" />
              ) : icon === "wrench" ? (
                <Wrench className="h-5 w-5 text-amber-500" aria-hidden="true" />
              ) : (
                <AlertTriangle className="h-5 w-5 text-amber-500" aria-hidden="true" />
              )}
            </div>
            <div className="min-w-0 flex-1">
              <h2 id={titleId} className="text-base font-semibold leading-tight">
                {title}
              </h2>
              {description && (
                <p id={descriptionId} className="mt-1.5 text-sm leading-relaxed text-muted-foreground">
                  {description}
                </p>
              )}
            </div>
            {closeLabel && (!readOnly || placement === "right") && (
              <Button
                ref={readOnly && placement === "right" ? cancelRef : undefined}
                type="button"
                size="icon"
                variant="ghost"
                className="h-8 w-8 shrink-0 cursor-pointer"
                aria-label={closeLabel}
                onClick={dismiss}
                disabled={dismissDisabled}
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </Button>
            )}
          </div>

          {children && <div className={cn("mt-4", placement === "right" && "min-h-0 flex-1 overflow-y-auto pr-1")}>{children}</div>}

          {expectedText && (
            <div className="mt-4 space-y-1.5">
              <Label htmlFor={expectedInputId} className="text-xs text-muted-foreground">
                {t("confirmDialog.typeToConfirm", { text: expectedText })}
              </Label>
              <Input
                id={expectedInputId}
                value={typed}
                onChange={(e) => setTyped(e.target.value)}
                placeholder={expectedText}
                autoComplete="off"
                className="font-mono text-sm"
              />
            </div>
          )}

          {reasonLabel && (
            <div className="mt-4 space-y-1.5">
              <Label htmlFor={reasonInputId} className="text-xs text-muted-foreground">
                {reasonLabel}
                {reasonRequired ? " *" : ""}
              </Label>
              <textarea
                id={reasonInputId}
                rows={3}
                maxLength={500}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder={reasonPlaceholder}
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
            </div>
          )}

          {error && (
            <p role="alert" className="mt-4 whitespace-pre-line break-words rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
              {error}
            </p>
          )}

          {!(readOnly && placement === "right" && closeLabel) && <div className="mt-6 flex shrink-0 justify-end gap-3">
            <Button
              ref={cancelRef}
              type="button"
              variant="outline"
              onClick={dismiss}
              disabled={dismissDisabled}
              className="min-w-[88px] cursor-pointer"
            >
              {cancelLabel}
            </Button>
            {!readOnly && <Button
              type="button"
              variant={variant}
              onClick={() => onConfirm(reasonLabel ? reason.trim() : undefined)}
              disabled={loading || confirmDisabled || expectedMismatch || reasonMissing}
              aria-busy={loading}
              className="min-w-[88px] cursor-pointer"
            >
              {loading && <Loader2 className="mr-1.5 h-3.5 w-3.5 motion-safe:animate-spin" aria-hidden="true" />}
              {confirmLabel}
            </Button>}
          </div>}
        </div>
      </div>
    </div>,
    document.body,
  );
}
