import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test, vi } from "vitest";
import type { BankAccount } from "@/types";

const api = vi.hoisted(() => ({
  getBankAccounts: vi.fn(),
  createBankAccount: vi.fn(),
  updateBankAccount: vi.fn(),
  deleteBankAccount: vi.fn(),
}));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
const store = vi.hoisted(() => ({
  state: { profiles: [] as { id: number; name: string; created_at: string }[], selectedProfileId: "all" },
}));

vi.mock("@/lib/api", () => api);
vi.mock("sonner", () => ({ toast }));
vi.mock("@/hooks/use-app-store", () => ({
  // utils.getToday() reads the timezone through getState(); "" means browser-local.
  useAppStore: Object.assign(
    (selector?: (s: unknown) => unknown) => {
      const s = { ...store.state, timezone: "" };
      return selector ? selector(s) : s;
    },
    { getState: () => ({ timezone: "" }) }
  ),
}));

import BankAccountsPage from "./page";

const TODAY = "2026-11-16";

function account(over: Partial<BankAccount>): BankAccount {
  return {
    id: 1, profile_id: 1, bank: "Chase", account_name: "Total Checking", account_type: "checking",
    last_digits: null, status: "open", open_date: null, close_date: null, monthly_fee: null,
    fee_waiver_notes: null, bonus_amount: null, bonus_requirement: null, bonus_deadline: null,
    bonus_earned: false, bonus_missed: false, bonus_received_date: null, earliest_close_date: null,
    notes: null, created_at: "2026-11-01T00:00:00", ...over,
  };
}

const card = (bank: string) => screen.getByText(bank).closest("li") as HTMLElement;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(`${TODAY}T15:00:00`));
  Object.values(api).forEach((f) => f.mockReset());
  toast.success.mockReset();
  toast.error.mockReset();
  store.state = {
    profiles: [
      { id: 1, name: "George", created_at: "" },
      { id: 2, name: "Wife", created_at: "" },
    ],
    selectedProfileId: "all",
  };
});

