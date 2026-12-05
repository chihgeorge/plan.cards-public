"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Plus, Pencil, Trash2, Check } from "lucide-react";
import type { BankAccount, BankAccountInput } from "@/types";
import { useAppStore } from "@/hooks/use-app-store";
import { createBankAccount, deleteBankAccount, getBankAccounts, updateBankAccount } from "@/lib/api";
import { formatCurrency, formatDate, getToday, parseDateStr, parseMoneyField, toDateStr } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { DatePicker } from "@/components/ui/date-picker";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { msg, tNow, useT } from "@/lib/i18n";

const ACCOUNT_TYPES = ["checking", "savings", "brokerage", "other"] as const;
// Lowercase like the enum values: the CSS capitalizes them in English.
const ACCOUNT_TYPE_LABELS: Record<string, string> = {
  checking: msg("checking"),
  savings: msg("savings"),
  brokerage: msg("brokerage"),
  other: msg("other"),
};

function daysUntil(dateStr: string): number {
  // getToday() carries the current time of day when no timezone is set, so
  // compare date-only strings: both sides parse to local midnight.
  const today = parseDateStr(toDateStr(getToday()));
  return Math.round((parseDateStr(dateStr).getTime() - today.getTime()) / 86_400_000);
}

function bonusStatus(a: BankAccount): { label: string; className?: string; variant: "default" | "secondary" | "outline" } | null {
  if (!a.bonus_amount) return null;
  if (a.bonus_earned) return { label: tNow("Bonus earned"), variant: "default" };
  if (a.bonus_missed) return { label: tNow("Bonus missed"), variant: "secondary" };
  if (!a.bonus_deadline) return { label: tNow("Bonus pending"), variant: "outline" };
  const days = daysUntil(a.bonus_deadline);
  if (days < 0) return { label: tNow("Deadline passed {n}d ago", { n: -days }), variant: "outline", className: "text-danger border-current" };
  return {
    label: tNow("{n}d left", { n: days }),
    variant: "outline",
    className: days <= 14 ? "text-danger border-current" : undefined,
  };
}

type FormState = {
  profile_id: string;
  bank: string;
  account_name: string;
  account_type: BankAccount["account_type"];
  last_digits: string;
  status: BankAccount["status"];
  open_date?: Date;
  close_date?: Date;
  monthly_fee: string;
  fee_waiver_notes: string;
  bonus_amount: string;
  bonus_requirement: string;
  bonus_deadline?: Date;
  bonus_result: "pending" | "earned" | "missed";
  bonus_received_date?: Date;
  earliest_close_date?: Date;
  notes: string;
};

const toDate = (s: string | null) => (s ? parseDateStr(s) : undefined);
const fromDate = (d?: Date) => (d ? toDateStr(d) : null);

function toForm(a: BankAccount | null, defaultProfileId: string): FormState {
  return {
    profile_id: a ? String(a.profile_id) : defaultProfileId,
    bank: a?.bank ?? "",
    account_name: a?.account_name ?? "",
    account_type: a?.account_type ?? "checking",
    last_digits: a?.last_digits ?? "",
    status: a?.status ?? "open",
    open_date: toDate(a?.open_date ?? null),
    close_date: toDate(a?.close_date ?? null),
    monthly_fee: a?.monthly_fee != null ? String(a.monthly_fee) : "",
    fee_waiver_notes: a?.fee_waiver_notes ?? "",
    bonus_amount: a?.bonus_amount != null ? String(a.bonus_amount) : "",
    bonus_requirement: a?.bonus_requirement ?? "",
    bonus_deadline: toDate(a?.bonus_deadline ?? null),
    bonus_result: a?.bonus_earned ? "earned" : a?.bonus_missed ? "missed" : "pending",
    bonus_received_date: toDate(a?.bonus_received_date ?? null),
    earliest_close_date: toDate(a?.earliest_close_date ?? null),
    notes: a?.notes ?? "",
  };
}

