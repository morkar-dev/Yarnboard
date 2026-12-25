/**
 * Remembers, on this device, that somebody was signed in here. The session
 * cookie itself is HttpOnly, so until GET /api/profile answers -- which can
 * take a minute while the server wakes up -- this is the only way to tell
 * "probably signed in, still checking" from "a guest". It's only a hint for
 * what to show meanwhile and grants nothing.
 */
const KEY = "yarnboard:signed-in";

export function hasSignedInHint(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

export function setSignedInHint(signedIn: boolean): void {
  try {
    if (signedIn) window.localStorage.setItem(KEY, "1");
    else window.localStorage.removeItem(KEY);
  } catch {
    // Storage unavailable: the app just shows the guest view while checking.
  }
}
