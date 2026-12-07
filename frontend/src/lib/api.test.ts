// Value: protects=once /api/auth/mode says card details are off, getCardSecrets rejects without
//   a request, and asks the server again when the mode turns back on; fails_when=the mirror in
//   getAuthMode is dropped or inverted, so a switched-off vault is polled (404s) or an enabled
//   one is never asked; why_new=api.ts had no tests; seam=none;
//   no_claim=the real server's response shape (fetch is stubbed)
import { afterEach, expect, test, vi } from "vitest";
import { changeCardTemplate, getAuthMode, getCardSecrets } from "./api";

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });

function stubServer(vaultField: Record<string, unknown>) {
  const fetchMock = vi.fn(async (url: RequestInfo | URL) =>
    String(url).endsWith("/api/auth/mode")
      ? json({ auth_mode: "open", registration_enabled: false, oauth_providers: [], ...vaultField })
      : json([])
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const secretsCalls = (m: ReturnType<typeof stubServer>) =>
  m.mock.calls.filter(([url]) => String(url).endsWith("/api/card-secrets")).length;

afterEach(() => vi.unstubAllGlobals());

test("getCardSecrets makes no request while the server has card details off", async () => {
  const fetchMock = stubServer({ card_vault_enabled: false });
  await getAuthMode();

  await expect(getCardSecrets()).rejects.toThrow("turned off");
  expect(secretsCalls(fetchMock)).toBe(0);
});

test("getCardSecrets asks the server when the vault is on or the field is absent", async () => {
  // An older backend sends no card_vault_enabled: that means on.
  const fetchMock = stubServer({});
  await getAuthMode();

  await expect(getCardSecrets()).resolves.toEqual([]);
  expect(secretsCalls(fetchMock)).toBe(1);
});

// Value (pass 2): protects=changeCardTemplate POSTs {template_id} to /api/cards/{id}/change-template, the shape the backend's ChangeTemplateRequest reads; fails_when=the path, method or body key drifts (e.g. new_template_id as in productChange); why_new=the dialog tests mock this function; seam=none; no_claim=the live backend (fetch is stubbed)
test("changeCardTemplate posts the template id to the card's change-template route", async () => {
  const fetchMock = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => json({}));
  vi.stubGlobal("fetch", fetchMock);
  await changeCardTemplate(7, "amex/gold");
  const [url, init] = fetchMock.mock.calls.at(-1)!;
  expect(String(url)).toMatch(/\/api\/cards\/7\/change-template$/);
  expect(init?.method).toBe("POST");
  expect(JSON.parse(String(init?.body))).toEqual({ template_id: "amex/gold" });
});
