import { describe, expect, it } from "vitest";
import { contextKey, hasApprovalFilters, matchesApproval, type ApprovalFilters } from "./approvalFilters";

const none: ApprovalFilters = { search: "", context: "all", agent: "all" };
const facts = { number: 412, text: ["Trocar turma", { rows: [{ full_name: "João Ávila" }] }], context: "area:Moodle", agentId: "a-1",
  createdAt: "2026-12-10T12:00:00Z" };

describe("approval filters (MSG-086)", () => {
  it.each<[string, Partial<ApprovalFilters>, boolean]>([
    ["no filter", {}, true], ["number", { search: "#412" }, true], ["part of a number", { search: "41" }, false],
    ["nested text, any case", { search: "joão" }, true], ["field names are not content", { search: "full_name" }, false],
    ["context", { context: "area:Moodle" }, true], ["other context", { context: "unclassified" }, false],
    ["agent", { agent: "a-1" }, true], ["other agent", { agent: "a-2" }, false],
    ["inside the dates", { from: "2026-12-10T00:00:00Z", to: "2026-12-10T23:59:59Z" }, true],
    ["before", { from: "2026-12-11T00:00:00Z" }, false], ["after", { to: "2026-12-09T00:00:00Z" }, false],
  ])("%s", (_, filters, expected) => expect(matchesApproval({ ...none, ...filters }, facts)).toBe(expected));
  it("an item without the date or agent asked for doesn't match", () => {
    expect(matchesApproval({ ...none, from: "2026-12-01T00:00:00Z" }, { text: [], context: "unclassified" })).toBe(false);
    expect(matchesApproval({ ...none, agent: "a-1" }, { text: [], context: "unclassified" })).toBe(false);
  });
  it("knows when a filter is on and names contexts as the server does", () => {
    expect(hasApprovalFilters(none)).toBe(false); expect(hasApprovalFilters({ ...none, search: " " })).toBe(false);
    expect(hasApprovalFilters({ ...none, agent: "a-1" })).toBe(true);
    expect([contextKey("p", "x"), contextKey(null, "x"), contextKey()]).toEqual(["project:p", "area:x", "unclassified"]);
  });
});
