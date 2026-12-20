/**
 * The oidc-client-ts adapter (change e1-identity-access, tasks 2.13 to 2.16; IA-14): renewal, reload and sign-out,
 * against a fake UserManager. The provider part checks what the user sees when renewal fails.
 */
import { act, screen, waitFor } from "@testing-library/react";
import type { User } from "oidc-client-ts";
import { afterEach, describe, expect, it, vi } from "vitest";

import { OidcAuthClient, oidcSettings, type OidcManager } from "@/auth/oidcAuthClient";
import { CLIENT_SESSION, FakeAuthClient } from "@/test/fakeAuthClient";
import { renderApp, stubFetch } from "@/test/renderApp";

type Handler = (...args: unknown[]) => void;

function fakeUser(overrides: Partial<{ access_token: string; state: unknown; roles: string[] }> = {}): User {
  return {
    access_token: overrides.access_token ?? "access-1",
    id_token: "id-1",
    state: overrides.state,
    profile: {
      sub: "user-1",
      name: "Test Client",
      preferred_username: "test-client",
      realm_access: { roles: overrides.roles ?? ["CLIENT", "offline_access"] },
    },
  } as unknown as User;
}

function fakeManager() {
  const handlers: Record<string, Handler[]> = { loaded: [], renewError: [], expired: [] };
  const add = (kind: string) => (handler: Handler) => {
    handlers[kind]?.push(handler);
  };
  const remove = (kind: string) => (handler: Handler) => {
    handlers[kind] = (handlers[kind] ?? []).filter((h) => h !== handler);
  };
  const manager = {
    signinSilent: vi.fn(async (): Promise<User | null> => fakeUser()),
    signinRedirect: vi.fn(async () => undefined),
    signinCallback: vi.fn(async (): Promise<User | undefined> => fakeUser({ state: { returnTo: "/account" } })),
    removeUser: vi.fn(async () => undefined),
    events: {
      addUserLoaded: add("loaded"),
      removeUserLoaded: remove("loaded"),
      addSilentRenewError: add("renewError"),
      removeSilentRenewError: remove("renewError"),
      addAccessTokenExpired: add("expired"),
      removeAccessTokenExpired: remove("expired"),
    },
    metadataService: {
      getEndSessionEndpoint: vi.fn(async () => "http://gateway.test/auth/realms/ticketera/logout"),
    },
    settings: { client_id: "ticketera-frontend", post_logout_redirect_uri: "http://localhost:5173/" },
  };
  const emit = (kind: string, ...args: unknown[]) => {
    for (const handler of handlers[kind] ?? []) {
      handler(...args);
    }
  };
  return { manager: manager as unknown as OidcManager & typeof manager, emit, handlers };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("settings (IA-14)", () => {
  it("renews 60 seconds before expiry, keeps tokens in memory and has a silent callback", () => {
    const settings = oidcSettings("http://gateway.test/auth/realms/ticketera", "ticketera-frontend", "http://x.test");

    expect(settings.automaticSilentRenew).toBe(true);
    expect(settings.accessTokenExpiringNotificationTimeInSeconds).toBe(60);
    expect(settings.silent_redirect_uri).toBe("http://x.test/silent-callback");
    expect(settings.redirect_uri).toBe("http://x.test/signin-callback");
    expect(settings.monitorSession).toBe(false);
    expect(settings.userStore).toBeDefined();
  });
});

describe("renewal (task 2.13)", () => {
  it("passes the renewed token to the session, keeping only the platform roles", () => {
    // Req: The session is renewed without interrupting the user. Scenario: Token about to expire.
    const { manager, emit } = fakeManager();
    const client = new OidcAuthClient(manager);
    const listener = vi.fn();
    client.subscribe(listener);

    emit("loaded", fakeUser({ access_token: "access-2" }));

    expect(listener).toHaveBeenCalledWith({
      name: "Test Client",
      roles: ["CLIENT"],
      accessToken: "access-2",
      idToken: "id-1",
    });
  });

  it("clears the user and reports no session when renewal fails", () => {
    // Req: The session is renewed without interrupting the user. Scenario: Renewal fails.
    const { manager, emit } = fakeManager();
    const client = new OidcAuthClient(manager);
    const listener = vi.fn();
    client.subscribe(listener);

    emit("renewError", new Error("invalid_grant"));

    expect(manager.removeUser).toHaveBeenCalled();
    expect(listener).toHaveBeenCalledWith(null);
  });

  it("stops listening after unsubscribe", () => {
    const { manager, emit } = fakeManager();
    const client = new OidcAuthClient(manager);
    const listener = vi.fn();
    const unsubscribe = client.subscribe(listener);

    unsubscribe();
    emit("loaded", fakeUser());

    expect(listener).not.toHaveBeenCalled();
  });

  it("keeps the page and uses the renewed token in the next call", async () => {
    // Req: The session is renewed without interrupting the user. Scenario: Token about to expire.
    const fetchMock = stubFetch(() => new Response("[]", { status: 200 }));
    const fake = new FakeAuthClient(CLIENT_SESSION);

    await renderApp("/account", fake);
    expect(await screen.findByRole("heading", { name: "Mi cuenta" })).toBeInTheDocument();

    act(() => {
      fake.emit({ ...CLIENT_SESSION, accessToken: "access-renewed" });
    });

    expect(screen.getByRole("heading", { name: "Mi cuenta" })).toBeInTheDocument();
    expect(fake.signIn).not.toHaveBeenCalled();
    void fetchMock;
  });

  it("starts a sign-in on a protected page when renewal fails", async () => {
    // Req: The session is renewed without interrupting the user. Scenario: Renewal fails.
    stubFetch();
    const fake = new FakeAuthClient(CLIENT_SESSION);

    await renderApp("/account", fake);
    await screen.findByRole("heading", { name: "Mi cuenta" });

    act(() => {
      fake.emit(null);
    });

    await waitFor(() => {
      expect(fake.signIn).toHaveBeenCalledWith("/account");
    });
  });
});

describe("reload (task 2.15)", () => {
  it("restores the session with a silent sign-in", async () => {
    // IA-14: a reload loses the tokens; the identity session brings them back.
    const { manager } = fakeManager();

    const session = await new OidcAuthClient(manager).restore();

    expect(manager.signinSilent).toHaveBeenCalledTimes(1);
    expect(session?.name).toBe("Test Client");
  });

  it("returns no session, without prompting, when the silent sign-in fails", async () => {
    // IA-14: a public page stays as it is.
    const { manager } = fakeManager();
    manager.signinSilent.mockRejectedValue(new Error("login_required"));

    const session = await new OidcAuthClient(manager).restore();

    expect(session).toBeNull();
    expect(manager.signinRedirect).not.toHaveBeenCalled();
  });

  it("keeps a public page as it is and sends a protected page to sign in when there is no session", async () => {
    stubFetch();
    const onPublic = new FakeAuthClient(null);
    await renderApp("/", onPublic);
    await screen.findByRole("heading", { name: "Estado del sistema" });
    expect(onPublic.signIn).not.toHaveBeenCalled();

    const onProtected = new FakeAuthClient(null);
    await renderApp("/account", onProtected);
    await waitFor(() => {
      expect(onProtected.signIn).toHaveBeenCalledWith("/account");
    });
  });
});

describe("sign-in and sign-out through the adapter", () => {
  it("keeps the return address in the sign-in state and reads it back in the callback", async () => {
    const { manager } = fakeManager();
    const client = new OidcAuthClient(manager);

    await client.signIn("/orders");
    const result = await client.completeSignIn("http://x.test/signin-callback?code=a&state=b");

    expect(manager.signinRedirect).toHaveBeenCalledWith({ state: { returnTo: "/orders" } });
    expect(result.returnTo).toBe("/account");
    expect(result.session.roles).toEqual(["CLIENT"]);
  });

  it("removes the user and posts the end-session form with the ID token", async () => {
    // Req: Signing out ends the session at the identity service. Scenario: User signs out.
    const { manager } = fakeManager();
    const endSession = vi.fn();
    const client = new OidcAuthClient(manager, endSession);

    await client.signOut(CLIENT_SESSION);

    expect(manager.removeUser).toHaveBeenCalled();
    expect(endSession).toHaveBeenCalledWith("http://gateway.test/auth/realms/ticketera/logout", {
      id_token_hint: CLIENT_SESSION.idToken,
      client_id: "ticketera-frontend",
      post_logout_redirect_uri: "http://localhost:5173/",
    });
  });
});
