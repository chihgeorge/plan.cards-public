"use client";

import { useState } from "react";
import type { CardBenefit } from "@/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { setBenefitHistory, updateBenefitUsage } from "@/lib/api";
import { centsToDollarInput, formatCents, formatDate, parseDollarsToCents } from "@/lib/utils";
import { toast } from "sonner";
import { ChevronDown } from "lucide-react";
import { useT } from "@/lib/i18n";

const CURRENT = "current";

/** This year's total for one credit, and each period's amount, editable. The
    current period saves through the usage endpoint, ended ones through history. */
export function BenefitHistory({ cardId, benefit, onSaved }: { cardId: number; benefit: CardBenefit; onSaved: () => void | Promise<void> }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [newStart, setNewStart] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  const rows = [
    { key: CURRENT, start: benefit.period_start, used: benefit.amount_used },
    ...(benefit.usage_history ?? []).map((r) => ({ key: r.period_start, start: r.period_start, used: r.amount_used })),
  ];

  const save = async (key: string, start: string | null, raw: string) => {
    const cents = parseDollarsToCents(raw);
    if (cents === null || cents < 0 || !start) {
      toast.error(t("Enter a dollar amount"));
      return;
    }
    setBusy(key);
    try {
      if (key === CURRENT) await updateBenefitUsage(cardId, benefit.id, { amount_used: cents, period_start: start });
      else await setBenefitHistory(cardId, benefit.id, { period_start: start, amount_used: cents });
      setDrafts((d) => { const next = { ...d }; delete next[key]; return next; });
      if (key === "new") setNewStart("");
      await onSaved();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("Failed to update usage"));
    } finally {
      setBusy(null);
    }
  };

  const amountInput = (key: string, fallback: string, label: string) => (
    <>
      <span aria-hidden="true">$</span>
      <Input
        className="h-7 w-20 text-sm"
        type="number" inputMode="decimal" step="0.01" min="0" enterKeyHint="done"
        aria-label={label}
        value={drafts[key] ?? fallback}
        onChange={(e) => setDrafts((d) => ({ ...d, [key]: e.target.value }))}
      />
      <Button type="submit" size="sm" variant="outline" className="h-7 px-2 text-xs" disabled={busy === key}>
        {t("Save")}
      </Button>
    </>
  );

  return (
    <div className="text-xs text-muted-foreground space-y-1.5">
      <button type="button" className="flex items-center gap-1 hover:text-foreground" aria-expanded={open} onClick={() => setOpen(!open)}>
        <ChevronDown className={`h-3 w-3 transition-transform ${!open ? "-rotate-90" : ""}`} />
        {t("Used this year: {amount}", { amount: formatCents(benefit.used_this_year) })}
      </button>
      {open && (
        <div className="space-y-1.5 pl-4">
          {rows.map((row) => (
            <form key={row.key} className="flex flex-wrap items-center gap-1.5" onSubmit={(e) => { e.preventDefault(); save(row.key, row.start, drafts[row.key] ?? centsToDollarInput(row.used)); }}>
              <span className="w-40 shrink-0">
                {formatDate(row.start)}{row.key === CURRENT && ` · ${t("current period")}`}
              </span>
              {amountInput(row.key, centsToDollarInput(row.used), t("Dollars of {name} used in the period starting {date}", { name: benefit.benefit_name, date: formatDate(row.start) }))}
            </form>
          ))}
          <form className="flex flex-wrap items-center gap-1.5" onSubmit={(e) => { e.preventDefault(); save("new", newStart || null, drafts.new ?? ""); }}>
            <Input
              className="h-7 w-40 shrink-0 text-xs"
              type="date"
              aria-label={t("Start date of an earlier period of {name}", { name: benefit.benefit_name })}
              value={newStart}
              onChange={(e) => setNewStart(e.target.value)}
            />
            {amountInput("new", "", t("Dollars of {name} used in that earlier period", { name: benefit.benefit_name }))}
          </form>
        </div>
      )}
    </div>
  );
}
