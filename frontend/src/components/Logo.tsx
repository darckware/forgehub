import { cn } from "@/lib/utils";

export function LogoMark({ className }: { className?: string }) {
  return <img src="/favicon.svg?v=brand-v2" className={className} alt="" aria-hidden="true" />;
}

export function SidebarLogo() {
  return (
    <div className="flex min-w-0 items-center gap-1.5">
      <LogoMark className="h-8 w-8 shrink-0" />
      <div className="min-w-0 leading-none">
        <span className="block whitespace-nowrap text-[22px] font-bold leading-none tracking-[-0.045em]">
          Forge<span className="text-[#7c3aed] dark:text-[#a855f7]">Hub</span>
        </span>
        <span className="mt-1 block whitespace-nowrap text-[7.5px] font-semibold leading-none tracking-[0.02em] text-muted-foreground">
          AI SOFTWARE ORCHESTRATION
        </span>
      </div>
    </div>
  );
}

export function LoginLogo() {
  return (
    <div className="flex min-w-0 items-center gap-3.5">
      <LogoMark className="h-14 w-14 shrink-0" />
      <div className="flex min-w-0 flex-col items-start justify-center text-left leading-none">
        <span className="block whitespace-nowrap text-[28px] font-bold leading-none tracking-[-0.03em] text-foreground sm:text-[34px]">
          Forge<span className="text-[#7c3aed] dark:text-[#a855f7]">Hub</span>
        </span>
        <span className="mt-1.5 block whitespace-nowrap text-[9.5px] font-semibold uppercase leading-none tracking-[0.12em] text-muted-foreground sm:text-[11px] sm:tracking-[0.16em]">
          AI SOFTWARE ORCHESTRATION
        </span>
      </div>
    </div>
  );
}

export function Logo({ className }: { className?: string }) {
  return (
    <div className={cn("min-w-0 w-36 max-w-full", className)}>
      <img src="/brand/forgehub-wordmark-light.svg?v=brand-v2" alt="ForgeHub" className="block h-auto w-full dark:hidden" />
      <img src="/brand/forgehub-wordmark-dark.svg?v=brand-v2" alt="ForgeHub" className="hidden h-auto w-full dark:block" />
    </div>
  );
}
