"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Loader2, Plug } from "lucide-react";
import { Button } from "@/components/ui/button";
import { answerMcpConsent, getMcpConsent, type McpConsentRequest } from "@/lib/api";
import { useT } from "@/lib/i18n";

function Consent() {
  const t = useT();
  const requestId = useSearchParams().get("request") ?? "";
  const [request, setRequest] = useState<McpConsentRequest | null>(null);
  const [expired, setExpired] = useState(false);
  const [write, setWrite] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!requestId) {
      setExpired(true);
      return;
    }
    getMcpConsent(requestId)
      .then((r) => {
        setRequest(r);
        setWrite(r.write_requested);
      })
      .catch(() => setExpired(true));
  }, [requestId]);

  const answer = async (approve: boolean) => {
    setBusy(true);
    setError(null);
    try {
      const { redirect_url } = await answerMcpConsent(requestId, approve, write);
      window.location.href = redirect_url;
    } catch {
      setBusy(false);
      setError(t("Couldn't answer the request. Try again."));
    }
  };

  if (expired) {
    return <p className="text-sm text-muted-foreground">{t("This connection request has expired. Start again from Claude.")}</p>;
  }
  if (!request) {
    return <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" aria-label={t("Loading...")} />;
  }
  return (
    <div className="space-y-4">
      <h1 className="flex items-center gap-2 text-lg font-semibold">
        <Plug className="h-5 w-5" />
        {t("Connect {name} to plan.cards", { name: request.client_name })}
      </h1>
      <p className="text-sm">{t("{name} will be able to see your statement credits and what is left of each.", { name: request.client_name })}</p>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={write} onChange={(e) => setWrite(e.target.checked)} />
        {t("Also let it record credit usage you report")}
      </label>
      <p className="text-xs text-muted-foreground">{t("You'll go back to {host} afterwards.", { host: request.redirect_host })}</p>
      {error && <p className="text-sm text-danger">{error}</p>}
      <div className="flex gap-2">
        <Button onClick={() => answer(true)} disabled={busy}>{t("Allow")}</Button>
        <Button variant="outline" onClick={() => answer(false)} disabled={busy}>{t("Cancel")}</Button>
      </div>
    </div>
  );
}

export default function ConnectPage() {
  return (
    <main className="mx-auto max-w-md px-4 py-12">
      <Suspense>
        <Consent />
      </Suspense>
    </main>
  );
}
