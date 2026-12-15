"use client";

import { useCallback, useEffect, useState } from "react";
import { Copy, Loader2, Plug } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { API_BASE, createMcpToken, getMcpGrants, revokeMcpGrant } from "@/lib/api";
import { copyToClipboard } from "@/lib/clipboard";
import { useT } from "@/lib/i18n";
import { formatCents, formatDate } from "@/lib/utils";
import type { McpGrant } from "@/types";

// Server timestamps are datetimes; formatDate takes a YYYY-MM-DD date.
const day = (iso: string) => formatDate(iso.slice(0, 10));

export function ConnectedApps() {
  const t = useT();
  const [grants, setGrants] = useState<McpGrant[] | null>(null);
  const [label, setLabel] = useState("Claude");
  const [canWrite, setCanWrite] = useState(false);
  const [creating, setCreating] = useState(false);
  const [newToken, setNewToken] = useState<string | null>(null);
  const [revokeTarget, setRevokeTarget] = useState<McpGrant | null>(null);
  // API_BASE is the backend origin when the browser talks to it directly (Docker with __env.js).
  const connectorUrl = `${API_BASE || (typeof window !== "undefined" ? window.location.origin : "")}/api/mcp`;

  const load = useCallback(async () => {
    try {
      setGrants(await getMcpGrants());
    } catch {
      setGrants([]);
      toast.error(t("Couldn't load connected apps."));
    }
  }, [t]);

  useEffect(() => { load(); }, [load]);

  const copy = async (text: string) => {
    if ((await copyToClipboard(text)) === "failed") toast.error(t("Couldn't copy. Select it and copy manually."));
    else toast.success(t("Copied"));
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    try {
      const created = await createMcpToken(label.trim() || "Claude", canWrite);
      setNewToken(created.token);
      await load();
    } catch {
      toast.error(t("Couldn't create the token."));
    } finally {
      setCreating(false);
    }
  };

  const handleRevoke = async () => {
    if (!revokeTarget) return;
    try {
      await revokeMcpGrant(revokeTarget.id);
      setRevokeTarget(null);
      await load();
    } catch {
      toast.error(t("Couldn't revoke access."));
    }
  };

  return (
    <div className="space-y-3">
      <h3 className="font-medium text-sm flex items-center gap-1.5">
        <Plug className="h-4 w-4" />
        {t("Connected apps")}
      </h3>
      <p className="text-xs text-muted-foreground">{t("Apps that can read your credits through Claude.")}</p>
      <div className="space-y-1">
        <Label>{t("Connector URL")}</Label>
        <div className="flex items-center gap-2">
          <code className="flex-1 truncate rounded border bg-muted px-2 py-1 text-xs" title={connectorUrl}>{connectorUrl}</code>
          <Button type="button" variant="ghost" size="sm" onClick={() => copy(connectorUrl)} aria-label={t("Copy connector URL")}>
            <Copy className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      {newToken && (
        <div className="space-y-1.5 rounded-lg border border-amber-500/40 bg-amber-500/5 p-3">
          <p className="text-xs">{t("This token is shown only now. Copy it into Claude.")}</p>
          <div className="flex items-center gap-2">
            <code className="flex-1 break-all text-xs" data-testid="new-token">{newToken}</code>
            <Button type="button" size="sm" variant="outline" onClick={() => copy(newToken)}>{t("Copy")}</Button>
          </div>
        </div>
      )}

      {grants === null ? (
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          {t("Loading...")}
        </div>
      ) : grants.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("No apps connected yet.")}</p>
      ) : (
        <ul className="space-y-2">
          {grants.map((g) => (
            <li key={g.id} className="flex items-start justify-between gap-2 rounded-lg border p-3">
              <div className="min-w-0 text-xs text-muted-foreground space-y-0.5">
                <div className="truncate text-sm font-medium text-foreground" title={g.label}>{g.label}</div>
                <div>
                  {g.scopes.includes("credits:write") ? `${t("Read credits")} · ${t("Record usage")}` : t("Read credits")}
                  {" · "}
                  {g.profile_ids === null ? t("All profiles") : t("{count} profiles", { count: g.profile_ids.length })}
                </div>
                <div>{t("Connected {date}", { date: day(g.created_at) })} · {t("Expires {date}", { date: day(g.expires_at) })}</div>
                <div>{g.last_used_at ? t("Last used {date}", { date: day(g.last_used_at) }) : t("Never used")}</div>
                {!!g.writes_7d && (
                  <div className="pt-1 space-y-0.5">
                    <div>{t("{count} writes in the last 7 days", { count: g.writes_7d })}</div>
                    <ul data-testid={`recent-writes-${g.id}`}>
                      {(g.recent_writes ?? []).map((w, i) => (
                        <li key={i}>
                          {w.benefit_name ?? t("Deleted credit")} {w.delta_cents > 0 ? "+" : ""}{formatCents(w.delta_cents)} · {day(w.created_at)}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
              <Button variant="ghost" size="sm" className="shrink-0" onClick={() => setRevokeTarget(g)}>
                {t("Revoke")}
              </Button>
            </li>
          ))}
        </ul>
      )}

      <form className="space-y-2" onSubmit={handleCreate}>
        <div className="flex items-end gap-2">
          <div className="flex-1 space-y-1">
            <Label htmlFor="mcp-token-label">{t("Token label")}</Label>
            <Input id="mcp-token-label" value={label} maxLength={100} onChange={(e) => setLabel(e.target.value)} />
          </div>
          <Button type="submit" size="sm" disabled={creating}>
            {creating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : t("Create personal token")}
          </Button>
        </div>
        <label className="flex items-center gap-2 text-xs">
          <input type="checkbox" checked={canWrite} onChange={(e) => setCanWrite(e.target.checked)} />
          {t("Also let it record credit usage you report")}
        </label>
      </form>

      <ConfirmDialog
        open={!!revokeTarget}
        onOpenChange={(open) => { if (!open) setRevokeTarget(null); }}
        title={t("Revoke access for {name}?", { name: revokeTarget?.label ?? "" })}
        description={t("{name} will no longer be able to read your credits.", { name: revokeTarget?.label ?? "" })}
        confirmLabel={t("Revoke")}
        variant="destructive"
        onConfirm={handleRevoke}
      />
    </div>
  );
}
