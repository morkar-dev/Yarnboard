/**
 * Holds the logged-in user (if any) for the whole app. On mount, tries to
 * restore an existing session by calling GET /api/profile -- if the
 * browser already has a valid session cookie (e.g. the user refreshed the
 * page), this logs them back in without a form.
 *
 * Only a 401 means "logged out". Any other failure (no network, the server
 * waking up) says nothing about the session, so it's retried until the
 * server gives a real answer.
 */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import * as api from "../api/client";
import type { User } from "../types/models";
import { clearAllGuestProgress, getAllGuestProgress } from "../utils/guestProgress";
import { hasSignedInHint, setSignedInHint } from "../utils/signedInHint";

/** Waits between session checks; the last one repeats. */
const RETRY_DELAYS_MS = [1_000, 2_000, 5_000, 10_000, 30_000];

interface AuthContextValue {
  user: User | null;
  /** The session check hasn't had an answer yet. */
  loading: boolean;
  /** Still loading, on a device where somebody was signed in: don't show
   * the guest view, they most likely still are. */
  restoring?: boolean;
  /** Still loading, and the last check failed to reach the server. */
  unreachable?: boolean;
  login: (email: string, password: string, remember: boolean) => Promise<void>;
  register: (username: string, email: string, password: string) => Promise<void>;
  /** Create the account of someone who came from Google, Apple or
   * Microsoft. The result says whether they're logged in now. */
  finishSignUp: (username: string, fullName: string) => Promise<api.SignUpResult>;
  /** Connect that sign-in to their existing account, and log in. */
  connectAccount: (password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const [unreachable, setUnreachable] = useState(false);
  const [signedInBefore] = useState(hasSignedInHint);
  const stopRestoring = useRef(() => {});

  const settle = useCallback((next: User | null) => {
    // A check still in flight must not overwrite this newer answer.
    stopRestoring.current();
    setSignedInHint(next !== null);
    setUser(next);
    setUnreachable(false);
    setLoading(false);
  }, []);

  useEffect(() => {
    let stopped = false;
    let attempt = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    stopRestoring.current = () => {
      stopped = true;
      clearTimeout(timer);
    };

    function check() {
      api.fetchProfile().then(
        (profile) => {
          if (!stopped) settle(profile);
        },
        (err) => {
          if (stopped) return;
          if (err instanceof api.ApiError && err.status === 401) {
            settle(null);
            return;
          }
          setUnreachable(true);
          timer = setTimeout(check, RETRY_DELAYS_MS[Math.min(attempt, RETRY_DELAYS_MS.length - 1)]);
          attempt += 1;
        },
      );
    }

    check();
    return () => stopRestoring.current();
  }, [settle]);

  async function login(email: string, password: string, remember: boolean) {
    await api.login(email, password, remember);
    settle(await api.fetchProfile());
  }

  async function register(username: string, email: string, password: string) {
    // Deliberately doesn't log in afterwards: the account is created
    // unverified, and login() now 403s until the emailed link is followed
    // (see auth/routes.py). RegisterPage shows a "check your email"
    // message instead of navigating in as if a session had started.
    //
    // Any checklist progress ticked off in this browser as a guest (see
    // guestProgress.ts) is handed off to the new account here, once, so
    // it isn't silently lost the moment someone who's been using the app
    // logged-out signs up -- cleared locally right after so a later
    // registration in the same browser (a different account) doesn't
    // re-attach it.
    await api.register(username, email, password, getAllGuestProgress());
    clearAllGuestProgress();
  }

  async function finishSignUp(username: string, fullName: string) {
    const result = await api.finishSignUp(username, fullName, getAllGuestProgress());
    clearAllGuestProgress();
    if (result.logged_in) settle(await api.fetchProfile());
    return result;
  }

  async function connectAccount(password: string) {
    await api.connectAccount(password);
    settle(await api.fetchProfile());
  }

  async function logout() {
    await api.logout();
    settle(null);
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        restoring: loading && signedInBefore,
        unreachable,
        login,
        register,
        finishSignUp,
        connectAccount,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within an AuthProvider");
  return ctx;
}
