// Value: protects=dashboard credit tiles and the "remaining" header turn API cents into dollars ("$15", "$7.50"); fails_when=a cents value is formatted as dollars (shows "$1,500") or sub-dollar cents are dropped; why_new=amounts moved from whole dollars to cents; seam=none; no_claim=editing usage or the card vault (api module mocked)
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { BenefitSummaryItem } from "@/types";

const item = (over: Partial<BenefitSummaryItem>): BenefitSummaryItem => ({
  id: 1, card_id: 7, benefit_name: "Uber Cash", benefit_amount: 1500, frequency: "monthly",
  reset_type: "calendar", benefit_type: "credit", from_template: false, retired: false,
  notes: null, amount_used: 1000, period_start: "2026-12-01", period_end: "2026-12-31",
  days_until_reset: 29, reset_label: null, created_at: "2026-01-15T00:00:00", used_this_year: 0,
  card_name: "Test Card", issuer: "Amex", last_digits: null, template_id: null,
  card_image: null, profile_id: 1, profile_name: "Primary",
  ...over,
});

const getAllBenefits = vi.hoisted(() => vi.fn());
const getCardSecrets = vi.hoisted(() => vi.fn(async () => []));
const updateBenefitUsage = vi.hoisted(() => vi.fn(async () => ({})));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()), getAllBenefits, getCardSecrets, updateBenefitUsage,
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock("@/hooks/use-app-store", () => {
  const state = { selectedProfileId: "1", cards: [], authMode: "open" };
  return {
    useAppStore: Object.assign(
      (selector?: (s: typeof state) => unknown) => (selector ? selector(state) : state),
      { getState: () => state }
    ),
  };
});

import { toast } from "sonner";
import { CreditsWidget } from "./credits-widget";

test("whole-dollar cents render exactly as the old dollar values did", async () => {
  getAllBenefits.mockResolvedValue([item({})]);
  render(<CreditsWidget />);
  expect(await screen.findByText("$10 / $15")).toBeInTheDocument();
  expect(screen.getByText("$5 remaining")).toBeInTheDocument();
});

test("750 cents renders as $7.50", async () => {
  getAllBenefits.mockResolvedValue([item({ benefit_amount: 750, amount_used: 0 })]);
  render(<CreditsWidget />);
  expect(await screen.findByText("$0 / $7.50")).toBeInTheDocument();
  expect(screen.getByText("$7.50 remaining")).toBeInTheDocument();
});

// Value: protects=typing "7.50" in Add sends the new total in cents (1000 + 750 = 1750) to the API; fails_when=the input is parsed as whole dollars, rejected, or sent unscaled; why_new=other tests here cover display only; seam=none; no_claim=server acceptance (api module mocked)
test("adding $7.50 of usage posts the total in cents", async () => {
  getAllBenefits.mockResolvedValue([item({})]);
  render(<CreditsWidget />);
  const input = await screen.findByLabelText("Add to amount used for Uber Cash");
  fireEvent.change(input, { target: { value: "7.50" } });
  fireEvent.submit(input.closest("form")!);
  await waitFor(() => expect(updateBenefitUsage).toHaveBeenCalledWith(7, 1, { amount_used: 1750 }));
});

// Value: protects=blur no-change compare works in cents; fails_when=compare uses string vs cents and saves spuriously;
// why_new=no set-usage test; seam=none; no_claim=server acceptance (api mocked)
test("blurring the amount-used field saves only a changed value, in cents", async () => {
  getAllBenefits.mockResolvedValue([item({})]);
  updateBenefitUsage.mockClear();
  render(<CreditsWidget />);

  fireEvent.click(await screen.findByTitle("Edit amount used for Uber Cash"));
  const field = screen.getByLabelText("Amount used for Uber Cash");
  expect(field).toHaveValue(10);
  fireEvent.focusOut(field);
  await waitFor(() => expect(screen.queryByLabelText("Amount used for Uber Cash")).not.toBeInTheDocument());
  expect(updateBenefitUsage).not.toHaveBeenCalled();

  fireEvent.click(screen.getByTitle("Edit amount used for Uber Cash"));
  const field2 = screen.getByLabelText("Amount used for Uber Cash");
  fireEvent.change(field2, { target: { value: "10.5" } });
  fireEvent.focusOut(field2);
  await waitFor(() => expect(updateBenefitUsage).toHaveBeenCalledWith(7, 1, { amount_used: 1050 }));
});

// Value: protects=invalid input is rejected visibly; fails_when=null parse passes through or is silent;
// why_new=only valid add tested; seam=none; no_claim=none beyond protects
// "abc" cannot reach the handler: the field is type="number", so the browser (and jsdom) empties it.
// "1.234" is what a number field does let through and parseDollarsToCents rejects.
test("adding sub-cent usage toasts an error and makes no API call", async () => {
  getAllBenefits.mockResolvedValue([item({})]);
  updateBenefitUsage.mockClear();
  render(<CreditsWidget />);
  const input = await screen.findByLabelText("Add to amount used for Uber Cash");
  fireEvent.change(input, { target: { value: "1.234" } });
  fireEvent.submit(input.closest("form")!);
  await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Enter a dollar amount"));
  expect(updateBenefitUsage).not.toHaveBeenCalled();
});
