// Value: protects=fetchAuthMode stores cardVaultEnabled false only when the server says false, and true when the field is absent; fails_when=the store stops copying card_vault_enabled, or treats a missing field from an older backend as off; why_new=api.test.ts checks the api module's own mirror, not the store flag the pages read; seam=none; no_claim=that pages hide the vault UI from this flag
import { beforeEach, expect, test, vi } from "vitest";

const getAuthMode = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), getAuthMode }));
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
