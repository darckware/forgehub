import { cn } from "@/lib/utils";

export function LogoMark({ className }: { className?: string }) {
  return <img src="/favicon.svg?v=brand-v2" className={className} alt="" aria-hidden="true" />;
}

interface LogoProps {
  className?: string;
  iconOnly?: boolean;
}

export function Logo({ className, iconOnly = false }: LogoProps) {
  if (iconOnly) {
    return <span aria-label="ForgeHub" role="img" className={cn("flex shrink-0 items-center", className)}>
      <LogoMark className="h-10 w-10" />
    </span>;
  }
  return (
    <div className={cn("min-w-0 w-36 max-w-full", className)}>
      <img src="/brand/forgehub-wordmark-light.svg?v=brand-v2" alt="ForgeHub" className="block h-auto w-full dark:hidden" />
      <img src="/brand/forgehub-wordmark-dark.svg?v=brand-v2" alt="ForgeHub" className="hidden h-auto w-full dark:block" />
    </div>
  );
}
