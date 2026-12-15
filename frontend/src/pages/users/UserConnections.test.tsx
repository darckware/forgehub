import { fireEvent, render, screen } from "@testing-library/react";
import { vi, it, expect, beforeEach } from "vitest";
import UserConnections from "./UserConnections";

const mutate = vi.fn();
const blockIpMutate = vi.fn();

vi.mock("./useUserConnections", () => ({
  useUserConnections: () => ({
    query: {
      data: [
        {
          id: "session-1",
          is_active: true,
          is_current: true,
          expires_at: "2099-01-01T00:00:00Z",
          last_activity_at: "2026-01-01T00:00:00Z",
          ip_address: "177.38.101.244",
          user_agent: "Test browser",
          device_summary: "Test browser",
          agent_name: null,
        },
        {
          id: "session-2",
          is_active: true,
          is_current: false,
          expires_at: "2099-01-01T00:00:00Z",
          last_activity_at: "2026-01-01T00:00:00Z",
          ip_address: "203.0.113.99",
          user_agent: "Mozilla/5.0 (Linux; Android 15) Chrome/158.0 ForgeHubAndroid/1",
          device_summary: null,
          agent_name: null,
        },
      ],
    },
    revoke: { mutate, isPending: false },
    blockIp: { mutate: blockIpMutate, isPending: false, reset: vi.fn() },
  }),
}));

beforeEach(() => {
  mutate.mockReset();
  blockIpMutate.mockReset();
});

it("confirms before ending a connection and shows public IPs with status", () => {
  render(<UserConnections userId="user-1" />);
  expect(screen.getByText("177.38.101.244")).toBeInTheDocument();
  expect(screen.getByText("203.0.113.99")).toBeInTheDocument();
  expect(screen.getByText("Android 15 · ForgeHub App")).toBeInTheDocument();

  const endButtons = screen.getAllByRole("button", { name: "users.connections.end" });
  fireEvent.click(endButtons[0]);
  expect(mutate).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "confirmDialog.defaultConfirm" }));
  expect(mutate).toHaveBeenCalledWith("session-1", expect.any(Object));
});

it("disables blocking the current session IP and confirms blocking another IP", () => {
  render(<UserConnections userId="user-1" />);
  const blockButtons = screen.getAllByRole("button", { name: "Bloquear IP" });
  expect(blockButtons[0]).toBeDisabled();
  expect(blockButtons[1]).not.toBeDisabled();

  fireEvent.click(blockButtons[1]);
  expect(blockIpMutate).not.toHaveBeenCalled();
  const confirmButtons = screen.getAllByRole("button", { name: "Bloquear IP" });
  fireEvent.click(confirmButtons[confirmButtons.length - 1]);
  expect(blockIpMutate).toHaveBeenCalledWith("203.0.113.99", expect.any(Object));
});
