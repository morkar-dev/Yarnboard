import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import LoginPage from "./LoginPage";
import { useAuth } from "../context/AuthContext";
import i18n from "../i18n";

vi.mock("../context/AuthContext", () => ({ useAuth: vi.fn() }));

const login = vi.fn();

function renderPage() {
  render(
    <MemoryRouter>
      <LoginPage />
    </MemoryRouter>,
  );
}

async function logIn(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Email"), "jane@example.com");
  await user.type(screen.getByLabelText("Password"), "hunter2222");
  await user.click(screen.getByRole("button", { name: "Log in" }));
}

beforeEach(() => {
  login.mockReset().mockResolvedValue(undefined);
  vi.mocked(useAuth).mockReturnValue({ user: null, loading: false, login, register: vi.fn(), logout: vi.fn() });
});

afterEach(async () => {
  await i18n.changeLanguage("en");
});

describe("LoginPage", () => {
  it("doesn't remember the login unless asked to", async () => {
    renderPage();
    expect(screen.getByRole("checkbox", { name: "Remember me" })).not.toBeChecked();
    await logIn(userEvent.setup());
    expect(login).toHaveBeenCalledWith("jane@example.com", "hunter2222", false);
  });

  it("remembers the login when the box is ticked", async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(screen.getByLabelText("Remember me"));
    await logIn(user);
    expect(login).toHaveBeenCalledWith("jane@example.com", "hunter2222", true);
  });

  it("offers the choice in Hebrew", async () => {
    await i18n.changeLanguage("he");
    renderPage();
    expect(screen.getByRole("checkbox", { name: "זכרו אותי" })).toBeInTheDocument();
  });

  it("lets password managers fill and save the login", () => {
    renderPage();
    expect(screen.getByLabelText("Email")).toHaveAttribute("autocomplete", "username");
    expect(screen.getByLabelText("Password")).toHaveAttribute("autocomplete", "current-password");
  });
});
