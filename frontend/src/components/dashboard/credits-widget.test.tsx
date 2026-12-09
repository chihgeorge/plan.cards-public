// Value: protects=dashboard credit tiles and the "remaining" header turn API cents into dollars ("$15", "$7.50"); fails_when=a cents value is formatted as dollars (shows "$1,500") or sub-dollar cents are dropped; why_new=amounts moved from whole dollars to cents; seam=none; no_claim=editing usage or the card vault (api module mocked)
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
const revealCardSecret = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()), getAllBenefits, getCardSecrets, updateBenefitUsage, revealCardSecret,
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
import { useAppStore } from "@/hooks/use-app-store";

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
  await waitFor(() => expect(updateBenefitUsage).toHaveBeenCalledWith(7, 1, { amount_used: 1750, period_start: "2026-12-01" }));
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
  await waitFor(() => expect(updateBenefitUsage).toHaveBeenCalledWith(7, 1, { amount_used: 1050, period_start: "2026-12-01" }));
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

// Value: protects=the dashboard's mark-full button sends the period the page showed; fails_when=period_start is dropped in handleAutoComplete;
// why_new=Add and blur were checked, mark-full was not; seam=none; no_claim=server 409 (api mocked)
test("mark-full sends the shown period", async () => {
  getAllBenefits.mockResolvedValue([item({})]);
  updateBenefitUsage.mockClear();
  render(<CreditsWidget />);
  fireEvent.click(await screen.findByRole("button", { name: "Mark Uber Cash as fully used" }));
  await waitFor(() => expect(updateBenefitUsage).toHaveBeenCalledWith(7, 1, { amount_used: 1500, period_start: "2026-12-01" }));
});

// Value: protects=fully used credits are hidden until "Show used (n)" is clicked, then listed after the unused ones; fails_when=a used credit shows by default, the toggle does not reveal it, or it sorts ahead of an unused one; why_new=hiding used credits is new; seam=none; no_claim=spend thresholds (never hidden)
// The Dec 31 banner repeats benefit names in a button, so tiles are matched by their <p> heading.
const tile = { selector: "p" };
test("fully used credits are hidden by default and sort last once shown", async () => {
  getAllBenefits.mockResolvedValue([
    item({ id: 1, benefit_name: "Airline Fee", amount_used: 1500 }),
    item({ id: 2, benefit_name: "Uber Cash", amount_used: 1000 }),
    item({ id: 3, benefit_name: "Walmart+", amount_used: 0 }),
  ]);
  render(<CreditsWidget />);
  expect(await screen.findByText("Uber Cash", tile)).toBeInTheDocument();
  expect(screen.queryByText("Airline Fee", tile)).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Show used (1)" }));
  const names = screen.getAllByText(/^(Airline Fee|Uber Cash|Walmart\+)$/, tile).map((el) => el.textContent);
  expect(names).toEqual(["Uber Cash", "Walmart+", "Airline Fee"]);

  fireEvent.click(screen.getByRole("button", { name: "Hide used" }));
  expect(screen.queryByText("Airline Fee", tile)).not.toBeInTheDocument();
});

test("when every credit is used the widget says so and offers the toggle", async () => {
  getAllBenefits.mockResolvedValue([item({ amount_used: 1500 })]);
  render(<CreditsWidget />);
  expect(await screen.findByText("All credits are used for now.")).toBeInTheDocument();
  expect(screen.queryByText("No active credits to track.")).not.toBeInTheDocument();
  expect(screen.queryByText("Uber Cash", tile)).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Show used (1)" }));
  expect(screen.getByText("Uber Cash", tile)).toBeInTheDocument();
  expect(screen.queryByText("All credits are used for now.")).not.toBeInTheDocument();
});

