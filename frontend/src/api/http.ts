/** Small helpers for the gateway calls of the screens. */

/** A gateway answer outside 2xx; the screens choose their message by the status. */
export class HttpError extends Error {
  readonly status: number;

  constructor(status: number) {
    super(`The gateway answered ${status}`);
    this.name = "HttpError";
    this.status = status;
  }
}

/** The JSON body of a 2xx answer, or an HttpError. */
export async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    throw new HttpError(response.status);
  }
  return (await response.json()) as T;
}

/** The status of a failed call, or null when the request never got an answer (network error). */
export function statusOf(error: unknown): number | null {
  return error instanceof HttpError ? error.status : null;
}

/** A public call without token, so the browser sends no preflight (EC-02). */
export function publicFetch(apiBaseUrl: string, path: string, init: RequestInit = {}): Promise<Response> {
  return fetch(`${apiBaseUrl.replace(/\/+$/, "")}${path}`, init);
}

/** A new Idempotency-Key: a random UUID (version 4). */
export function newIdempotencyKey(): string {
  if (typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40;
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
