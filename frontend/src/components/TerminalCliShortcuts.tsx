import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Bot, ChevronDown } from "lucide-react";
import claudeIcon from "@lobehub/icons-static-png/dark/claude-color.png";
import codexIcon from "@lobehub/icons-static-png/dark/codex-color.png";
import agyIcon from "@lobehub/icons-static-png/dark/antigravity-color.png";
import { Button } from "@/components/ui/button";
import { useClickOutside } from "@/hooks/useClickOutside";
import { usePhoneMenuStyle } from "@/hooks/usePhoneMenuStyle";
import { terminalCliLaunchers, terminalCliShortcuts, type TerminalCli } from "@/lib/terminalCli";

const icons = { claude: claudeIcon, codex: codexIcon, agy: agyIcon };
const runtimes: TerminalCli[] = ["claude", "codex", "agy"];

export function TerminalCliLaunchers({ onLaunch }: { onLaunch: (cli: TerminalCli) => void }) {
  const { t } = useTranslation("workspace");
  const anchor = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  useClickOutside(anchor, () => setOpen(false), open);
  const style = usePhoneMenuStyle(anchor, open);
  return (
    <div ref={anchor} className="relative flex shrink-0 gap-1" onKeyDown={(e) => {
      if (e.key === "Escape") setOpen(false);
    }}>
      {runtimes.map((cli) => {
        const icon = icons[cli];
        const label = t("cli.launch", { name: terminalCliLaunchers[cli].label });
        return (
          <Button key={cli} type="button" variant="outline" size="icon" className="hidden h-8 w-8 md:inline-flex" aria-label={label} title={label} onClick={() => onLaunch(cli)}>
            <img src={icon} alt="" className="h-4 w-4" />
          </Button>
        );
      })}
      <Button type="button" variant="outline" size="sm" className="h-8 gap-1 md:hidden" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Bot className="h-4 w-4" /> {t("cli.launchMenu")}
      </Button>
      {open && <div style={style} className="fixed inset-x-2 z-30 rounded-md border bg-card p-1 shadow-md md:hidden">
        {runtimes.map((cli) => {
          const icon = icons[cli];
          return <Button key={cli} type="button" variant="ghost" className="w-full justify-start gap-2" onClick={() => { setOpen(false); onLaunch(cli); }}>
            <img src={icon} alt="" className="h-4 w-4" /> {terminalCliLaunchers[cli].label}
          </Button>;
        })}
      </div>}
    </div>
  );
}

export function TerminalCliShortcuts({ cli, cwd, connected, onInsert }: {
  cli: TerminalCli;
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
  const name = terminalCliLaunchers[cli].label;

  function insert(text: string) {
    if (onInsert(text)) setOpen(false);
    else setError(true);
  }

  return (
    <div ref={anchor} className="relative shrink-0" onKeyDown={(e) => {
      if (e.key === "Escape" && open) { setOpen(false); trigger.current?.focus(); }
    }}>
      <Button ref={trigger} type="button" variant={open ? "secondary" : "outline"} size="sm" className="h-8 gap-1" aria-expanded={open}
        title={t("cli.autonomy", { name })} onClick={() => { setError(false); setOpen(!open); }}>
        <span className="font-mono">/</span> {t("cli.commands")} <ChevronDown className="h-3 w-3" />
      </Button>
      {open && <div style={style} className="absolute right-0 top-full z-30 mt-1 max-h-[66vh] w-96 max-w-[calc(100vw-1rem)] overflow-auto rounded-md border bg-card p-2 shadow-md max-md:fixed max-md:inset-x-2 max-md:w-auto">
        <h2 className="text-sm font-semibold">{t("cli.autonomy", { name })}</h2>
        {cwd && <p className="truncate font-mono text-xs text-muted-foreground" title={cwd}>{cwd}</p>}
        <p className="my-2 text-xs text-muted-foreground">{t("cli.editBeforeEnter")}</p>
        {(!connected || error) && <p role="status" className="mb-2 text-xs text-muted-foreground">{t("cli.connecting")}</p>}
        <ul className="divide-y">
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
        </ul>
      </div>}
    </div>
  );
}
