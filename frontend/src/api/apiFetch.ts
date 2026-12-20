/** Calls to protected API routes through the gateway (IA-13; spec identity/user-authentication). */

export interface ApiFetchOptions {
  /** Public address of the gateway (VITE_API_BASE_URL). */
  apiBaseUrl: string;
  /** The current access token, or null without a session. */
  getAccessToken: () => string | null;
  /** Runs once when the gateway rejects the token: clears the session and starts a sign-in. */
  onUnauthorized: () => void;
}

export interface ApiFetch {
  (path: string, init?: RequestInit): Promise<Response>;
  /** Allows the next 401 to start a sign-in again, after a new session. */
  reset: () => void;
}

/**
 * fetch with `Authorization: Bearer <access token>`. A 401 starts one sign-in, however many calls are rejected at
 * the same time. The status page does not use it: its health calls carry no token.
 */
export function createApiFetch({ apiBaseUrl, getAccessToken, onUnauthorized }: ApiFetchOptions): ApiFetch {
  const base = apiBaseUrl.replace(/\/+$/, "");
  let signingIn = false;

  const apiFetch = (async (path: string, init: RequestInit = {}) => {
    const headers = new Headers(init.headers);
    const token = getAccessToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    const response = await fetch(`${base}${path}`, { ...init, headers });
    if (response.status === 401 && !signingIn) {
      signingIn = true;
      onUnauthorized();
    }
    return response;
  }) as ApiFetch;

  apiFetch.reset = () => {
    signingIn = false;
  };
  return apiFetch;
}
