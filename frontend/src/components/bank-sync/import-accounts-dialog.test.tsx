// Value: protects=the import screen pre-links an account to the card with the same last digits and posts it as a link row, skips accounts already linked, and won't create a card without an open date; fails_when=the suggestion is ignored, a linked account is re-sent, or a create row goes out without open_date; why_new=new dialog; seam=none; no_claim=Plaid Link and server validation (api module mocked)
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { PlaidItemAccounts } from "@/types";

const importPlaidAccounts = vi.hoisted(() => vi.fn(async () => []));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()), importPlaidAccounts,
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("@/hooks/use-app-store", () => {
  const state = {
    cards: [
      { id: 12, profile_id: 1, card_name: "Sapphire", last_digits: "1111", plaid_linked: false },
      { id: 13, profile_id: 1, card_name: "Freedom", last_digits: "9999", plaid_linked: true },
    ],
  };
  return { useAppStore: (selector: (s: typeof state) => unknown) => selector(state) };
});

import { ImportAccountsDialog } from "./import-accounts-dialog";

const item = { id: 4, profile_id: 1, institution_name: "Chase", status: "ok" as const, last_synced_at: null, created_at: "" };

test("posts the suggested link and leaves linked accounts out", async () => {
  const data: PlaidItemAccounts = {
    item,
    accounts: [
      { account_id: "a1", name: "Sapphire", mask: "1111", credit_limit: null, linked_card_id: null,
        suggestion: { kind: "existing", card_id: 12, template_id: null, name: "Sapphire" } },
      { account_id: "a2", name: "Freedom", mask: "9999", credit_limit: null, linked_card_id: 13, suggestion: null },
    ],
  };
  const onImported = vi.fn();
  render(<ImportAccountsDialog data={data} onClose={vi.fn()} onImported={onImported} />);
  expect(screen.getByText(/linked to Freedom/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(importPlaidAccounts).toHaveBeenCalledWith(4, [{ account_id: "a1", action: "link", card_id: 12 }]));
  expect(onImported).toHaveBeenCalled();
});

test("a new card needs an open date before Save", () => {
  const data: PlaidItemAccounts = {
    item,
    accounts: [{ account_id: "a3", name: "Ink", mask: "2222", credit_limit: null, linked_card_id: null,
      suggestion: { kind: "template", card_id: null, template_id: "chase/ink", name: "Ink Business" } }],
  };
  render(<ImportAccountsDialog data={data} onClose={vi.fn()} onImported={vi.fn()} />);
  expect(screen.getByText("Open date (required)")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
});
