// Value: protects=the OAuth consent page sends the user's answer (with the write choice) and follows the returned redirect; fails_when=Allow ignores the checkbox, Cancel approves, or an expired request shows a spinner forever; why_new=new page; seam=@/lib/api and next/navigation mocked; no_claim=that the redirect URL is safe (the server builds it from the registered redirect URI)
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

const api = vi.hoisted(() => ({ getMcpConsent: vi.fn(), answerMcpConsent: vi.fn() }));
const search = vi.hoisted(() => ({ value: "request=req1" }));
vi.mock("@/lib/api", () => api);
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(search.value) }));

import ConnectPage from "./page";

const realLocation = window.location;
beforeEach(() => {
  vi.clearAllMocks();
  search.value = "request=req1";
  Object.defineProperty(window, "location", { configurable: true, value: { href: "" } });
});
afterEach(() => {
  Object.defineProperty(window, "location", { configurable: true, value: realLocation });
});

test("allow sends the write choice and follows the redirect", async () => {
  api.getMcpConsent.mockResolvedValue({ client_name: "Claude", redirect_host: "claude.ai", write_requested: false });
  api.answerMcpConsent.mockResolvedValue({ redirect_url: "https://claude.ai/cb?code=x" });
  render(<ConnectPage />);
  expect(await screen.findByText("Connect Claude to plan.cards")).toBeInTheDocument();
  expect(screen.getByText("You'll go back to claude.ai afterwards.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("checkbox"));
  await userEvent.click(screen.getByRole("button", { name: "Allow" }));
  expect(api.answerMcpConsent).toHaveBeenCalledWith("req1", true, true);
  expect(window.location.href).toBe("https://claude.ai/cb?code=x");
});

test("cancel declines", async () => {
  api.getMcpConsent.mockResolvedValue({ client_name: "Claude", redirect_host: "claude.ai", write_requested: true });
  api.answerMcpConsent.mockResolvedValue({ redirect_url: "https://claude.ai/cb?error=access_denied" });
  render(<ConnectPage />);
  expect(await screen.findByRole("checkbox")).toBeChecked();
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(api.answerMcpConsent).toHaveBeenCalledWith("req1", false, true);
});

test("an expired or missing request says so", async () => {
  api.getMcpConsent.mockRejectedValue(new Error("gone"));
  render(<ConnectPage />);
  expect(await screen.findByText("This connection request has expired. Start again from Claude.")).toBeInTheDocument();
  search.value = "";
  render(<ConnectPage />);
  expect(api.getMcpConsent).toHaveBeenCalledTimes(1);
});
