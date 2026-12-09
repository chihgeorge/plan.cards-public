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
const updateBenefitUsage = vi.hoisted(() => vi.fn(async () => ({})));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()), getCardBenefits, createCardBenefit, updateCardBenefit, updateBenefitUsage,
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

// Value: protects=used-up and retired credits sink below the ones still open, each group in API order; fails_when=the sort is dropped, inverted, ignores retired, or reorders within a group; why_new=the owner asked to see unused credits first; seam=none; no_claim=spend thresholds (own list)
test("fully used credits are listed after the ones still open", async () => {
  getCardBenefits.mockResolvedValue([
    benefit({ id: 1, benefit_name: "Used Up", amount_used: 1500 }),
    benefit({ id: 2, benefit_name: "Still Open", amount_used: 0 }),
    benefit({ id: 3, benefit_name: "Gone Credit", amount_used: 0, retired: true }),
    benefit({ id: 4, benefit_name: "Also Open", amount_used: 500 }),
  ]);
  render(<BenefitsSection card={card} accentTint="" onUpdated={() => {}} expanded onToggleExpand={() => {}} onExpand={() => {}} />);
  await screen.findByText("Still Open");
  // Open ones keep API order; used-up and retired keep API order among themselves.
  const order = ["Still Open", "Also Open", "Used Up", "Gone Credit"].map((n) => screen.getByText(n));
  for (let i = 1; i < order.length; i++) {
    expect(order[i - 1].compareDocumentPosition(order[i]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  }
});

// Value: protects=the card-level line sums credits used this year without spend thresholds and shows the annual fee converted from dollars; fails_when=spend thresholds are summed in, the fee is shown as cents ($6.95) or unconverted, or the line shows on an all-threshold card; why_new=no test of the card total line; seam=none; no_claim=used_this_year math (server-side, covered in test_benefit_history.py)
test("card total counts credits but not spend thresholds, with the annual fee in dollars", async () => {
  getCardBenefits.mockResolvedValue([
    benefit({ id: 1, benefit_name: "Uber Cash", used_this_year: 12000 }),
    benefit({ id: 2, benefit_name: "Hotel Credit", used_this_year: 5050 }),
    benefit({ id: 3, benefit_name: "Spend 4k", benefit_type: "spend_threshold", used_this_year: 400000 }),
  ]);
  const { unmount } = render(<BenefitsSection card={{ ...card, annual_fee: 695 }} accentTint="" onUpdated={() => {}} expanded onToggleExpand={() => {}} onExpand={() => {}} />);
  expect(await screen.findByText("Credits used this year: $170.50 · Annual fee: $695")).toBeInTheDocument();
  unmount();

  render(<BenefitsSection card={{ ...card, annual_fee: null }} accentTint="" onUpdated={() => {}} expanded onToggleExpand={() => {}} onExpand={() => {}} />);
  expect(await screen.findByText("Credits used this year: $170.50")).toBeInTheDocument();
});

test("a card with only spend thresholds shows no credits-used line", async () => {
  getCardBenefits.mockResolvedValue([benefit({ id: 3, benefit_name: "Spend 4k", benefit_type: "spend_threshold", used_this_year: 400000 })]);
  render(<BenefitsSection card={{ ...card, annual_fee: 95 }} accentTint="" onUpdated={() => {}} expanded onToggleExpand={() => {}} onExpand={() => {}} />);
  await waitFor(() => expect(getCardBenefits).toHaveBeenCalled());
  await screen.findAllByText(/Spend 4k/);
  expect(screen.queryByText(/Credits used this year/)).not.toBeInTheDocument();
});

// Value: protects=saving a period in the per-credit history refetches the card's benefits and tells the page, so the year totals on screen update; fails_when=onSaved stops calling getCardBenefits or onUpdated, leaving the old total shown; why_new=benefit-history.test stubs onSaved; seam=none; no_claim=the server's recomputed total (api mocked)
test("saving a period in a credit's history refreshes the year totals and notifies the page", async () => {
  getCardBenefits.mockReset();
  getCardBenefits
    .mockResolvedValueOnce([benefit({ used_this_year: 1000 })])
    .mockResolvedValue([benefit({ used_this_year: 1500 })]);
  const onUpdated = vi.fn();
  render(<BenefitsSection card={card} accentTint="" onUpdated={onUpdated} expanded onToggleExpand={() => {}} onExpand={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: "Used this year: $10" }));
  fireEvent.change(screen.getByLabelText(/^Dollars of Uber Cash used in the period starting/), { target: { value: "15" } });
  fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);

  await waitFor(() => expect(updateBenefitUsage).toHaveBeenCalledWith(7, 1, { amount_used: 1500, period_start: "2026-12-01" }));
  expect(await screen.findByText("Credits used this year: $15")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Used this year: $15" })).toBeInTheDocument();
  expect(onUpdated).toHaveBeenCalledTimes(1);
});

// Value: protects=the card page's Add and mark-full buttons send the period the page showed; fails_when=period_start is dropped,
// so a page left open past a reset writes into the new period; why_new=only the history editor's save was checked; seam=none; no_claim=server 409 (api mocked)
test("Add and mark-full send the shown period with the new total", async () => {
  getCardBenefits.mockResolvedValue([benefit({})]);
  updateBenefitUsage.mockClear();
  render(<BenefitsSection card={card} accentTint="" onUpdated={() => {}} expanded onToggleExpand={() => {}} onExpand={() => {}} />);
  fireEvent.change(await screen.findByLabelText("Dollars to add to Uber Cash"), { target: { value: "2" } });
  fireEvent.click(screen.getByRole("button", { name: "Add usage to Uber Cash" }));
  await waitFor(() => expect(updateBenefitUsage).toHaveBeenCalledWith(7, 1, { amount_used: 1200, period_start: "2026-12-01" }));
  fireEvent.click(await screen.findByRole("button", { name: "Mark Uber Cash as fully used" }));
  await waitFor(() => expect(updateBenefitUsage).toHaveBeenCalledWith(7, 1, { amount_used: 1500, period_start: "2026-12-01" }));
});
