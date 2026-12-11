import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import { Bot, FolderCog, X } from "lucide-react";
import claudeIcon from "@lobehub/icons-static-png/dark/claude-color.png";
import codexIcon from "@lobehub/icons-static-png/dark/codex-color.png";
import agyIcon from "@lobehub/icons-static-png/dark/antigravity-color.png";
import { WorkingDirBrowser } from "@/components/WorkingDirPicker";
import { Button } from "@/components/ui/button";
import { useClickOutside } from "@/hooks/useClickOutside";
import { usePhoneMenuStyle } from "@/hooks/usePhoneMenuStyle";
import { terminalCliLaunchers, terminalCliShortcuts, type TerminalCliFolders, type TerminalCli } from "@/lib/terminalCli";

const icons = { claude: claudeIcon, codex: codexIcon, agy: agyIcon };
const runtimes: TerminalCli[] = ["claude", "codex", "agy"];

export function TerminalCliLaunchers({
  onLaunch, folders, fallbackFolder, onFolderChange, activeCli, onOpenCatalogTerminal, onInsert,
}: {
  onLaunch: (cli: TerminalCli) => void;
  folders: TerminalCliFolders;
  fallbackFolder: string;
  onFolderChange: (cli: TerminalCli, path?: string) => void;
  activeCli?: TerminalCli;
  onOpenCatalogTerminal: (cli: TerminalCli) => void;
  onInsert: (cli: TerminalCli, text: string) => boolean;
}) {
  const { t } = useTranslation("workspace");
  const anchor = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const mobileTrigger = useRef<HTMLButtonElement>(null);
  const [catalog, setCatalog] = useState<{ cli: TerminalCli; trigger: HTMLButtonElement }>();
  const [editing, setEditing] = useState<TerminalCli | null>(null);
  const [browseFrom, setBrowseFrom] = useState<string | undefined>();
  const dialog = useRef<HTMLDialogElement>(null);
  function closeMenus() {
    setOpen(false);
    setCatalog(undefined);
  }
  useClickOutside(anchor, closeMenus, open || !!catalog);
  const style = usePhoneMenuStyle(anchor, open);

  useEffect(() => {
    const element = dialog.current;
    if (editing && element && !element.open) element.showModal();
  }, [editing]);

  function openFolder(cli: TerminalCli) {
    closeMenus();
    setBrowseFrom(folders[cli] ?? fallbackFolder);
    setEditing(cli);
  }

  function folderButton(cli: TerminalCli, className: string) {
    const name = terminalCliLaunchers[cli].label;
    const label = t("cli.defaultFolder", { name });
    return <Button type="button" variant="outline" size="icon" className={className}
      aria-label={label} title={folders[cli] ? `${label}: ${folders[cli]}` : label} onClick={() => openFolder(cli)}>
      <FolderCog className="h-4 w-4" />
    </Button>;
  }

  function commandsButton(cli: TerminalCli, mobile = false) {
    const label = t("cli.commandsFor", { name: terminalCliLaunchers[cli].label });
    const expanded = catalog?.cli === cli;
    return <Button type="button" variant={expanded ? "secondary" : "outline"} size="icon"
      className={mobile ? "h-8 w-8 shrink-0 font-mono text-xs" : "h-8 w-8 rounded-none border-l-0 font-mono text-xs"}
      aria-label={label} title={label} aria-expanded={expanded} onClick={(event) => {
        if (expanded) {
          closeMenus();
          return;
        }
        const trigger = mobile ? mobileTrigger.current : event.currentTarget;
        if (trigger) setCatalog({ cli, trigger });
        setOpen(false);
      }}>/C</Button>;
  }

  return (
    <div ref={anchor} className="relative flex shrink-0 gap-1" onKeyDown={(e) => {
      if (e.key === "Escape" && (open || catalog)) {
        const trigger = catalog?.trigger ?? mobileTrigger.current;
        closeMenus();
        trigger?.focus();
      }
    }}>
      {runtimes.map((cli) => {
        const name = terminalCliLaunchers[cli].label;
        const label = t("cli.launch", { name });
        return <div key={cli} className="hidden md:inline-flex">
          <Button type="button" variant="outline" size="icon" className="h-8 w-8 rounded-r-none"
            aria-label={label} title={`${label}: ${folders[cli] ?? fallbackFolder}`} onClick={() => { closeMenus(); onLaunch(cli); }}>
            <img src={icons[cli]} alt="" className="h-4 w-4" />
          </Button>
          {commandsButton(cli)}
          {folderButton(cli, "h-8 w-7 rounded-l-none border-l-0")}
        </div>;
      })}
      <Button ref={mobileTrigger} type="button" variant="outline" size="sm" className="h-8 gap-1 md:hidden" aria-expanded={open || !!catalog}
        onClick={() => { setCatalog(undefined); setOpen(!open); }}>
        <Bot className="h-4 w-4" /> {t("cli.launchMenu")}
      </Button>
      {open && <div style={style} className="fixed inset-x-2 z-30 rounded-md border bg-card p-1 shadow-md md:hidden">
        {runtimes.map((cli) => (
          <div className="flex items-center gap-1" key={cli}>
            <Button type="button" variant="ghost" className="min-w-0 flex-1 justify-start gap-2"
              onClick={() => { setOpen(false); onLaunch(cli); }}>
              <img src={icons[cli]} alt="" className="h-4 w-4 shrink-0" />
              <span>{terminalCliLaunchers[cli].label}</span>
              <span className="min-w-0 truncate text-xs text-muted-foreground">{folders[cli] ?? fallbackFolder}</span>
            </Button>
            {commandsButton(cli, true)}
            {folderButton(cli, "h-8 w-8 shrink-0")}
          </div>
        ))}
      </div>}
      {catalog && <TerminalCliCatalog key={catalog.cli} cli={catalog.cli} trigger={catalog.trigger} matchesActive={activeCli === catalog.cli}
        onOpenTerminal={() => onOpenCatalogTerminal(catalog.cli)}
        onInsert={(text) => {
          if (!onInsert(catalog.cli, text)) return false;
          closeMenus();
          return true;
        }}
      />}
      {editing && <dialog ref={dialog} onClose={() => setEditing(null)} aria-labelledby="cli-folder-title"
        className="m-auto max-h-[85dvh] w-[calc(100%-1rem)] max-w-md overflow-auto rounded-lg border border-border bg-card text-card-foreground shadow-md backdrop:bg-black/60">
        <header className="flex items-start gap-2 border-b border-border p-3">
          <div className="min-w-0 flex-1">
            <h2 id="cli-folder-title" className="font-semibold">{t("cli.defaultFolder", { name: terminalCliLaunchers[editing].label })}</h2>
            <p className="text-sm text-muted-foreground">{t("cli.defaultFolderHelp")}</p>
          </div>
          <Button type="button" variant="ghost" size="icon" className="h-8 w-8 shrink-0" aria-label={t("cli.closeFolder")}
            onClick={() => dialog.current?.close()}><X className="h-4 w-4" /></Button>
        </header>
        <WorkingDirBrowser initialPath={browseFrom} onSelect={(path) => {
          onFolderChange(editing, path);
          dialog.current?.close();
        }} />
        {folders[editing] && <footer className="border-t border-border p-2">
          <Button size="sm" type="button" variant="ghost" onClick={() => {
            onFolderChange(editing);
            dialog.current?.close();
          }}>{t("cli.clearDefaultFolder")}</Button>
        </footer>}
      </dialog>}
    </div>
  );
}

