import { renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useDecisionsTotal } from "./useDecisionsTotal";

const work = vi.fn();
vi.mock("./useDemands", () => ({ useAgentWork: (params: { view: string }) => work(params) }));
vi.mock("./useGovernance", () => ({ useGovernedApprovalRequests: () => ({ data: [{ target_type: "project_task" }, { target_type: "other" }] }) }));
vi.mock("./useOperationsViewModel", () => ({ usePendingQuestions: () => ({ data: [{ status: "pending" }, { status: "answered" }] }) }));
vi.mock("./useAgentSecurity", () => ({ useAgentSecurity: () => ({ data: { agents: [{ agent_id: "a" }], blocked: 1, contaminated: 0 } }) }));
vi.mock("./useMissions", () => ({ missionDecisionsKey: ["missions", "pending-decisions"] }));
vi.mock("@/store/authStore", () => ({ useAuthStore: (pick: (state: unknown) => unknown) => pick({ user: { is_admin: true } }) }));
vi.mock("@tanstack/react-query", () => ({
  useQuery: ({ queryKey }: { queryKey: readonly string[] }) => ({ data: queryKey[0] === "personal" ? { items: [1] } : [1, 2] }),
}));

describe("useDecisionsTotal", () => {
  it("adds stuck, every approval source and the open questions, counting incubations apart", () => {
    work.mockImplementation(({ view }) => ({ data: { counts: view === "stuck" ? { stuck: 25, incubation: 9 } : { approvals_queue: 4 } } }));
    const { result } = renderHook(() => useDecisionsTotal());
    // approvals: 4 queue + 1 Moodle + 2 missions + 1 governed task approval
    expect(result.current).toEqual({ stuck: 25, approvals: 8, questions: 1, incubations: 9, security: 1, total: 35 });
  });
});