// Value: protects=inside one benefit shared by two cards, only the used card's row is hidden, an over-used amount counts as used, and it lists after the unused card once shown; fails_when=the whole group is hidden or kept, ">=" becomes "===", or the row sort ignores used; why_new=the tests above use one card per benefit and exact-equal usage; seam=none; no_claim=profile ordering in "all profiles" mode
test("a used card inside a shared benefit is hidden alone and lists last once shown", async () => {
  getAllBenefits.mockResolvedValue([
    item({ id: 1, card_id: 7, card_name: "Alpha Card", amount_used: 2000 }),
    item({ id: 2, card_id: 8, card_name: "Beta Card", amount_used: 0 }),
  ]);
  render(<CreditsWidget />);
  expect(await screen.findByText("Beta Card")).toBeInTheDocument();
  expect(screen.queryByText("Alpha Card")).not.toBeInTheDocument();
  expect(screen.queryByText("All credits are used for now.")).not.toBeInTheDocument();

  const toggle = screen.getByRole("button", { name: "Show used (1)" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(toggle);
  expect(screen.getByRole("button", { name: "Hide used" })).toHaveAttribute("aria-expanded", "true");
  expect(screen.getAllByText(/^(Alpha|Beta) Card$/).map((el) => el.textContent)).toEqual(["Beta Card", "Alpha Card"]);
});

// Value: protects=a met spend threshold and a $0 credit are never "used": both stay on screen, thresholds keep A-Z order, and no "Show used" toggle appears; fails_when=isFullyUsed drops its spend_threshold or amount > 0 guard; why_new=the tests above only use positive-amount credits; seam=none; no_claim=threshold progress display
test("a met spend threshold and a $0 credit are not hidden and add no toggle", async () => {
  getAllBenefits.mockResolvedValue([
    item({ id: 1, benefit_name: "Free Perk", benefit_amount: 0, amount_used: 0 }),
    item({ id: 2, benefit_name: "Airline Bonus", benefit_type: "spend_threshold", benefit_amount: 1500, amount_used: 1500 }),
    item({ id: 3, benefit_name: "Hotel Bonus", benefit_type: "spend_threshold", benefit_amount: 1500, amount_used: 0 }),
  ]);
  render(<CreditsWidget />);
  expect(await screen.findByText("Free Perk", tile)).toBeInTheDocument();
  const names = screen.getAllByText(/^(Airline|Hotel) Bonus$/, tile).map((el) => el.textContent);
  expect(names).toEqual(["Airline Bonus", "Hotel Bonus"]);
  expect(screen.queryByRole("button", { name: /Show used/ })).not.toBeInTheDocument();
});

// Value: protects=with no benefits at all the widget still says "No active credits to track." and shows no used toggle; fails_when=the new usedCount term in the empty-state condition is inverted or the toggle renders at zero; why_new=no test rendered an empty list; seam=none; no_claim=the load-error state
test("an empty list still shows the no-credits message and no toggle", async () => {
  getAllBenefits.mockResolvedValue([]);
  render(<CreditsWidget />);
  expect(await screen.findByText("No active credits to track.")).toBeInTheDocument();
  expect(screen.queryByText("All credits are used for now.")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Show used/ })).not.toBeInTheDocument();
});

// Value: protects=pressing "Hide used" disarms a pending "Delete?" on a used credit, so "Show used" never brings back an armed delete; fails_when=the toggle stops clearing deletingId; why_new=no test hides a tile mid-interaction; seam=none; no_claim=the delete request itself
test("hiding used credits disarms a pending delete", async () => {
  getAllBenefits.mockResolvedValue([item({ amount_used: 1500 })]);
  render(<CreditsWidget />);
  fireEvent.click(await screen.findByRole("button", { name: "Show used (1)" }));
  fireEvent.click(screen.getByLabelText("Delete Uber Cash"));
  expect(screen.getByText("Delete?")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Hide used" }));
  fireEvent.click(screen.getByRole("button", { name: "Show used (1)" }));
  expect(screen.queryByText("Delete?")).not.toBeInTheDocument();
});

// Value: protects=a used credit's revealed card details are closed when its tile is hidden, so the card does not stay revealed off screen; fails_when=the hidden-tile panel effect is removed or stops calling hide; why_new=no test reveals a card in this widget; seam=none; no_claim=real decryption (reveal API mocked with a made-up number)
test("hiding a used credit closes its revealed card details", async () => {
  getAllBenefits.mockResolvedValue([item({ amount_used: 1500 })]);
  getCardSecrets.mockResolvedValue([{ card_id: 7, code_label: "CVV" }] as never);
  revealCardSecret.mockResolvedValue({ card_id: 7, pan: "0000 000000 00000", pan_digits: "000000000000000", exp_display: "01/30" });
  render(<CreditsWidget />);
  fireEvent.click(await screen.findByRole("button", { name: "Show used (1)" }));
  fireEvent.click(await screen.findByTitle("Card number & CVV"));
  expect(await screen.findByText("1 card revealed", { exact: false })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Hide used" }));
  await waitFor(() => expect(screen.queryByText("1 card revealed", { exact: false })).not.toBeInTheDocument());
});

// Value: protects=a credit that becomes fully used during this page load keeps its tile in place (no "Show used" button appears), and is hidden only on the next load; fails_when=hiding follows live usage instead of the usage the list loaded with; why_new=the owner chose "hide on next load" so a mis-click cannot make a tile vanish; seam=none; no_claim=server acceptance (api module mocked)
test("a credit marked fully used stays until the next load", async () => {
  getCardSecrets.mockResolvedValue([]);
  getAllBenefits.mockResolvedValueOnce([item({})]).mockResolvedValue([item({ amount_used: 1500 })]);
  const first = render(<CreditsWidget />);
  fireEvent.click(await screen.findByLabelText("Mark Uber Cash as fully used"));
  expect(await screen.findByText("$15 / $15")).toBeInTheDocument();
  expect(screen.getByText("Uber Cash", tile)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Show used/ })).not.toBeInTheDocument();

  first.unmount();
  render(<CreditsWidget />);
  expect(await screen.findByRole("button", { name: "Show used (1)" })).toBeInTheDocument();
  expect(screen.queryByText("Uber Cash", tile)).not.toBeInTheDocument();
});

