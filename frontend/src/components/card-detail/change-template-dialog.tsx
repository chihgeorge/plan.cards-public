"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import type { Card, CardTemplate } from "@/types";
import { changeCardTemplate, getTemplates } from "@/lib/api";
import { rankTemplates } from "@/lib/fuzzy";
import { useT } from "@/lib/i18n";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";

/**
 * "Wrong card?": swap a card to the right template, e.g. after a bad bank-import
 * suggestion. Benefits and the fee schedule are rebuilt as if the card had been
 * added with the right one; no product change goes on the timeline.
 */
export function ChangeTemplateDialog({ card, onClose, onChanged }: { card: Card; onClose: () => void; onChanged: () => void }) {
  const t = useT();
  const [templates, setTemplates] = useState<CardTemplate[]>([]);
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  useEffect(() => {
    getTemplates().then(setTemplates).catch(() => {
      setLoadFailed(true);
      toast.error(t("Failed to load card templates"));
    });
  }, []);

  const others = templates.filter((t) => t.id !== card.template_id);
  // No search: cards close to this card's name first, or every card if none are close (a custom name).
  const near = rankTemplates(others, card.card_name);
  const shown = (search.trim() ? rankTemplates(others, search) : near.length ? near : others).slice(0, 30);

  const save = async () => {
    if (!picked) return;
    setSaving(true);
    try {
      await changeCardTemplate(card.id, picked);
      toast.success(t("Card updated"));
      onChanged();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("Failed to change card"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open onOpenChange={(v) => !v && !saving && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>{t("Wrong card?")}</DialogTitle>
          <DialogDescription>
            {t("Pick the card this really is. Its name, annual fee and benefits are replaced with the right card's. Fees the bank posted are kept. This is a fix, not a product change.")}
          </DialogDescription>
        </DialogHeader>
        <Input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={t("Search cards (e.g. sapphire pref)")}
          aria-label={t("Search cards")}
          autoComplete="off"
          autoFocus
        />
        <div role="listbox" aria-label={t("Cards")} className="max-h-[40vh] overflow-y-auto rounded-md border divide-y">
          {shown.map((t) => (
            <button
              key={t.id}
              type="button"
              role="option"
              aria-selected={picked === t.id}
              onClick={() => setPicked(t.id)}
              className={`w-full text-left px-3 py-2 text-sm hover:bg-muted ${picked === t.id ? "bg-muted font-medium" : ""}`}
            >
              {t.name} <span className="text-muted-foreground">({t.issuer})</span>
            </button>
          ))}
          {shown.length === 0 && (
            <p className="px-3 py-2 text-sm text-muted-foreground">
              {loadFailed ? t("Could not load cards. Close and try again.") : t("No cards match.")}
            </p>
          )}
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose} disabled={saving}>{t("Cancel")}</Button>
          <Button onClick={save} disabled={!picked || saving}>{saving ? t("Saving…") : t("Change card")}</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
