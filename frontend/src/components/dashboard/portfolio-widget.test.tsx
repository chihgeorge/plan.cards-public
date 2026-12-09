// Value: protects=the Portfolio tile sums each benefit's used_this_year (cents) and shows it next to the year's fees; fails_when=cents are shown as dollars, a benefit is dropped, a spend threshold is counted, or the net line ignores fees; why_new=new tile; seam=none; no_claim=how the server computes used_this_year (api module mocked)
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";

const getAllBenefits = vi.hoisted(() => vi.fn());
const getPortfolioValues = vi.hoisted(() => vi.fn(async () => [] as unknown[]));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()), getAllBenefits, getPortfolioValues,
}));
vi.mock("@/hooks/use-timezone", () => ({ useToday: () => new Date(2026, 11, 8) }));
const state = vi.hoisted(() => ({ current: null as unknown as Record<string, unknown> }));
vi.mock("@/hooks/use-app-store", () => {
  const state_ = {
    selectedProfileId: "all", profiles: [],
    cards: [{
      id: 7, profile_id: 1, status: "active", issuer: "Amex", annual_fee: 895,
      open_date: "2024-01-15", annual_fee_date: null,
      events: [{ event_type: "annual_fee_posted", event_date: "2026-01-20", metadata_json: { annual_fee: 895 } }],
    }],
  };
  state.current = state_;
  return { useAppStore: (selector?: (s: typeof state_) => unknown) => (selector ? selector(state.current as typeof state_) : state.current) };
});

import { PortfolioWidget } from "./portfolio-widget";

test("credits used this year are summed in cents and compared with the year's fees", async () => {
  getAllBenefits.mockResolvedValue([
    { used_this_year: 120050 }, { used_this_year: 24397 },
    { used_this_year: 400000, benefit_type: "spend_threshold" },  // spend toward a reward, not a credit
  ]);
  render(<PortfolioWidget />);
  expect(await screen.findByText("$1,444.47")).toBeInTheDocument();
  expect(screen.getByText("2026 Credits Used")).toBeInTheDocument();
  expect(screen.getByText("Net vs fees: $549.47")).toBeInTheDocument();
});

// Value: protects=a failed benefits fetch shows "—" and no net line, not a false $0; fails_when=catch sets 0 or the net line renders with null; why_new=only success was tested; seam=none; no_claim=retry behavior
test("a failed fetch shows a dash and hides the net line", async () => {
  getAllBenefits.mockRejectedValue(new Error("down"));
  render(<PortfolioWidget />);
  await vi.waitFor(() => expect(getAllBenefits).toHaveBeenCalled());
  await new Promise((r) => setTimeout(r, 0));
  expect(screen.getByText("—")).toBeInTheDocument();
  expect(screen.queryByText(/Net vs fees/)).toBeNull();
});

// Value: protects=switching profile refetches benefits for that profile id; fails_when=selectedProfileId leaves the effect deps or "all"/id parsing breaks; why_new=only the "all" profile was rendered; seam=none; no_claim=store wiring of the profile switcher
test("changing the selected profile refetches with that profile id", async () => {
  getAllBenefits.mockResolvedValue([]);
  const { rerender } = render(<PortfolioWidget />);
  await vi.waitFor(() => expect(getAllBenefits).toHaveBeenCalledWith(undefined, true));
  state.current = { ...state.current, selectedProfileId: "1" };
  rerender(<PortfolioWidget />);
  await vi.waitFor(() => expect(getAllBenefits).toHaveBeenLastCalledWith(1, true));
});

// Value: protects=the tile refetches when the store's cards change (the store refreshes them after a usage edit); fails_when=cards leaves the effect deps, so the total stays stale after an edit; why_new=only the profile dependency was tested; seam=none; no_claim=that the store actually refreshes cards after an edit
test("a cards refresh refetches the credits total", async () => {
  getAllBenefits.mockResolvedValue([{ used_this_year: 150 }]);
  const { rerender } = render(<PortfolioWidget />);
  await vi.waitFor(() => expect(getAllBenefits).toHaveBeenCalled());
  const calls = getAllBenefits.mock.calls.length;
  getAllBenefits.mockResolvedValue([{ used_this_year: 350 }]);
  state.current = { ...state.current, cards: [...(state.current.cards as unknown[])] };
  rerender(<PortfolioWidget />);
  expect(await screen.findByText("$3.50")).toBeInTheDocument();
  expect(getAllBenefits.mock.calls.length).toBe(calls + 1);
});

// Value: protects=the earn-back tile counts cards whose verdict is not "short" and lists each with its verdict; fails_when=a points-only card is miscounted or the list shows the wrong figures; why_new=new tile; seam=none; no_claim=how the server computes verdicts (api mocked)
test("earn-back tile counts earned and earned-with-points cards", async () => {
  getAllBenefits.mockResolvedValue([]);
  getPortfolioValues.mockResolvedValue([
    { card_id: 7, card_name: "Card A", verdict: "earned", realized_cents: 90000, fee_cents: 89500, short_by_cents: 0 },
    { card_id: 8, card_name: "Card B", verdict: "earned_with_points", realized_cents: 30000, fee_cents: 39500, short_by_cents: 0 },
    { card_id: 9, card_name: "Card C", verdict: "short", realized_cents: 0, fee_cents: 9500, short_by_cents: 9500 },
  ]);
  render(<PortfolioWidget />);
  expect(await screen.findByText("2 / 3")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Cards earning back their fee/ }));
  expect(screen.getByText("Card C")).toBeInTheDocument();
  expect(screen.getByText("$95 short")).toBeInTheDocument();
  expect(screen.getByText("Earned back with points")).toBeInTheDocument();
});
