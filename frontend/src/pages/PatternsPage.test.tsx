import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import PatternsPage from "./PatternsPage";
import * as api from "../api/client";
import { useAuth } from "../context/AuthContext";
import type { Pattern, User } from "../types/models";

vi.mock("../context/AuthContext", () => ({
  useAuth: vi.fn(),
}));

const knitter: User = { id: 1, username: "jane", email: "jane@example.com", is_admin: false };

function mockAuth(user: User | null) {
  vi.mocked(useAuth).mockReturnValue({
    user,
    loading: false,
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
  });
}

function pattern(id: number, title: string, last_used_at: string | null): Pattern {
  return {
    id,
    title,
    last_used_at,
    is_public: true,
    access: "public",
    is_saved: false,
    has_photo: false,
    uploader: "maker",
    translations: {},
  } as unknown as Pattern;
}

// In the API's order (newest first), which isn't the last-used order.
const library = [
  pattern(4, "Never Used", null),
  pattern(3, "Used Long Ago", "2026-01-01T10:00:00"),
  pattern(2, "Used Last", "2026-03-01T10:00:00.250000"),
  pattern(1, "Used Between", "2026-03-01T10:00:00"),
];

function Url() {
  return <output data-testid="url">{useLocation().search}</output>;
}

async function renderPage(url: string) {
  render(
    <MemoryRouter initialEntries={[url]}>
      <PatternsPage />
      <Url />
    </MemoryRouter>,
  );
  await screen.findByLabelText("Sort by");
  await vi.waitFor(() => expect(document.querySelector(".spinner-border")).toBeNull());
}

const titles = () => [...document.querySelectorAll(".card-title")].map((el) => el.textContent);
const sortOptions = () =>
  within(screen.getByLabelText("Sort by")).getAllByRole("option").map((el) => el.textContent);

beforeEach(() => {
  mockAuth(knitter);
  vi.spyOn(api, "fetchLibraryBooks").mockResolvedValue([]);
  vi.spyOn(api, "fetchLibrary").mockReset().mockResolvedValue(library);
});

describe("PatternsPage's Last used filter", () => {
  it("lists only patterns the user worked on, most recent first, whatever sort was on", async () => {
    const user = userEvent.setup();
    await renderPage("/patterns?sort=title");
    expect(titles()).toHaveLength(4);
    expect(sortOptions()).not.toContain("Last used");

    await user.click(screen.getByRole("button", { name: "Last used" }));

    await vi.waitFor(() => expect(titles()).toEqual(["Used Last", "Used Between", "Used Long Ago"]));
    expect(screen.getByTestId("url")).toHaveTextContent("?show=used");
    expect(screen.getByLabelText("Sort by")).toHaveValue("used");
    // It's sorted here; the API doesn't know this sort.
    expect(api.fetchLibrary).toHaveBeenLastCalledWith(expect.objectContaining({ sort: "" }));
  });

  it("can still be sorted another way, and back", async () => {
    const user = userEvent.setup();
    await renderPage("/patterns?show=used");

    await user.selectOptions(screen.getByLabelText("Sort by"), "newest");
    expect(titles()).toEqual(["Used Long Ago", "Used Last", "Used Between"]);
    expect(screen.getByTestId("url")).toHaveTextContent("?show=used&sort=newest");

    await user.selectOptions(screen.getByLabelText("Sort by"), "used");
    expect(titles()).toEqual(["Used Last", "Used Between", "Used Long Ago"]);
    expect(screen.getByTestId("url")).toHaveTextContent("?show=used");
  });

  it("goes back to newest first when leaving the filter", async () => {
    const user = userEvent.setup();
    await renderPage("/patterns?show=used");

    await user.click(screen.getByRole("button", { name: "All" }));

    expect(titles()).toEqual(library.map((p) => p.title));
    expect(screen.getByLabelText("Sort by")).toHaveValue("newest");
  });

  it("says how to get patterns in there when it's empty", async () => {
    vi.mocked(api.fetchLibrary).mockResolvedValue([library[0]]);
    await renderPage("/patterns?show=used");

    expect(screen.getByText(/Tick a step or mark a chart cell/)).toBeInTheDocument();
  });

  it("doesn't give that hint when a tag filter is what hides them", async () => {
    vi.mocked(api.fetchLibrary).mockResolvedValue([]);
    await renderPage("/patterns?show=used&craft=crochet");

    expect(screen.getByText("Nothing here yet.")).toBeInTheDocument();
  });

  it("isn't offered to guests, who get the whole list from its link", async () => {
    mockAuth(null);
    await renderPage("/patterns?show=used");

    expect(screen.queryByRole("button", { name: "Last used" })).toBeNull();
    expect(titles()).toHaveLength(4);
    expect(screen.getByLabelText("Sort by")).toHaveValue("newest");
  });
});