// Value: protects=loading, empty, no-profile and load-error states each render and never hang;
//   fails_when=the catch stops falling back to an empty list, or the empty copy ignores profiles;
//   why_new=the frontend had no tests; seam=none; no_claim=real network failures (api module mocked)
describe("page states", () => {
  test("shows loading, then the empty state", async () => {
    let resolve!: (v: BankAccount[]) => void;
    api.getBankAccounts.mockReturnValue(new Promise((r) => (resolve = r)));
    render(<BankAccountsPage />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading bank accounts");
    resolve([]);
    expect(await screen.findByText("No bank accounts yet.")).toBeInTheDocument();
  });

  test("with no profiles, asks for a profile and disables Add", async () => {
    store.state = { profiles: [], selectedProfileId: "all" };
    api.getBankAccounts.mockResolvedValue([]);
    render(<BankAccountsPage />);
    expect(await screen.findByText(/Add a profile first/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add account" })).toBeDisabled();
  });

  test("a failed load toasts the error and still leaves the loading state", async () => {
    api.getBankAccounts.mockRejectedValue(new Error("boom"));
    render(<BankAccountsPage />);
    expect(await screen.findByText("No bank accounts yet.")).toBeInTheDocument();
    expect(toast.error).toHaveBeenCalledWith("boom");
  });
});

// Value: protects=the bonus badge label for every state, and the red warning at 14 days or less;
//   fails_when=the day math drifts by one, the 14-day threshold moves, or earned/missed swap;
//   why_new=the frontend had no tests; seam=none; no_claim=a configured non-local timezone
test("bonus badge covers every state and turns red inside 14 days", async () => {
  api.getBankAccounts.mockResolvedValue([
    account({ id: 1, bank: "Soon", bonus_amount: 300, bonus_deadline: "2026-11-26" }),
    account({ id: 2, bank: "Later", bonus_amount: 300, bonus_deadline: "2026-12-31" }),
    account({ id: 3, bank: "Late", bonus_amount: 300, bonus_deadline: "2026-11-10" }),
    account({ id: 4, bank: "Earned", bonus_amount: 300, bonus_earned: true }),
    account({ id: 5, bank: "Missed", bonus_amount: 300, bonus_missed: true }),
    account({ id: 6, bank: "Open-ended", bonus_amount: 300 }),
    account({ id: 7, bank: "Plain" }),
  ]);
  render(<BankAccountsPage />);
  await screen.findByText("Soon");
  expect(within(card("Soon")).getByText("10d left")).toHaveClass("text-danger");
  expect(within(card("Later")).getByText("45d left")).not.toHaveClass("text-danger");
  expect(within(card("Late")).getByText("Deadline passed 6d ago")).toHaveClass("text-danger");
  expect(within(card("Earned")).getByText("Bonus earned")).toBeInTheDocument();
  expect(within(card("Missed")).getByText("Bonus missed")).toBeInTheDocument();
  expect(within(card("Open-ended")).getByText("Bonus pending")).toBeInTheDocument();
  expect(within(card("Plain")).queryByText(/Bonus|left/)).not.toBeInTheDocument();
  // Only an undecided bonus offers the shortcut button.
  expect(screen.getAllByRole("button", { name: "Mark bonus earned" })).toHaveLength(4);
});

// Value: protects=cards and the earned/pending totals follow the selected profile;
//   fails_when=the profile filter or either reducer changes, e.g. missed counted as pending;
//   why_new=the frontend had no tests; seam=none; no_claim=none beyond protects
test("profile filter scopes the cards and the totals", async () => {
  const rows = [
    account({ id: 1, profile_id: 1, bank: "Chase", bonus_amount: 300, bonus_earned: true }),
    account({ id: 2, profile_id: 1, bank: "Citi", bonus_amount: 200 }),
    account({ id: 3, profile_id: 2, bank: "Amex", bonus_amount: 500 }),
    account({ id: 4, profile_id: 2, bank: "Chime", bonus_amount: 100, bonus_missed: true }),
  ];
  api.getBankAccounts.mockResolvedValue(rows);
  const { unmount } = render(<BankAccountsPage />);
  await screen.findByText("Chase");
  expect(screen.getByText(/Bonuses earned/)).toHaveTextContent("Bonuses earned: $300 · pending: $700");
  expect(within(card("Amex")).getByText("Wife")).toBeInTheDocument();
  unmount();

  store.state = { ...store.state, selectedProfileId: "2" };
  render(<BankAccountsPage />);
  await screen.findByText("Amex");
  expect(screen.queryByText("Chase")).not.toBeInTheDocument();
  expect(screen.getByText(/Bonuses earned/)).toHaveTextContent("Bonuses earned: $0 · pending: $500");
});

// Value: protects=Mark bonus earned sends earned plus today's date, then reloads the list;
//   fails_when=the button stops calling the API, sends the wrong date, or skips the reload;
//   why_new=the frontend had no tests; seam=none; no_claim=the API accepting it (mocked; see backend tests)
test("Mark bonus earned updates the account and reloads", async () => {
  api.getBankAccounts
    .mockResolvedValueOnce([account({ id: 7, bonus_amount: 300 })])
    .mockResolvedValueOnce([account({ id: 7, bonus_amount: 300, bonus_earned: true })]);
  api.updateBankAccount.mockResolvedValue({});
  render(<BankAccountsPage />);
  await userEvent.click(await screen.findByRole("button", { name: "Mark bonus earned" }));
  expect(api.updateBankAccount).toHaveBeenCalledWith(7, { bonus_earned: true, bonus_received_date: TODAY });
  expect(await screen.findByText("Bonus earned")).toBeInTheDocument();
  expect(screen.getByText(/Bonuses earned/)).toHaveTextContent("Bonuses earned: $300 · pending: $0");
});

// Value: protects=the save payload: money parsed from "$1,300", hidden dates sent as null, one create
//   per Save, and an edit that never sends profile_id; fails_when=a hidden field's stale value is
//   sent, the saving guard is removed, or a bad amount is treated as cleared;
//   why_new=the frontend had no tests; seam=none; no_claim=the Select and DatePicker widgets (not driven here)
describe("add / edit dialog", () => {
  test("creates once with a clean payload, even on a double submit", async () => {
    api.getBankAccounts.mockResolvedValue([]);
    let finish!: (v: unknown) => void;
    api.createBankAccount.mockReturnValue(new Promise((r) => (finish = r)));
    store.state = { ...store.state, selectedProfileId: "2" };
    render(<BankAccountsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Add account" }));
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).toBeDisabled(); // bank and account name are required
    await userEvent.type(screen.getByLabelText("Bank"), " Chase ");
    await userEvent.type(screen.getByLabelText("Account name"), "Total Checking");
    await userEvent.type(screen.getByLabelText("Bonus amount ($)"), "$1,300");
    await userEvent.type(screen.getByLabelText("Bank"), "{Enter}");
    await userEvent.type(screen.getByLabelText("Bank"), "{Enter}");
    expect(api.createBankAccount).toHaveBeenCalledTimes(1);
    expect(api.createBankAccount.mock.calls[0][0]).toMatchObject({
      profile_id: 2, bank: "Chase", account_name: "Total Checking", account_type: "checking",
      status: "open", bonus_amount: 1300, bonus_earned: false, bonus_missed: false,
      close_date: null, bonus_received_date: null, monthly_fee: null, last_digits: null,
    });
    finish({});
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(toast.success).toHaveBeenCalledWith("Bank account added");
  });

  test("rejects a non-whole amount without calling the API", async () => {
    api.getBankAccounts.mockResolvedValue([]);
    render(<BankAccountsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Add account" }));
    await userEvent.type(screen.getByLabelText("Bank"), "Chase");
    await userEvent.type(screen.getByLabelText("Account name"), "x");
    await userEvent.type(screen.getByLabelText("Bonus amount ($)"), "300.5");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(toast.error).toHaveBeenCalledWith("Bonus amount must be a whole dollar amount");
    expect(api.createBankAccount).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  test("rejects a zero bonus with a plain message", async () => {
    api.getBankAccounts.mockResolvedValue([]);
    render(<BankAccountsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Add account" }));
    await userEvent.type(screen.getByLabelText("Bank"), "Chase");
    await userEvent.type(screen.getByLabelText("Account name"), "x");
    await userEvent.type(screen.getByLabelText("Bonus amount ($)"), "0");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(toast.error).toHaveBeenCalledWith("Bonus amount must be more than 0 (leave it empty for no bonus)");
    expect(api.createBankAccount).not.toHaveBeenCalled();
  });

  test("editing keeps the stored values and never sends profile_id", async () => {
    api.getBankAccounts.mockResolvedValue([
      account({ id: 9, profile_id: 2, bonus_amount: 300, bonus_earned: true, bonus_received_date: "2026-10-01" }),
    ]);
    api.updateBankAccount.mockResolvedValue({});
    render(<BankAccountsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit Chase Total Checking" }));
    expect(screen.getByLabelText("Bank")).toHaveValue("Chase");
    await userEvent.type(screen.getByLabelText("Monthly fee ($)"), "12");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.updateBankAccount).toHaveBeenCalledTimes(1));
    const [id, data] = api.updateBankAccount.mock.calls[0];
    expect(id).toBe(9);
    expect(data).not.toHaveProperty("profile_id");
    expect(data).toMatchObject({ monthly_fee: 12, bonus_earned: true, bonus_received_date: "2026-10-01" });
  });
});

// Value: protects=nothing is deleted until the confirm button is pressed, then the card goes away;
//   fails_when=the trash icon deletes directly, or onConfirm stops reloading the list;
//   why_new=the frontend had no tests; seam=none; no_claim=the API delete (mocked; see backend tests)
test("delete asks first, then removes the card", async () => {
  api.getBankAccounts.mockResolvedValueOnce([account({ id: 4 })]).mockResolvedValueOnce([]);
  api.deleteBankAccount.mockResolvedValue(undefined);
  render(<BankAccountsPage />);
  await userEvent.click(await screen.findByRole("button", { name: "Delete Chase Total Checking" }));
  expect(api.deleteBankAccount).not.toHaveBeenCalled();
  const dialog = screen.getByRole("dialog");
  await userEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
  expect(api.deleteBankAccount).toHaveBeenCalledWith(4);
  expect(await screen.findByText("No bank accounts yet.")).toBeInTheDocument();
  expect(toast.success).toHaveBeenCalledWith("Bank account deleted");
});
