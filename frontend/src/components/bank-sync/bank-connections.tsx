"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Loader2, Plus } from "lucide-react";
import type { PlaidItem, PlaidItemAccounts } from "@/types";
import {
  createPlaidLinkToken,
  disconnectPlaidItem,
  exchangePlaidToken,
  getPlaidItemAccounts,
  getPlaidItems,
  markPlaidReconnected,
} from "@/lib/api";
import { openPlaidLink } from "@/lib/plaid-link";
import { useAppStore } from "@/hooks/use-app-store";
import { formatDate } from "@/lib/utils";
import { tNow, useT } from "@/lib/i18n";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ImportAccountsDialog } from "./import-accounts-dialog";

const errorText = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);

/** Admin panel "Banks" tab: connected banks, connect, link accounts, reconnect, disconnect. */
export function BankConnections() {
  const t = useT();
  const profiles = useAppStore((s) => s.profiles);
  const refresh = useAppStore((s) => s.refresh);
  const [items, setItems] = useState<PlaidItem[] | null>(null);
  const [profileId, setProfileId] = useState<string>("");
  const [busy, setBusy] = useState<string | null>(null);
  const [importing, setImporting] = useState<PlaidItemAccounts | null>(null);
  const [disconnecting, setDisconnecting] = useState<PlaidItem | null>(null);

  const load = useCallback(async () => {
    try {
      setItems(await getPlaidItems());
    } catch (e) {
      toast.error(errorText(e, tNow("Couldn't load bank connections")));
      setItems([]);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const selectedProfile = profileId || (profiles.length === 1 ? String(profiles[0].id) : "");
  const profileName = (id: number) => profiles.find((p) => p.id === id)?.name ?? "";

  const connect = async () => {
    setBusy("connect");
    try {
      const pid = Number(selectedProfile);
      const { link_token } = await createPlaidLinkToken(pid);
      const result = await openPlaidLink(link_token);
      if (!result) return;
      const data = await exchangePlaidToken({
        profile_id: pid,
        public_token: result.publicToken,
        institution_name: result.institutionName,
      });
      await load();
      setImporting(data);
    } catch (e) {
      toast.error(errorText(e, t("Couldn't connect the bank")));
    } finally {
      setBusy(null);
    }
  };

  const linkAccounts = async (item: PlaidItem) => {
    setBusy(`link-${item.id}`);
    try {
      setImporting(await getPlaidItemAccounts(item.id));
    } catch (e) {
      toast.error(errorText(e, t("Couldn't load the bank's accounts")));
      await load(); // a sign-in error flips the status to Reconnect
    } finally {
      setBusy(null);
    }
  };

  // Plaid only shares the accounts picked when connecting; this reopens the
  // bank's account picker so a card opened since then can be linked.
  const findNewCards = async (item: PlaidItem) => {
    setBusy(`find-${item.id}`);
    try {
      const { link_token } = await createPlaidLinkToken(item.profile_id, item.id, true);
      if (!(await openPlaidLink(link_token))) return;
      await markPlaidReconnected(item.id);
      setImporting(await getPlaidItemAccounts(item.id));
    } catch (e) {
      toast.error(errorText(e, t("Couldn't look for new cards")));
      await load();
    } finally {
      setBusy(null);
    }
  };

  const reconnect = async (item: PlaidItem) => {
    setBusy(`reconnect-${item.id}`);
    try {
      const { link_token } = await createPlaidLinkToken(item.profile_id, item.id);
      if (await openPlaidLink(link_token)) {
        await markPlaidReconnected(item.id);
        toast.success(t("Bank reconnected"));
        await load();
      }
    } catch (e) {
      toast.error(errorText(e, t("Couldn't reconnect the bank")));
    } finally {
      setBusy(null);
    }
  };

  const disconnect = async () => {
    if (!disconnecting) return;
    try {
      await disconnectPlaidItem(disconnecting.id);
      toast.success(t("Bank disconnected"));
      setDisconnecting(null);
      await Promise.all([load(), refresh()]);
    } catch (e) {
      toast.error(errorText(e, t("Couldn't disconnect the bank")));
    }
  };

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        {t("Connected banks are checked once a day for annual fees and statement credits on linked cards.")}
      </p>

      <div className="flex flex-wrap items-center gap-2">
        {profiles.length > 1 && (
          <Select value={selectedProfile} onValueChange={setProfileId}>
            <SelectTrigger className="w-44" aria-label={t("Profile to connect a bank for")}>
              <SelectValue placeholder={t("Choose a profile")} />
            </SelectTrigger>
            <SelectContent>
              {profiles.map((p) => (
                <SelectItem key={p.id} value={String(p.id)}>{p.name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
        <Button size="sm" onClick={connect} disabled={!selectedProfile || busy !== null}>
          {busy === "connect" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
          {t("Connect a bank")}
        </Button>
      </div>

      {items === null ? (
        <div className="flex justify-center py-6"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
      ) : items.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("No banks connected yet.")}</p>
      ) : (
        <ul className="divide-y rounded-lg border">
          {items.map((item) => (
            <li key={item.id} className="flex flex-wrap items-center gap-2 p-3">
              <div className="min-w-0 flex-1">
                <div className="text-sm font-medium">
                  {item.institution_name ?? t("Bank")}
                  {profiles.length > 1 && <span className="text-muted-foreground"> · {profileName(item.profile_id)}</span>}
                </div>
                <div className="text-xs text-muted-foreground">
                  {item.status === "login_required"
                    ? t("The bank needs you to sign in again")
                    : t("Last synced: {date}", {
                        date: item.last_synced_at ? formatDate(item.last_synced_at.slice(0, 10)) : t("never"),
                      })}
                </div>
              </div>
              {item.status === "login_required" ? (
                <Button size="sm" onClick={() => reconnect(item)} disabled={busy !== null}>{t("Reconnect")}</Button>
              ) : (
                <Button size="sm" variant="outline" onClick={() => linkAccounts(item)} disabled={busy !== null}>
                  {busy === `link-${item.id}` && <Loader2 className="h-4 w-4 animate-spin" />}
                  {t("Link accounts")}
                </Button>
              )}
              {item.status !== "login_required" && (
                <Button size="sm" variant="outline" onClick={() => findNewCards(item)} disabled={busy !== null}>
                  {busy === `find-${item.id}` && <Loader2 className="h-4 w-4 animate-spin" />}
                  {t("Find new cards")}
                </Button>
              )}
              <Button size="sm" variant="ghost" onClick={() => setDisconnecting(item)} disabled={busy !== null}>
                {t("Disconnect")}
              </Button>
            </li>
          ))}
        </ul>
      )}

      {importing && (
        <ImportAccountsDialog
          data={importing}
          onClose={() => setImporting(null)}
          onImported={async () => {
            setImporting(null);
            await refresh();
          }}
        />
      )}
      <ConfirmDialog
        open={disconnecting !== null}
        onOpenChange={(v) => !v && setDisconnecting(null)}
        title={t("Disconnect bank")}
        description={t(
          "Stop syncing {bank}? Its cards, fees and credits already recorded stay; the cards are just no longer linked. If you connect it again later, its recent credits come to Review bank credits instead of being counted again.",
          { bank: disconnecting?.institution_name ?? t("this bank") },
        )}
        confirmLabel={t("Disconnect")}
        pendingLabel={t("Disconnecting…")}
        variant="destructive"
        onConfirm={disconnect}
      />
    </div>
  );
}
