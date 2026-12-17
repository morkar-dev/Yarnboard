import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderUpdateBody } from "./updateBody";

function html(text: string) {
  const { container } = render(<div>{renderUpdateBody(text)}</div>);
  return container.firstElementChild!.innerHTML;
}

describe("renderUpdateBody", () => {
  it("splits paragraphs on blank lines and keeps single line breaks", () => {
    expect(html("New this week!\nPhotos work again.\n\nEnjoy")).toBe(
      '<p dir="auto">New this week!<br>Photos work again.</p><p dir="auto">Enjoy</p>',
    );
  });

  it("links http(s) URLs, leaving trailing punctuation outside the link", () => {
    const out = html("See https://www.yarnboard.net/community.");
    expect(out).toContain('<a href="https://www.yarnboard.net/community" target="_blank" rel="noopener noreferrer">');
    expect(out).toContain("</a>.");
  });

  it("never turns text into markup", () => {
    const out = html('<img src=x onerror=alert(1)> javascript:alert(1)');
    expect(out).not.toContain("<img");
    expect(out).toContain("&lt;img");
    expect(out).not.toContain("<a");
  });

  it("shows icon-tagged lines as icon rows", () => {
    const { container } = render(<div>{renderUpdateBody("[camera] Photos from PDFs.\n[globe] Hebrew reads right.")}</div>);
    const items = container.querySelectorAll("ul.update-items > li");
    expect(items).toHaveLength(2);
    expect(items[0].querySelector(".home-step-icon svg")).not.toBeNull();
    expect(items[0].textContent).toBe("Photos from PDFs.");
    expect(container.innerHTML).not.toContain("[camera]");
  });

  it("shows a tagged heading with plain lines below as a section", () => {
    const { container } = render(
      <div>{renderUpdateBody("[grid] Mark your place on charts\nTap or drag to mark cells.\nIt's saved.")}</div>,
    );
    const section = container.querySelector(".update-section")!;
    expect(section.querySelector(".home-step-icon svg")).not.toBeNull();
    expect(section.querySelector("strong")!.textContent).toBe("Mark your place on charts");
    expect(section.textContent).toContain("Tap or drag to mark cells.It's saved.");
    expect(container.innerHTML).not.toContain("[grid]");
  });

  it("leaves unknown tags, and paragraphs that mix tagged and plain lines, as text", () => {
    expect(html("[unicorn] Not an icon.")).toBe('<p dir="auto">[unicorn] Not an icon.</p>');
    expect(html("[unicorn] Heading\nplain")).toBe('<p dir="auto">[unicorn] Heading<br>plain</p>');
    expect(html("[camera] Tagged\nplain\n[globe] Tagged")).toBe(
      '<p dir="auto">[camera] Tagged<br>plain<br>[globe] Tagged</p>',
    );
  });
});
