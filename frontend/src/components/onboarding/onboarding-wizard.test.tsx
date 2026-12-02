// Value: protects=with SETUP_TOKEN required the wizard shows the token field, blocks Complete until it is typed, sends it as setup_token, and shows a rejection; fails_when=the gate, field or setup_token payload is dropped or inverted, or the open-mode error stops rendering; why_new=nothing rendered the onboarding wizard; seam=none; no_claim=the backend 403 itself (api and store mocked; unit only)
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";

const api = vi.hoisted(() => ({ completeSetup: vi.fn(), getOAuthPresets: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), ...api }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
const store = vi.hoisted(() => ({ hasExistingData: false, setupTokenRequired: false, setSetupComplete: vi.fn() }));
vi.mock("@/hooks/use-app-store", () => ({ useAppStore: () => store }));

import { OnboardingWizard } from "./onboarding-wizard";

/** Walks to the last step with Home hosting and No Password. */
async function toConfigStep() {
  const user = userEvent.setup();
  render(<OnboardingWizard />);
  await user.click(screen.getByRole("button", { name: /Next/ }));
  await user.click(screen.getByRole("button", { name: /Home \/ Local Network/ }));
  await user.click(screen.getByRole("button", { name: /Next/ }));
  await user.click(screen.getByRole("button", { name: /No Password/ }));
  await user.click(screen.getByRole("button", { name: /Next/ }));
  return user;
}

beforeEach(() => {
  api.completeSetup.mockReset();
  store.setSetupComplete.mockClear();
  store.setupTokenRequired = false;
});

test("token required: Complete stays disabled until the token is typed, then sends it", async () => {
  store.setupTokenRequired = true;
  api.completeSetup.mockReturnValue(new Promise(() => {})); // never settles: no reload
  const user = await toConfigStep();
  const complete = screen.getByRole("button", { name: /Complete Setup/ });
  expect(complete).toBeDisabled();

  await user.type(screen.getByLabelText("Setup token"), "s3cret-token");
  expect(complete).toBeEnabled();
  await user.click(complete);
  expect(api.completeSetup).toHaveBeenCalledWith(
    expect.objectContaining({ auth_mode: "open", setup_token: "s3cret-token" })
  );
});

test("token required: a server rejection is shown on the open-mode step", async () => {
  store.setupTokenRequired = true;
  api.completeSetup.mockRejectedValue(new Error("Setup token is wrong"));
  const user = await toConfigStep();
  await user.type(screen.getByLabelText("Setup token"), "wrong");
  await user.click(screen.getByRole("button", { name: /Complete Setup/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Setup token is wrong");
  expect(store.setSetupComplete).not.toHaveBeenCalled();
});

test("token not required: no token field, Complete is enabled and sends no setup_token", async () => {
  api.completeSetup.mockReturnValue(new Promise(() => {}));
  const user = await toConfigStep();
  expect(screen.queryByLabelText("Setup token")).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: /Complete Setup/ }));
  expect(api.completeSetup.mock.calls[0][0].setup_token).toBeUndefined();
});

// Value: protects=in OAuth mode a rejected setup keeps the wizard and its input instead of marking setup complete and reloading; fails_when=the catch path runs setSetupComplete() for a rejected call again, or the token field moves back above the heading; why_new=only open mode was tested; seam=none; no_claim=the OAuth redirect after a successful setup (api mocked)
test("token required, OAuth mode: a rejection keeps the wizard and does not mark setup complete", async () => {
  store.setupTokenRequired = true;
  api.getOAuthPresets.mockResolvedValue([{ name: "google", display_name: "Google" }]);
  api.completeSetup.mockRejectedValue(new Error("Setup token is wrong"));
  const user = userEvent.setup();
  render(<OnboardingWizard />);
  await user.click(screen.getByRole("button", { name: /Next/ }));
  await user.click(screen.getByRole("button", { name: /Public \/ Cloud/ }));
  await user.click(screen.getByRole("button", { name: /Next/ }));
  await user.click(screen.getByRole("button", { name: /Multi-User with OAuth/ }));
  await user.click(screen.getByRole("button", { name: /Next/ }));

  const heading = screen.getByRole("heading", { name: "Configure OAuth Provider" });
  const tokenInput = screen.getByLabelText("Setup token");
  expect(heading.compareDocumentPosition(tokenInput) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

  await user.type(await screen.findByLabelText("Client ID"), "client-id");
  await user.type(screen.getByLabelText("Client Secret"), "client-pw");
  await user.type(tokenInput, "wrong");
  await user.click(screen.getByRole("button", { name: /Complete & Connect OAuth/ }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Setup token is wrong");
  expect(store.setSetupComplete).not.toHaveBeenCalled();
  expect(screen.getByLabelText("Client ID")).toHaveValue("client-id");
});
