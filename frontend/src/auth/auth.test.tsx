/**
 * Sign-in in the frontend (change e1-identity-access, tasks 2.3, 2.5, 2.7, 2.9 and 2.11; spec
 * identity/user-authentication). The identity service is a FakeAuthClient and the gateway a stubbed fetch.
 */
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { createApiFetch } from "@/api/apiFetch";
import { AuthProvider, useApiFetch } from "@/auth/AuthProvider";
import { postToEndSession } from "@/auth/endSession";
import { RequireRole } from "@/auth/guards";
import { platformRoles, safeReturnTo } from "@/auth/roles";
import { ADMIN_SESSION, CLIENT_SESSION, FakeAuthClient, OWNER_SESSION } from "@/test/fakeAuthClient";
import { API_BASE_URL, apiCalls, json, renderApp, stubFetch } from "@/test/renderApp";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function location() {
  return screen.getByTestId("location").textContent;
}

describe("status page and header (task 2.3)", () => {
  it("renders the status page at / without starting a sign-in", async () => {
    // Req: The status page stays public. Scenario: Anonymous user opens the status page.
    stubFetch();
    const client = new FakeAuthClient();

    await renderApp("/", client);

    expect(await screen.findByRole("heading", { name: "Estado del sistema" })).toBeInTheDocument();
    expect(client.signIn).not.toHaveBeenCalled();
  });

  it("still renders every service when the identity service cannot be reached", async () => {
    // Req: The status page stays public. Scenario: Identity service down.
    stubFetch();
    const client = new FakeAuthClient();
    client.restore.mockRejectedValue(new TypeError("Failed to fetch"));

    await renderApp("/", client);

    for (const service of ["catalog", "sales", "payments", "recommendation"]) {
      expect(await screen.findByRole("listitem", { name: service })).toBeInTheDocument();
    }
  });

  it("shows a sign-in action and no user name to an anonymous user", async () => {
    // Req: The frontend shows who is signed in. Scenario: Anonymous user.
    stubFetch();

    await renderApp("/", new FakeAuthClient());

    expect(await screen.findByRole("button", { name: "Iniciar sesión" })).toBeInTheDocument();
    expect(screen.queryByText(CLIENT_SESSION.name)).not.toBeInTheDocument();
  });
});

describe("sign-in (task 2.5)", () => {
  it("sends an anonymous user who opens /account to the identity service with /account as return address", async () => {
    // Req: A person signs in through the identity service. Scenario: Anonymous user opens a protected page.
    stubFetch();
    const client = new FakeAuthClient();

    await renderApp("/account", client);

    await waitFor(() => {
      expect(client.signIn).toHaveBeenCalledWith("/account");
    });
    expect(screen.queryByRole("heading", { name: "Mi cuenta" })).not.toBeInTheDocument();
  });

  it("comes back to the return address after the callback and removes code and state from the address", async () => {
    // Req: A person signs in through the identity service. Scenario: Anonymous user opens a protected page.
    stubFetch();
    const client = new FakeAuthClient();
    client.callbackResult = { session: CLIENT_SESSION, returnTo: "/account" };

    await renderApp("/signin-callback?code=abc&state=xyz", client);

    expect(await screen.findByRole("heading", { name: "Mi cuenta" })).toBeInTheDocument();
    expect(location()).toBe("/account");
    expect(client.completeSignIn).toHaveBeenCalledTimes(1);
  });

  it("goes to / when the return address is not a relative path of the frontend", async () => {
    // Req: A person signs in through the identity service: no open redirect.
    stubFetch();
    const client = new FakeAuthClient();
    client.callbackResult = { session: CLIENT_SESSION, returnTo: "https://attacker.test/phish" };

    await renderApp("/signin-callback?code=abc&state=xyz", client);

    await waitFor(() => {
      expect(location()).toBe("/");
    });
    expect(safeReturnTo("//attacker.test")).toBe("/");
    expect(safeReturnTo("/\\attacker.test")).toBe("/");
    expect(safeReturnTo("/events?type=CONCERT")).toBe("/events?type=CONCERT");
  });

  it("shows the error and a retry when the user denies access, and leaves no session", async () => {
    // Req: A person signs in through the identity service. Scenario: Sign-in cancelled or denied.
    stubFetch();
    const client = new FakeAuthClient();
    client.callbackResult = new Error("access_denied");
    const user = userEvent.setup();

    await renderApp("/signin-callback?error=access_denied&state=xyz", client);

    expect(await screen.findByRole("alert")).toHaveTextContent(/no se pudo iniciar sesión/i);
    expect(location()).toBe("/signin-callback");
    expect(screen.getAllByRole("button", { name: "Iniciar sesión" }).length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "Intentar de nuevo" }));
    expect(client.signIn).toHaveBeenCalledWith("/");
  });

  it("shows the error and leaves no session when the callback matches no sign-in", async () => {
    // Req: A person signs in through the identity service. Scenario: Callback that matches no sign-in.
    stubFetch();
    const client = new FakeAuthClient();

    await renderApp("/signin-callback?code=old&state=unknown", client);

    expect(await screen.findByRole("alert")).toHaveTextContent(/no se pudo iniciar sesión/i);
    expect(screen.queryByText(CLIENT_SESSION.name)).not.toBeInTheDocument();
  });
});

