import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import * as api from "../api/client";
import { useAuth } from "../context/AuthContext";
import FinishSignUpPage from "./FinishSignUpPage";

vi.mock("../context/AuthContext", () => ({ useAuth: vi.fn() }));

const finishSignUp = vi.fn();
const connectAccount = vi.fn();
const pending: api.PendingSignUp = {
  provider: "google",
  email: "jane@gmail.com",
  full_name: "Jane Doe",
  account_exists: false,
  log_in_with: [],
};

function renderPage(answer: Partial<api.PendingSignUp> = {}) {
  vi.spyOn(api, "fetchPendingSignUp").mockResolvedValue({ ...pending, ...answer });
  render(
    <MemoryRouter initialEntries={["/register/finish"]}>
      <Routes>
        <Route path="/register/finish" element={<FinishSignUpPage />} />
        <Route path="/" element={<p>Home page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  finishSignUp.mockReset().mockResolvedValue({ logged_in: true, email: pending.email });
  connectAccount.mockReset().mockResolvedValue(undefined);
  vi.mocked(useAuth).mockReturnValue({ finishSignUp, connectAccount } as unknown as ReturnType<typeof useAuth>);
});

describe("FinishSignUpPage", () => {
  it("asks for a username, without suggesting the real name", async () => {
    const user = userEvent.setup();
    renderPage();
    const username = await screen.findByLabelText("Username");
    expect(username).toHaveValue("");
    expect(screen.getByLabelText("Full name (optional)")).toHaveValue("Jane Doe");
    expect(screen.getByRole("link", { name: "Terms of Use" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Sign up" }));
    expect(finishSignUp).not.toHaveBeenCalled();

    await user.type(username, "jane");
    await user.click(screen.getByRole("button", { name: "Sign up" }));
    expect(finishSignUp).toHaveBeenCalledWith("jane", "Jane Doe");
    expect(await screen.findByText("Home page")).toBeInTheDocument();
  });

  it("says to check the inbox when the email must be confirmed", async () => {
    const user = userEvent.setup();
    finishSignUp.mockResolvedValue({ logged_in: false, email: pending.email });
    renderPage();
    await user.type(await screen.findByLabelText("Username"), "jane");
    await user.click(screen.getByRole("button", { name: "Sign up" }));
    expect(await screen.findByRole("heading", { name: "Check your email" })).toBeInTheDocument();
  });

  it("connects an existing account with its password", async () => {
    const user = userEvent.setup();
    connectAccount.mockRejectedValueOnce(new api.ApiError(401, "no", "wrong_password"));
    renderPage({ account_exists: true });
    await user.type(await screen.findByLabelText("Password"), "hunter2222");
    await user.click(screen.getByRole("button", { name: "Connect and log in" }));
    expect(await screen.findByText("That's not the right password.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Connect and log in" }));
    expect(await screen.findByText("Home page")).toBeInTheDocument();
  });

  it("points to the right button when that account has no password", async () => {
    renderPage({ provider: "microsoft", account_exists: true, log_in_with: ["google"] });
    expect(await screen.findByRole("link", { name: "Continue with Google" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
  });

  it("explains a sign-in that took too long", async () => {
    vi.spyOn(api, "fetchPendingSignUp").mockRejectedValue(new api.ApiError(400, "late", "signin_expired"));
    render(
      <MemoryRouter>
        <FinishSignUpPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/took too long or was interrupted/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to login" })).toHaveAttribute("href", "/login");
  });
});
