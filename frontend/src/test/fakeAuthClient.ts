/** A fake AuthClient for the tests: no identity service, every call recorded. */
import { vi } from "vitest";

import type { AuthClient, Session, SignInResult } from "@/auth/types";

export const CLIENT_SESSION: Session = {
  name: "Test Client",
  roles: ["CLIENT"],
  accessToken: "access-client",
  idToken: "id-client",
};

export const ADMIN_SESSION: Session = {
  name: "Test Admin",
  roles: ["ADMIN"],
  accessToken: "access-admin",
  idToken: "id-admin",
};

export const OWNER_SESSION: Session = {
  name: "Test Event Owner",
  roles: ["EVENT_OWNER"],
  accessToken: "access-owner",
  idToken: "id-owner",
};

export class FakeAuthClient implements AuthClient {
  private listeners = new Set<(session: Session | null) => void>();

  /** What restore() answers: the session a silent sign-in finds, or null. */
  restored: Session | null;
  /** What completeSignIn() answers or throws. */
  callbackResult: SignInResult | Error = new Error("No matching state found in storage");

  restore = vi.fn(async (): Promise<Session | null> => this.restored);
  signIn = vi.fn(async (returnTo: string): Promise<void> => {
    void returnTo;
  });
  completeSignIn = vi.fn(async (url: string): Promise<SignInResult> => {
    void url;
    if (this.callbackResult instanceof Error) {
      throw this.callbackResult;
    }
    return this.callbackResult;
  });
  signOut = vi.fn(async (session: Session): Promise<void> => {
    void session;
  });
  clear = vi.fn(async (): Promise<void> => undefined);

  constructor(restored: Session | null = null) {
    this.restored = restored;
  }

  subscribe(listener: (session: Session | null) => void): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  /** Simulates a renewal (a new session) or its failure (null). */
  emit(session: Session | null) {
    for (const listener of this.listeners) {
      listener(session);
    }
  }
}
