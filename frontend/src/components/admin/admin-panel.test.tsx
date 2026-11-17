// Value: protects=the Invited emails box shows only for OAuth mode with registration off, and saving sends each typed address as its own list item; fails_when=the visibility condition loosens or inverts, or the newline/comma split is dropped so one joined string is sent; why_new=backend tests cover PUT /api/admin/config only, nothing rendered the admin panel; seam=none; no_claim=server-side email validation or the 200-address cap (api module mocked)
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";

const api = vi.hoisted(() => ({
  getAdminConfig: vi.fn(),
  updateAdminConfig: vi.fn(),
  getAdminUsers: vi.fn(),
  getOAuthProviders: vi.fn(),
  getOAuthPresets: vi.fn(),
}));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), ...api }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock("@/hooks/use-app-store", () => {
  const state = { currentUser: null, fetchAuthMode: async () => {}, timezone: "" };
  return {
    useAppStore: Object.assign(
      (selector?: (s: typeof state) => unknown) => (selector ? selector(state) : state),
      { getState: () => state }
    ),
  };
});

import { AdminPanel } from "./admin-panel";

const config = (auth_mode: string, registration_enabled: boolean) => ({
  auth_mode, registration_enabled, invited_emails: [], admin_oauth_linked: true,
});

async function openSettings() {
  const user = userEvent.setup();
  render(<AdminPanel onClose={() => {}} />);
  await user.click(await screen.findByRole("tab", { name: "Settings" }));
  expect(await screen.findByText(/^Current:/)).toBeInTheDocument();
  return user;
}

beforeEach(() => {
  Object.values(api).forEach((f) => f.mockReset());
  api.getAdminUsers.mockResolvedValue([]);
  api.getOAuthProviders.mockResolvedValue([]);
  api.getOAuthPresets.mockResolvedValue([]);
});

test.each([
  ["multi_user_oauth", true],
  ["multi_user", false],
])("no Invited emails box for %s with registration_enabled=%s", async (mode, registration) => {
  api.getAdminConfig.mockResolvedValue(config(mode, registration));
  await openSettings();
  expect(screen.queryByLabelText("Invited emails")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Save invite list" })).not.toBeInTheDocument();
});

test("OAuth mode with registration off: saving splits the typed addresses", async () => {
  api.getAdminConfig.mockResolvedValue(config("multi_user_oauth", false));
  api.updateAdminConfig.mockImplementation(async (data: { invited_emails: string[] }) => ({
    ...config("multi_user_oauth", false), ...data,
  }));
  const user = await openSettings();

  await user.type(screen.getByLabelText("Invited emails"), "a@example.com\nb@example.com, c@example.com,d@example.com");
  await user.click(screen.getByRole("button", { name: "Save invite list" }));

  await waitFor(() => expect(api.updateAdminConfig).toHaveBeenCalledTimes(1));
  expect(api.updateAdminConfig).toHaveBeenCalledWith({
    invited_emails: ["a@example.com", "b@example.com", "c@example.com", "d@example.com"],
  });
});
