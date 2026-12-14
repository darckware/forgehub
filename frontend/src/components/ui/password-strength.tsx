import { Check, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils";

export const PASSWORD_MIN_LENGTH = 12;

export interface PasswordRuleResult {
  key: "minLength" | "upper" | "lower" | "digit" | "symbol";
  passed: boolean;
}

export function evaluatePasswordRules(password: string): PasswordRuleResult[] {
  return [
    { key: "minLength", passed: password.length >= PASSWORD_MIN_LENGTH },
    { key: "upper", passed: /[A-Z]/.test(password) },
    { key: "lower", passed: /[a-z]/.test(password) },
    { key: "digit", passed: /\d/.test(password) },
    { key: "symbol", passed: /[^A-Za-z0-9]/.test(password) },
  ];
}

export function isPasswordPolicySatisfied(password: string): boolean {
  return evaluatePasswordRules(password).every((r) => r.passed);
}

interface PasswordStrengthProps {
  password: string;
  className?: string;
}

/** Darckware standard 3-tier password strength meter + live 5-rule checklist (CoreTI / IDENTITY_ACCESS_AND_SECURITY_STANDARD.md). */
export function PasswordStrength({ password, className }: PasswordStrengthProps) {
  const { t } = useTranslation("common");
  const rules = evaluatePasswordRules(password);
  const passedCount = rules.filter((r) => r.passed).length;

  const tier: "empty" | "weak" | "medium" | "strong" =
    password.length === 0
      ? "empty"
      : passedCount <= 2
        ? "weak"
        : passedCount <= 4
          ? "medium"
          : "strong";

  const barWidth =
    tier === "empty" ? "0%" : tier === "weak" ? "33%" : tier === "medium" ? "66%" : "100%";

  const barColor =
    tier === "weak"
      ? "bg-red-500"
      : tier === "medium"
        ? "bg-amber-500"
        : tier === "strong"
          ? "bg-emerald-500"
          : "bg-muted";

  const labelColor =
    tier === "weak"
      ? "text-red-500"
      : tier === "medium"
        ? "text-amber-500"
        : tier === "strong"
          ? "text-emerald-500"
          : "text-muted-foreground";

  return (
    <div className={cn("space-y-2", className)} aria-live="polite">
      <div className="flex items-center justify-between gap-2 text-xs">
        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted">
          <div
            className={cn("h-full rounded-full transition-all duration-200", barColor)}
            style={{ width: barWidth }}
          />
        </div>
        {tier !== "empty" && (
          <span className={cn("shrink-0 font-medium", labelColor)}>
            {t(`password.strength.${tier}`)}
          </span>
        )}
      </div>

      <ul className="grid grid-cols-1 gap-1 text-xs sm:grid-cols-2">
        {rules.map((rule) => (
          <li
            key={rule.key}
            className={cn(
              "flex items-center gap-1.5",
              rule.passed ? "text-emerald-600 dark:text-emerald-400" : "text-muted-foreground",
            )}
          >
            {rule.passed ? (
              <Check className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            ) : (
              <X className="h-3.5 w-3.5 shrink-0 opacity-60" aria-hidden="true" />
            )}
            <span>{t(`password.rule.${rule.key}`)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
