import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, fetchPattern } from "../api/client";
import type { Pattern } from "../types/models";

/** Waits before each automatic retry; after the last one it's up to the user. */
const RETRY_DELAYS_MS = [1_000, 3_000];

export type PatternLoadState = "loading" | "retrying" | "failed" | "notFound" | "loaded";

/**
 * Loads the pattern a page is about and hands it to `onLoad`. Only a 404
 * means it doesn't exist (or isn't visible to this user). Any other
 * failure -- no network, a server error -- says nothing about the pattern,
 * so it's retried, and then left to `retry`. See PatternLoadStatus for
 * what to show meanwhile.
 */
export function useLoadPattern(id: string | undefined, onLoad: (pattern: Pattern) => void) {
  const [state, setState] = useState<PatternLoadState>("loading");
  const [round, setRound] = useState(0);
  const latestOnLoad = useRef(onLoad);
  latestOnLoad.current = onLoad;

  useEffect(() => {
    if (!id) return;
    let stopped = false;
    let attempt = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    setState("loading");

    function load() {
      fetchPattern(Number(id)).then(
        (pattern) => {
          if (stopped) return;
          latestOnLoad.current(pattern);
          setState("loaded");
        },
        (err) => {
          if (stopped) return;
          if (err instanceof ApiError && err.status === 404) {
            setState("notFound");
          } else if (attempt < RETRY_DELAYS_MS.length) {
            setState("retrying");
            timer = setTimeout(load, RETRY_DELAYS_MS[attempt]);
            attempt += 1;
          } else {
            setState("failed");
          }
        },
      );
    }

    load();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [id, round]);

  const retry = useCallback(() => setRound((n) => n + 1), []);
  return { state, retry };
}