describe("guards and My account (task 2.7)", () => {
  it("shows the CLIENT user's name and only the CLIENT role", async () => {
    // Req: The "My account" page shows the signed-in user. Scenario: CLIENT user.
    stubFetch();

    await renderApp("/account", new FakeAuthClient(CLIENT_SESSION));

    const heading = await screen.findByRole("heading", { name: "Mi cuenta" });
    const page = heading.closest("main") as HTMLElement;
    expect(page).toHaveTextContent(CLIENT_SESSION.name);
    expect(page).toHaveTextContent("CLIENT");
    expect(page).not.toHaveTextContent("ADMIN");
  });

  it("shows only ADMIN to the ADMIN user", async () => {
    // Req: The "My account" page shows the signed-in user. Scenario: ADMIN user.
    stubFetch();

    await renderApp("/account", new FakeAuthClient(ADMIN_SESSION));

    const heading = await screen.findByRole("heading", { name: "Mi cuenta" });
    const page = heading.closest("main") as HTMLElement;
    expect(page).toHaveTextContent("ADMIN");
    expect(page).not.toHaveTextContent("CLIENT");
  });

  it("keeps only the platform roles from the ID token", () => {
    // Req: The "My account" page shows the signed-in user. Scenario: Default roles are not shown.
    expect(
      platformRoles({ realm_access: { roles: ["offline_access", "CLIENT", "uma_authorization", "default-roles-x"] } }),
    ).toEqual(["CLIENT"]);
    expect(platformRoles({})).toEqual([]);
  });

  it("makes no protected API call for an anonymous user on /account", async () => {
    // Req: Pages are guarded by session. Scenario: Anonymous user.
    const fetchMock = stubFetch();

    await renderApp("/account", new FakeAuthClient());

    expect(apiCalls(fetchMock)).toHaveLength(0);
  });

  it("shows the signed-in user's name and a sign-out action in the header", async () => {
    // Req: The frontend shows who is signed in. Scenario: Signed-in user.
    stubFetch();

    await renderApp("/", new FakeAuthClient(CLIENT_SESSION));

    const banner = await screen.findByRole("banner");
    await waitFor(() => {
      expect(banner).toHaveTextContent(CLIENT_SESSION.name);
    });
    expect(screen.getByRole("button", { name: "Cerrar sesión" })).toBeInTheDocument();
  });

  describe("RequireRole with a test-only ADMIN page", () => {
    function AdminOnly() {
      const apiFetch = useApiFetch();
      useEffect(() => {
        void apiFetch("/api/sales/admin-only");
      }, [apiFetch]);
      return <h1>Solo administradores</h1>;
    }

    async function renderAdminPage(client: FakeAuthClient) {
      render(
        <MemoryRouter initialEntries={["/admin"]}>
          <AuthProvider client={client} apiBaseUrl={API_BASE_URL}>
            <Routes>
              <Route
                path="/admin"
                element={
                  <RequireRole role="ADMIN">
                    <AdminOnly />
                  </RequireRole>
                }
              />
            </Routes>
          </AuthProvider>
        </MemoryRouter>,
      );
      await act(async () => {
        await Promise.resolve();
      });
    }

    it.each([
      ["CLIENT", CLIENT_SESSION],
      ["EVENT_OWNER", OWNER_SESSION],
    ])("shows the access-denied page to %s and makes no API call", async (_role, session) => {
      // Req: Pages are guarded by role. Scenario: User without the role.
      const fetchMock = stubFetch();

      await renderAdminPage(new FakeAuthClient(session));

      expect(await screen.findByRole("heading", { name: "Acceso denegado" })).toBeInTheDocument();
      expect(screen.queryByText("Solo administradores")).not.toBeInTheDocument();
      expect(apiCalls(fetchMock)).toHaveLength(0);
    });

    it("shows the page to ADMIN", async () => {
      // Req: Pages are guarded by role. Scenario: User with the role.
      stubFetch();

      await renderAdminPage(new FakeAuthClient(ADMIN_SESSION));

      expect(await screen.findByText("Solo administradores")).toBeInTheDocument();
    });

    it("sends an anonymous user to sign in", async () => {
      // Req: Pages are guarded by role. Scenario: Anonymous user.
      stubFetch();
      const client = new FakeAuthClient();

      await renderAdminPage(client);

      await waitFor(() => {
        expect(client.signIn).toHaveBeenCalledWith("/admin");
      });
    });
  });
});

