// Value: protects=the Portfolio tile sums each benefit's used_this_year (cents) and shows it next to the year's fees; fails_when=cents are shown as dollars, a benefit is dropped, a spend threshold is counted, or the net line ignores fees; why_new=new tile; seam=none; no_claim=how the server computes used_this_year (api module mocked)
import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";

const getAllBenefits = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()), getAllBenefits,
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
