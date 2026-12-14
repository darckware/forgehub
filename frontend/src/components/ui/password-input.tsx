import * as React from "react";
import { Eye, EyeOff } from "lucide-react";
import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils";
import { Input } from "./input";

export interface PasswordInputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "type"> {
  /** Controlled visibility override (optional). */
  visible?: boolean;
  onVisibilityChange?: (visible: boolean) => void;
  /** Optional leading icon element. */
  leadingIcon?: React.ReactNode;
}

export const PasswordInput = React.forwardRef<HTMLInputElement, PasswordInputProps>(
  ({ className, visible, onVisibilityChange, leadingIcon, ...props }, ref) => {
    const { t } = useTranslation("common");
    const [internalVisible, setInternalVisible] = React.useState(false);
    const isVisible = visible ?? internalVisible;

    const toggle = () => {
      const next = !isVisible;
      if (onVisibilityChange) onVisibilityChange(next);
      else setInternalVisible(next);
    };

    return (
      <div className="relative">
        {leadingIcon && (
          <span
            aria-hidden="true"
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground"
          >
            {leadingIcon}
          </span>
        )}
        <Input
          ref={ref}
          type={isVisible ? "text" : "password"}
          className={cn("pr-9", leadingIcon && "pl-9", className)}
          {...props}
        />
        <button
          type="button"
          tabIndex={-1}
          onClick={toggle}
          aria-label={isVisible ? t("password.hide") : t("password.show")}
          className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground transition-colors hover:text-foreground"
        >
          {isVisible ? <EyeOff className="h-4 w-4" aria-hidden="true" /> : <Eye className="h-4 w-4" aria-hidden="true" />}
        </button>
      </div>
    );
  },
);
PasswordInput.displayName = "PasswordInput";