// Value: protects=an open amount-used edit on a credit that stays visible survives both "Show used" and "Hide used"; fails_when=the toggle clears edit state for credits it does not hide; why_new=review found "Show used" dropped a draft; seam=none; no_claim=drafts on the used credits being hidden (cleared on purpose, covered above)
test("the used toggle keeps an open edit on a visible credit", async () => {
  getCardSecrets.mockResolvedValue([]);
  getAllBenefits.mockResolvedValue([
    item({ id: 1, benefit_name: "Airline Fee", amount_used: 1500 }),
    item({ id: 2, benefit_name: "Uber Cash", amount_used: 1000 }),
  ]);
  render(<CreditsWidget />);
  fireEvent.click(await screen.findByTitle("Edit amount used for Uber Cash"));
  fireEvent.change(screen.getByLabelText("Amount used for Uber Cash"), { target: { value: "12" } });
  fireEvent.click(screen.getByRole("button", { name: "Show used (1)" }));
  expect(screen.getByLabelText("Amount used for Uber Cash")).toHaveValue(12);
  fireEvent.click(screen.getByRole("button", { name: "Hide used" }));
  expect(screen.getByLabelText("Amount used for Uber Cash")).toHaveValue(12);
  expect(screen.queryByText("Airline Fee", tile)).not.toBeInTheDocument();
});

// The store mock is a plain object: change it and rerender to act as a profile switch (a load) or a cards change (a background refresh).
const store = useAppStore.getState() as unknown as { selectedProfileId: string; cards: unknown[] };
const used = item({ amount_used: 1500 });

// Value: protects=a credit used at load, set back to unused, then used again in the same page load keeps its tile; fails_when=the load-time list of used credits is not pruned on refresh; why_new=final review found the tile vanished on this sequence; seam=none; no_claim=which control changed the usage (refreshes are driven by the store mock)
test("a credit un-used and used again in one load stays in place", async () => {
  getCardSecrets.mockResolvedValue([]);
  getAllBenefits.mockResolvedValueOnce([used]).mockResolvedValueOnce([item({ amount_used: 0 })]).mockResolvedValue([used]);
  const view = render(<CreditsWidget />);
  await screen.findByRole("button", { name: "Show used (1)" });
  store.cards = [];
  view.rerender(<CreditsWidget />);
  expect(await screen.findByText("$0 / $15")).toBeInTheDocument();
  store.cards = [];
  view.rerender(<CreditsWidget />);
  expect(await screen.findByText("$15 / $15")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Show used/ })).not.toBeInTheDocument();
});

// Value: protects=when the first load fails and a background refresh then succeeds, used credits are still hidden behind the button; fails_when=only a successful full load records which credits were used; why_new=final review found hiding silently off after a failed load; seam=none; no_claim=the error view itself
test("a refresh after a failed first load still hides used credits", async () => {
  getCardSecrets.mockResolvedValue([]);
  getAllBenefits.mockRejectedValueOnce(new Error("down")).mockResolvedValue([used]);
  const view = render(<CreditsWidget />);
  await screen.findByText("Try again");
  store.cards = [];
  view.rerender(<CreditsWidget />);
  expect(await screen.findByRole("button", { name: "Show used (1)" })).toBeInTheDocument();
  expect(screen.queryByText("Uber Cash", tile)).not.toBeInTheDocument();
});

// Value: protects=a credit used up this session with an armed "Delete?" loses that state when a profile switch hides it; fails_when=a load hides a tile without clearing its delete or edit state; why_new=final review found "Show used" brought the tile back one click from deletion; seam=none; no_claim=the delete request itself
test("a load that hides a credit disarms its pending delete", async () => {
  getCardSecrets.mockResolvedValue([]);
  getAllBenefits.mockResolvedValueOnce([item({})]).mockResolvedValue([used]);
  const view = render(<CreditsWidget />);
  fireEvent.click(await screen.findByLabelText("Mark Uber Cash as fully used"));
  await screen.findByText("$15 / $15");
  fireEvent.click(screen.getByLabelText("Delete Uber Cash"));
  expect(screen.getByText("Delete?")).toBeInTheDocument();
  store.selectedProfileId = "2";
  view.rerender(<CreditsWidget />);
  fireEvent.click(await screen.findByRole("button", { name: "Show used (1)" }));
  expect(screen.getByText("Uber Cash", tile)).toBeInTheDocument();
  expect(screen.queryByText("Delete?")).not.toBeInTheDocument();
  store.selectedProfileId = "1";
});