function AccountDialog({
  account,
  open,
  onClose,
  onSaved,
}: {
  account: BankAccount | null;
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const t = useT();
  const { profiles, selectedProfileId } = useAppStore();
  const defaultProfileId = selectedProfileId !== "all" ? selectedProfileId : String(profiles[0]?.id ?? "");
  const [f, setF] = useState<FormState>(() => toForm(account, defaultProfileId));
  const [saving, setSaving] = useState(false);
  const set = <K extends keyof FormState>(key: K, value: FormState[K]) => setF((prev) => ({ ...prev, [key]: value }));

  // Re-seed whenever the dialog opens for a different account.
  useEffect(() => {
    if (open) setF(toForm(account, defaultProfileId));
  }, [open, account, defaultProfileId]);

  const save = async () => {
    if (saving) return;
    setSaving(true);
    try {
      if (f.last_digits && !/^\d{1,5}$/.test(f.last_digits)) throw new Error(t("Last digits must be 1 to 5 digits"));
      const monthlyFee = parseMoneyField(f.monthly_fee, t("Monthly fee"));
      const bonusAmount = parseMoneyField(f.bonus_amount, t("Bonus amount"));
      if (monthlyFee !== null && monthlyFee < 0) throw new Error(t("Monthly fee cannot be negative"));
      if (bonusAmount !== null && bonusAmount <= 0) throw new Error(t("Bonus amount must be more than 0 (leave it empty for no bonus)"));
      const data: BankAccountInput = {
        profile_id: parseInt(f.profile_id),
        bank: f.bank.trim(),
        account_name: f.account_name.trim(),
        account_type: f.account_type,
        last_digits: f.last_digits || null,
        status: f.status,
        open_date: fromDate(f.open_date),
        close_date: f.status === "closed" ? fromDate(f.close_date) : null,
        monthly_fee: monthlyFee,
        fee_waiver_notes: f.fee_waiver_notes.trim() || null,
        bonus_amount: bonusAmount,
        bonus_requirement: f.bonus_requirement.trim() || null,
        bonus_deadline: fromDate(f.bonus_deadline),
        bonus_earned: f.bonus_result === "earned",
        bonus_missed: f.bonus_result === "missed",
        bonus_received_date: f.bonus_result === "earned" ? fromDate(f.bonus_received_date) : null,
        earliest_close_date: fromDate(f.earliest_close_date),
        notes: f.notes.trim() || null,
      };
      if (account) {
        // The profile of an existing account is fixed; the API has no move.
        delete data.profile_id;
        await updateBankAccount(account.id, data);
      } else {
        await createBankAccount(data);
      }
      toast.success(account ? t("Bank account updated") : t("Bank account added"));
      onSaved();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("Failed to save bank account"));
    } finally {
      setSaving(false);
    }
  };

  const canSave = !!f.profile_id && !!f.bank.trim() && !!f.account_name.trim();

  return (
    <Dialog open={open} onOpenChange={(v) => !v && !saving && onClose()}>
      <DialogContent className="max-w-lg max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{account ? t("Edit bank account") : t("Add bank account")}</DialogTitle>
          <DialogDescription>{t("Account details and its opening bonus.")}</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (canSave) save();
          }}
        >
          {!account && (
            <div className="space-y-1.5">
              <Label>{t("Profile")}</Label>
              <Select value={f.profile_id} onValueChange={(v) => set("profile_id", v)}>
                <SelectTrigger aria-label={t("Profile")}><SelectValue placeholder={t("Select profile")} /></SelectTrigger>
                <SelectContent>
                  {profiles.map((p) => (
                    <SelectItem key={p.id} value={String(p.id)}>{p.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <Label htmlFor="ba-bank">{t("Bank")}</Label>
              <Input id="ba-bank" value={f.bank} onChange={(e) => set("bank", e.target.value)} maxLength={100} placeholder="Chase" autoComplete="off" />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ba-name">{t("Account name")}</Label>
              <Input id="ba-name" value={f.account_name} onChange={(e) => set("account_name", e.target.value)} maxLength={200} placeholder="Total Checking" autoComplete="off" />
            </div>
            <div className="space-y-1.5">
              <Label>{t("Type")}</Label>
              <Select value={f.account_type} onValueChange={(v) => set("account_type", v as FormState["account_type"])}>
                <SelectTrigger aria-label={t("Account type")} className="capitalize"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {ACCOUNT_TYPES.map((type) => (
                    <SelectItem key={type} value={type} className="capitalize">{t(ACCOUNT_TYPE_LABELS[type])}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ba-digits">{t("Last digits")}</Label>
              <Input id="ba-digits" value={f.last_digits} onChange={(e) => set("last_digits", e.target.value)} maxLength={5} inputMode="numeric" placeholder="1234" autoComplete="off" />
            </div>
            <div className="space-y-1.5">
              <Label>{t("Opened|bank account")}</Label>
              <DatePicker value={f.open_date} onChange={(d) => set("open_date", d)} />
            </div>
            <div className="space-y-1.5">
              <Label>{t("Status")}</Label>
              <Select value={f.status} onValueChange={(v) => set("status", v as FormState["status"])}>
                <SelectTrigger aria-label={t("Status")} className="capitalize"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="open">{t("Open")}</SelectItem>
                  <SelectItem value="closed">{t("Closed|bank account")}</SelectItem>
                </SelectContent>
              </Select>
            </div>
            {f.status === "closed" && (
              <div className="space-y-1.5">
                <Label>{t("Closed|bank account")}</Label>
                <DatePicker value={f.close_date} onChange={(d) => set("close_date", d)} />
              </div>
            )}
            <div className="space-y-1.5">
              <Label htmlFor="ba-fee">{t("Monthly fee ($)")}</Label>
              <Input id="ba-fee" value={f.monthly_fee} onChange={(e) => set("monthly_fee", e.target.value)} inputMode="numeric" placeholder="12" autoComplete="off" />
            </div>
            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="ba-waiver">{t("How to waive the fee")}</Label>
              <Input id="ba-waiver" value={f.fee_waiver_notes} onChange={(e) => set("fee_waiver_notes", e.target.value)} maxLength={1000} placeholder={t("$500 direct deposit per month")} autoComplete="off" />
            </div>
          </div>

          <div className="border-t pt-4 grid grid-cols-1 sm:grid-cols-2 gap-4">
            <h3 className="text-sm font-semibold sm:col-span-2">{t("Opening bonus")}</h3>
            <div className="space-y-1.5">
              <Label htmlFor="ba-bonus">{t("Bonus amount ($)")}</Label>
              <Input id="ba-bonus" value={f.bonus_amount} onChange={(e) => set("bonus_amount", e.target.value)} inputMode="numeric" placeholder="300" autoComplete="off" />
            </div>
            <div className="space-y-1.5">
              <Label>{t("Requirement deadline")}</Label>
              <DatePicker value={f.bonus_deadline} onChange={(d) => set("bonus_deadline", d)} />
            </div>
            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="ba-req">{t("Requirement")}</Label>
              <Input id="ba-req" value={f.bonus_requirement} onChange={(e) => set("bonus_requirement", e.target.value)} maxLength={1000} placeholder={t("$1,000 direct deposit within 90 days")} autoComplete="off" />
            </div>
            <div className="space-y-1.5">
              <Label>{t("Result")}</Label>
              <Select value={f.bonus_result} onValueChange={(v) => set("bonus_result", v as FormState["bonus_result"])}>
                <SelectTrigger aria-label={t("Bonus result")} className="capitalize"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="pending">{t("Pending")}</SelectItem>
                  <SelectItem value="earned">{t("Earned")}</SelectItem>
                  <SelectItem value="missed">{t("Missed")}</SelectItem>
                </SelectContent>
              </Select>
            </div>
            {f.bonus_result === "earned" && (
              <div className="space-y-1.5">
                <Label>{t("Bonus received")}</Label>
                <DatePicker value={f.bonus_received_date} onChange={(d) => set("bonus_received_date", d)} />
              </div>
            )}
            <div className="space-y-1.5">
              <Label>{t("Safe to close after")}</Label>
              <DatePicker value={f.earliest_close_date} onChange={(d) => set("earliest_close_date", d)} />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="ba-notes">{t("Notes")}</Label>
            <Input id="ba-notes" value={f.notes} onChange={(e) => set("notes", e.target.value)} maxLength={2000} autoComplete="off" />
          </div>

          <div className="flex gap-2 justify-end">
            <Button type="button" variant="outline" onClick={onClose} disabled={saving}>{t("Cancel")}</Button>
            <Button type="submit" disabled={saving || !canSave}>{saving ? t("Saving...") : t("Save")}</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export default function BankAccountsPage() {
  const t = useT();
  const { profiles, selectedProfileId } = useAppStore();
  const [accounts, setAccounts] = useState<BankAccount[] | null>(null);
  const [editing, setEditing] = useState<BankAccount | null>(null);
  const [showDialog, setShowDialog] = useState(false);
  const [deleting, setDeleting] = useState<BankAccount | null>(null);

  const load = useCallback(async () => {
    try {
      setAccounts(await getBankAccounts());
    } catch (e) {
      toast.error(e instanceof Error ? e.message : tNow("Failed to load bank accounts"));
      setAccounts((prev) => prev ?? []);
    }
  }, []);

  // Reload with the profile list: deleting a profile cascades to its accounts.
  useEffect(() => {
    load();
  }, [load, profiles]);

  const visible = (accounts ?? []).filter(
    (a) => selectedProfileId === "all" || a.profile_id === parseInt(selectedProfileId)
  );
  const earned = visible.filter((a) => a.bonus_earned).reduce((sum, a) => sum + (a.bonus_amount ?? 0), 0);
  const pending = visible
    .filter((a) => !a.bonus_earned && !a.bonus_missed)
    .reduce((sum, a) => sum + (a.bonus_amount ?? 0), 0);

  const markEarned = async (a: BankAccount) => {
    try {
      await updateBankAccount(a.id, { bonus_earned: true, bonus_received_date: toDateStr(getToday()) });
      toast.success(t("Bonus marked as earned"));
      load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("Failed to update bank account"));
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-bold">{t("Bank accounts")}</h1>
        <Button onClick={() => { setEditing(null); setShowDialog(true); }} disabled={profiles.length === 0}>
          <Plus className="h-4 w-4 mr-1" aria-hidden="true" />
          {t("Add account")}
        </Button>
      </div>

      {visible.length > 0 && (
        <p className="text-sm text-muted-foreground">
          {t("Bonuses earned:")} <span className="font-medium text-foreground">{formatCurrency(earned)}</span>
          {" · "}
          {t("pending:")} <span className="font-medium text-foreground">{formatCurrency(pending)}</span>
        </p>
      )}

      {accounts === null ? (
        <p role="status" className="text-sm text-muted-foreground">{t("Loading bank accounts…")}</p>
      ) : visible.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          {profiles.length === 0 ? t("Add a profile first, then add bank accounts to it.") : t("No bank accounts yet.")}
        </p>
      ) : (
        <ul className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {visible.map((a) => {
            const status = bonusStatus(a);
            const lockDays = a.status === "open" && a.earliest_close_date ? daysUntil(a.earliest_close_date) : null;
            return (
              <li key={a.id} className="rounded-xl border bg-card p-4 space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="font-semibold truncate">{a.bank}</p>
                    <p className="text-sm text-muted-foreground truncate">
                      {a.account_name}
                      {a.last_digits ? ` ···${a.last_digits}` : ""}
                    </p>
                  </div>
                  <div className="flex shrink-0 gap-1">
                    <Button size="icon" variant="ghost" className="h-8 w-8 min-h-[44px] min-w-[44px] sm:min-h-0 sm:min-w-0" aria-label={t("Edit {account}", { account: `${a.bank} ${a.account_name}` })} onClick={() => { setEditing(a); setShowDialog(true); }}>
                      <Pencil className="h-4 w-4" aria-hidden="true" />
                    </Button>
                    <Button size="icon" variant="ghost" className="h-8 w-8 min-h-[44px] min-w-[44px] sm:min-h-0 sm:min-w-0" aria-label={t("Delete {account}", { account: `${a.bank} ${a.account_name}` })} onClick={() => setDeleting(a)}>
                      <Trash2 className="h-4 w-4" aria-hidden="true" />
                    </Button>
                  </div>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  <Badge variant="secondary" className="capitalize">{t(ACCOUNT_TYPE_LABELS[a.account_type] ?? a.account_type)}</Badge>
                  {a.status === "closed" && <Badge variant="outline">{t("Closed|bank account")}</Badge>}
                  {selectedProfileId === "all" && (
                    <Badge variant="outline">{profiles.find((p) => p.id === a.profile_id)?.name}</Badge>
                  )}
                  {status && <Badge variant={status.variant} className={status.className}>{status.label}</Badge>}
                </div>

                <dl className="text-sm space-y-1">
                  {a.bonus_amount != null && (
                    <div className="flex justify-between gap-2">
                      <dt className="text-muted-foreground">{t("Bonus")}</dt>
                      <dd className="font-medium">{formatCurrency(a.bonus_amount)}</dd>
                    </div>
                  )}
                  {a.bonus_requirement && (
                    <div className="flex justify-between gap-2">
                      <dt className="text-muted-foreground shrink-0">{t("Requirement")}</dt>
                      <dd className="text-right">{a.bonus_requirement}</dd>
                    </div>
                  )}
                  {a.bonus_deadline && !a.bonus_earned && !a.bonus_missed && (
                    <div className="flex justify-between gap-2">
                      <dt className="text-muted-foreground">{t("Deadline")}</dt>
                      <dd>{formatDate(a.bonus_deadline)}</dd>
                    </div>
                  )}
                  {a.open_date && (
                    <div className="flex justify-between gap-2">
                      <dt className="text-muted-foreground">{t("Opened|bank account")}</dt>
                      <dd>{formatDate(a.open_date)}</dd>
                    </div>
                  )}
                  {a.monthly_fee != null && (
                    <div className="flex justify-between gap-2">
                      <dt className="text-muted-foreground">{t("Monthly fee")}</dt>
                      <dd>{formatCurrency(a.monthly_fee)}</dd>
                    </div>
                  )}
                  {a.fee_waiver_notes && (
                    <div className="flex justify-between gap-2">
                      <dt className="text-muted-foreground shrink-0">{t("Fee waiver")}</dt>
                      <dd className="text-right">{a.fee_waiver_notes}</dd>
                    </div>
                  )}
                  {lockDays !== null && (
                    <div className="flex justify-between gap-2">
                      <dt className="text-muted-foreground">{t("Safe to close")}</dt>
                      <dd>{lockDays > 0 ? t("{date} ({n}d)", { date: formatDate(a.earliest_close_date), n: lockDays }) : t("Now")}</dd>
                    </div>
                  )}
                  {a.notes && (
                    <div className="flex justify-between gap-2">
                      <dt className="text-muted-foreground shrink-0">{t("Notes")}</dt>
                      <dd className="text-right">{a.notes}</dd>
                    </div>
                  )}
                </dl>

                {a.bonus_amount != null && !a.bonus_earned && !a.bonus_missed && (
                  <Button size="sm" variant="outline" className="w-full" onClick={() => markEarned(a)}>
                    <Check className="h-4 w-4 mr-1" aria-hidden="true" />
                    {t("Mark bonus earned")}
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      )}

      <AccountDialog
        account={editing}
        open={showDialog}
        onClose={() => setShowDialog(false)}
        onSaved={() => { setShowDialog(false); load(); }}
      />

      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(v) => !v && setDeleting(null)}
        title={t("Delete bank account")}
        description={deleting ? t("Permanently delete \"{account}\"?", { account: `${deleting.bank} ${deleting.account_name}` }) : ""}
        confirmLabel={t("Delete")}
        pendingLabel={t("Deleting…")}
        variant="destructive"
        onConfirm={async () => {
          if (!deleting) return;
          try {
            await deleteBankAccount(deleting.id);
            setDeleting(null);
            toast.success(t("Bank account deleted"));
            load();
          } catch (e) {
            toast.error(e instanceof Error ? e.message : t("Failed to delete bank account"));
          }
        }}
      />
    </div>
  );
}
