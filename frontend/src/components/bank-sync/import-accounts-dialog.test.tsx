// Value: protects=the import screen pre-links an account to the card with the same last digits and posts it as a link row, skips accounts already linked, sends a blank open date as null for the server to estimate, and the card search narrows to the bank's issuer; fails_when=the suggestion is ignored, a linked account is re-sent, a blank date blocks Save or goes out as an empty string, or the search drops the chosen card; why_new=new dialog; seam=none; no_claim=Plaid Link and server validation (api module mocked)
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { PlaidItemAccounts } from "@/types";

const importPlaidAccounts = vi.hoisted(() => vi.fn(async () => []));
const getTemplates = vi.hoisted(() => vi.fn(async () => []));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()), importPlaidAccounts, getTemplates,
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

import type { CardTemplate } from "@/types";
import { filterTemplates, ImportAccountsDialog } from "./import-accounts-dialog";

const item = { id: 4, profile_id: 1, institution_name: "Chase", status: "ok" as const, last_synced_at: null, created_at: "",
  history_days: 730 };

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

test("a new card can go without an open date: the server estimates it", async () => {
  const data: PlaidItemAccounts = {
    item,
    accounts: [{ account_id: "a3", name: "Ink", mask: "2222", credit_limit: null, linked_card_id: null,
      suggestion: { kind: "template", card_id: null, template_id: "chase/ink", name: "Ink Business" } }],
  };
  render(<ImportAccountsDialog data={data} onClose={vi.fn()} onImported={vi.fn()} />);
  expect(screen.getByText(/estimated from the oldest transaction/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(importPlaidAccounts).toHaveBeenCalledWith(4, [
      { account_id: "a3", action: "create", template_id: "chase/ink", open_date: null }]));
});

test("an older connection (90 days of history) needs the open date", () => {
  const data: PlaidItemAccounts = {
    item: { ...item, history_days: null },
    accounts: [{ account_id: "a3", name: "Ink", mask: "2222", credit_limit: null, linked_card_id: null,
      suggestion: { kind: "template", card_id: null, template_id: "chase/ink", name: "Ink Business" } }],
  };
  render(<ImportAccountsDialog data={data} onClose={vi.fn()} onImported={vi.fn()} />);
  expect(screen.queryByText(/estimated from the oldest transaction/)).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
});

test("card search: the bank's issuer by default, any card by name, the chosen one kept", () => {
  const t = (id: string, name: string, issuer: string) => ({ id, name, issuer }) as CardTemplate;
  const all = [t("chase/ink", "Ink Business", "Chase"), t("chase/csp", "Sapphire Preferred", "Chase"),
    t("amex/gold", "Gold Card", "Amex")];
  expect(filterTemplates(all, "", "Chase", "").map((x) => x.id)).toEqual(["chase/ink", "chase/csp"]);
  expect(filterTemplates(all, "", "Some Credit Union", "").length).toBe(3);
  expect(filterTemplates(all, "gold", "Chase", "chase/ink").map((x) => x.id)).toEqual(["chase/ink", "amex/gold"]);
  // Value (extension, added by the coverage audit): protects=an unknown bank with a suggested card still lists every card; fails_when=the `keep ? 1 : 0` guard becomes `> 0`, leaving only the suggestion; why_new=no row had keep set with no issuer match; seam=none; no_claim=none beyond protects
  expect(filterTemplates(all, "", "Some Credit Union", "amex/gold").length).toBe(3);
  // Value (extension, added by the coverage audit): protects=with no search, the issuer's card closest to the bank's account name is listed first; fails_when=accountName is not passed or not ranked; why_new=no row passed an account name; seam=none; no_claim=none beyond protects
  expect(filterTemplates(all, "", "Chase", "", "SAPPHIRE PREF").map((x) => x.id)).toEqual(["chase/csp", "chase/ink"]);
  // "American Express" is Amex, as in the backend's issuer aliases.
  expect(filterTemplates(all, "", "American Express", "").map((x) => x.id)).toEqual(["amex/gold"]);
  // Whole words: "Citizens" is not Citi; an unknown bank keeps the chosen card first.
  const citi = [...all, t("citi/dc", "Double Cash", "Citi")];
  expect(filterTemplates(citi, "", "Citizens", "citi/dc").map((x) => x.id)[0]).toBe("citi/dc");
  expect(filterTemplates(citi, "", "Citizens", "").length).toBe(4);
});
