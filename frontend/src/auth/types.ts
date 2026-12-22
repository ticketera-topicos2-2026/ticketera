/** The frontend's view of a signed-in user and the port to the identity service (IA-13). */

/** The platform roles (PLAN 1.1); any other role of the identity service is never shown. */
export const PLATFORM_ROLES = ["ADMIN", "EVENT_OWNER", "CLIENT"] as const;

export type PlatformRole = (typeof PLATFORM_ROLES)[number];

export interface Session {
  /** `name` of the ID token, else `preferred_username`. */
  name: string;
  roles: PlatformRole[];
  /** Kept in memory only (IA-14). */
  accessToken: string;
  idToken: string;
}

export interface SignInResult {
  session: Session;
  /** The page that started the sign-in; checked with safeReturnTo before navigating. */
  returnTo: string;
}

/** The identity service as the frontend uses it; OidcAuthClient implements it with oidc-client-ts. */
export interface AuthClient {
  /** Silent sign-in on startup: the session of the identity service's cookie, or null. */
  restore(): Promise<Session | null>;
  /** Sends the browser to the identity service; it comes back to /signin-callback. */
  signIn(returnTo: string): Promise<void>;
  /** Exchanges the code of the callback address for the tokens. */
  completeSignIn(url: string): Promise<SignInResult>;
  /** Forgets the user and ends the session at the identity service (IA-15). */
  signOut(session: Session): Promise<void>;
  /** Forgets the user in this tab only. */
  clear(): Promise<void>;
  /** A renewed session, or null when renewal failed or the token expired. */
  subscribe(listener: (session: Session | null) => void): () => void;
}
