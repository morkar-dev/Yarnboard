import { Fragment, type ReactNode } from "react";
import {
  BellIcon,
  BoltIcon,
  CameraIcon,
  ChecklistIcon,
  FileIcon,
  GlobeIcon,
  GridIcon,
  HeartIcon,
  LinkIcon,
  LockIcon,
  MonitorIcon,
  NoteIcon,
  PencilIcon,
  PhoneIcon,
  SearchIcon,
  ShareIcon,
  ShieldIcon,
  TextIcon,
  WrenchIcon,
} from "../components/Icons";

/**
 * Renders a product update's plain-text body the same way the newsletter
 * email does (backend/app/email.py's render_newsletter_body): blank lines
 * split paragraphs, single newlines are line breaks, and http(s) URLs
 * become links. A line that starts with an icon tag ("[camera] Photos
 * work again.") is shown as one row with that icon in front, in the
 * homepage's round icon style; a paragraph whose first line is tagged and
 * the rest plain is a section of the weekly update -- icon, bold heading,
 * the text below it. The email shows a matching emoji instead
 * (UPDATE_ICON_EMOJI in email.py -- keep the two lists in step). Built as React elements, never as HTML, so nothing in the
 * text can inject markup.
 */
const URL_PATTERN = /(https?:\/\/[^\s<>"]+)/g;
// Trailing punctuation belongs to the sentence, not the link.
const TRAILING = /[.,;:!?)\]}'"]+$/;

function linkify(line: string, keyPrefix: string): ReactNode[] {
  return line.split(URL_PATTERN).map((part, i) => {
    if (i % 2 === 0) return part;
    const trailing = part.match(TRAILING)?.[0] ?? "";
    const url = trailing ? part.slice(0, -trailing.length) : part;
    return (
      <Fragment key={`${keyPrefix}-${i}`}>
        <a href={url} target="_blank" rel="noopener noreferrer">
          {url}
        </a>
        {trailing}
      </Fragment>
    );
  });
}

const UPDATE_ICONS: Record<string, (p: { size?: number }) => ReactNode> = {
  bell: BellIcon,
  bolt: BoltIcon,
  camera: CameraIcon,
  checklist: ChecklistIcon,
  file: FileIcon,
  globe: GlobeIcon,
  grid: GridIcon,
  heart: HeartIcon,
  link: LinkIcon,
  lock: LockIcon,
  monitor: MonitorIcon,
  note: NoteIcon,
  pencil: PencilIcon,
  phone: PhoneIcon,
  search: SearchIcon,
  share: ShareIcon,
  shield: ShieldIcon,
  text: TextIcon,
  wrench: WrenchIcon,
};

const ICON_LINE = /^\[([a-z]+)\]\s+(.*)$/;

/** [icon, text] when `line` starts with a known icon tag, else null. */
function iconLine(line: string): [string, string] | null {
  const match = ICON_LINE.exec(line.trim());
  return match && match[1] in UPDATE_ICONS ? [match[1], match[2]] : null;
}

export function renderUpdateBody(text: string): ReactNode[] {
  return text
    .replace(/\r\n/g, "\n")
    .split(/\n\s*\n/)
    .map((paragraph) => paragraph.trim())
    .filter(Boolean)
    .map((paragraph, p) => {
      const items = paragraph.split("\n").map(iconLine);
      if (items.every(Boolean)) {
        return (
          <ul key={p} className="update-items list-unstyled d-flex flex-column gap-2" dir="auto">
            {(items as [string, string][]).map(([icon, line], l) => {
              const IconComponent = UPDATE_ICONS[icon];
              return (
                <li key={l} className="d-flex align-items-center gap-2">
                  <span className="home-step-icon flex-shrink-0">
                    <IconComponent size={18} />
                  </span>
                  <span>{linkify(line, `${p}-${l}`)}</span>
                </li>
              );
            })}
          </ul>
        );
      }
      const [heading, ...rest] = items;
      if (heading && rest.every((item) => item === null)) {
        const [icon, title] = heading;
        const IconComponent = UPDATE_ICONS[icon];
        return (
          <div key={p} className="update-section d-flex align-items-start gap-2 mb-3" dir="auto">
            <span className="home-step-icon flex-shrink-0">
              <IconComponent size={18} />
            </span>
            <div>
              <strong>{linkify(title, `${p}-h`)}</strong>
              {paragraph
                .split("\n")
                .slice(1)
                .map((line, l) => (
                  <Fragment key={l}>
                    <br />
                    {linkify(line, `${p}-${l}`)}
                  </Fragment>
                ))}
            </div>
          </div>
        );
      }
      return renderParagraph(paragraph, p);
    });
}

function renderParagraph(paragraph: string, p: number): ReactNode {
  return (
    <p key={p} dir="auto">
      {paragraph.split("\n").map((line, l) => (
        <Fragment key={l}>
          {l > 0 && <br />}
          {linkify(line, `${p}-${l}`)}
        </Fragment>
      ))}
    </p>
  );
}
