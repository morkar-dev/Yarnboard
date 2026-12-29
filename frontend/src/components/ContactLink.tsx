/** The site's public contact address, as a mail link. Shared by the Terms
 * of Use and the Privacy Policy so the two can't name different ones. */
const CONTACT_EMAIL = "moredolls54@gmail.com";

export default function ContactLink() {
  return <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>;
}
