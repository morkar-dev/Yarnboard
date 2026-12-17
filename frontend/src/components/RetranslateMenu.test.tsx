import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import RetranslateMenu, { staleLineCount } from "./RetranslateMenu";
import * as api from "../api/client";
import type { HebrewTranslation, Pattern } from "../types/models";


const he: HebrewTranslation = {
  title: "כובע",
  materials: "חוט",
  abbreviations: null,
  instructions: {
    Brim: { heading_he: "שוליים", steps_he: ["10 ע״ש."] },
    Top: { heading_he: "חלק עליון", steps_he: ["Dec."] },
  },
  reviewed: false,
  stale: { instructions: { Top: { steps: [0] } } },
};

const pattern = {
  id: 7,
  title: "Hat",
  materials: "Yarn",
  abbreviations: null,
  instructions: { Brim: ["Ch 10."], Top: ["Dec."] },
  translations: { he, en: null },
  can_edit: true,
} as unknown as Pattern;

describe("staleLineCount", () => {
  it("counts every listed line", () => {
    expect(staleLineCount(null)).toBe(0);
    expect(
      staleLineCount({ title: true, materials: [0, 2], instructions: { A: { heading: true, steps: [1] } } }),
    ).toBe(5);
  });
});

describe("RetranslateMenu", () => {
  afterEach(() => vi.restoreAllMocks());

  it("offers to translate the lines an edit left untranslated", async () => {
    const updated = { ...pattern, translations: { he: { ...he, stale: null }, en: null } } as Pattern;
    const retranslate = vi.spyOn(api, "retranslatePattern").mockResolvedValue({ message: "", translated: 1, pattern: updated });
    const onChange = vi.fn();
    render(<RetranslateMenu pattern={pattern} lang="he" translation={he} onPatternChange={onChange} />);

    expect(screen.getByTestId("stale-lines")).toHaveTextContent("1 line wasn't translated");
    await userEvent.click(screen.getByRole("button", { name: "Translate them now" }));

    expect(retranslate).toHaveBeenCalledWith(7, "he", {});
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(updated));
    expect(screen.getByRole("status")).toHaveTextContent("Translated 1 line.");
  });

  it("retranslates a whole part from the menu, named by its translated heading", async () => {
    const retranslate = vi.spyOn(api, "retranslatePattern").mockResolvedValue({ message: "", translated: 2, pattern });
    render(<RetranslateMenu pattern={pattern} lang="he" translation={{ ...he, stale: null }} onPatternChange={vi.fn()} />);

    expect(screen.queryByTestId("stale-lines")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Retranslate..." }));
    expect(screen.queryByText("Abbreviations")).toBeNull(); // the pattern has none
    await userEvent.click(screen.getByText("Part: שוליים"));

    expect(retranslate).toHaveBeenCalledWith(7, "he", { parts: ["Brim"] });
  });

  it("shows the error when the AI doesn't answer", async () => {
    const retranslate = vi.spyOn(api, "retranslatePattern").mockRejectedValue(new Error("network"));
    render(<RetranslateMenu pattern={pattern} lang="he" translation={he} onPatternChange={vi.fn()} />);

    await userEvent.click(screen.getByRole("button", { name: "Retranslate..." }));
    await userEvent.click(screen.getByText("The title"));

    expect(retranslate).toHaveBeenCalledWith(7, "he", { fields: ["title"] });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Could not translate these lines."));
  });
});
