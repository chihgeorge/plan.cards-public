"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import type { CardTemplate, PlaidAccount, PlaidImportRow, PlaidItemAccounts } from "@/types";
import { getTemplates, importPlaidAccounts } from "@/lib/api";
import { useAppStore } from "@/hooks/use-app-store";
import { toDateStr } from "@/lib/utils";
import { tNow, useT } from "@/lib/i18n";
import { rankTemplates } from "@/lib/fuzzy";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

// "skip", "create", or an existing card id to link ("card:12").
type Choice = string;

function initialChoice(acc: PlaidAccount): Choice {
  if (acc.suggestion?.kind === "existing" && acc.suggestion.card_id) return `card:${acc.suggestion.card_id}`;
  return acc.suggestion?.kind === "template" ? "create" : "skip";
}

// "none" = no template: the card takes the bank's account name.
const NO_TEMPLATE = "none";

/**
 * Templates for the picker, best match first. A search is fuzzy (abbreviations,
 * word order, typos). With no search: the bank's own issuer, ranked by how close
 * each is to the bank's account name. The chosen template always stays listed.
 */
export function filterTemplates(
  templates: CardTemplate[], search: string, institution: string | null, keep: string, accountName = "",
) {
  const kept = templates.filter((t) => t.id === keep);
  const rest = templates.filter((t) => t.id !== keep);
  if (search.trim()) return [...kept, ...rankTemplates(rest, search)];
  // Whole words, dots dropped ("U.S. Bank"), and the backend's alias ("American Express" = Amex).
  const norm = (s: string) => ` ${s.toLowerCase().replace(/\./g, "").replace(/[^a-z0-9]+/g, " ").trim()} `;
  const bank = norm(institution ?? "").replace(" american express ", " amex ");
  const own = rest.filter((t) => t.issuer && bank.trim() && bank.includes(norm(t.issuer)));
  if (!own.length) return [...kept, ...rest];
  const close = accountName ? rankTemplates(own, accountName) : [];
  return [...kept, ...close, ...own.filter((t) => !close.includes(t))];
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
  const t = useT();
  const cards = useAppStore((s) => s.cards);
  const profileCards = cards.filter((c) => c.profile_id === data.item.profile_id);
  const open = data.accounts.filter((a) => a.linked_card_id === null);
  const [choices, setChoices] = useState<Record<string, Choice>>(
    () => Object.fromEntries(open.map((a) => [a.account_id, initialChoice(a)])),
  );
  const [dates, setDates] = useState<Record<string, Date | undefined>>({});
  const [templateIds, setTemplateIds] = useState<Record<string, string>>(() =>
    Object.fromEntries(open.map((a) => [
      a.account_id,
      a.suggestion?.kind === "template" && a.suggestion.template_id ? a.suggestion.template_id : NO_TEMPLATE,
    ])),
  );
  const [searches, setSearches] = useState<Record<string, string>>({});
  const [templates, setTemplates] = useState<CardTemplate[]>([]);
  useEffect(() => {
    getTemplates().then(setTemplates).catch(() => toast.error(tNow("Failed to load card templates")));
  }, []);
  const [saving, setSaving] = useState(false);

  const chosenCards = Object.values(choices).filter((c) => c.startsWith("card:"));
  const rows: PlaidImportRow[] = [];
  for (const acc of open) {
    const choice = choices[acc.account_id];
    if (choice.startsWith("card:")) {
      rows.push({ account_id: acc.account_id, action: "link", card_id: Number(choice.slice(5)) });
    } else if (choice === "create") {
      const d = dates[acc.account_id];
      const tid = templateIds[acc.account_id];
      rows.push({
        account_id: acc.account_id,
        action: "create",
        template_id: tid === NO_TEMPLATE ? null : tid,
        // Blank: the daily sync estimates it once the bank's full history is in.
        open_date: d ? toDateStr(d) : null,
      });
    }
  }
  const duplicateCard = new Set(chosenCards).size !== chosenCards.length;
  // Older connections hold 90 days of history, too few to estimate from.
  const canEstimate = !!data.item.history_days;
  const missingDate = !canEstimate && rows.some((r) => r.action === "create" && !r.open_date);

  const save = async () => {
    setSaving(true);
    try {
      await importPlaidAccounts(data.item.id, rows);
      toast.success(rows.length === 1 ? t("{n} card linked", { n: 1 }) : t("{n} cards linked", { n: rows.length }));
      onImported();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("Import failed"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open onOpenChange={(v) => !v && !saving && onClose()}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>{t("Link accounts: {bank}", { bank: data.item.institution_name ?? t("Bank") })}</DialogTitle>
          <DialogDescription>
            {t("Link each credit card account to a card you track, or add it as a new card. Fees and credits start filling in on the next daily sync.")}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3 max-h-[60vh] overflow-y-auto">
          {data.accounts.map((acc) => {
            const label = `${acc.name}${acc.mask ? ` ··${acc.mask}` : ""}`;
            if (acc.linked_card_id !== null) {
              const card = cards.find((c) => c.id === acc.linked_card_id);
              return (
                <div key={acc.account_id} className="rounded-lg border p-3 text-sm text-muted-foreground">
                  {t("{label}: linked to {card}", { label, card: card?.card_name ?? t("a card") })}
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
                  <SelectTrigger aria-label={t("What to do with {label}", { label })}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="skip">{t("Skip")}</SelectItem>
                    <SelectItem value="create">{t("Add as a new card")}</SelectItem>
                    {profileCards
                      .filter((c) => !c.plaid_linked || c.id === acc.suggestion?.card_id)
                      .map((c) => (
                        <SelectItem key={c.id} value={`card:${c.id}`}>
                          {t("Link to {card}", { card: `${c.card_name}${c.last_digits ? ` ··${c.last_digits}` : ""}` })}
                        </SelectItem>
                      ))}
                  </SelectContent>
                </Select>
                {choice === "create" && (() => {
                  const tid = templateIds[acc.account_id];
                  const shown = filterTemplates(
                    templates, searches[acc.account_id] ?? "", data.item.institution_name,
                    tid === NO_TEMPLATE ? "" : tid, acc.name,
                  );
                  return (
                    <>
                      <Input
                        value={searches[acc.account_id] ?? ""}
                        onChange={(e) => setSearches((prev) => ({ ...prev, [acc.account_id]: e.target.value }))}
                        placeholder={t("Search cards (e.g. sapphire pref)")}
                        aria-label={t("Search cards for {label}", { label })}
                        autoComplete="off"
                      />
                      <Select
                        value={tid}
                        onValueChange={(v) => setTemplateIds((prev) => ({ ...prev, [acc.account_id]: v }))}
                      >
                        <SelectTrigger aria-label={t("Card for {label}", { label })}>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value={NO_TEMPLATE}>{t("No match: use the name \"{name}\"", { name: acc.name })}</SelectItem>
                          {shown.map((tpl) => (
                            <SelectItem key={tpl.id} value={tpl.id}>{tpl.name} ({tpl.issuer})</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                      <div className="flex items-center gap-2 text-sm">
                        <span className="text-muted-foreground">{t("Opened")}</span>
                        <DatePicker
                          value={dates[acc.account_id]}
                          onChange={(d) => setDates((prev) => ({ ...prev, [acc.account_id]: d }))}
                          placeholder={t("Open date")}
                        />
                      </div>
                      {!dates[acc.account_id] && canEstimate && (
                        <p className="text-xs text-muted-foreground">
                          {t("Left blank, it is estimated from the oldest transaction once the bank shares its full history (usually by the next day) and marked \"estimated\" on the card. Saving the card's edit form confirms it.")}
                        </p>
                      )}
                    </>
                  );
                })()}
              </div>
            );
          })}
          {open.length === 0 && (
            <p className="text-sm text-muted-foreground">{t("Every account at this bank is already linked.")}</p>
          )}
        </div>

        {duplicateCard && <p className="text-sm text-destructive">{t("Each card can be linked to only one account.")}</p>}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose} disabled={saving}>{t("Cancel")}</Button>
          <Button onClick={save} disabled={saving || rows.length === 0 || duplicateCard || missingDate}>
            {saving ? t("Saving…") : t("Save")}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
