// Value: protects=with the card vault off, the Edit Card form has no stored Card details block and opening it never calls getCardSecrets; fails_when=the vaultEnabled check is removed from the edit-form effect or from the block, so every edit fires a doomed request; why_new=no test rendered the card detail panel, and api.test.ts cannot see what this component calls; seam=none; no_claim=the vault-on block, or saving the edit form (api module mocked)
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import type { Card } from "@/types";

const getCardSecrets = vi.hoisted(() => vi.fn(async () => []));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), getCardSecrets }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock("@/hooks/use-app-store", () => {
  const state = { cardVaultEnabled: false, timezone: "", profiles: [], cards: [] };
  return {
    useAppStore: Object.assign(
      (selector?: (s: typeof state) => unknown) => (selector ? selector(state) : state),
      { getState: () => state }
    ),
  };
});

import { CardDetailContent } from "./card-detail-content";

const card: Card = {
  id: 7, profile_id: 1, template_id: null, template_version_id: null, card_image: null,
  card_name: "Test Card", last_digits: null, issuer: "Chase", network: "Visa", card_type: "personal",
  status: "active", open_date: "2026-01-15", close_date: null, annual_fee: 95, annual_fee_date: null,
  credit_limit: null, custom_notes: null, custom_tags: null, spend_reminder_enabled: false,
  spend_requirement: null, spend_deadline: null, spend_reminder_notes: null, signup_bonus_amount: null,
  signup_bonus_type: null, signup_bonus_earned: false, created_at: "2026-01-15T00:00:00",
  updated_at: "2026-01-15T00:00:00", events: [], bonuses: [],
};

test("vault off: the edit form opens without a Card details block or a secrets lookup", async () => {
  Element.prototype.scrollIntoView = () => {}; // jsdom has none; the form scrolls itself into view
  const user = userEvent.setup();
  render(<CardDetailContent card={card} onUpdated={() => {}} />);

  await user.click(screen.getByRole("button", { name: "Edit Card" }));

  expect(await screen.findByRole("heading", { name: "Edit Card" })).toBeInTheDocument();
  expect(screen.queryByText("Card details")).not.toBeInTheDocument();
  expect(screen.queryByText(/Checking for stored details/)).not.toBeInTheDocument();
  expect(getCardSecrets).not.toHaveBeenCalled();
});

// Value (added by the coverage audit): protects=a bank-import estimated open date shows "(estimated)" after the date, and an owner-set date does not; fails_when=the open_date_estimated check is dropped or inverted in the Opened row; why_new=no test rendered the Opened row; seam=none; no_claim=the API returning the flag (backend test_plaid.py covers that)
test("the Opened row marks a bank-import estimate and nothing else", () => {
  const { unmount } = render(<CardDetailContent card={{ ...card, open_date_estimated: true }} onUpdated={() => {}} />);
  expect(screen.getByText(/\(estimated\)/)).toBeInTheDocument();
  unmount();
  render(<CardDetailContent card={card} onUpdated={() => {}} />);
  expect(screen.queryByText(/\(estimated\)/)).not.toBeInTheDocument();
});
