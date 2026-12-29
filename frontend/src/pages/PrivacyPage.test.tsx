import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import i18n from "../i18n";
import PrivacyPage from "./PrivacyPage";

// Every outside service the backend sends user data to (email.py,
// translation.py, hosting). Both language versions must name them all.
const SERVICES = ["Cloudflare", "Render", "Neon", "Resend", "Groq", "Google (Gemini)"];

describe("PrivacyPage", () => {
  afterEach(async () => {
    await i18n.changeLanguage("en");
  });

  it.each([
    ["en", "Yarnboard – Privacy Policy"],
    ["he", "מדיניות פרטיות – Yarnboard"],
  ])("shows the %s policy with every service that receives data", async (language, title) => {
    await i18n.changeLanguage(language);
    render(<PrivacyPage />);
    expect(screen.getByRole("heading", { level: 1, name: title })).toBeInTheDocument();
    for (const name of SERVICES) expect(screen.getByRole("cell", { name })).toBeInTheDocument();
  });
});
