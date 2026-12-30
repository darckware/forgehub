import { useState } from "react";
import { useTranslation } from "react-i18next";
import { CheckCircle2, Download, FileCode2, FileText, Loader2, ShieldAlert, ShieldCheck, Wand2 } from "lucide-react";

import { CopyButton } from "@/components/CopyButton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  downloadRemoteSupportFile,
  useRemoteSupportDoc,
  useRemoteSupportInfo,
  type RemoteSupportFile,
} from "@/hooks/useRemoteSupport";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  return `${(bytes / 1024).toFixed(1)} KB`;
}

export function InstallersPanel({
  onOpenGenerator,
}: {
  onOpenGenerator: (platform: "windows" | "linux") => void;
}) {
  const { t } = useTranslation("remoteAccess");
  const info = useRemoteSupportInfo();
  const [selectedDoc, setSelectedDoc] = useState<string>("installation");
  const [downloadingKey, setDownloadingKey] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const docQuery = useRemoteSupportDoc(selectedDoc === "changelog" ? null : selectedDoc);

  const handleDownload = async (file: RemoteSupportFile) => {
    setDownloadError(null);
    setDownloadingKey(file.key);
    try {
      await downloadRemoteSupportFile(file.key);
    } catch (err) {
      setDownloadError(err instanceof Error ? err.message : t("installers.downloadFailed"));
    } finally {
      setDownloadingKey(null);
    }
  };

  if (info.isLoading) {
    return (
      <div className="flex min-h-48 items-center justify-center rounded-lg border border-border" role="status">
        <Loader2 className="mr-2 h-4 w-4 motion-safe:animate-spin" aria-hidden="true" />
        <span className="text-sm text-muted-foreground">{t("installers.loading")}</span>
      </div>
    );
  }

  if (info.isError || !info.data) {
    return (
      <div className="rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive" role="alert">
        {t("installers.loadFailed")}
      </div>
    );
  }

  const bundle = info.data;
  const installers = bundle.files.filter((f) => f.kind === "installer");
  const rollbacks = bundle.files.filter((f) => f.kind === "rollback");

  const renderFileCard = (file: RemoteSupportFile) => (
    <div key={file.key} className="flex flex-col justify-between gap-3 rounded-lg border border-border bg-card p-4">
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <FileCode2 className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          <span className="font-medium">{file.title}</span>
          <Badge variant="outline">{t(`os.${file.platform}`)}</Badge>
          <Badge variant={file.kind === "installer" ? "secondary" : "outline"}>
            {t(`installers.kind.${file.kind}`)}
          </Badge>
        </div>
        <p className="text-xs text-muted-foreground">{file.description}</p>
        <div className="space-y-1 rounded-md border border-border/70 bg-muted/40 p-2">
          <div className="flex items-center justify-between gap-2 text-[11px] text-muted-foreground">
            <span className="font-mono">{file.filename} · {formatBytes(file.size_bytes)}</span>
            <Badge variant={file.checksum_valid ? "success" : "destructive"} className="text-[10px]">
              {t(file.checksum_valid ? "installers.shaOk" : "installers.shaInvalid")}
            </Badge>
          </div>
          <div className="flex items-center gap-1.5">
            <code className="min-w-0 flex-1 break-all font-mono text-[11px] text-foreground">
              SHA-256: {file.sha256}
            </code>
            <CopyButton getText={() => file.sha256} title={t("installers.copySha")} />
          </div>
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          size="sm"
          variant={file.kind === "installer" ? "default" : "outline"}
          disabled={downloadingKey !== null}
          onClick={() => void handleDownload(file)}
          className="cursor-pointer gap-1.5"
        >
          {downloadingKey === file.key ? (
            <Loader2 className="h-3.5 w-3.5 motion-safe:animate-spin" aria-hidden="true" />
          ) : (
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          {t("installers.download", { filename: file.filename })}
        </Button>
      </div>
    </div>
  );

  return (
    <div className="space-y-6 max-md:break-words">
      <Card>
        <CardHeader className="flex flex-col gap-3 space-y-0 pb-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <ShieldCheck className="h-4 w-4 text-primary" aria-hidden="true" />
                {t("installers.title")}
              </CardTitle>
              <Badge variant="secondary">v{bundle.version}</Badge>
              <Badge variant={bundle.checksums_valid ? "success" : "destructive"} className="gap-1">
                {bundle.checksums_valid ? (
                  <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                ) : (
                  <ShieldAlert className="h-3 w-3" aria-hidden="true" />
                )}
                {t(bundle.checksums_valid ? "installers.integrityOk" : "installers.integrityWarn")}
              </Badge>
            </div>
            <p className="text-xs text-muted-foreground">{t("installers.subtitle")}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              onClick={() => onOpenGenerator("windows")}
              className="cursor-pointer gap-1.5"
            >
              <Wand2 className="h-3.5 w-3.5" aria-hidden="true" />
              {t("installers.generateWindows")}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => onOpenGenerator("linux")}
              className="cursor-pointer gap-1.5"
            >
              <Wand2 className="h-3.5 w-3.5" aria-hidden="true" />
              {t("installers.generateLinux")}
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {downloadError && (
            <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {downloadError}
            </p>
          )}
          <div className="space-y-2">
            <h3 className="text-sm font-semibold">{t("installers.sections.installers")}</h3>
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">{installers.map(renderFileCard)}</div>
          </div>
          <div className="space-y-2">
            <h3 className="text-sm font-semibold">{t("installers.sections.rollbacks")}</h3>
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">{rollbacks.map(renderFileCard)}</div>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="space-y-3 pb-3">
          <CardTitle className="flex items-center gap-2 text-base">
            <FileText className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            {t("installers.docsTitle")}
          </CardTitle>
          <div className="flex flex-wrap gap-2" role="tablist" aria-label={t("installers.docsTitle")}>
            {bundle.docs.map((doc) => (
              <Button
                key={doc.key}
                type="button"
                size="sm"
                role="tab"
                aria-selected={selectedDoc === doc.key}
                variant={selectedDoc === doc.key ? "default" : "outline"}
                onClick={() => setSelectedDoc(doc.key)}
                className="cursor-pointer"
              >
                {doc.title}
              </Button>
            ))}
            <Button
              type="button"
              size="sm"
              role="tab"
              aria-selected={selectedDoc === "changelog"}
              variant={selectedDoc === "changelog" ? "default" : "outline"}
              onClick={() => setSelectedDoc("changelog")}
              className="cursor-pointer"
            >
              {t("installers.changelogTab")}
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          {selectedDoc === "changelog" ? (
            <pre className="max-h-[55vh] overflow-auto whitespace-pre-wrap break-words rounded-md border border-border bg-muted/30 p-4 font-mono text-xs leading-relaxed">
              {bundle.changelog}
            </pre>
          ) : docQuery.isLoading ? (
            <p className="py-6 text-center text-sm text-muted-foreground" role="status">
              {t("installers.loadingDoc")}
            </p>
          ) : docQuery.isError || !docQuery.data ? (
            <p className="py-6 text-center text-sm text-destructive" role="alert">
              {t("installers.docLoadFailed")}
            </p>
          ) : (
            <pre className="max-h-[55vh] overflow-auto whitespace-pre-wrap break-words rounded-md border border-border bg-muted/30 p-4 font-mono text-xs leading-relaxed">
              {docQuery.data.content}
            </pre>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
