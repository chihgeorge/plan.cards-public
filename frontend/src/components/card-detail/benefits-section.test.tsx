// Value: protects=benefit amounts arrive from the API in cents and render as dollars ("$15", "$7.50"); fails_when=a cents value is formatted as dollars (shows "$1,500") or sub-dollar cents are dropped; why_new=amounts moved from whole dollars to cents; seam=none; no_claim=editing or saving a benefit (api module mocked)
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { Card, CardBenefit } from "@/types";

const benefit = (over: Partial<CardBenefit>): CardBenefit => ({
  id: 1, card_id: 7, benefit_name: "Uber Cash", benefit_amount: 1500, frequency: "monthly",
  reset_type: "calendar", benefit_type: "credit", from_template: false, retired: false,
  notes: null, amount_used: 1000, period_start: "2026-12-01", period_end: "2026-12-31",
  days_until_reset: 29, reset_label: null, created_at: "2026-01-15T00:00:00", used_this_year: 0,
  ...over,
});

const getCardBenefits = vi.hoisted(() => vi.fn());
const createCardBenefit = vi.hoisted(() => vi.fn(async () => ({})));
const updateCardBenefit = vi.hoisted(() => vi.fn(async () => ({})));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()), getCardBenefits, createCardBenefit, updateCardBenefit,
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));

import { BenefitsSection } from "./benefits-section";

const card = { id: 7, template_id: null, card_name: "Test Card" } as Card;

test("whole-dollar cents render exactly as the old dollar values did", async () => {
  getCardBenefits.mockResolvedValue([benefit({})]);
  render(<BenefitsSection card={card} accentTint="" onUpdated={() => {}} expanded onToggleExpand={() => {}} onExpand={() => {}} />);
  expect(await screen.findByText("$10 / $15")).toBeInTheDocument();
});

test("750 cents renders as $7.50", async () => {
  getCardBenefits.mockResolvedValue([benefit({ benefit_amount: 750, amount_used: 0 })]);
  render(<BenefitsSection card={card} accentTint="" onUpdated={() => {}} expanded onToggleExpand={() => {}} onExpand={() => {}} />);
  expect(await screen.findByText("$0 / $7.50")).toBeInTheDocument();
});

// Value: protects=add form sends cents and rejects sub-cent input; fails_when=parse reverts to whole dollars or skips x100;
// why_new=only render tested; seam=none; no_claim=server acceptance (api mocked)
test("adding a $7.50 benefit sends 750 cents; 1.234 is rejected without an API call", async () => {
  getCardBenefits.mockResolvedValue([]);
  createCardBenefit.mockClear();
  render(<BenefitsSection card={card} accentTint="" onUpdated={() => {}} expanded onToggleExpand={() => {}} onExpand={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add" }));
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Dining Credit" } });
  const amount = screen.getByLabelText("Amount ($)");

  fireEvent.change(amount, { target: { value: "1.234" } });
  fireEvent.click(screen.getByRole("button", { name: "Add Benefit" }));
  expect(await screen.findByText("Amount must be a positive dollar amount")).toBeInTheDocument();
  expect(createCardBenefit).not.toHaveBeenCalled();

  fireEvent.change(amount, { target: { value: "7.50" } });
  fireEvent.click(screen.getByRole("button", { name: "Add Benefit" }));
  await waitFor(() => expect(createCardBenefit).toHaveBeenCalledWith(7, expect.objectContaining({ benefit_amount: 750 })));
});

// Value: protects=edit prefill/save round-trips cents; fails_when=prefill shows 750 or save sends dollars;
// why_new=no edit test; seam=none; no_claim=server acceptance (api mocked)
test("editing a 750-cent benefit prefills 7.5 and saves 750 cents", async () => {
  getCardBenefits.mockResolvedValue([benefit({ benefit_amount: 750, amount_used: 0 })]);
  updateCardBenefit.mockClear();
  render(<BenefitsSection card={card} accentTint="" onUpdated={() => {}} expanded onToggleExpand={() => {}} onExpand={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: "Edit Uber Cash" }));
  expect(screen.getByLabelText("Amount ($)")).toHaveValue(7.5);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(updateCardBenefit).toHaveBeenCalledWith(7, 1, expect.objectContaining({ benefit_amount: 750 })));
});
