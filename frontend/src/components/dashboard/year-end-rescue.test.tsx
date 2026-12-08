// Value: protects=the year-end banner lists only unused, unretired credits whose period ends this Dec 31, grouped and summed in cents, and only from Nov 1; fails_when=used, retired, threshold or later-ending credits show, the total ignores partial use, or the banner shows before November; why_new=new banner; seam=none; no_claim=server period math
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import type { BenefitSummaryItem } from "@/types";
import { YearEndRescue, yearEndGroups } from "./year-end-rescue";

const item = (over: Partial<BenefitSummaryItem>): BenefitSummaryItem => ({
  id: 1, card_id: 7, benefit_name: "Uber Cash", benefit_amount: 1500, frequency: "monthly",
  reset_type: "calendar", benefit_type: "credit", from_template: true, retired: false,
  notes: null, amount_used: 0, period_start: "2026-12-01", period_end: "2026-12-31",
  days_until_reset: 25, reset_label: null, created_at: "2026-01-15T00:00:00", used_this_year: 0,
  card_name: "Platinum", issuer: "Amex", last_digits: "1007", template_id: null,
  card_image: null, profile_id: 1, profile_name: "Primary",
  ...over,
});

const benefits = [
  item({ id: 1 }),
  item({ id: 2, benefit_name: "Lululemon Credit", frequency: "quarterly", benefit_amount: 7500, amount_used: 2500 }),
  item({ id: 3, benefit_name: "Used up", amount_used: 1500 }),
  item({ id: 4, benefit_name: "Retired", retired: true }),
  item({ id: 5, benefit_name: "Spend goal", benefit_type: "spend_threshold" }),
  item({ id: 6, benefit_name: "Travel Credit", frequency: "annual", benefit_amount: 30000, period_end: "2027-01-04" }),
];

test("keeps unused credits ending Dec 31 and sums what is left", () => {
  const groups = yearEndGroups(benefits, new Date(2026, 11, 7));
  expect(groups.map((g) => [g.frequency, g.items.map((b) => b.id), g.left])).toEqual([
    ["monthly", [1], 1500],
    ["quarterly", [2], 5000],
  ]);
});

test("shows nothing before November", () => {
  expect(yearEndGroups(benefits, new Date(2026, 9, 31))).toEqual([]);
  // Value: protects=the banner starts on Nov 1; fails_when=the month guard moves to December; why_new=only Oct 31 and Dec 7 were checked; seam=none; no_claim=none beyond protects
  expect(yearEndGroups(benefits, new Date(2026, 10, 1))).toHaveLength(2);
});

test("banner shows the total and days left", () => {
  render(<YearEndRescue benefits={benefits} today={new Date(2026, 11, 7)} showProfile={false} />);
  expect(screen.getByText("$65 in credits reset on Dec 31")).toBeInTheDocument();
  expect(screen.getByText("25 days left to use them.")).toBeInTheDocument();
});

// Value: protects=last-day wording, profile name in the all-profiles view, and a click opening the credit's card; fails_when=the <=1 branch inverts, showProfile is ignored, or the click passes the wrong id; why_new=only the many-days text was checked; seam=none; no_claim=dashboard wiring in credits-widget
test("last day, profile name and card click", async () => {
  const onCardClick = vi.fn();
  render(
    <YearEndRescue
      benefits={[item({ id: 1, card_id: 42, days_until_reset: 1 })]}
      today={new Date(2026, 11, 31)}
      showProfile
      onCardClick={onCardClick}
    />,
  );
  expect(screen.getByText("Last day to use them.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /Uber Cash.*Primary/ }));
  expect(onCardClick).toHaveBeenCalledWith(42);
});
