import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import * as api from "../api/client";
import i18n from "../i18n";
import SocialSignIn from "./SocialSignIn";

afterEach(async () => {
  vi.restoreAllMocks();
  await i18n.changeLanguage("en");
});

describe("SocialSignIn", () => {
  it("links to each provider the site accepts", async () => {
    vi.spyOn(api, "fetchSignInProviders").mockResolvedValue({ providers: ["google", "microsoft"] });
    render(<SocialSignIn remember />);
    expect(await screen.findByRole("link", { name: "Continue with Google" })).toHaveAttribute(
      "href",
      expect.stringContaining("/api/auth/google/start?lang=en&remember=1"),
    );
    expect(screen.getByRole("link", { name: "Continue with Microsoft" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Apple/ })).not.toBeInTheDocument();
  });

  it("brings people back in Hebrew", async () => {
    await i18n.changeLanguage("he");
    vi.spyOn(api, "fetchSignInProviders").mockResolvedValue({ providers: ["google"] });
    render(<SocialSignIn />);
    expect(await screen.findByRole("link", { name: "המשיכו עם Google" })).toHaveAttribute(
      "href",
      expect.stringMatching(/start\?lang=he$/),
    );
  });

  it("shows nothing when no provider is set up, or the server can't say", async () => {
    const fetch = vi.spyOn(api, "fetchSignInProviders").mockResolvedValueOnce({ providers: [] });
    const { container, unmount } = render(<SocialSignIn />);
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
    expect(container).toBeEmptyDOMElement();
    unmount();

    fetch.mockRejectedValueOnce(new Error("offline"));
    const second = render(<SocialSignIn />);
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    expect(second.container).toBeEmptyDOMElement();
  });
});
