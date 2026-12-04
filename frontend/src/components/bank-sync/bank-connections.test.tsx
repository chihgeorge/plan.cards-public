// Value: protects=Reconnect opens Link in update mode for that item and marks it reconnected only after Link finishes; fails_when=item id is dropped (a new Plaid Item is created) or reconnected is posted when the person closes Link; why_new=bank-connections had no test; seam=none; no_claim=Plaid Link itself and the server (api and plaid-link mocked)
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import type { PlaidItem } from "@/types";

const item: PlaidItem = {
  id: 4, profile_id: 1, institution_name: "Chase", status: "login_required", last_synced_at: null, created_at: "",
};
const getPlaidItems = vi.hoisted(() => vi.fn());
const createPlaidLinkToken = vi.hoisted(() => vi.fn(async () => ({ link_token: "link-update" })));
const markPlaidReconnected = vi.hoisted(() => vi.fn(async () => undefined));
const openPlaidLink = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()), getPlaidItems, createPlaidLinkToken, markPlaidReconnected,
}));
vi.mock("@/lib/plaid-link", () => ({ openPlaidLink }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("@/hooks/use-app-store", () => {
  const state = { profiles: [{ id: 1, name: "George" }], refresh: vi.fn() };
  return { useAppStore: (selector: (s: typeof state) => unknown) => selector(state) };
});

import { BankConnections } from "./bank-connections";

beforeEach(() => {
  vi.clearAllMocks();
  getPlaidItems.mockResolvedValue([item]);
});

test("reconnect opens Link for that item, then marks it reconnected", async () => {
  openPlaidLink.mockResolvedValue({ publicToken: "public-unused", institutionName: "Chase" });
  render(<BankConnections />);
  expect(await screen.findByText("The bank needs you to sign in again")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Reconnect" }));
  await waitFor(() => expect(markPlaidReconnected).toHaveBeenCalledWith(4));
  expect(createPlaidLinkToken).toHaveBeenCalledWith(1, 4);
  expect(openPlaidLink).toHaveBeenCalledWith("link-update");
});

test("closing Link without finishing leaves the item as it was", async () => {
  openPlaidLink.mockResolvedValue(null);
  render(<BankConnections />);
  fireEvent.click(await screen.findByRole("button", { name: "Reconnect" }));
  await waitFor(() => expect(openPlaidLink).toHaveBeenCalled());
  await waitFor(() => expect(screen.getByRole("button", { name: "Reconnect" })).toBeEnabled());
  expect(markPlaidReconnected).not.toHaveBeenCalled();
});
