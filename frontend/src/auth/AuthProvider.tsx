/* eslint-disable react-refresh/only-export-components -- the provider and its hooks belong together */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useLocation } from "react-router";

import { createApiFetch, type ApiFetch } from "@/api/apiFetch";

import type { AuthClient, Session } from "./types";

interface AuthContextValue {
  /** The signed-in user, or null. */
  session: Session | null;
  /** False until the startup silent sign-in answers; public pages never wait for it. */
  ready: boolean;
  /** Public address of the gateway. */
  apiBaseUrl: string;
  signIn: (returnTo: string) => Promise<void>;
  /** Completes the callback and returns the address to go back to. */
  completeSignIn: (url: string) => Promise<string>;
  signOut: () => Promise<void>;
  /** True from "Cerrar sesión" until the browser leaves for the identity service's end-session endpoint. */
  signingOut: boolean;
  apiFetch: ApiFetch;
}

const AuthContext = createContext<AuthContextValue | null>(null);

/** The latest session and page, read by callbacks outside render (apiFetch, sign-out). */
class Latest {
  private currentSession: Session | null = null;
  private currentPage = "/";

  session(): Session | null {
    return this.currentSession;
  }

  setSession(session: Session | null) {
    this.currentSession = session;
  }

  page(): string {
    return this.currentPage;
  }

  setPage(page: string) {
    this.currentPage = page;
  }

  /** False when a redirect to the identity service is already under way. */
  startRedirect(): boolean {
    if (this.redirecting) {
      return false;
    }
    this.redirecting = true;
    return true;
  }

  endRedirect() {
    this.redirecting = false;
  }

  private redirecting = false;
}

/**
 * Holds the session in memory (IA-14) and exposes sign-in, sign-out and apiFetch (IA-13). It starts a silent sign-in
 * in the background, so the status page renders at once and still works when the identity service is down.
 */
export function AuthProvider({
  client,
  apiBaseUrl,
  children,
}: {
  client: AuthClient;
  apiBaseUrl: string;
  children: ReactNode;
}) {
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [latest] = useState(() => new Latest());
  const location = useLocation();
  const currentPage = location.pathname + location.search;

  // Layout effects of this provider run before the effects of the pages inside, so a page's first API call already
  // sees the current token.
  useLayoutEffect(() => {
    latest.setSession(session);
  }, [latest, session]);
  useLayoutEffect(() => {
    latest.setPage(currentPage);
  }, [latest, currentPage]);

  // React StrictMode runs effects twice: only one redirect to the identity service.
  const signIn = useCallback(
    async (returnTo: string) => {
      if (!latest.startRedirect()) {
        return;
      }
      try {
        await client.signIn(returnTo);
      } finally {
        // In the browser the page is gone by now; in tests and on failure a later sign-in is allowed.
        latest.endRedirect();
      }
    },
    [client, latest],
  );

  const getAccessToken = useCallback(() => latest.session()?.accessToken ?? null, [latest]);
  const onUnauthorized = useCallback(() => {
    void client.clear();
    latest.setSession(null);
    setSession(null);
    void signIn(latest.page());
  }, [client, latest, signIn]);
  const apiFetch = useMemo(
    () => createApiFetch({ apiBaseUrl, getAccessToken, onUnauthorized }),
    [apiBaseUrl, getAccessToken, onUnauthorized],
  );

  useEffect(() => {
    let active = true;
    client
      .restore()
      .then((restored) => {
        if (active && restored) {
          // A sign-in completed meanwhile wins over the restored session.
          setSession((current) => current ?? restored);
        }
      })
      .catch(() => {
        // The identity service cannot be reached: the user stays anonymous.
      })
      .finally(() => {
        if (active) {
          setReady(true);
        }
      });
    const unsubscribe = client.subscribe((renewed) => {
      setSession(renewed);
    });
    return () => {
      active = false;
      unsubscribe();
    };
  }, [client]);

  useEffect(() => {
    if (session) {
      apiFetch.reset();
    }
  }, [session, apiFetch]);

  const completeSignIn = useCallback(
    async (url: string) => {
      const result = await client.completeSignIn(url);
      setSession(result.session);
      setReady(true);
      return result.returnTo;
    },
    [client],
  );

  // Signing out holds the redirect lock: without it, a guarded page sees no session and redirects to sign in, and the
  // still-open identity session signs the user back in before the end-session form is posted.
  const signOut = useCallback(async () => {
    const current = latest.session();
    const locked = latest.startRedirect();
    setSigningOut(true);
    latest.setSession(null);
    setSession(null);
    if (!current) {
      setSigningOut(false);
      if (locked) latest.endRedirect();
      return;
    }
    try {
      await client.signOut(current);
    } catch (error) {
      setSigningOut(false);
      if (locked) latest.endRedirect();
      throw error;
    }
  }, [client, latest]);

  const value = useMemo(
    () => ({ session, ready, apiBaseUrl, signIn, completeSignIn, signOut, signingOut, apiFetch }),
    [session, ready, apiBaseUrl, signIn, completeSignIn, signOut, signingOut, apiFetch],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return value;
}

/** fetch for protected API routes, with the access token (IA-13). */
export function useApiFetch(): ApiFetch {
  return useAuth().apiFetch;
}
