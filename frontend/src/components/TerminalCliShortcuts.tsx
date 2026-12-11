import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Bot, ChevronDown, FolderCog, X } from "lucide-react";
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

export function TerminalCliLaunchers({ onLaunch, folders, fallbackFolder, onFolderChange }: {
  onLaunch: (cli: TerminalCli) => void;
  folders: TerminalCliFolders;
  fallbackFolder: string;
  onFolderChange: (cli: TerminalCli, path?: string) => void;
}) {
  const { t } = useTranslation("workspace");
  const anchor = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<TerminalCli | null>(null);
  const [browseFrom, setBrowseFrom] = useState<string | undefined>();
  const dialog = useRef<HTMLDialogElement>(null);
  useClickOutside(anchor, () => setOpen(false), open);
  const style = usePhoneMenuStyle(anchor, open);

  useEffect(() => {
    const element = dialog.current;
    if (editing && element && !element.open) element.showModal();
  }, [editing]);

  function openFolder(cli: TerminalCli) {
    setOpen(false);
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

  return (
    <div ref={anchor} className="relative flex shrink-0 gap-1" onKeyDown={(e) => {
      if (e.key === "Escape") setOpen(false);
    }}>
      {runtimes.map((cli) => {
        const name = terminalCliLaunchers[cli].label;
        const label = t("cli.launch", { name });
        return <div key={cli} className="hidden md:inline-flex">
          <Button type="button" variant="outline" size="icon" className="h-8 w-8 rounded-r-none"
            aria-label={label} title={`${label}: ${folders[cli] ?? fallbackFolder}`} onClick={() => onLaunch(cli)}>
            <img src={icons[cli]} alt="" className="h-4 w-4" />
          </Button>
          {folderButton(cli, "h-8 w-6 rounded-l-none border-l-0")}
        </div>;
      })}
      <Button type="button" variant="outline" size="sm" className="h-8 gap-1 md:hidden" aria-expanded={open} onClick={() => setOpen(!open)}>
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
            {folderButton(cli, "h-8 w-8 shrink-0")}
          </div>
        ))}
      </div>}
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

export function TerminalCliShortcuts({ cli, onSelectCli, cwd, connected, onInsert }: {
  cli?: TerminalCli;
  onSelectCli: (cli: TerminalCli) => void;
  cwd?: string;
  connected: boolean;
  onInsert: (text: string) => boolean;
}) {
  const { t } = useTranslation("workspace");
  const anchor = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState(false);
  useClickOutside(anchor, () => setOpen(false), open);
  const style = usePhoneMenuStyle(anchor, open);
  const name = cli ? terminalCliLaunchers[cli].label : undefined;

  function insert(text: string) {
    if (onInsert(text)) setOpen(false);
    else setError(true);
  }

  return (
    <div ref={anchor} className="relative shrink-0" onKeyDown={(e) => {
      if (e.key === "Escape" && open) { setOpen(false); trigger.current?.focus(); }
    }}>
      <Button ref={trigger} type="button" variant={open ? "secondary" : "outline"} size="sm" className="h-8 gap-1" aria-expanded={open}
        title={name ? `${t("cli.commands")} · ${name}` : t("cli.commands")} onClick={() => { setError(false); setOpen(!open); }}>
        <span className="font-mono">/</span> {t("cli.commands")} <ChevronDown className="h-3 w-3" />
      </Button>
      {open && <div style={style} className="absolute right-0 top-full z-30 mt-1 max-h-[66vh] w-96 max-w-[calc(100vw-1rem)] overflow-auto rounded-md border bg-card p-2 shadow-md max-md:fixed max-md:inset-x-2 max-md:w-auto">
        <label className="flex items-center justify-between gap-2 text-sm font-semibold">
          {t("cli.selectCli")}
          <select className="min-w-0 rounded border border-border bg-background px-2 py-1 text-sm font-normal"
            value={cli ?? ""} onChange={(event) => {
              const next = runtimes.find((runtime) => runtime === event.target.value);
              if (next) onSelectCli(next);
            }}>
            <option value="" disabled>{t("cli.selectCliPlaceholder")}</option>
            {runtimes.map((runtime) => <option key={runtime} value={runtime}>{terminalCliLaunchers[runtime].label}</option>)}
          </select>
        </label>
        {cwd && <p className="truncate font-mono text-xs text-muted-foreground" title={cwd}>{cwd}</p>}
        <p className="my-2 text-xs text-muted-foreground">{t("cli.editBeforeEnter")}</p>
        {(!connected || error) && <p role="status" className="mb-2 text-xs text-muted-foreground">{t("cli.connecting")}</p>}
        {cli && <ul className="divide-y">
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
                {input && <Button type="button" size="sm" variant="outline" disabled={!connected} onClick={() => insert(input)}>{t("cli.insertCommand", { command: input.trim() })}</Button>}
                {example !== undefined && exampleText && <Button type="button" size="sm" variant="ghost" disabled={!connected} onClick={() => insert(exampleText)}>{t("cli.insertExample")}</Button>}
              </div>
            </li>;
          })}
        </ul>}
      </div>}
    </div>
  );
}
