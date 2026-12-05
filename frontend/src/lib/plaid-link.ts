import { tNow } from "@/lib/i18n";

// Plaid Link runs from Plaid's CDN script, loaded only when someone connects
// a bank (no npm package: one script tag is all Link needs).
const SCRIPT_URL = "https://cdn.plaid.com/link/v2/stable/link-initialize.js";

interface PlaidHandler {
  open: () => void;
  destroy: () => void;
}
interface PlaidGlobal {
  create: (config: {
    token: string;
    onSuccess: (publicToken: string, metadata: { institution?: { name?: string } | null }) => void;
    onExit: () => void;
  }) => PlaidHandler;
}

let loading: Promise<PlaidGlobal> | null = null;

function loadPlaid(): Promise<PlaidGlobal> {
  const existing = (window as unknown as { Plaid?: PlaidGlobal }).Plaid;
  if (existing) return Promise.resolve(existing);
  loading ??= new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT_URL;
    script.async = true;
    script.onload = () => resolve((window as unknown as { Plaid: PlaidGlobal }).Plaid);
    script.onerror = () => {
      loading = null;
      reject(new Error(tNow("Couldn't load Plaid Link")));
    };
    document.head.appendChild(script);
  });
  return loading;
}

export interface PlaidLinkResult {
  publicToken: string;
  institutionName: string | null;
}

/** Opens Link; resolves null if the person closes it without finishing. */
export async function openPlaidLink(linkToken: string): Promise<PlaidLinkResult | null> {
  const Plaid = await loadPlaid();
  return new Promise((resolve) => {
    const handler = Plaid.create({
      token: linkToken,
      onSuccess: (publicToken, metadata) => {
        handler.destroy();
        resolve({ publicToken, institutionName: metadata.institution?.name ?? null });
      },
      onExit: () => {
        handler.destroy();
        resolve(null);
      },
    });
    handler.open();
  });
}
