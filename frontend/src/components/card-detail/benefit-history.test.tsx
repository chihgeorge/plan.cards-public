// Value: protects=a credit's per-period record shows this year's total, and an edit of the current period goes to the usage endpoint while an ended period goes to history; fails_when=the two endpoints are swapped, cents are sent as dollars, or the year total is dropped; why_new=the card page had no way to see or correct an earlier period, or lower the current one; seam=none; no_claim=server acceptance (api mocked)
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { CardBenefit } from "@/types";

const updateBenefitUsage = vi.hoisted(() => vi.fn(async () => ({})));
const setBenefitHistory = vi.hoisted(() => vi.fn(async () => ({})));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()), updateBenefitUsage, setBenefitHistory,
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));

import { toast } from "sonner";
import { BenefitHistory } from "./benefit-history";

const benefit: CardBenefit = {
  id: 3, card_id: 7, benefit_name: "Hotel Credit", benefit_amount: 20000, frequency: "semi_annual",
  reset_type: "calendar", benefit_type: "credit", from_template: false, retired: false, notes: null,
  amount_used: 20000, period_start: "2026-07-01", period_end: "2026-12-31", days_until_reset: 23,
  reset_label: null, created_at: "2026-01-15T00:00:00", used_this_year: 27550,
  usage_history: [{ period_start: "2026-01-01", amount_used: 7550 }],
};

test("shows the year total; the current period saves to usage and an ended one to history, in cents", async () => {
  const onSaved = vi.fn();
  render(<BenefitHistory cardId={7} benefit={benefit} onSaved={onSaved} />);
  fireEvent.click(screen.getByRole("button", { name: "Used this year: $275.50" }));

  const [current, ended] = screen.getAllByLabelText(/^Dollars of Hotel Credit used in the period starting/);
  expect(current).toHaveValue(200);
  expect(ended).toHaveValue(75.5);
  const saves = screen.getAllByRole("button", { name: "Save" });

  fireEvent.change(current, { target: { value: "0" } });
  fireEvent.click(saves[0]);
  await waitFor(() => expect(updateBenefitUsage).toHaveBeenCalledWith(7, 3, { amount_used: 0, period_start: "2026-07-01" }));

  fireEvent.change(ended, { target: { value: "80.25" } });
  fireEvent.click(saves[1]);
  await waitFor(() => expect(setBenefitHistory).toHaveBeenCalledWith(7, 3, { period_start: "2026-01-01", amount_used: 8025 }));
  expect(onSaved).toHaveBeenCalledTimes(2);

  fireEvent.change(screen.getByLabelText("Start date of an earlier period of Hotel Credit"), { target: { value: "2025-07-01" } });
  fireEvent.change(screen.getByLabelText("Dollars of Hotel Credit used in that earlier period"), { target: { value: "200" } });
  fireEvent.click(saves[2]);
  await waitFor(() => expect(setBenefitHistory).toHaveBeenCalledWith(7, 3, { period_start: "2025-07-01", amount_used: 20000 }));
});

// Value: protects=bad input never reaches the API and a server refusal is shown without pretending it saved; fails_when=a missing start date or non-dollar amount is sent, the error toast is dropped, or onSaved runs after a failure; why_new=only the happy path was tested; seam=none; no_claim=server validation (api mocked)
test("invalid input toasts without an API call; an API error toasts its message and skips onSaved", async () => {
  setBenefitHistory.mockClear();
  updateBenefitUsage.mockClear();
  vi.mocked(toast.error).mockClear();
  const onSaved = vi.fn();
  render(<BenefitHistory cardId={7} benefit={benefit} onSaved={onSaved} />);
  fireEvent.click(screen.getByRole("button", { name: "Used this year: $275.50" }));
  const saves = screen.getAllByRole("button", { name: "Save" });

  // earlier period with an amount but no start date
  fireEvent.change(screen.getByLabelText("Dollars of Hotel Credit used in that earlier period"), { target: { value: "50" } });
  fireEvent.click(saves[2]);
  // current period cleared (negatives are already blocked by the input's min="0")
  const [current] = screen.getAllByLabelText(/^Dollars of Hotel Credit used in the period starting/);
  fireEvent.change(current, { target: { value: "" } });
  fireEvent.click(saves[0]);
  expect(toast.error).toHaveBeenCalledTimes(2);
  expect(toast.error).toHaveBeenCalledWith("Enter a dollar amount");
  expect(setBenefitHistory).not.toHaveBeenCalled();
  expect(updateBenefitUsage).not.toHaveBeenCalled();

  setBenefitHistory.mockRejectedValueOnce(new Error("Period has not ended"));
  const [, ended] = screen.getAllByLabelText(/^Dollars of Hotel Credit used in the period starting/);
  fireEvent.change(ended, { target: { value: "10" } });
  fireEvent.click(saves[1]);
  await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Period has not ended"));
  expect(onSaved).not.toHaveBeenCalled();
  expect(ended).toHaveValue(10);
});

// Value: protects=a period's Save is disabled while its request is in flight, so a double click cannot send two writes, and re-enables after; fails_when=the busy flag is dropped, never cleared, or disables every row; why_new=no test held a save open; seam=none; no_claim=server-side idempotency (api mocked)
test("Save is disabled only for the row whose save is in flight", async () => {
  let finish!: () => void;
  updateBenefitUsage.mockImplementationOnce(() => new Promise((r) => { finish = () => r({}); }));
  render(<BenefitHistory cardId={7} benefit={benefit} onSaved={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Used this year: $275.50" }));
  const saves = screen.getAllByRole("button", { name: "Save" });

  fireEvent.click(saves[0]);
  await waitFor(() => expect(saves[0]).toBeDisabled());
  expect(saves[1]).toBeEnabled();
  finish();
  await waitFor(() => expect(saves[0]).toBeEnabled());
});

// Value: protects=after an earlier period saves, its date and amount inputs empty out so the next entry starts clean; fails_when=the draft or the start date is kept after a successful save, inviting a duplicate write of the same period; why_new=tests only checked the API call; seam=none; no_claim=the refreshed list from the server (onSaved is a stub)
test("a saved earlier period clears its date and amount inputs", async () => {
  render(<BenefitHistory cardId={7} benefit={benefit} onSaved={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Used this year: $275.50" }));
  const date = screen.getByLabelText("Start date of an earlier period of Hotel Credit");
  const amount = screen.getByLabelText("Dollars of Hotel Credit used in that earlier period");
  fireEvent.change(date, { target: { value: "2025-07-01" } });
  fireEvent.change(amount, { target: { value: "120" } });
  fireEvent.click(screen.getAllByRole("button", { name: "Save" })[2]);

  await waitFor(() => expect(date).toHaveValue(""));
  expect(amount).toHaveValue(null);
});
