"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Landmark } from "lucide-react";
import type { BankCreditReview } from "@/types";
import { assignBankCredit, dismissBankCredit, getBankCreditReview } from "@/lib/api";
import { useAppStore } from "@/hooks/use-app-store";
import { formatCents, formatDate } from "@/lib/utils";
import { useT } from "@/lib/i18n";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

/**
 * Bank credits the daily sync couldn't match to a benefit. Assigning one
 * applies it and teaches the sync that statement name for next time. Hidden
 * when there is nothing to review.
 */
export function BankCreditsWidget({ className = "" }: { className?: string }) {
  const t = useT();
  const refresh = useAppStore((s) => s.refresh);
  const [rows, setRows] = useState<BankCreditReview[]>([]);
  const [picked, setPicked] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      setRows(await getBankCreditReview());
    } catch {
      setRows([]); // bank sync off or not an admin: nothing to show
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const act = async (row: BankCreditReview, action: "assign" | "dismiss") => {
    setBusy(row.id);
    try {
      if (action === "assign") {
        await assignBankCredit(row.id, Number(picked[row.id]));
        await refresh();
      } else {
        await dismissBankCredit(row.id);
      }
      setRows((prev) => prev.filter((r) => r.id !== row.id));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("Couldn't save"));
    } finally {
      setBusy(null);
    }
  };

  if (rows.length === 0) return null;

  return (
    <div className={`bg-card rounded-xl border p-5 space-y-4 ${className}`}>
      <div className="flex items-center gap-2">
        <Landmark className="h-5 w-5 text-emerald-500" />
        <h2 className="font-semibold">{t("Review bank credits")}</h2>
      </div>
      <ul className="divide-y">
        {rows.map((row) => (
          <li key={row.id} className="flex flex-wrap items-center gap-2 py-2">
            <div className="min-w-0 flex-1 text-sm">
              <div className="font-medium">
                {formatCents(row.amount)} · <span className="uppercase">{row.name || t("credit")}</span>
              </div>
              <div className="text-xs text-muted-foreground">
                {row.card_name} · {formatDate(row.posted_date)}
              </div>
            </div>
            {row.benefits.length > 0 && (
              <Select value={picked[row.id] ?? ""} onValueChange={(v) => setPicked((p) => ({ ...p, [row.id]: v }))}>
                <SelectTrigger className="w-44" aria-label={t("Benefit for {name}", { name: row.name })}>
                  <SelectValue placeholder={t("Which benefit?")} />
                </SelectTrigger>
                <SelectContent>
                  {row.benefits.map((b) => (
                    <SelectItem key={b.id} value={String(b.id)}>{b.benefit_name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
            <Button size="sm" onClick={() => act(row, "assign")} disabled={busy !== null || !picked[row.id]}>
              {t("Apply")}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => act(row, "dismiss")} disabled={busy !== null}>
              {t("Not a benefit")}
            </Button>
          </li>
        ))}
      </ul>
    </div>
  );
}
