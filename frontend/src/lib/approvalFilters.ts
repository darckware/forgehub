/** Filters of the Aprovações tab (MSG-086). The task queue is filtered by the server; Moodle, mission
 * decisions and task completions come whole, so the same rules are applied here. */
export interface ApprovalFilters {
  search: string;
  /** Context key ("project:<id>", "area:<name>", "unclassified") or "all". */
  context: string;
  /** Agent id or "all". */
  agent: string;
  /** ISO instants, as sent to the server. */
  from?: string;
  to?: string;
}
export interface ApprovalFacts {
  number?: number;
  /** Anything searchable: strings are matched, objects and arrays by their values. */
  text: unknown[];
  context: string;
  agentId?: string | null;
  createdAt?: string | null;
}

export const contextKey = (projectId?: string | null, area?: string | null) =>
  projectId ? `project:${projectId}` : area ? `area:${area}` : "unclassified";

export const hasApprovalFilters = (filters: ApprovalFilters) =>
  Boolean(filters.search.trim() || filters.from || filters.to) || filters.context !== "all" || filters.agent !== "all";

function includesText(value: unknown, term: string): boolean {
  if (value === null || value === undefined) return false;
  if (typeof value === "object") return Object.values(value).some(entry => includesText(entry, term));
  return String(value).toLowerCase().includes(term);
}

/** An item without the fact a filter asks for doesn't match; the screen says how many were left out. */
export function matchesApproval(filters: ApprovalFilters, facts: ApprovalFacts): boolean {
  const term = filters.search.trim().replace(/^#/, "").toLowerCase();
  if (term && !(/^\d+$/.test(term) && facts.number === Number(term)) && !includesText(facts.text, term)) return false;
  if (filters.context !== "all" && facts.context !== filters.context) return false;
  if (filters.agent !== "all" && facts.agentId !== filters.agent) return false;
  if (filters.from || filters.to) {
    const created = facts.createdAt ? new Date(facts.createdAt).getTime() : NaN;
    if (!Number.isFinite(created)) return false;
    if (filters.from && created < new Date(filters.from).getTime()) return false;
    if (filters.to && created > new Date(filters.to).getTime()) return false;
  }
  return true;
}
