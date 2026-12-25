import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import * as api from "../api/client";
import NavBar from "../components/NavBar";
import ProtectedRoute from "../components/ProtectedRoute";
import type { User } from "../types/models";
import { hasSignedInHint, setSignedInHint } from "../utils/signedInHint";
import { AuthProvider, useAuth } from "./AuthContext";

const jane: User = { id: 1, username: "jane", email: "jane@example.com", is_admin: false };
const unauthorized = () => new api.ApiError(401, "Unauthorized", "unauthorized");

function LogoutButton() {
  const { logout } = useAuth();
  return <button onClick={() => void logout()}>test logout</button>;
}

async function renderApp() {
  render(
    <MemoryRouter initialEntries={["/private"]}>
      <AuthProvider>
        <NavBar />
        <LogoutButton />
        <Routes>
          <Route path="/private" element={<ProtectedRoute>private page</ProtectedRoute>} />
          <Route path="/login" element="login page" />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
  await wait(0);
}

const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const loginLink = () => screen.queryByRole("link", { name: "Log in" });

beforeEach(() => {
  vi.useFakeTimers();
  localStorage.clear();
  vi.spyOn(api, "fetchNotificationInbox").mockResolvedValue([]);
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("restoring the session", () => {
  it.each([
    ["the network fails", () => new TypeError("Failed to fetch")],
    ["the server is still waking up", () => new api.ApiError(503, "Service Unavailable")],
  ])("keeps a signed-in user's place when %s, then restores them", async (_name, error) => {
    setSignedInHint(true);
    vi.spyOn(api, "fetchProfile").mockRejectedValueOnce(error()).mockResolvedValue(jane);
    await renderApp();

    expect(screen.queryByText("login page")).not.toBeInTheDocument();
    expect(loginLink()).not.toBeInTheDocument();
    expect(screen.getByText(/Can't reach Yarnboard right now/)).toBeInTheDocument();
    expect(hasSignedInHint()).toBe(true);

    await wait(1_000);
    expect(screen.getByText("private page")).toBeInTheDocument();
    expect(screen.getByText("Hi, jane")).toBeInTheDocument();
  });

  it("logs out on a 401, without retrying", async () => {
    setSignedInHint(true);
    const fetchProfile = vi.spyOn(api, "fetchProfile").mockRejectedValue(unauthorized());
    await renderApp();
    await wait(60_000);

    expect(screen.getByText("login page")).toBeInTheDocument();
    expect(loginLink()).toBeInTheDocument();
    expect(fetchProfile).toHaveBeenCalledTimes(1);
    expect(hasSignedInHint()).toBe(false);
  });

  it("still offers guests the login link while the server is slow", async () => {
    vi.spyOn(api, "fetchProfile").mockReturnValue(new Promise(() => {}));
    await renderApp();
    expect(loginLink()).toBeInTheDocument();
  });

  it("ignores a session check that answers after logging out", async () => {
    let answer!: (user: User) => void;
    vi.spyOn(api, "fetchProfile").mockReturnValue(new Promise((resolve) => (answer = resolve)));
    vi.spyOn(api, "logout").mockResolvedValue({ message: "ok" });
    await renderApp();

    await act(async () => screen.getByText("test logout").click());
    await act(async () => answer(jane));
    expect(screen.queryByText("Hi, jane")).not.toBeInTheDocument();
    expect(screen.getByText("login page")).toBeInTheDocument();
  });
});
