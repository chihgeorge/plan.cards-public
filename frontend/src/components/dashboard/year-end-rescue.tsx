"use client";

import type { BenefitSummaryItem } from "@/types";
import { frequencyLabel } from "@/lib/benefit-utils";
import { formatCents } from "@/lib/utils";
import { maskLastDigits } from "@/lib/card-number";
import { useT } from "@/lib/i18n";
import { CalendarClock } from "lucide-react";

const FREQUENCY_ORDER = ["monthly", "quarterly", "semi_annual", "annual"];

export interface YearEndGroup {
  frequency: string;
  items: BenefitSummaryItem[];
  left: number;
}

/**
 * Unused credits whose current period ends on Dec 31 of this year, grouped by
 * frequency. Empty outside Nov 1 – Dec 31, so the banner only shows in the
 * last two months.
 */
export function yearEndGroups(benefits: BenefitSummaryItem[], today: Date): YearEndGroup[] {
  if (today.getMonth() < 10) return [];
  const yearEnd = `${today.getFullYear()}-12-31`;
  const open = benefits.filter(
    (b) => b.benefit_type === "credit" && !b.retired && b.period_end === yearEnd && b.amount_used < b.benefit_amount,
  );
  return FREQUENCY_ORDER.map((frequency) => {
    const items = open.filter((b) => b.frequency === frequency);
    return { frequency, items, left: items.reduce((sum, b) => sum + b.benefit_amount - b.amount_used, 0) };
  }).filter((g) => g.items.length > 0);
}

interface YearEndRescueProps {
  benefits: BenefitSummaryItem[];
  today: Date;
  showProfile: boolean;
  onCardClick?: (cardId: number) => void;
}

export function YearEndRescue({ benefits, today, showProfile, onCardClick }: YearEndRescueProps) {
  const t = useT();
  const groups = yearEndGroups(benefits, today);
  if (groups.length === 0) return null;
  const total = groups.reduce((sum, g) => sum + g.left, 0);
  // The server's count, so the banner and each credit's "Nd left" agree.
  const daysLeft = groups[0].items[0].days_until_reset;

  return (
    <section
      aria-label={t("Credits that reset on Dec 31")}
      className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 space-y-3"
    >
      <div className="flex items-start gap-2">
        <CalendarClock className="h-5 w-5 shrink-0 text-amber-600" />
        <div className="text-sm">
          <p className="font-medium">
            {t("{amount} in credits reset on Dec 31", { amount: formatCents(total) })}
          </p>
          <p className="text-muted-foreground">
            {daysLeft !== null && (daysLeft <= 1 ? t("Last day to use them.") : t("{n} days left to use them.", { n: daysLeft }))}
          </p>
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {groups.map((g) => (
          <div key={g.frequency} className="space-y-1">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              {frequencyLabel(g.frequency)} · {formatCents(g.left)}
            </h3>
            <ul className="space-y-0.5 text-sm">
              {g.items.map((b) => (
                <li key={b.id} className="flex items-baseline justify-between gap-2">
                  <button
                    type="button"
                    className="min-w-0 truncate text-left hover:underline"
                    onClick={() => onCardClick?.(b.card_id)}
                  >
                    {b.benefit_name}
                    <span className="text-muted-foreground">
                      {" "}· {b.card_name}
                      {b.last_digits && ` ${maskLastDigits(b.last_digits)}`}
                      {showProfile ? ` · ${b.profile_name}` : ""}
                    </span>
                  </button>
                  <span className="shrink-0 tabular-nums">{formatCents(b.benefit_amount - b.amount_used)}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}
