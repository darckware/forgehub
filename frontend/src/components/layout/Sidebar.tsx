import React, { useEffect, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { motion } from "framer-motion";
import {
  ChevronDown,
  ChevronRight,
  Search,
  PanelLeftClose,
  PanelLeftOpen,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { UserSettingsMenu } from "@/components/layout/UserSettingsMenu";
import { NotificationBell } from "@/components/layout/NotificationBell";
import { CommandPalette } from "@/components/layout/CommandPalette";
import { NAV_SECTIONS, isNavEntryVisible, type NavGroupEntry, type NavLinkEntry } from "@/components/layout/navSections";
import { LogoMark, SidebarLogo } from "@/components/Logo";
import { Button } from "@/components/ui/button";
import { PwaInstallButton } from "@/components/PwaInstallButton";
import { useAuthStore } from "@/store/authStore";
import { usePermission } from "@/hooks/usePermission";
import { computeInboxTotalCount, useDemands } from "@/hooks/useDemands";
import { useSecurityOverview } from "@/hooks/useSecurityCves";

const COLLAPSE_STORAGE_KEY = "forgehub-sidebar-collapsed";
const GROUP_COLLAPSE_STORAGE_KEY = "forgehub-sidebar-group-collapsed";

function navLinkClasses(isActive: boolean, collapsed: boolean) {
  return cn(
    "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors",
    collapsed && "justify-center px-2",
    isActive
      ? "bg-accent text-accent-foreground"
      : "text-muted-foreground hover:bg-accent hover:text-accent-foreground"
  );
}

function PermissionGate({ module, children }: { module?: string; children: React.ReactNode }) {
  const perm = usePermission(module ?? "__always__");
  if (module && !perm.can_view) return null;
  return <>{children}</>;
}

/** Hamburger (≡) morphing into an X -- `open` is the sidebar/menu's own
 * open state, not the icon's: three lines mean "click to open", the X
 * means "click to close" (standard convention). */
function AnimatedMenuIcon({ open }: { open: boolean }) {
  return (
    <div className="relative h-4 w-4">
      <motion.span
        className="absolute inset-x-0 h-0.5 rounded-full bg-current"
        animate={open ? { top: "7px", rotate: 45 } : { top: "3px", rotate: 0 }}
        transition={{ duration: 0.2, ease: "easeInOut" }}
      />
      <motion.span
        className="absolute inset-x-0 top-[7px] h-0.5 rounded-full bg-current"
        animate={open ? { opacity: 0 } : { opacity: 1 }}
        transition={{ duration: 0.15 }}
      />
      <motion.span
        className="absolute inset-x-0 h-0.5 rounded-full bg-current"
        animate={open ? { top: "7px", rotate: -45 } : { top: "11px", rotate: 0 }}
        transition={{ duration: 0.2, ease: "easeInOut" }}
      />
    </div>
  );
}

// Below this width there's no room for a permanently-visible sidebar (icon
// rail or otherwise) -- phones and small tablets get an off-canvas overlay
// instead, same pattern as the workspace chat panels' mobile treatment.
const MOBILE_BREAKPOINT = 768;

export function Sidebar() {
  const { t } = useTranslation("common");
  const location = useLocation();
  const { user } = useAuthStore();
  // Badge on the "Messages" nav link -- same count/query the Messages
  // page's own header badge uses (react-query dedupes the request
  // regardless of which page is mounted, so this doesn't add a second poll
  // while /demands is open), both reading computeInboxTotalCount so this
  // always agrees with the Incoming tree's own root badge (2026-07-28,
  // Marcelo: "os todas tem que obedecer o total do grupo de entrada...
  // tem que haver sync").
  const { data: demandsForBadge } = useDemands();
  const unreadDemandsCount = computeInboxTotalCount(demandsForBadge ?? []);
  const securityCvePerm = usePermission("security_cves");
  const { data: securityOverviewForBadge } = useSecurityOverview(securityCvePerm.can_view);
  const openCveCount = securityOverviewForBadge?.open_total ?? 0;
  const [collapsed, setCollapsed] = useState(
    () => localStorage.getItem(COLLAPSE_STORAGE_KEY) === "1"
  );
  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>(() => {
    try {
      return JSON.parse(localStorage.getItem(GROUP_COLLAPSE_STORAGE_KEY) ?? "{}");
    } catch {
      return {};
    }
  });
  const [isMobile, setIsMobile] = useState(() => window.innerWidth < MOBILE_BREAKPOINT);
  // Mobile's overlay open/closed state is separate from the desktop
  // icon-rail/expanded preference (`collapsed`) -- there's no icon-rail
  // state on mobile, it's either fully hidden or fully shown as an overlay.
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

  useEffect(() => {
    localStorage.setItem(COLLAPSE_STORAGE_KEY, collapsed ? "1" : "0");
  }, [collapsed]);

  useEffect(() => {
    localStorage.setItem(GROUP_COLLAPSE_STORAGE_KEY, JSON.stringify(collapsedGroups));
  }, [collapsedGroups]);

  useEffect(() => {
    function onResize() {
      setIsMobile(window.innerWidth < MOBILE_BREAKPOINT);
    }
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  // Tapping a nav link closes the mobile overlay (desktop push-layout is
  // unaffected -- `collapsed` doesn't change on navigation).
  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  const effectiveCollapsed = isMobile ? false : collapsed;

  function toggleSidebar() {
    if (isMobile) {
      setMobileOpen((v) => !v);
    } else {
      setCollapsed((c) => !c);
    }
  }

  const toggleGroup = (key: string) =>
    setCollapsedGroups((prev) => ({ ...prev, [key]: !prev[key] }));

  const renderLink = (entry: NavLinkEntry) => {
    if (!isNavEntryVisible(entry, user?.is_admin === true)) return null;
    // Only "Messages" carries a badge today -- generalize (a `badgeCount`
    // field on NavLinkEntry) if a second nav item ever needs one.
    const badgeCount =
      entry.to === "/demands"
        ? unreadDemandsCount
        : entry.to === "/security-cves"
          ? openCveCount
          : 0;
    const badgeText = badgeCount > 9 ? "9+" : String(badgeCount);
    return (
      <PermissionGate key={entry.to} module={entry.module}>
        <NavLink
          to={entry.to}
          end={entry.to === "/"}
          title={effectiveCollapsed ? t(entry.labelKey) : undefined}
          className={({ isActive }) => navLinkClasses(isActive, effectiveCollapsed)}
        >
          <span className="relative shrink-0">
            <entry.icon className="h-4 w-4" />
            {effectiveCollapsed && badgeCount > 0 && (
              <span className="absolute -right-1.5 -top-1.5 flex h-3.5 w-3.5 items-center justify-center rounded-full bg-destructive text-[8px] font-bold text-destructive-foreground">
                {badgeText}
              </span>
            )}
          </span>
          {!effectiveCollapsed && (
            <span className="flex flex-1 items-center justify-between gap-2">
              {t(entry.labelKey)}
              {badgeCount > 0 && (
                <span className="flex h-4 min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-bold text-destructive-foreground">
                  {badgeText}
                </span>
              )}
            </span>
          )}
        </NavLink>
      </PermissionGate>
    );
  };

  const renderGroup = (entry: NavGroupEntry) => {
    const visibleItems = entry.items.filter((item) => isNavEntryVisible(item, user?.is_admin === true));
    if (visibleItems.length === 0) return null;

    if (effectiveCollapsed) {
      return visibleItems.map((item) => (
        <PermissionGate key={item.to} module={item.module}>
          <NavLink
            to={item.to}
            title={t(item.labelKey)}
            className={({ isActive }) => navLinkClasses(isActive, effectiveCollapsed)}
          >
            <item.icon className="h-4 w-4 shrink-0" />
          </NavLink>
        </PermissionGate>
      ));
    }

    const GroupIcon = entry.icon;
    const isGroupActive = entry.items.some((item) => location.pathname.startsWith(item.to));
    const isGroupCollapsed = collapsedGroups[entry.labelKey] ?? false;

    return (
      <div key={entry.labelKey}>
        <button
          type="button"
          onClick={() => toggleGroup(entry.labelKey)}
          className={cn(
            "flex w-full items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors",
            isGroupActive
              ? "text-foreground"
              : "text-muted-foreground hover:bg-accent hover:text-accent-foreground"
          )}
        >
          <GroupIcon className="h-4 w-4 shrink-0" />
          <span className="flex-1 text-left">{t(entry.labelKey)}</span>
          {isGroupCollapsed ? (
            <ChevronRight className="h-3.5 w-3.5 shrink-0" />
          ) : (
            <ChevronDown className="h-3.5 w-3.5 shrink-0" />
          )}
        </button>
        {!isGroupCollapsed && (
          <div className="ml-3 space-y-1 border-l border-border pl-2 pt-1">
            {visibleItems.map((item) => (
              <PermissionGate key={item.to} module={item.module}>
                <NavLink
                  to={item.to}
                  className={({ isActive }) => navLinkClasses(isActive, false)}
                >
                  <item.icon className="h-4 w-4 shrink-0" />
                  {t(item.labelKey)}
                </NavLink>
              </PermissionGate>
            ))}
          </div>
        )}
      </div>
    );
  };

  const searchButton = (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      className="h-8 w-8 shrink-0"
      aria-label={t("sidebar.search")}
      title={t("sidebar.searchHint")}
      onClick={() => setPaletteOpen(true)}
    >
      <Search className="h-4 w-4" />
    </Button>
  );

  const renderEntry = (entry: NavLinkEntry | NavGroupEntry): React.ReactNode => {
    if (entry.type === "link") return renderLink(entry);
    return renderGroup(entry);
  };

  return (
    <>
      {/* Mobile: floating trigger, always visible, opens the overlay. */}
      {isMobile && !mobileOpen && (
        <Button
          variant="outline"
          size="icon"
          className="fixed left-3 top-3 z-40 h-9 w-9 shadow-md"
          aria-label={t("sidebar.openMenu")}
          title={t("sidebar.openMenu")}
          onClick={toggleSidebar}
        >
          <AnimatedMenuIcon open={false} />
        </Button>
      )}

      {/* Backdrop -- mobile overlay only, dismiss on tap outside. */}
      {isMobile && mobileOpen && (
        <div className="fixed inset-0 z-30 bg-black/60 backdrop-blur-sm" onClick={() => setMobileOpen(false)} />
      )}

      <aside
        className={cn(
          "flex h-full shrink-0 flex-col border-r border-border bg-card transition-[width] duration-200",
          isMobile
            ? cn(
                "fixed inset-y-0 left-0 z-40 w-64 transition-transform duration-200",
                mobileOpen ? "translate-x-0" : "-translate-x-full"
              )
            : effectiveCollapsed
            ? "w-16"
            : "w-64"
        )}
      >
        <div
          className={cn(
            "flex h-16 shrink-0 items-center border-b border-border",
            effectiveCollapsed ? "justify-center px-2" : "justify-between gap-2 px-3"
          )}
        >
          {effectiveCollapsed && !isMobile ? (
            // Icon-rail mode: the logo itself is the expand trigger -- hover
            // (or click) swaps the mark for the expand icon, same affordance
            // as the collapse button in expanded mode below.
            <button
              type="button"
              onClick={toggleSidebar}
              aria-label={t("sidebar.expandSidebar")}
              className="group relative flex h-10 w-10 items-center justify-center rounded-md hover:bg-accent"
            >
              <LogoMark className="h-8 w-8 shrink-0 transition-opacity group-hover:opacity-0" />
              <PanelLeftOpen className="absolute h-4 w-4 opacity-0 transition-opacity group-hover:opacity-100" />
              <span className="pointer-events-none absolute left-full top-1/2 z-20 ml-2 -translate-y-1/2 whitespace-nowrap rounded-md bg-foreground px-2 py-1 text-xs font-medium text-background opacity-0 shadow-md transition-opacity group-hover:opacity-100">
                {t("sidebar.expandSidebar")}
              </span>
            </button>
          ) : (
            <SidebarLogo />
          )}
          {!effectiveCollapsed && (
            <div className="flex shrink-0 items-center gap-1">
              {searchButton}
              {!isMobile && (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-8 w-8 shrink-0"
                  aria-label={t("sidebar.collapseSidebar")}
                  title={t("sidebar.collapseSidebar")}
                  onClick={toggleSidebar}
                >
                  <PanelLeftClose className="h-4 w-4" />
                </Button>
              )}
            </div>
          )}
        </div>

        <nav className="min-h-0 flex-1 space-y-4 overflow-y-auto px-3 py-4">
          {effectiveCollapsed && <div className="flex justify-center">{searchButton}</div>}
          <PwaInstallButton compact={effectiveCollapsed} className="w-full" />
          {NAV_SECTIONS.map((section) => {
            // Icon-rail mode ignores section collapse -- there's no label to
            // click there, so items always render as bare icons.
            const isSectionCollapsed = !effectiveCollapsed && (collapsedGroups[section.labelKey] ?? false);
            return (
              <div key={section.labelKey}>
                {!effectiveCollapsed && (
                  <button
                    type="button"
                    onClick={() => toggleGroup(section.labelKey)}
                    className="flex w-full items-center justify-between px-3 pb-1 text-[10px] font-semibold uppercase tracking-widest text-muted-foreground/60 hover:text-muted-foreground"
                  >
                    <span>{t(section.labelKey)}</span>
                    {isSectionCollapsed ? (
                      <ChevronRight className="h-3 w-3 shrink-0" />
                    ) : (
                      <ChevronDown className="h-3 w-3 shrink-0" />
                    )}
                  </button>
                )}
                {!isSectionCollapsed && (
                  <div className="space-y-1">
                    {section.entries
                      // hiddenInSidebar routes are reached from inside another
                      // page; they stay in NAV_SECTIONS only so the command
                      // palette can still find them.
                      .filter((entry) => !(entry.type === "link" && entry.hiddenInSidebar))
                      .map((entry, i) => (
                        <React.Fragment key={i}>
                          {renderEntry(entry as NavLinkEntry | NavGroupEntry)}
                        </React.Fragment>
                      ))}
                  </div>
                )}
              </div>
            );
          })}
        </nav>

        <div className="shrink-0 space-y-1 border-t border-border p-3">
          {user && !effectiveCollapsed && (
            <div className="flex items-center gap-1 rounded-md px-1 py-1 mb-1">
              <UserSettingsMenu
                collapsed={false}
                stretch={false}
                avatarTrigger
                avatarUrl={user.avatar_data_url}
                usernameInitial={user.username[0]}
                displayName={user.full_name || user.username}
                roleLabel={user.is_admin ? t("sidebar.admin") : t("sidebar.user", { defaultValue: "Usuário" })}
                isAdmin={user.is_admin}
              />
              <NotificationBell collapsed={false} stretch={false} />
            </div>
          )}
          {/* Icon-rail mode has no user row to embed the gear/bell into --
              keep them as their own standalone buttons there. */}
          {effectiveCollapsed && (
            <>
              <UserSettingsMenu collapsed avatarUrl={user?.avatar_data_url} usernameInitial={user?.username?.[0]} />
              <NotificationBell collapsed />
            </>
          )}
          {user?.is_admin ? (
            <NavLink
              to="/version-control"
              title={`ForgeHub v${__APP_VERSION__} — abrir Controle de Versão`}
              className={({ isActive }) =>
                cn(
                  "mt-1 flex items-center justify-center gap-1.5 rounded-md border px-2 py-1 font-mono text-[11px] transition-colors",
                  isActive
                    ? "border-primary/60 bg-accent text-foreground"
                    : "border-border bg-background/60 text-muted-foreground hover:border-primary/40 hover:text-foreground"
                )
              }
            >
              <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" aria-hidden="true" />
              <span className="truncate">
                {effectiveCollapsed ? `v${__APP_VERSION__}` : `ForgeHub v${__APP_VERSION__}`}
              </span>
            </NavLink>
          ) : (
            <div
              title={`ForgeHub v${__APP_VERSION__}`}
              className="mt-1 flex items-center justify-center gap-1.5 rounded-md border border-border bg-background/60 px-2 py-1 font-mono text-[11px] text-muted-foreground"
            >
              <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" aria-hidden="true" />
              <span className="truncate">
                {effectiveCollapsed ? `v${__APP_VERSION__}` : `ForgeHub v${__APP_VERSION__}`}
              </span>
            </div>
          )}
        </div>
      </aside>

      <CommandPalette sections={NAV_SECTIONS} open={paletteOpen} onOpenChange={setPaletteOpen} />
    </>
  );
}
