"use client";

import { useCallback, useEffect, useId, useState } from "react";
import type { Card, CardCertificate, CardValue } from "@/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { getCardValue, updateCardCertificate } from "@/lib/api";
import { formatCents, formatDate, parseDollarsToCents, toDateStr } from "@/lib/utils";
import { useToday } from "@/hooks/use-timezone";
import { useT } from "@/lib/i18n";
import { toast } from "sonner";
import { ChevronDown, Scale } from "lucide-react";

const SECTION_HEADER_CLASS = "flex items-center gap-2 text-left min-h-[44px] sm:min-h-0 py-2 -my-2";

/** "$145–185" for a points range; one figure when low and high match. */
export function formatRange(low: number, high: number): string {
  if (low === high) return formatCents(low);
  return `${formatCents(low)}–${formatCents(high).replace("$", "")}`;
}

/** True when the "2026-12" review stamp is more than 13 months old. */
export function isStale(reviewed: string | null, today = new Date()): boolean {
  const m = reviewed?.match(/^(\d{4})-(\d{2})/);
  if (!m) return false;
  const months = (today.getFullYear() - Number(m[1])) * 12 + (today.getMonth() + 1 - Number(m[2]));
  return months > 13;
}

interface FeeValueSectionProps {
  card: Card;
  accentTint: string;
  expanded: boolean;
  onToggleExpand: () => void;
  onUpdated?: () => void;
}

