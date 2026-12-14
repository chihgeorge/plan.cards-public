// Value: protects=fetchAuthMode stores cardVaultEnabled false only when the server says false, and true when the field is absent; fails_when=the store stops copying card_vault_enabled, or treats a missing field from an older backend as off; why_new=api.test.ts checks the api module's own mirror, not the store flag the pages read; seam=none; no_claim=that pages hide the vault UI from this flag
import { beforeEach, expect, test, vi } from "vitest";

const getAuthMode = vi.hoisted(() => vi.fn());
const getSetupStatus = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), getAuthMode, getSetupStatus }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));

import { useAppStore } from "./use-app-store";

const mode = { auth_mode: "multi_user_oauth", registration_enabled: false, oauth_providers: [] };

beforeEach(() => getAuthMode.mockReset());

test("cardVaultEnabled is false when the server reports the vault off", async () => {
  getAuthMode.mockResolvedValue({ ...mode, card_vault_enabled: false });
  await useAppStore.getState().fetchAuthMode();
  expect(useAppStore.getState().cardVaultEnabled).toBe(false);
});

test("cardVaultEnabled is true when the field is absent", async () => {
  useAppStore.setState({ cardVaultEnabled: false });
  getAuthMode.mockResolvedValue(mode);
  await useAppStore.getState().fetchAuthMode();
  expect(useAppStore.getState().cardVaultEnabled).toBe(true);
});

// Value: protects=checkSetup sets setupTokenRequired from GET /api/setup/status, false when the field is absent; fails_when=the store stops copying setup_token_required, so the wizard never shows the token field and every submit gets 403; why_new=only the vault flag was tested here; seam=none; no_claim=the backend status value (api mocked)
test.each([
  [{ setup_token_required: true }, true],
  [{}, false],
])("checkSetup: setupTokenRequired from %j", async (extra, expected) => {
  useAppStore.setState({ setupTokenRequired: !expected });
  getSetupStatus.mockResolvedValue({ setup_complete: false, has_existing_data: false, ...extra });
  await useAppStore.getState().checkSetup();
  expect(useAppStore.getState().setupTokenRequired).toBe(expected);
});

// Value: protects=the Connected apps section (gated on mcpEnabled) stays hidden unless the server says mcp_enabled is true; fails_when=the store copies a missing or false field as on; why_new=no test covered the MCP flag; seam=none; no_claim=the AccountMenu render itself
test.each([
  [{ mcp_enabled: true }, true],
  [{ mcp_enabled: false }, false],
  [{}, false],
])("mcpEnabled from %j", async (extra, expected) => {
  useAppStore.setState({ mcpEnabled: !expected });
  getAuthMode.mockResolvedValue({ ...mode, ...extra });
  await useAppStore.getState().fetchAuthMode();
  expect(useAppStore.getState().mcpEnabled).toBe(expected);
});
