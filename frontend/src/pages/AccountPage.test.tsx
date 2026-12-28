import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import AccountPage from "./AccountPage";
import * as api from "../api/client";
import { AuthProvider } from "../context/AuthContext";
import type { AccountDeletion, User } from "../types/models";

const jane: User = { id: 1, username: "jane", email: "jane@example.com", is_admin: false };
const summary: AccountDeletion = {
  private_count: 2,
  shared: [{ id: 5, title: "Scarf" }],
  community: [],
  offer_days: 30,
  is_last_admin: false,
};

function open(overrides: Partial<AccountDeletion> = {}) {
  vi.spyOn(api, "fetchProfile").mockResolvedValue(jane);
  vi.spyOn(api, "fetchAccountDeletion").mockResolvedValue({ ...summary, ...overrides });
  render(
    <MemoryRouter>
      <AuthProvider>
        <AccountPage />
      </AuthProvider>
    </MemoryRouter>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("AccountPage", () => {
  it("says what goes and what is passed on", async () => {
    open();
    expect(await screen.findByText("2 private patterns that only you can see")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Scarf" })).toHaveAttribute("href", "/pattern/5");
    expect(screen.queryByText(/stay in the community/)).not.toBeInTheDocument();
  });

  it("deletes only after the password and the checkbox, then says so", async () => {
    const user = userEvent.setup();
    const remove = vi.spyOn(api, "deleteAccount").mockResolvedValue({ message: "ok" });
    open();
    const button = await screen.findByRole("button", { name: "Delete my account" });
    await user.type(screen.getByLabelText("Your password"), "password123");
    expect(button).toBeDisabled();
    await user.click(screen.getByRole("checkbox"));
    await user.click(button);
    expect(remove).toHaveBeenCalledWith("password123");
    expect(await screen.findByText("Your account is deleted")).toBeInTheDocument();
  });

  it("stays on the page when the password is wrong", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "deleteAccount").mockRejectedValue(new api.ApiError(403, "no", "wrong_password"));
    open();
    await user.type(await screen.findByLabelText("Your password"), "nope");
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Delete my account" }));
    expect(await screen.findByText("That password isn't right.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete my account" })).toBeEnabled();
  });

  it("offers the only admin no way to delete", async () => {
    open({ is_last_admin: true });
    expect(await screen.findByText(/only admin account/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete my account" })).not.toBeInTheDocument();
  });
});
