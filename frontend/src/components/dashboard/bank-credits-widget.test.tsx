// Value: protects=bank credits the sync couldn't match show up for review, "Not a benefit" removes one, Apply waits for a benefit, and the widget hides when empty; fails_when=the list doesn't render, dismiss calls the wrong id, or Apply can post without a benefit; why_new=new widget; seam=none; no_claim=server matching (api module mocked)
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { BankCreditReview } from "@/types";

const row: BankCreditReview = {
  id: 5, card_id: 7, card_name: "Gold", name: "grubhub credit", amount: 1000,
  posted_date: "2026-11-10", benefits: [{ id: 3, benefit_name: "Dining credit" }],
};
const getBankCreditReview = vi.hoisted(() => vi.fn());
const dismissBankCredit = vi.hoisted(() => vi.fn(async () => undefined));
const assignBankCredit = vi.hoisted(() => vi.fn(async () => undefined));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()), getBankCreditReview, dismissBankCredit, assignBankCredit,
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("@/hooks/use-app-store", () => {
  const state = { refresh: vi.fn() };
  return { useAppStore: (selector: (s: typeof state) => unknown) => selector(state) };
});

import { BankCreditsWidget } from "./bank-credits-widget";

test("lists a credit to review and removes it on Not a benefit", async () => {
  getBankCreditReview.mockResolvedValue([row]);
  render(<BankCreditsWidget />);
  expect(await screen.findByText("Review bank credits")).toBeInTheDocument();
  expect(screen.getByText(/\$10/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Apply" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Not a benefit" }));
  await waitFor(() => expect(dismissBankCredit).toHaveBeenCalledWith(5));
  await waitFor(() => expect(screen.queryByText("Review bank credits")).not.toBeInTheDocument());
  expect(assignBankCredit).not.toHaveBeenCalled();
});

test("renders nothing when there is nothing to review or sync is off", async () => {
  getBankCreditReview.mockRejectedValue(new Error("Not found"));
  const { container } = render(<BankCreditsWidget />);
  await waitFor(() => expect(getBankCreditReview).toHaveBeenCalled());
  expect(container).toBeEmptyDOMElement();
});
