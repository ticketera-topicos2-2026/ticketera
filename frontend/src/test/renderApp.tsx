/** Renders the whole app at one address, with a fake identity service and a stubbed gateway. */
import { act, render } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router";
import { vi } from "vitest";

import App from "@/App";
import type { AuthClient } from "@/auth/types";

export const API_BASE_URL = "http://gateway.test:18080";

export type FetchHandler = (url: URL, init?: RequestInit) => Response | Promise<Response>;

/** Health answers 200; any other path answers what the handler says, 404 by default. */
export function stubFetch(handler: FetchHandler = () => new Response(null, { status: 404 })) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input));
    if (/^\/api\/[^/]+\/health$/.test(url.pathname)) {
      return new Response(null, { status: 200 });
    }
    return handler(url, init);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

/** The fetch calls that are not health checks. */
export function apiCalls(fetchMock: ReturnType<typeof stubFetch>) {
  return fetchMock.mock.calls.filter(([input]) => !/\/health$/.test(new URL(String(input)).pathname));
}

/** Shows the router's current address, so a test can check where the app navigated. */
function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname + location.search}</output>;
}

export async function renderApp(path: string, client: AuthClient) {
  const result = render(
    <MemoryRouter initialEntries={[path]}>
      <App apiBaseUrl={API_BASE_URL} authClient={client} />
      <LocationProbe />
    </MemoryRouter>,
  );
  // Lets the background restore() and the first effects settle.
  await act(async () => {
    await Promise.resolve();
  });
  return result;
}

export function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}