describe("API calls (task 2.9)", () => {
  it("adds the current access token to a protected call", async () => {
    // Req: API calls carry the access token only where it is needed. Scenario: Protected call.
    const fetchMock = stubFetch(() => new Response(null, { status: 200 }));
    const apiFetch = createApiFetch({
      apiBaseUrl: API_BASE_URL,
      getAccessToken: () => "token-1",
      onUnauthorized: vi.fn(),
    });

    await apiFetch("/api/sales/orders");

    const [input, init] = fetchMock.mock.calls[0] ?? [];
    expect(String(input)).toBe(`${API_BASE_URL}/api/sales/orders`);
    expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer token-1");
  });

  it.each([
    ["an anonymous user", null],
    ["a signed-in user", CLIENT_SESSION],
  ])("sends the status page's health calls without Authorization for %s", async (_who, session) => {
    // Req: API calls carry the access token only where it is needed. Scenario: Status page.
    const fetchMock = stubFetch();

    await renderApp("/", new FakeAuthClient(session));
    await screen.findByRole("heading", { name: "Estado del sistema" });

    const healthCalls = fetchMock.mock.calls.filter(([input]) => String(input).endsWith("/health"));
    expect(healthCalls.length).toBeGreaterThan(0);
    for (const [, init] of healthCalls) {
      expect(new Headers(init?.headers).has("Authorization")).toBe(false);
    }
  });

  it("starts one sign-in for several concurrent 401 answers", async () => {
    // Req: A rejected token ends the frontend session. Scenario: Several calls rejected at once.
    stubFetch(() => new Response(null, { status: 401 }));
    const onUnauthorized = vi.fn();
    const apiFetch = createApiFetch({ apiBaseUrl: API_BASE_URL, getAccessToken: () => "old", onUnauthorized });

    await Promise.all([apiFetch("/api/sales/orders"), apiFetch("/api/sales/orders"), apiFetch("/api/catalog/x")]);

    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("clears the session and signs in again with the current page as return address on a 401", async () => {
    // Req: A rejected token ends the frontend session. Scenario: Token rejected by the gateway.
    stubFetch(() => new Response(null, { status: 401 }));
    const client = new FakeAuthClient(CLIENT_SESSION);

    function Protected() {
      const apiFetch = useApiFetch();
      useEffect(() => {
        void apiFetch("/api/sales/orders");
      }, [apiFetch]);
      return <p>Mis órdenes</p>;
    }

    render(
      <MemoryRouter initialEntries={["/orders?page=2"]}>
        <AuthProvider client={client} apiBaseUrl={API_BASE_URL}>
          <Routes>
            <Route path="/orders" element={<Protected />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(client.signIn).toHaveBeenCalledWith("/orders?page=2");
    });
    expect(client.clear).toHaveBeenCalled();
  });
});

describe("sign-out (task 2.11)", () => {
  it("removes the user and ends the session at the identity service", async () => {
    // Req: Signing out ends the session at the identity service. Scenario: User signs out.
    stubFetch();
    const client = new FakeAuthClient(CLIENT_SESSION);
    const user = userEvent.setup();

    await renderApp("/", client);
    await user.click(await screen.findByRole("button", { name: "Cerrar sesión" }));

    expect(client.signOut).toHaveBeenCalledWith(CLIENT_SESSION);
    expect(await screen.findByRole("button", { name: "Iniciar sesión" })).toBeInTheDocument();
    expect(screen.queryByText(CLIENT_SESSION.name)).not.toBeInTheDocument();
  });

  it("signs out from a guarded page without starting a new sign-in", async () => {
    // Req: Signing out ends the session at the identity service. Scenario: User signs out. Found in the browser: on
    // "Mis eventos" the guard saw no session and redirected to sign in again, and the identity session signed the
    // EVENT_OWNER back in.
    stubFetch(() => json({ items: [], total: 0, limit: 100, offset: 0 }));
    const client = new FakeAuthClient(OWNER_SESSION);
    const user = userEvent.setup();

    await renderApp("/manage/events", client);
    await user.click(await screen.findByRole("button", { name: "Cerrar sesión" }));

    expect(client.signOut).toHaveBeenCalledWith(OWNER_SESSION);
    expect(client.signIn).not.toHaveBeenCalled();
    expect(await screen.findByText("Cerrando sesión…")).toBeInTheDocument();
  });

  it("posts a form to the end-session endpoint with the token in the body, never in the address", () => {
    // Req: Signing out ends the session at the identity service. Scenario: No token in the sign-out address.
    const submit = vi.spyOn(HTMLFormElement.prototype, "submit").mockImplementation(() => undefined);

    postToEndSession("http://gateway.test:18080/auth/realms/ticketera/protocol/openid-connect/logout", {
      id_token_hint: "id-client",
      client_id: "ticketera-frontend",
      post_logout_redirect_uri: "http://localhost:5173/",
    });

    const form = document.querySelector("form");
    expect(form).not.toBeNull();
    expect(form?.method).toBe("post");
    expect(form?.action).not.toContain("id-client");
    const fields = Object.fromEntries(new FormData(form as HTMLFormElement));
    expect(fields).toEqual({
      id_token_hint: "id-client",
      client_id: "ticketera-frontend",
      post_logout_redirect_uri: "http://localhost:5173/",
    });
    expect(submit).toHaveBeenCalledTimes(1);
  });
});
