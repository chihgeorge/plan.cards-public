"use client";

import { useState } from "react";
import { toast } from "sonner";
import type { PlaidAccount, PlaidImportRow, PlaidItemAccounts } from "@/types";
import { importPlaidAccounts } from "@/lib/api";
import { useAppStore } from "@/hooks/use-app-store";
import { toDateStr } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

// "skip", "create", or an existing card id to link ("card:12").
type Choice = string;

function initialChoice(acc: PlaidAccount): Choice {
  if (acc.suggestion?.kind === "existing" && acc.suggestion.card_id) return `card:${acc.suggestion.card_id}`;
  return acc.suggestion?.kind === "template" ? "create" : "skip";
}

/**
 * The import screen (design F7/D5): one row per credit account of a bank
 * connection. Each can be linked to a card you already have, created as a new
 * card (from the suggested template when there is one) or skipped.
 */
export function ImportAccountsDialog({
  data,
  onClose,
  onImported,
}: {
  data: PlaidItemAccounts;
  onClose: () => void;
  onImported: () => void;
}) {
  const cards = useAppStore((s) => s.cards);
  const profileCards = cards.filter((c) => c.profile_id === data.item.profile_id);
  const open = data.accounts.filter((a) => a.linked_card_id === null);
  const [choices, setChoices] = useState<Record<string, Choice>>(
    () => Object.fromEntries(open.map((a) => [a.account_id, initialChoice(a)])),
  );
  const [dates, setDates] = useState<Record<string, Date | undefined>>({});
  const [saving, setSaving] = useState(false);

  const chosenCards = Object.values(choices).filter((c) => c.startsWith("card:"));
  const rows: PlaidImportRow[] = [];
  let missingDate = false;
  for (const acc of open) {
    const choice = choices[acc.account_id];
    if (choice.startsWith("card:")) {
      rows.push({ account_id: acc.account_id, action: "link", card_id: Number(choice.slice(5)) });
    } else if (choice === "create") {
      const d = dates[acc.account_id];
      if (!d) missingDate = true;
      rows.push({
        account_id: acc.account_id,
        action: "create",
        template_id: acc.suggestion?.kind === "template" ? acc.suggestion.template_id : null,
        open_date: d ? toDateStr(d) : "",
      });
    }
  }
  const duplicateCard = new Set(chosenCards).size !== chosenCards.length;

  const save = async () => {
    setSaving(true);
    try {
      await importPlaidAccounts(data.item.id, rows);
      toast.success(`${rows.length} card${rows.length === 1 ? "" : "s"} linked`);
      onImported();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Import failed");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open onOpenChange={(v) => !v && !saving && onClose()}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Link accounts: {data.item.institution_name ?? "Bank"}</DialogTitle>
          <DialogDescription>
            Link each credit card account to a card you track, or add it as a new card. Fees and
            credits start filling in on the next daily sync.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3 max-h-[60vh] overflow-y-auto">
          {data.accounts.map((acc) => {
            const label = `${acc.name}${acc.mask ? ` ··${acc.mask}` : ""}`;
            if (acc.linked_card_id !== null) {
              const card = cards.find((c) => c.id === acc.linked_card_id);
              return (
                <div key={acc.account_id} className="rounded-lg border p-3 text-sm text-muted-foreground">
                  {label}: linked to {card?.card_name ?? "a card"}
                </div>
              );
            }
            const choice = choices[acc.account_id];
            return (
              <div key={acc.account_id} className="rounded-lg border p-3 space-y-2">
                <div className="text-sm font-medium">{label}</div>
                <Select
                  value={choice}
                  onValueChange={(v) => setChoices((prev) => ({ ...prev, [acc.account_id]: v }))}
                >
                  <SelectTrigger aria-label={`What to do with ${label}`}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="skip">Skip</SelectItem>
                    <SelectItem value="create">
                      Add as a new card{acc.suggestion?.kind === "template" ? `: ${acc.suggestion.name}` : ""}
                    </SelectItem>
                    {profileCards
                      .filter((c) => !c.plaid_linked || c.id === acc.suggestion?.card_id)
                      .map((c) => (
                        <SelectItem key={c.id} value={`card:${c.id}`}>
                          Link to {c.card_name}{c.last_digits ? ` ··${c.last_digits}` : ""}
                        </SelectItem>
                      ))}
                  </SelectContent>
                </Select>
                {choice === "create" && (
                  <div className="flex items-center gap-2 text-sm">
                    <span className="text-muted-foreground">Opened</span>
                    <DatePicker
                      value={dates[acc.account_id]}
                      onChange={(d) => setDates((prev) => ({ ...prev, [acc.account_id]: d }))}
                      placeholder="Open date (required)"
                    />
                  </div>
                )}
              </div>
            );
          })}
          {open.length === 0 && (
            <p className="text-sm text-muted-foreground">Every account at this bank is already linked.</p>
          )}
        </div>

        {duplicateCard && <p className="text-sm text-destructive">Each card can be linked to only one account.</p>}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose} disabled={saving}>Cancel</Button>
          <Button onClick={save} disabled={saving || rows.length === 0 || missingDate || duplicateCard}>
            {saving ? "Saving…" : "Save"}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
