import { useRef, useState } from "react";
import { FileText, Globe, Link2, Loader2, Plus, RefreshCw, ShieldAlert, Trash2, Upload } from "lucide-react";
import { Table, TableBody } from "@/components/ui/table";

export interface BlocklistItem {
  id: string;
  slug: string;
  name: string;
  category: "domains" | "ips" | "mixed" | string;
  source_type: "feed" | "custom_feed" | "custom_txt" | string;
  source_url: string | null;
  enabled: boolean;
  domains_count: number;
  ips_count: number;
  last_synced_at: string | null;
  last_error: string | null;
  created_at: string | null;
}

interface BlocklistsPanelProps {
  blocklists: BlocklistItem[];
  autoUpdate: boolean;
  updateIntervalHours: number;
  busy: boolean;
  syncingId: string | null;
  onToggleAutoUpdate: (enabled: boolean, intervalHours: number) => void;
  onSyncAll: () => void;
  onSyncOne: (id: string) => void;
  onToggleBlocklist: (id: string, enabled: boolean) => void;
  onUploadTxt: (name: string, content: string) => Promise<void>;
  onAddFeedUrl: (name: string, url: string) => Promise<void>;
  onDeleteBlocklist: (id: string) => void;
}

export function BlocklistsPanel({
  blocklists,
  autoUpdate,
  updateIntervalHours,
  busy,
  syncingId,
  onToggleAutoUpdate,
  onSyncAll,
  onSyncOne,
  onToggleBlocklist,
  onUploadTxt,
  onAddFeedUrl,
  onDeleteBlocklist,
}: BlocklistsPanelProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [addMode, setAddMode] = useState<"file" | "url">("file");
  const [customName, setCustomName] = useState("");
  const [feedUrl, setFeedUrl] = useState("");
  const [uploading, setUploading] = useState(false);

  const activeLists = blocklists.filter((b) => b.enabled).length;
  const totalDomains = blocklists.reduce((acc, b) => acc + (b.enabled ? b.domains_count : 0), 0);
  const totalIps = blocklists.reduce((acc, b) => acc + (b.enabled ? b.ips_count : 0), 0);

  async function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setUploading(true);
    try {
      const content = await file.text();
      const name = customName.trim() || file.name.replace(/\.txt$/i, "") || "Lista personalizada";
      await onUploadTxt(name, content);
      setCustomName("");
    } finally {
      setUploading(false);
    }
  }

  async function handleAddFeedSubmit(e: React.FormEvent) {
    e.preventDefault();
    const cleanedUrl = feedUrl.trim();
    if (!cleanedUrl || uploading || busy) return;
    setUploading(true);
    try {
      await onAddFeedUrl(customName.trim(), cleanedUrl);
      setCustomName("");
      setFeedUrl("");
    } finally {
      setUploading(false);
    }
  }

  return (
    <section className="rounded-xl border border-border bg-card p-5 space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <ShieldAlert className="h-4 w-4 text-amber-400" />
            Listas Negras (Feeds da Internet &amp; Arquivos .txt)
          </h2>
          <p className="mt-1 text-xs text-muted-foreground">
            {totalDomains.toLocaleString("pt-BR")} domínio(s) · {totalIps.toLocaleString("pt-BR")} IP(s)/CIDR(s)
            bloqueados em {activeLists} lista(s) ativa(s).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-2 rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs cursor-pointer select-none">
            <input
              type="checkbox"
              checked={autoUpdate}
              disabled={busy}
              onChange={(e) => onToggleAutoUpdate(e.target.checked, updateIntervalHours)}
              className="h-3.5 w-3.5 accent-sky-500"
            />
            <span>Atualização automática</span>
          </label>

          <select
            aria-label="Intervalo de atualização automática"
            title="Intervalo de atualização automática"
            value={updateIntervalHours}
            disabled={busy || !autoUpdate}
            onChange={(e) => onToggleAutoUpdate(autoUpdate, Number(e.target.value))}
            className="rounded-lg border border-border bg-background px-2 py-1.5 text-xs focus:border-sky-500 focus:outline-none disabled:opacity-50"
          >
            <option value={6}>A cada 6h</option>
            <option value={12}>A cada 12h</option>
            <option value={24}>A cada 24h</option>
          </select>

          <button
            type="button"
            disabled={busy || syncingId !== null}
            onClick={onSyncAll}
            title="Sincronizar todas as listas ativas agora"
            aria-label="Sincronizar todas as listas ativas agora"
            className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs font-medium hover:bg-accent disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncingId === "all" ? "animate-spin text-sky-400" : ""}`} />
            <span>Sincronizar todas</span>
          </button>
        </div>
      </div>

      {/* Add custom blocklist: File (.txt) OR Remote URL feed */}
      <div className="space-y-2.5 rounded-lg border border-dashed border-border bg-background/40 p-3">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setAddMode("file")}
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
              addMode === "file"
                ? "bg-sky-600 text-white"
                : "border border-border bg-background text-muted-foreground hover:text-foreground"
            }`}
          >
            <FileText className="h-3.5 w-3.5" />
            <span>Arquivo .txt</span>
          </button>
          <button
            type="button"
            onClick={() => setAddMode("url")}
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
              addMode === "url"
                ? "bg-sky-600 text-white"
                : "border border-border bg-background text-muted-foreground hover:text-foreground"
            }`}
          >
            <Link2 className="h-3.5 w-3.5" />
            <span>Link da Internet (URL)</span>
          </button>
        </div>

        {addMode === "file" ? (
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <div className="flex items-center gap-2 flex-1 min-w-0">
              <FileText className="h-4 w-4 shrink-0 text-muted-foreground" />
              <input
                type="text"
                value={customName}
                onChange={(e) => setCustomName(e.target.value)}
                placeholder="Nome da lista personalizada (opcional)"
                className="flex-1 min-w-0 rounded-md border border-border bg-background px-2.5 py-1.5 text-xs focus:border-sky-500 focus:outline-none"
              />
            </div>
            <input
              ref={fileInputRef}
              type="file"
              accept=".txt,text/plain"
              className="hidden"
              onChange={(e) => void handleFileChange(e)}
            />
            <button
              type="button"
              disabled={uploading || busy}
              onClick={() => fileInputRef.current?.click()}
              title="Importar arquivo .txt (1 domínio, IP ou CIDR por linha)"
              className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-sky-500 disabled:opacity-50"
            >
              {uploading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
              <span>Importar .txt</span>
            </button>
          </div>
        ) : (
          <form onSubmit={(e) => void handleAddFeedSubmit(e)} className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <input
              type="text"
              value={customName}
              onChange={(e) => setCustomName(e.target.value)}
              placeholder="Nome do feed (opcional)"
              className="sm:w-52 rounded-md border border-border bg-background px-2.5 py-1.5 text-xs focus:border-sky-500 focus:outline-none"
            />
            <div className="flex items-center gap-2 flex-1 min-w-0">
              <Globe className="h-4 w-4 shrink-0 text-muted-foreground" />
              <input
                type="url"
                required
                value={feedUrl}
                onChange={(e) => setFeedUrl(e.target.value)}
                placeholder="https://exemplo.com/lista-negra.txt"
                className="flex-1 min-w-0 rounded-md border border-border bg-background px-2.5 py-1.5 text-xs font-mono focus:border-sky-500 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={uploading || busy || !feedUrl.trim()}
              title="Adicionar link de lista negra com suporte a atualização automática"
              className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-sky-500 disabled:opacity-50"
            >
              {uploading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
              <span>Adicionar link</span>
            </button>
          </form>
        )}
      </div>
      <p className="text-[11px] text-muted-foreground -mt-2">
        Formato aceito: 1 domínio, URL, IP ou bloco CIDR por linha (ex.: <code className="font-mono">evil.com</code>,{" "}
        <code className="font-mono">185.220.101.1</code>, <code className="font-mono">192.0.2.0/24</code>). Links
        adicionados participam da atualização automática.
      </p>

      {/* Lists table */}
      <div className="rounded-lg border border-border">
        <Table className="w-full text-left text-xs">
          <thead className="border-b border-border bg-background/60 text-muted-foreground">
            <tr>
              <th className="px-3 py-2 w-10">Ativa</th>
              <th className="px-3 py-2">Lista</th>
              <th className="px-3 py-2">Tipo</th>
              <th className="px-3 py-2 text-right">Domínios</th>
              <th className="px-3 py-2 text-right">IPs/CIDRs</th>
              <th className="px-3 py-2">Última atualização</th>
              <th className="px-3 py-2 text-right">Ações</th>
            </tr>
          </thead>
          <TableBody className="divide-y divide-border">
            {blocklists.map((item) => (
              <tr key={item.id} className="hover:bg-accent/20">
                <td className="px-3 py-2">
                  <input
                    type="checkbox"
                    checked={item.enabled}
                    disabled={busy}
                    aria-label={`Ativar lista ${item.name}`}
                    onChange={(e) => onToggleBlocklist(item.id, e.target.checked)}
                    className="h-4 w-4 rounded border-border accent-sky-500 cursor-pointer"
                  />
                </td>
                <td className="px-3 py-2">
                  <div className="font-medium text-foreground">{item.name}</div>
                  {item.source_type === "custom_feed" && item.source_url && (
                    <div className="mt-0.5 text-[11px] font-mono text-muted-foreground truncate max-w-xs" title={item.source_url}>
                      {item.source_url}
                    </div>
                  )}
                  {item.last_error && (
                    <div className="mt-0.5 text-[11px] text-rose-400 break-all" title={item.last_error}>
                      Erro: {item.last_error}
                    </div>
                  )}
                </td>
                <td className="px-3 py-2 whitespace-nowrap">
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                      item.source_type === "custom_txt"
                        ? "bg-violet-500/15 text-violet-300"
                        : item.source_type === "custom_feed"
                          ? "bg-emerald-500/15 text-emerald-300"
                          : item.category === "ips"
                            ? "bg-amber-500/15 text-amber-300"
                            : "bg-sky-500/15 text-sky-300"
                    }`}
                  >
                    {item.source_type === "custom_txt"
                      ? "Arquivo .txt"
                      : item.source_type === "custom_feed"
                        ? "Link (Feed)"
                        : item.category === "ips"
                          ? "Feed IPs/CIDRs"
                          : "Feed Domínios"}
                  </span>
                </td>
                <td className="px-3 py-2 text-right font-mono text-muted-foreground">
                  {item.domains_count.toLocaleString("pt-BR")}
                </td>
                <td className="px-3 py-2 text-right font-mono text-muted-foreground">
                  {item.ips_count.toLocaleString("pt-BR")}
                </td>
                <td className="px-3 py-2 whitespace-nowrap text-muted-foreground">
                  {item.last_synced_at
                    ? new Date(item.last_synced_at).toLocaleString("pt-BR")
                    : "Ainda não sincronizada"}
                </td>
                <td className="px-3 py-2 text-right whitespace-nowrap">
                  <div className="inline-flex items-center gap-1">
                    {(item.source_type === "feed" || item.source_type === "custom_feed") && (
                      <button
                        type="button"
                        disabled={busy || syncingId !== null}
                        onClick={() => onSyncOne(item.id)}
                        title={`Sincronizar ${item.name}`}
                        aria-label={`Sincronizar ${item.name}`}
                        className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] text-muted-foreground hover:bg-accent hover:text-foreground disabled:opacity-50"
                      >
                        <RefreshCw className={`h-3.5 w-3.5 ${syncingId === item.id ? "animate-spin text-sky-400" : ""}`} />
                        <span>Sincronizar</span>
                      </button>
                    )}
                    {(item.source_type === "custom_txt" || item.source_type === "custom_feed") && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => onDeleteBlocklist(item.id)}
                        title={`Remover ${item.name}`}
                        aria-label={`Remover ${item.name}`}
                        className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] text-muted-foreground hover:bg-rose-500/15 hover:text-rose-400 disabled:opacity-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        <span>Remover</span>
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
            {blocklists.length === 0 && (
              <tr>
                <td colSpan={7} className="px-3 py-6 text-center text-muted-foreground">
                  Nenhuma lista negra carregada.
                </td>
              </tr>
            )}
          </TableBody>
        </Table>
      </div>
    </section>
  );
}
