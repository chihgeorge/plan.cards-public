"use client";

import { useEffect, useMemo, useState } from "react";
import { useAppStore } from "@/hooks/use-app-store";
import { CreditCard, DollarSign, CalendarDays, Building2, XCircle, ChevronRight, Gift, Scale } from "lucide-react";
import { cn, formatCents, formatCurrency, parseDateStr } from "@/lib/utils";
import { getAllBenefits, getPortfolioValues } from "@/lib/api";
import type { CardValue } from "@/types";
import { getNextFeeInfo } from "@/lib/fee-utils";
import { useToday } from "@/hooks/use-timezone";
import { PastFeesDialog } from "./past-fees-dialog";
import { useT } from "@/lib/i18n";

export function PortfolioWidget({
  className,
  onCardClick,
}: {
  className?: string;
  onCardClick?: (cardId: number) => void;
}) {
  const t = useT();
  const { cards, profiles, selectedProfileId } = useAppStore();
  const today = useToday();
  const [showPastFees, setShowPastFees] = useState(false);
  // null until loaded, so the tile shows "—" rather than a false $0.
  const [creditsUsedCents, setCreditsUsedCents] = useState<number | null>(null);
  // Each active card's current fee year (backend value_service); null until loaded.
  const [values, setValues] = useState<CardValue[] | null>(null);
  const [showValues, setShowValues] = useState(false);

  // Refetch when cards change: the store refreshes them after a usage edit.
  useEffect(() => {
    let live = true;
    const profileId = selectedProfileId === "all" ? undefined : parseInt(selectedProfileId);
    // Closed cards and retired credits count too: the fee total includes closed cards.
    getAllBenefits(profileId, true)
      // Spend thresholds track spend toward a reward, not credit used (as in the Credits widget).
      .then((items) => { if (live) setCreditsUsedCents(items
        .filter((b) => b.benefit_type !== "spend_threshold")
        .reduce((s, b) => s + (b.used_this_year ?? 0), 0)); })
      .catch(() => { if (live) setCreditsUsedCents(null); });
    getPortfolioValues(profileId)
      .then((v) => { if (live) setValues(v); })
      .catch(() => { if (live) setValues(null); });
    return () => { live = false; };
  }, [cards, selectedProfileId]);

  const stats = useMemo(() => {
    const filtered = selectedProfileId === "all"
      ? cards
      : cards.filter((c) => c.profile_id === parseInt(selectedProfileId));

    const active = filtered.filter((c) => c.status === "active");
    const closed = filtered.filter((c) => c.status === "closed");

    // Lifetime fees: all cards (active + closed)
    const lifetimeFees = filtered.reduce((sum, card) => {
      const cardNet = card.events
        .filter((e) => e.event_type === "annual_fee_posted" || e.event_type === "annual_fee_refund")
        .reduce((s, e) => {
          const fee = (e.metadata_json as Record<string, unknown> | null)?.annual_fee;
          if (fee == null) return s;
          const feeNum = Number(fee);
          if (isNaN(feeNum)) return s;
          return s + (e.event_type === "annual_fee_refund" ? -Math.abs(feeNum) : feeNum);
        }, 0);
      return sum + cardNet;
    }, 0);

    // This year's estimated fees
    const currentYear = today.getFullYear();
    let thisYearFees = 0;

    // 1. Sum fees already posted/refunded this year (all cards)
    const cardsWithThisYearPosted = new Set<number>();
    for (const card of filtered) {
      for (const e of card.events) {
        if (e.event_type !== "annual_fee_posted" && e.event_type !== "annual_fee_refund") continue;
        const eventDate = parseDateStr(e.event_date);
        if (eventDate.getFullYear() !== currentYear) continue;
        const fee = (e.metadata_json as Record<string, unknown> | null)?.annual_fee;
        if (fee == null) continue;
        const feeNum = Number(fee);
        if (isNaN(feeNum)) continue;
        thisYearFees += e.event_type === "annual_fee_refund" ? -Math.abs(feeNum) : feeNum;
        if (e.event_type === "annual_fee_posted") cardsWithThisYearPosted.add(card.id);
      }
    }

    // 2. Add projected fees for active cards whose next fee date is this year but haven't posted yet
    for (const card of active) {
      if (cardsWithThisYearPosted.has(card.id)) continue;
      if (!card.annual_fee || card.annual_fee <= 0) continue;
      const feeInfo = getNextFeeInfo(card.open_date, card.annual_fee, card.status, card.annual_fee_date, today);
      if (feeInfo && feeInfo.nextDate.getFullYear() === currentYear) {
        thisYearFees += card.annual_fee;
      }
    }

    const byIssuer: Record<string, number> = {};
    for (const card of active) {
      byIssuer[card.issuer] = (byIssuer[card.issuer] || 0) + 1;
    }
    const issuerBreakdown = Object.entries(byIssuer)
      .sort((a, b) => b[1] - a[1]);

    return { active: active.length, closed: closed.length, lifetimeFees, thisYearFees, issuerBreakdown };
  }, [cards, selectedProfileId, today]);

  // Icons and colours match the app's own event vocabulary in lib/event-icons.ts:
  // an opened card is a green CreditCard, a closed one a red XCircle. "Closed"
  // was drawing a rising TrendingUp, which reads as growth.
  const statCards = [
    { key: "active", label: t("Active Cards"), value: stats.active, icon: CreditCard, color: "text-green-500" },
    { key: "closed", label: t("Closed Cards"), value: stats.closed, icon: XCircle, color: "text-red-500" },
    { key: "thisYear", label: t("{year} Estimated Fees", { year: today.getFullYear() }), value: formatCurrency(stats.thisYearFees), icon: CalendarDays, color: "text-blue-500" },
    { key: "credits", label: t("{year} Credits Used", { year: today.getFullYear() }), value: formatCents(creditsUsedCents), icon: Gift, color: "text-emerald-500" },
    {
      key: "earnBack",
      label: t("Cards earning back their fee"),
      value: values ? `${values.filter((v) => v.verdict !== "short").length} / ${values.length}` : "—",
      icon: Scale,
      color: "text-amber-500",
    },
    { key: "lifetime", label: t("Lifetime Annual Fees"), value: formatCurrency(stats.lifetimeFees), icon: DollarSign, color: "text-orange-500" },
  ] as const;

  return (
    <div className={cn("bg-card rounded-xl border p-5 space-y-4", className)}>
      <div className="flex items-center gap-2">
        <Building2 className="h-5 w-5 text-purple-500" />
        <h2 className="font-semibold">{t("Portfolio Overview")}</h2>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4">
        {statCards.map((s) => {
          const isLifetime = s.key === "lifetime";
          const isEarnBack = s.key === "earnBack";
          const content = (
            <>
              <s.icon className={`h-5 w-5 mx-auto ${s.color}`} />
              <p className="text-2xl font-bold">{s.value}</p>
              <p className="text-xs text-muted-foreground">{s.label}</p>
              {s.key === "credits" && creditsUsedCents !== null && (
                <p className="text-[11px] text-muted-foreground">
                  {t("Net vs fees: {amount}", { amount: formatCents(creditsUsedCents - stats.thisYearFees * 100) })}
                </p>
              )}
              {isEarnBack && values && values.length > 0 && (
                <p className="text-[11px] text-primary font-medium inline-flex items-center gap-0.5">
                  {showValues ? t("Hide cards") : t("Show cards")}
                  <ChevronRight className={`h-3 w-3 transition-transform ${showValues ? "rotate-90" : ""}`} />
                </p>
              )}
              {isLifetime && (
                <p className="text-[11px] text-primary font-medium inline-flex items-center gap-0.5">
                  {t("View by year")}
                  <ChevronRight className="h-3 w-3" />
                </p>
              )}
            </>
          );
          // Every tile carries the same py-1 so the clickable one does not sit
          // 4px lower than its three neighbours.
          if (isLifetime || (isEarnBack && values && values.length > 0)) {
            return (
              <button
                key={s.key}
                type="button"
                aria-expanded={isEarnBack ? showValues : undefined}
                onClick={() => (isEarnBack ? setShowValues((v) => !v) : setShowPastFees(true))}
                className="text-center space-y-1 rounded-lg -mx-2 px-2 py-1 hover:bg-accent/60 transition-colors cursor-pointer"
              >
                {content}
              </button>
            );
          }
          return (
            <div key={s.key} className="text-center space-y-1 py-1">
              {content}
            </div>
          );
        })}
      </div>

      {showValues && values && values.length > 0 && (
        <ul className="space-y-1 border-t pt-3 text-sm">
          {values.map((v) => (
            <li key={v.card_id}>
              <button
                type="button"
                onClick={() => onCardClick?.(v.card_id)}
                className="w-full flex items-center justify-between gap-3 rounded-md px-2 py-1.5 hover:bg-accent/60 text-left"
              >
                <span className="truncate">{v.card_name}</span>
                <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
                  {formatCents(v.realized_cents)} / {formatCents(v.fee_cents)} ·{" "}
                  <span className={v.verdict === "earned" ? "text-emerald-600" : v.verdict === "earned_with_points" ? "text-amber-600" : ""}>
                    {v.verdict === "earned"
                      ? t("Earned back")
                      : v.verdict === "earned_with_points"
                        ? t("Earned back with points")
                        : t("{amount} short", { amount: formatCents(v.short_by_cents) })}
                  </span>
                </span>
              </button>
            </li>
          ))}
          <li className="px-2 pt-1 text-[11px] text-muted-foreground">{t("Each card's current fee year, or calendar year when all its credits reset on the calendar. Points count at the low estimate.")}</li>
        </ul>
      )}

      <PastFeesDialog
        open={showPastFees}
        onOpenChange={setShowPastFees}
        cards={cards}
        profiles={profiles}
        selectedProfileId={selectedProfileId}
        onCardClick={onCardClick}
      />

      {stats.issuerBreakdown.length > 0 && (
        <div className="space-y-2 pt-2 border-t">
          <p className="text-xs font-medium text-muted-foreground">{t("Active Cards by Issuer")}</p>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-x-4 gap-y-1 text-sm">
            {stats.issuerBreakdown.map(([issuer, count]) => (
              <div key={issuer} className="flex items-center justify-between gap-2">
                <span className="truncate min-w-0" title={issuer}>{issuer}</span>
                <span className="font-medium shrink-0">{count}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
