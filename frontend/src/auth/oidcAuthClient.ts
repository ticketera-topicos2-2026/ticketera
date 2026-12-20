/** The identity service through oidc-client-ts: code flow with PKCE (IA-13), tokens in memory (IA-14). */
import {
  InMemoryWebStorage,
  WebStorageStateStore,
  type User,
  type UserManager,
  type UserManagerSettings,
} from "oidc-client-ts";

import { postToEndSession } from "./endSession";
import { platformRoles } from "./roles";
import type { AuthClient, Session, SignInResult } from "./types";

/** Settings of the frontend client of the realm (`ticketera-frontend`). */
export function oidcSettings(authority: string, clientId: string, origin: string): UserManagerSettings {
  return {
    authority,
    client_id: clientId,
    redirect_uri: `${origin}/signin-callback`,
    silent_redirect_uri: `${origin}/silent-callback`,
    post_logout_redirect_uri: `${origin}/`,
    response_type: "code",
    scope: "openid profile",
    // Tokens only in memory: nothing in localStorage or sessionStorage (IA-14). The PKCE state of a sign-in in
    // progress stays in sessionStorage, as the library does.
    userStore: new WebStorageStateStore({ store: new InMemoryWebStorage() }),
    // Renewal with the refresh token, 60 seconds before the access token expires (IA-14).
    automaticSilentRenew: true,
    accessTokenExpiringNotificationTimeInSeconds: 60,
    monitorSession: false,
    // A down identity service must not keep a protected page waiting for long.
    silentRequestTimeoutInSeconds: 5,
    loadUserInfo: false,
  };
}

/** The part of UserManager this client uses, so the tests can replace it. */
export type OidcManager = Pick<
  UserManager,
  "signinSilent" | "signinRedirect" | "signinCallback" | "removeUser" | "events" | "metadataService" | "settings"
>;

export class OidcAuthClient implements AuthClient {
  constructor(
    private readonly manager: OidcManager,
    private readonly endSession: typeof postToEndSession = postToEndSession,
  ) {}

  /** The session of a user: name and platform roles from the ID token's claims. */
  static toSession(user: User): Session {
    const profile = user.profile as User["profile"] & { realm_access?: { roles?: unknown } };
    return {
      name: profile.name ?? profile.preferred_username ?? "",
      roles: platformRoles(profile),
      accessToken: user.access_token,
      idToken: user.id_token ?? "",
    };
  }

  /** After a reload the tokens are gone: a silent sign-in in a hidden frame uses the identity session (IA-14). */
  async restore(): Promise<Session | null> {
    try {
      const user = await this.manager.signinSilent();
      return user ? OidcAuthClient.toSession(user) : null;
    } catch {
      await this.manager.removeUser();
      return null;
    }
  }

  async signIn(returnTo: string): Promise<void> {
    await this.manager.signinRedirect({ state: { returnTo } });
  }

  async completeSignIn(url: string): Promise<SignInResult> {
    const user = await this.manager.signinCallback(url);
    if (!user) {
      throw new Error("The callback returned no user");
    }
    const state = user.state as { returnTo?: unknown } | undefined;
    return {
      session: OidcAuthClient.toSession(user),
      returnTo: typeof state?.returnTo === "string" ? state.returnTo : "/",
    };
  }

  async signOut(session: Session): Promise<void> {
    await this.manager.removeUser();
    const endpoint = await this.manager.metadataService.getEndSessionEndpoint();
    if (!endpoint) {
      return;
    }
    this.endSession(endpoint, {
      id_token_hint: session.idToken,
      client_id: this.manager.settings.client_id,
      post_logout_redirect_uri: this.manager.settings.post_logout_redirect_uri ?? `${window.location.origin}/`,
    });
  }

  async clear(): Promise<void> {
    await this.manager.removeUser();
  }

  subscribe(listener: (session: Session | null) => void): () => void {
    const { events } = this.manager;
    const loaded = (user: User) => {
      listener(OidcAuthClient.toSession(user));
    };
    const failed = () => {
      void this.manager.removeUser();
      listener(null);
    };
    const expired = () => {
      listener(null);
    };
    events.addUserLoaded(loaded);
    events.addSilentRenewError(failed);
    events.addAccessTokenExpired(expired);
    return () => {
      events.removeUserLoaded(loaded);
      events.removeSilentRenewError(failed);
      events.removeAccessTokenExpired(expired);
    };
  }
}