export function FeeValueSection({ card, accentTint, expanded, onToggleExpand, onUpdated }: FeeValueSectionProps) {
  const t = useT();
  const today = useToday();  // the configured timezone's date, the one the server checks redeemed_on against
  const todayStr = toDateStr(today);
  const formId = useId();
  const [back, setBack] = useState(0);
  const [value, setValue] = useState<CardValue | null>(null);
  // Last basis seen, so an empty previous year keeps the calendar-year labels.
  const [calendar, setCalendar] = useState(false);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [marking, setMarking] = useState<number | null>(null);
  const [markDate, setMarkDate] = useState("");
  const [markPrice, setMarkPrice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (isLive: () => boolean = () => true) => {
    try {
      const v = await getCardValue(card.id, back);
      if (!isLive()) return;
      setValue(v);
      if (v) setCalendar(v.basis === "calendar_year");
      setFailed(false);
    } catch {
      if (isLive()) setFailed(true);
    } finally {
      if (isLive()) setLoading(false);
    }
  }, [card.id, back]);

  // `card` changes when a benefit or event edit refreshes it, so credits and the verdict follow.
  useEffect(() => {
    let live = true;
    setLoading(true);
    load(() => live);
    return () => { live = false; };
  }, [load, card]);

  const save = async (cert: CardCertificate, redeemed: boolean) => {
    let price: number | null = null;
    if (redeemed && markPrice.trim()) {
      price = parseDollarsToCents(markPrice);
      if (price === null || price < 0) {
        toast.error(t("Price must be a dollar amount"));
        return;
      }
    }
    setBusy(true);
    try {
      await updateCardCertificate(card.id, cert.id, redeemed
        ? { redeemed_on: markDate || todayStr, redeemed_value_cents: price }
        : { redeemed_on: null });
      setMarking(null);
      await load();
      onUpdated?.();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("Couldn't save"));
    } finally {
      setBusy(false);
    }
  };

  const verdictBadge = value && (
    value.verdict === "earned" ? (
      <Badge className="text-xs bg-emerald-600 hover:bg-emerald-600">{t("Earned back")}</Badge>
    ) : value.verdict === "earned_with_points" ? (
      <Badge className="text-xs bg-amber-500 hover:bg-amber-500" title={t("Counts points at the low estimate")}>{t("Earned back with points")}</Badge>
    ) : (
      <Badge variant="secondary" className="text-xs">{t("{amount} short", { amount: formatCents(value.short_by_cents) })}</Badge>
    )
  );

  const yearToggle = (
    <div className="flex gap-1">
      <Button size="sm" variant={back === 0 ? "secondary" : "ghost"} className="h-7 px-2 text-xs" onClick={() => setBack(0)}>{calendar ? t("This year") : t("This fee year")}</Button>
      <Button size="sm" variant={back === 1 ? "secondary" : "ghost"} className="h-7 px-2 text-xs" onClick={() => setBack(1)}>{calendar ? t("Previous year") : t("Previous fee year")}</Button>
    </div>
  );

  return (
    <div className="space-y-3">
      <div className="h-px" style={{ backgroundColor: accentTint }} />
      <div className="flex items-center justify-between">
        <button onClick={onToggleExpand} aria-expanded={expanded} className={SECTION_HEADER_CLASS}>
          <ChevronDown className={`h-3.5 w-3.5 text-muted-foreground transition-transform ${!expanded ? "-rotate-90" : ""}`} />
          <Scale className="h-4 w-4 text-muted-foreground" />
          <h4 className="font-medium text-sm">{t("Annual fee earn-back")}</h4>
          {!loading && verdictBadge}
        </button>
      </div>

      {expanded && loading && <Skeleton className="h-16 w-full" />}
      {expanded && !loading && failed && <p className="text-sm text-muted-foreground">{t("Couldn't load the earn-back.")}</p>}
      {expanded && !loading && !failed && !value && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm text-muted-foreground">
            {back === 0 ? t("No annual fee has posted yet.") : calendar ? t("No earlier year.") : t("No earlier fee year.")}
          </p>
          {back > 0 && yearToggle}
        </div>
      )}

      {expanded && !loading && value && (
        <div className="space-y-3 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground">
              {value.basis === "calendar_year"
                ? value.is_current
                  ? t("Calendar year {year} · {n} days left", { year: value.window_start.slice(0, 4), n: value.days_left })
                  : t("Calendar year {year}", { year: value.window_start.slice(0, 4) })
                : value.is_current
                ? t("Fee year {start} – {end} · {n} days left", { start: formatDate(value.window_start), end: formatDate(value.window_end), n: value.days_left })
                : t("Fee year {start} – {end}", { start: formatDate(value.window_start), end: formatDate(value.window_end) })}
            </p>
            {yearToggle}
          </div>

          <p className="font-medium">
            {t("Returned {realized} of a {fee} fee", { realized: formatCents(value.realized_cents), fee: formatCents(value.fee_cents) })}
          </p>
          {value.fee_expected && (
            <p className="text-xs text-muted-foreground">{t("The fee has not posted yet, so this uses the card's annual fee.")}</p>
          )}

          <div className="rounded-lg border p-3 space-y-2">
            <p className="text-xs font-medium text-muted-foreground">{t("Exact")}</p>
            <Row label={t("Credits used")} amount={formatCents(value.credits_cents)} />
            {value.signup_cash_cents > 0 && <Row label={t("Signup bonus")} amount={formatCents(value.signup_cash_cents)} />}

            {value.redeemed.length > 0 && (
              <>
                <p className="text-xs font-medium text-muted-foreground pt-1">{t("Certificates")}</p>
                {value.redeemed.map((c) => (
                  <div key={c.id} className="space-y-0.5">
                    <Row
                      label={`${c.name} · ${c.redeemed_on
                        ? formatDate(c.redeemed_on)
                        : c.expires_on ? t("Unused, expires {date}", { date: formatDate(c.expires_on) }) : t("Unused")}`}
                      amount={formatCents(c.redeemed_value_cents ?? c.value_cents ?? 0)}
                    />
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>
                        {c.redeemed_value_cents != null
                          ? t("Your price")
                          : c.value_source ? t("Valued at: {source}", { source: c.value_source }) : t("No published value")}
                      </span>
                      {c.redeemed_on && (
                        <Button size="sm" variant="ghost" className="h-6 px-2 text-xs" disabled={busy} onClick={() => save(c, false)}>
                          {t("Mark unused")}
                        </Button>
                      )}
                    </div>
                  </div>
                ))}
              </>
            )}

            {value.points_items.length > 0 && (
              <>
                <p className="text-xs font-medium text-muted-foreground pt-1">{t("Estimated points")}</p>
                {value.points_items.map((p, i) => (
                  <div key={i} className="space-y-0.5">
                    <Row
                      label={`${p.name} · ${t("{n} points", { n: p.points.toLocaleString("en-US") })}`}
                      amount={p.low_cents != null && p.high_cents != null ? formatRange(p.low_cents, p.high_cents) : "—"}
                    />
                    <p className="text-xs text-muted-foreground">
                      {p.cpp_low != null
                        ? t("{low}–{high}¢ per point ({program})", { low: p.cpp_low, high: p.cpp_high ?? p.cpp_low, program: p.program_name ?? "" })
                        : t("No valuation for this program")}
                    </p>
                  </div>
                ))}
              </>
            )}

            <div className="h-px bg-border" />
            <Row
              label={t("Total for the verdict (points at the low end)")}
              amount={`${formatCents(value.realized_cents + value.points_low_cents)} / ${formatCents(value.fee_cents)}`}
            />
          </div>

          {value.in_hand.length > 0 && (
            <div className="space-y-2">
              <p className="text-xs font-medium text-muted-foreground">{t("Not used yet")}</p>
              {value.in_hand.map((c) => (
                <div key={c.id} className="rounded-lg border p-3 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate">{c.name}</p>
                      <p className="text-xs text-muted-foreground">
                        {c.expires_on ? t("Expires {date}", { date: formatDate(c.expires_on) }) : t("Issued {date}", { date: formatDate(c.issued_on) })}
                        {c.value_cents != null && ` · ${formatCents(c.value_cents)}`}
                      </p>
                    </div>
                    {marking !== c.id && (
                      <Button size="sm" variant="outline" className="h-7 px-2 text-xs shrink-0"
                        onClick={() => { setMarking(c.id); setMarkDate(todayStr); setMarkPrice(""); }}>
                        {t("Mark used")}
                      </Button>
                    )}
                  </div>
                  {marking === c.id && (
                    <div className="grid grid-cols-2 gap-2 items-end">
                      <div className="space-y-1">
                        <Label htmlFor={`${formId}-date`} className="text-xs">{t("Date used")}</Label>
                        <Input id={`${formId}-date`} type="date" className="h-8 text-sm" value={markDate} onChange={(e) => setMarkDate(e.target.value)} />
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor={`${formId}-price`} className="text-xs">{t("Actual cash price ($, optional)")}</Label>
                        <Input id={`${formId}-price`} inputMode="decimal" className="h-8 text-sm" value={markPrice}
                          placeholder={c.value_cents != null ? String(c.value_cents / 100) : ""}
                          onChange={(e) => setMarkPrice(e.target.value)} />
                      </div>
                      <div className="col-span-2 flex justify-end gap-1.5">
                        <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => setMarking(null)}>{t("Cancel")}</Button>
                        <Button size="sm" className="h-7 px-2 text-xs" disabled={busy} onClick={() => save(c, true)}>{t("Save")}</Button>
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {value.expired_unused.length > 0 && (
            <div className="space-y-1">
              <p className="text-xs font-medium text-muted-foreground">{t("Expired unused")}</p>
              {value.expired_unused.map((c) => (
                <div key={c.id} className="flex items-baseline justify-between gap-3 text-sm text-muted-foreground">
                  <span className="min-w-0 truncate line-through">{c.name}</span>
                  <span className="text-xs shrink-0">
                    {t("Expired {date}", { date: formatDate(c.expires_on!) })}
                    {c.value_cents != null && ` · ${formatCents(c.value_cents)}`}
                  </span>
                </div>
              ))}
            </div>
          )}

          <p className="text-xs text-muted-foreground">{t("Not counted: lounges, insurance, elite status and points earned on spend.")}</p>
          {isStale(value.programs_reviewed, today) && (
            <p className="text-xs text-amber-600">{t("Point values were last reviewed {date}; they may be out of date.", { date: value.programs_reviewed ?? "" })}</p>
          )}
        </div>
      )}
    </div>
  );
}

function Row({ label, amount }: { label: string; amount: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <span className="min-w-0 truncate">{label}</span>
      <span className="tabular-nums shrink-0">{amount}</span>
    </div>
  );
}
