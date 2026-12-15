// Value: protects=the Connected apps section lists grants, shows a new token once, and revokes only after the confirm; fails_when=the token is not shown after create, revoke fires without the confirm, or a write-scope grant reads as read-only; why_new=new component; seam=@/lib/api mocked; no_claim=that account-menu shows the section only when mcp_enabled
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import type { McpGrant } from "@/types";

const api = vi.hoisted(() => ({
  API_BASE: "",
  getMcpGrants: vi.fn(),
  createMcpToken: vi.fn(),
  revokeMcpGrant: vi.fn(),
}));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock("@/lib/api", () => api);
vi.mock("sonner", () => ({ toast }));

import { ConnectedApps } from "./connected-apps";

const grant = (over: Partial<McpGrant> = {}): McpGrant => ({
  id: 1, label: "Claude", scopes: ["credits:read"], profile_ids: null,
  created_at: "2026-12-09T10:00:00", expires_at: "2027-03-09T10:00:00", last_used_at: null, ...over,
});

beforeEach(() => {
  vi.clearAllMocks();
});

test("empty state, then a created token is shown once", async () => {
  api.getMcpGrants.mockResolvedValueOnce([]).mockResolvedValueOnce([grant()]);
  api.createMcpToken.mockResolvedValue({ ...grant(), token: "pcmp_abc" });
  render(<ConnectedApps />);
  expect(await screen.findByText("No apps connected yet.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Create personal token" }));
  expect(api.createMcpToken).toHaveBeenCalledWith("Claude", false);
  expect(await screen.findByTestId("new-token")).toHaveTextContent("pcmp_abc");
  expect(screen.getByText("This token is shown only now. Copy it into Claude.")).toBeInTheDocument();
  expect(await screen.findByText("Never used")).toBeInTheDocument();
});

test("lists scopes and profiles", async () => {
  api.getMcpGrants.mockResolvedValue([
    grant({ id: 1, label: "Reader" }),
    grant({ id: 2, label: "Writer", scopes: ["credits:read", "credits:write"], profile_ids: [3], last_used_at: "2026-12-09T11:00:00" }),
  ]);
  render(<ConnectedApps />);
  expect(await screen.findByText("Read credits · All profiles")).toBeInTheDocument();
  expect(screen.getByText("Read credits · Record usage · 1 profiles")).toBeInTheDocument();
});

test("revoke asks first, then calls the API", async () => {
  api.getMcpGrants.mockResolvedValueOnce([grant()]).mockResolvedValueOnce([]);
  api.revokeMcpGrant.mockResolvedValue(undefined);
  render(<ConnectedApps />);
  await userEvent.click(await screen.findByRole("button", { name: "Revoke" }));
  expect(api.revokeMcpGrant).not.toHaveBeenCalled();
  expect(screen.getByText("Revoke access for Claude?")).toBeInTheDocument();
  const buttons = screen.getAllByRole("button", { name: "Revoke" });
  await userEvent.click(buttons[buttons.length - 1]);
  await waitFor(() => expect(api.revokeMcpGrant).toHaveBeenCalledWith(1));
  expect(await screen.findByText("No apps connected yet.")).toBeInTheDocument();
});

// Value: protects=a failed load or create shows an error toast, shows no token and re-enables the create button; fails_when=the catch paths are removed or the button stays disabled after an error; why_new=only happy paths were tested; seam=@/lib/api mocked; no_claim=the real server's error responses
test("load and create failures show errors and leave the form usable", async () => {
  api.getMcpGrants.mockRejectedValueOnce(new Error("500")).mockResolvedValue([]);
  api.createMcpToken.mockRejectedValue(new Error("500"));
  render(<ConnectedApps />);
  expect(await screen.findByText("No apps connected yet.")).toBeInTheDocument();
  expect(toast.error).toHaveBeenCalledWith("Couldn't load connected apps.");
  const create = screen.getByRole("button", { name: "Create personal token" });
  await userEvent.click(create);
  await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Couldn't create the token."));
  expect(screen.queryByTestId("new-token")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Create personal token" })).toBeEnabled();
});

// Value: protects=the connector URL points at the backend origin when the browser calls it directly; fails_when=the URL ignores API_BASE; why_new=only the same-origin URL was rendered; seam=@/lib/api mocked; no_claim=that Claude reaches that origin
test("connector URL uses API_BASE when the backend has its own origin", async () => {
  api.API_BASE = "https://api.example.test";
  api.getMcpGrants.mockResolvedValue([]);
  try {
    render(<ConnectedApps />);
    expect(await screen.findByTitle("https://api.example.test/api/mcp")).toBeInTheDocument();
  } finally {
    api.API_BASE = "";
  }
});

test("the checkbox asks for a token that can record usage", async () => {
  api.getMcpGrants.mockResolvedValue([]);
  api.createMcpToken.mockResolvedValue({ ...grant(), token: "pcmp_w" });
  render(<ConnectedApps />);
  await screen.findByText("No apps connected yet.");
  await userEvent.click(screen.getByRole("checkbox", { name: "Also let it record credit usage you report" }));
  await userEvent.click(screen.getByRole("button", { name: "Create personal token" }));
  expect(api.createMcpToken).toHaveBeenCalledWith("Claude", true);
});

test("shows the week's writes, newest first", async () => {
  api.getMcpGrants.mockResolvedValue([grant({
    scopes: ["credits:read", "credits:write"], writes_7d: 2,
    recent_writes: [
      { benefit_name: "Uber Cash", delta_cents: 1500, created_at: "2026-12-08T09:00:00" },
      { benefit_name: null, delta_cents: -250, created_at: "2026-12-07T09:00:00" },
    ],
  })]);
  render(<ConnectedApps />);
  expect(await screen.findByText("2 writes in the last 7 days")).toBeInTheDocument();
  const items = screen.getByTestId("recent-writes-1").querySelectorAll("li");
  expect(items[0].textContent).toContain("Uber Cash +$15");
  expect(items[1].textContent).toContain("Deleted credit -$2.50");
});