function TerminalCliCatalog({ cli, trigger, matchesActive, onOpenTerminal, onInsert }: {
  cli: TerminalCli;
  trigger: HTMLButtonElement;
  matchesActive: boolean;
  onOpenTerminal: () => void;
  onInsert: (text: string) => boolean;
}) {
  const { t } = useTranslation("workspace");
  const [style, setStyle] = useState<CSSProperties>();
  const [error, setError] = useState(false);
  const name = terminalCliLaunchers[cli].label;

  useLayoutEffect(() => {
    function reposition() {
      const anchor = trigger.getBoundingClientRect();
      const width = Math.min(384, window.innerWidth - 16);
      const top = anchor.bottom + 4;
      const left = Math.min(window.innerWidth - width - 8, Math.max(8, anchor.right - width));
      setStyle({ top, left, width, maxHeight: `min(66dvh, calc(100dvh - ${top + 8}px))` });
    }
    reposition();
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => {
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, [trigger]);

  function insert(text: string) {
    if (matchesActive && !onInsert(text)) setError(true);
  }

  return (
    <section aria-label={t("cli.commandsFor", { name })} style={style}
      className="fixed z-30 overflow-auto rounded-md border bg-card shadow-md">
      <header className="sticky top-0 z-10 border-b border-border bg-card px-3 py-2">
        <h2 className="text-sm font-semibold">{t("cli.commandsFor", { name })}</h2>
        {matchesActive ? (
          <p className="mt-1 text-xs text-muted-foreground">{t("cli.editBeforeEnter")}</p>
        ) : (
          <Button type="button" size="sm" variant="outline" className="mt-2" onClick={() => { setError(false); onOpenTerminal(); }}>
            {t("cli.openCatalogTerminal", { name })}
          </Button>
        )}
        {matchesActive && error && <p role="status" className="mt-1 text-xs text-muted-foreground">{t("cli.connecting")}</p>}
      </header>
      <ul className="divide-y px-3">
          {terminalCliShortcuts(cli).map(({ id, input, example, recent }) => {
            const description = t(`cli.entries.${id}.description`);
            const exampleText = example?.endsWith(" ") || example === ""
              ? example + t(`cli.entries.${id}.example`)
              : example ?? input;
            return <li key={id} className="space-y-1 py-2">
              <div className="flex flex-wrap items-baseline gap-x-2">
                <span className="text-sm font-medium">{t(`cli.entries.${id}.label`)}</span>
                {recent && <span className="text-xs text-muted-foreground">{t("cli.recent")}</span>}
              </div>
              <p className="text-xs text-muted-foreground">{description}</p>
              <code className="block break-words rounded bg-muted px-1.5 py-1 text-xs">{exampleText}</code>
              <div className="flex flex-wrap gap-1">
                {input && <Button type="button" size="sm" variant="outline" disabled={!matchesActive} onClick={() => insert(input)}>{t("cli.insertCommand", { command: input.trim() })}</Button>}
                {example !== undefined && exampleText && <Button type="button" size="sm" variant="ghost" disabled={!matchesActive} onClick={() => insert(exampleText)}>{t("cli.insertExample")}</Button>}
              </div>
            </li>;
          })}
        </ul>
    </section>
  );
}