// Value: protects=each load, including a profile switch, starts with used credits hidden; fails_when="Show used" stays on across a load; why_new=final review found the next profile opened with used credits showing; seam=none; no_claim=persistence across page reloads (never stored)
test("a profile switch hides used credits again", async () => {
  getCardSecrets.mockResolvedValue([]);
  getAllBenefits.mockResolvedValue([used]);
  const view = render(<CreditsWidget />);
  fireEvent.click(await screen.findByRole("button", { name: "Show used (1)" }));
  expect(screen.getByRole("button", { name: "Hide used" })).toBeInTheDocument();
  store.selectedProfileId = "2";
  view.rerender(<CreditsWidget />);
  expect(await screen.findByRole("button", { name: "Show used (1)" })).toBeInTheDocument();
  expect(screen.queryByText("Uber Cash", tile)).not.toBeInTheDocument();
  store.selectedProfileId = "1";
});

// Value: protects=a slow response from an earlier profile load is dropped, so the current profile keeps its own list with used credits hidden behind the button; fails_when=any response may write regardless of which fetch is newest; why_new=review found a stale response emptied the used list and showed every used credit; seam=none; no_claim=aborting the stale request on the network (it is only ignored)
test("a stale response from an earlier profile load is ignored", async () => {
  getCardSecrets.mockResolvedValue([]);
  let resolveStale!: (v: unknown) => void;
  getAllBenefits
    .mockResolvedValueOnce([item({})])
    .mockImplementationOnce(() => new Promise((r) => { resolveStale = r; }))
    .mockResolvedValue([item({ id: 9, benefit_name: "Hotel Credit", amount_used: 1500 })]);
  const view = render(<CreditsWidget />);
  await screen.findByText("Uber Cash", tile);
  store.selectedProfileId = "2";
  view.rerender(<CreditsWidget />);
  store.selectedProfileId = "3";
  view.rerender(<CreditsWidget />);
  await screen.findByRole("button", { name: "Show used (1)" });
  await act(async () => { resolveStale([item({ id: 5, amount_used: 1500 })]); });
  expect(screen.getByRole("button", { name: "Show used (1)" })).toBeInTheDocument();
  expect(screen.queryByText("Uber Cash", tile)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Show used (1)" }));
  expect(screen.getByText("Hotel Credit", tile)).toBeInTheDocument();
  store.selectedProfileId = "1";
});

// Value: protects=when two saves overlap, the first tile's refresh is still applied, so a second Add on it builds on the fresh total (1000 + 200 + 300 = 1500) and the first amount is not overwritten; fails_when=a response is dropped merely because a newer request has started; why_new=review found the dropped refresh released the Add button on a stale total; seam=none; no_claim=server-side concurrency (api module mocked)
test("a second Add after an overlapping save builds on the fresh total", async () => {
  getCardSecrets.mockResolvedValue([]);
  updateBenefitUsage.mockClear();
  const other = item({ id: 2, benefit_name: "Hotel Credit", amount_used: 0 });
  let resolveFirst!: (v: unknown) => void;
  getAllBenefits
    .mockReset()
    .mockResolvedValueOnce([item({}), other])
    .mockImplementationOnce(() => new Promise((r) => { resolveFirst = r; }))
    .mockImplementation(() => new Promise(() => {}));
  render(<CreditsWidget />);
  const addA = await screen.findByLabelText("Add to amount used for Uber Cash");
  fireEvent.change(addA, { target: { value: "2" } });
  fireEvent.submit(addA.closest("form")!);
  await waitFor(() => expect(getAllBenefits).toHaveBeenCalledTimes(2));
  const addB = screen.getByLabelText("Add to amount used for Hotel Credit");
  fireEvent.change(addB, { target: { value: "1" } });
  fireEvent.submit(addB.closest("form")!);
  await waitFor(() => expect(getAllBenefits).toHaveBeenCalledTimes(3));
  await act(async () => { resolveFirst([item({ amount_used: 1200 }), other]); });
  const again = screen.getByLabelText("Add to amount used for Uber Cash");
  fireEvent.change(again, { target: { value: "3" } });
  fireEvent.submit(again.closest("form")!);
  await waitFor(() => expect(updateBenefitUsage).toHaveBeenLastCalledWith(7, 1, { amount_used: 1500, period_start: "2026-12-01" }));
  getAllBenefits.mockReset();
});
