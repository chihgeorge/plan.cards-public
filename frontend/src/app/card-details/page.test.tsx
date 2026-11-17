// Value: protects=with the card vault off, the Card details page shows the turned-off notice instead of a skeleton and sends no /api/card-secrets request; fails_when=the cardVaultEnabled guard is dropped or moved below the loading branch, or the page starts fetching secrets anyway; why_new=api.test.ts covers only the api module, no test rendered this page; seam=none; no_claim=the vault-on page, or the real server answering 404 (fetch is stubbed)
import { render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { getAuthMode } from "@/lib/api";

import { toast } from "sonner";
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>{children}</a>
  ),
}));
vi.mock("@/hooks/use-app-store", () => {
  // dataLoading stays true: without the vault guard the page would sit on its skeleton.
  const state = {
    cards: [], profiles: [], dataLoading: true, selectedProfileId: "all", authMode: "multi_user_oauth",
    cardVaultEnabled: false, timezone: "",
  };
  return {
    useAppStore: Object.assign(
      (selector?: (s: typeof state) => unknown) => (selector ? selector(state) : state),
      { getState: () => state }
    ),
  };
});

import CardDetailsPage from "./page";

afterEach(() => vi.unstubAllGlobals());

test("vault off: shows the notice, no skeleton, and asks the server for nothing", async () => {
  const fetchMock = vi.fn(async (url: RequestInfo | URL) => {
    const body = String(url).endsWith("/api/auth/mode")
      ? { auth_mode: "multi_user_oauth", registration_enabled: false, oauth_providers: [], card_vault_enabled: false }
      : [];
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetchMock);
  await getAuthMode(); // the app shell does this before any page renders

  const { container } = render(<CardDetailsPage />);

  expect(await screen.findByText("Storing card numbers is turned off on this server.")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Card details" })).toBeInTheDocument();
  expect(container.querySelector(".animate-pulse")).toBeNull();
  await new Promise((r) => setTimeout(r, 0)); // let the mount effect settle
  expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("/api/card-secrets"))).toHaveLength(0);
  // The notice is the whole message: no error toast beside it.
  expect(toast.error).not.toHaveBeenCalled();
});
