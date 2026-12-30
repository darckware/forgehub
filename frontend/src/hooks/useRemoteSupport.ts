import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/lib/api";

export interface RemoteSupportFile {
  key: string;
  filename: string;
  relative_path: string;
  platform: "windows" | "linux";
  kind: "installer" | "rollback";
  title: string;
  description: string;
  size_bytes: number;
  sha256: string;
  checksum_valid: boolean;
}

export interface RemoteSupportDocSummary {
  key: string;
  title: string;
  filename: string;
}

export interface RemoteSupportInfo {
  version: string;
  checksums_valid: boolean;
  files: RemoteSupportFile[];
  docs: RemoteSupportDocSummary[];
  changelog: string;
}

export interface RemoteSupportDoc {
  key: string;
  title: string;
  filename: string;
  content: string;
}

export function useRemoteSupportInfo() {
  return useQuery({
    queryKey: ["remote-support", "info"],
    queryFn: () => apiClient.get<RemoteSupportInfo>("/api/v1/remote-support/info"),
  });
}

export function useRemoteSupportDoc(docKey: string | null) {
  return useQuery({
    queryKey: ["remote-support", "doc", docKey],
    queryFn: () => apiClient.get<RemoteSupportDoc>(`/api/v1/remote-support/docs/${docKey}`),
    enabled: Boolean(docKey),
  });
}

export function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function downloadRemoteSupportFile(fileKey: string) {
  const { blob, filename } = await apiClient.downloadFile(`/api/v1/remote-support/files/${fileKey}`);
  triggerBlobDownload(blob, filename);
}
