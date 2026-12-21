/**
 * Screens of the event catalog (change e1-event-catalog, task 8.1; specs catalog/event-browsing and
 * catalog/event-management; mockups docs/mockups/catalog). The gateway is a stubbed fetch.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CLIENT_SESSION, FakeAuthClient, OWNER_SESSION } from "@/test/fakeAuthClient";
import { EVENT_ID, managedEvent, page, publicEvent, publicEventDetail } from "@/test/fixtures";
import { apiCalls, json, renderApp, stubFetch } from "@/test/renderApp";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function callsTo(fetchMock: ReturnType<typeof stubFetch>, path: string) {
  return apiCalls(fetchMock).filter(([input]) => new URL(String(input)).pathname === path);
}

describe("public catalog /events", () => {
  it("lists the published events with their type, date, venue and zones", async () => {
    // Req catalog/event-browsing: Anyone browses the published upcoming events.
    stubFetch((url) => (url.pathname === "/api/catalog/events" ? json(page([publicEvent()], 1)) : json({}, 404)));

    await renderApp("/events", new FakeAuthClient());

    const card = (await screen.findByRole("heading", { name: "Noche de Tango en el Puerto" })).closest("article");
    expect(card).not.toBeNull();
    const inCard = within(card as HTMLElement);
    expect(inCard.getByText("Concierto")).toBeInTheDocument();
    expect(inCard.getByText(/Teatro del Lago · Rosario/)).toBeInTheDocument();
    expect(inCard.getByText("Numerada · Platea")).toBeInTheDocument();
    expect(inCard.getByText("No numerada · Campo")).toBeInTheDocument();
    expect(screen.getByText("1 evento publicado")).toBeInTheDocument();
  });

  it("shows a cover photo that matches the event type, the same one for the same event", async () => {
    // Mockup catalog/01: each card has a cover; the catalog has no image field, so the type chooses the photo.
    stubFetch((url) => {
      if (url.pathname === "/api/catalog/events") {
        return json(page([publicEvent(), publicEvent({ id: "e-2", title: "Clásico del Litoral", type: "SPORTS" })], 2));
      }
      return json(publicEventDetail());
    });
    const user = userEvent.setup();

    await renderApp("/events", new FakeAuthClient());

    const cover = (title: string) =>
      screen.getByRole("heading", { name: title }).closest("article")?.querySelector("img")?.getAttribute("src");
    await screen.findByRole("heading", { name: "Noche de Tango en el Puerto" });
    expect(cover("Noche de Tango en el Puerto")).toMatch(/^\/images\/events\/concert-\d\.jpg$/);
    expect(cover("Clásico del Litoral")).toMatch(/^\/images\/events\/sports-\d\.jpg$/);
    const listCover = cover("Noche de Tango en el Puerto");

    await user.click(screen.getByRole("link", { name: "Noche de Tango en el Puerto" }));
    await screen.findByRole("heading", { level: 1, name: "Noche de Tango en el Puerto" });
    expect(document.querySelector("article img")?.getAttribute("src")).toBe(listCover);
  });

  it("filters by type and month", async () => {
    // Req catalog/event-browsing: The public catalog can be filtered by type and date.
    const fetchMock = stubFetch(() => json(page([publicEvent()], 1)));
    const user = userEvent.setup();

    await renderApp("/events", new FakeAuthClient());
    await screen.findByRole("heading", { name: "Noche de Tango en el Puerto" });

    await user.selectOptions(screen.getByLabelText("Tipo"), "CONCERT");
    // user-event types only into date and time inputs; a month input takes its value at once.
    fireEvent.change(screen.getByLabelText("Mes"), { target: { value: "2027-01" } });
    await user.click(screen.getByRole("button", { name: "Filtrar" }));

    await waitFor(() => {
      const last = new URL(String(callsTo(fetchMock, "/api/catalog/events").at(-1)?.[0]));
      expect(last.searchParams.get("type")).toBe("CONCERT");
      expect(last.searchParams.get("starts_from")).toMatch(/^2027-01-01T00:00:00/);
      expect(last.searchParams.get("starts_to")).toMatch(/^2027-02-01T00:00:00/);
      expect(last.searchParams.get("offset")).toBe("0");
    });
  });

  it("filters by type with one tap on a category and shows which one is active", async () => {
    // Req catalog/event-browsing: The public catalog can be filtered by type (GoPass identity, D-38: categories with
    // icons).
    const fetchMock = stubFetch(() => json(page([publicEvent()], 1)));
    const user = userEvent.setup();

    await renderApp("/events", new FakeAuthClient());
    await screen.findByRole("heading", { name: "Noche de Tango en el Puerto" });
    const categories = screen.getByRole("group", { name: "Categorías" });
    expect(within(categories).getByRole("button", { name: "Todos" })).toHaveAttribute("aria-pressed", "true");

    await user.click(within(categories).getByRole("button", { name: "Festivales" }));

    await waitFor(() => {
      const last = new URL(String(callsTo(fetchMock, "/api/catalog/events").at(-1)?.[0]));
      expect(last.searchParams.get("type")).toBe("FESTIVAL");
      expect(last.searchParams.get("offset")).toBe("0");
    });
    expect(within(categories).getByRole("button", { name: "Festivales" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByLabelText("Tipo")).toHaveValue("FESTIVAL");
  });

  it("pages through the results", async () => {
    // Req catalog/event-browsing: The public catalog is paginated.
    const fetchMock = stubFetch((url) =>
      json(page([publicEvent()], 8, Number(url.searchParams.get("offset") ?? 0), 6)),
    );
    const user = userEvent.setup();

    await renderApp("/events", new FakeAuthClient());
    await screen.findByText("Mostrando 1–6 de 8");

    await user.click(screen.getByRole("button", { name: "Siguiente" }));

    await waitFor(() => {
      const last = new URL(String(callsTo(fetchMock, "/api/catalog/events").at(-1)?.[0]));
      expect(last.searchParams.get("offset")).toBe("6");
      expect(last.searchParams.get("limit")).toBe("6");
    });
    expect(await screen.findByText("Mostrando 7–8 de 8")).toBeInTheDocument();
  });

  it("asks the public catalog without a token, also for a signed-in user", async () => {
    // EC-02: the public paths need no token, so the browser sends no preflight.
    const fetchMock = stubFetch(() => json(page([], 0)));

    await renderApp("/events", new FakeAuthClient(CLIENT_SESSION));
    await screen.findByText("No hay eventos publicados con estos filtros.");

    for (const [, init] of callsTo(fetchMock, "/api/catalog/events")) {
      expect(new Headers(init?.headers).has("Authorization")).toBe(false);
    }
  });
});

describe("event detail /events/:eventId", () => {
  it("shows both modalities: the seat ids of a numbered zone and the capacity of an unnumbered one", async () => {
    // Req catalog/event-browsing: Anyone sees a published event with its zones (EC-07).
    stubFetch((url) => (url.pathname === `/api/catalog/events/${EVENT_ID}` ? json(publicEventDetail()) : json({}, 404)));

    await renderApp(`/events/${EVENT_ID}`, new FakeAuthClient());

    expect(await screen.findByRole("heading", { level: 1, name: "Noche de Tango en el Puerto" })).toBeInTheDocument();
    const platea = screen.getByRole("region", { name: "Platea" });
    expect(within(platea).getByText("Numerada")).toBeInTheDocument();
    expect(within(platea).getByText("PLATEA-1")).toBeInTheDocument();
    expect(within(platea).getByText("PLATEA-3")).toBeInTheDocument();
    const campo = screen.getByRole("region", { name: "Campo" });
    expect(within(campo).getByText("No numerada")).toBeInTheDocument();
    expect(within(campo).getByText(/400 personas/)).toBeInTheDocument();
    expect(screen.getByText("Lucía Ríos")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Elegir asientos" })).toHaveAttribute(
      "href",
      `/events/${EVENT_ID}/buy`,
    );
  });

  it("says when the event does not exist or is not published", async () => {
    // Req catalog/event-browsing: A draft or unknown event is not found (404).
    stubFetch(() => json({ detail: "Not found" }, 404));

    await renderApp(`/events/${EVENT_ID}`, new FakeAuthClient());

    expect(await screen.findByRole("heading", { name: "Evento no encontrado" })).toBeInTheDocument();
  });
});

describe("My events /manage/events", () => {
  it("is hidden from a CLIENT, in the header and on the page", async () => {
    // Req catalog/event-management: Only EVENT_OWNER and ADMIN manage events.
    const fetchMock = stubFetch(() => json(page([], 0)));

    await renderApp("/manage/events", new FakeAuthClient(CLIENT_SESSION));

    expect(await screen.findByRole("heading", { name: "Acceso denegado" })).toBeInTheDocument();
    expect(within(screen.getByRole("navigation", { name: "Principal" })).queryByText("Mis eventos")).toBeNull();
    expect(callsTo(fetchMock, "/api/catalog/manage/events")).toHaveLength(0);
  });

  it("lists the owner's events in both states with the token", async () => {
    // Req catalog/event-management: The owner lists their events in both states.
    const fetchMock = stubFetch(() =>
      json(page([managedEvent(), managedEvent({ id: "e-2", title: "Coro de Fin de Año", status: "PUBLISHED" })], 2)),
    );

    await renderApp("/manage/events", new FakeAuthClient(OWNER_SESSION));

    const draft = (await screen.findByText("Noche de Tango en el Puerto")).closest("li") as HTMLElement;
    expect(within(draft).getByText("Borrador")).toBeInTheDocument();
    expect(within(draft).getByRole("link", { name: "Editar" })).toHaveAttribute("href", `/manage/events/${EVENT_ID}`);
    const published = screen.getByText("Coro de Fin de Año").closest("li") as HTMLElement;
    expect(within(published).getByText("Publicado")).toBeInTheDocument();
    expect(within(published).getByRole("link", { name: "Ver en el catálogo" })).toBeInTheDocument();
    const [, init] = callsTo(fetchMock, "/api/catalog/manage/events")[0] ?? [];
    expect(new Headers(init?.headers).get("Authorization")).toBe(`Bearer ${OWNER_SESSION.accessToken}`);
  });
});

describe("event form /manage/events/new and /manage/events/:eventId", () => {
  it("validates the form before sending anything", async () => {
    // Req catalog/event-management: An event needs a title, organizer, start and venue.
    const fetchMock = stubFetch(() => json({}, 500));
    const user = userEvent.setup();

    await renderApp("/manage/events/new", new FakeAuthClient(OWNER_SESSION));
    await user.click(await screen.findByRole("button", { name: "Guardar borrador" }));

    expect(await screen.findByText("El título es obligatorio.")).toBeInTheDocument();
    expect(screen.getByText("La sede necesita nombre y ciudad.")).toBeInTheDocument();
    expect(callsTo(fetchMock, "/api/catalog/manage/events")).toHaveLength(0);
  });

  it("creates the draft with an Idempotency-Key and opens it", async () => {
    // Req catalog/event-management: An owner creates a draft; a retry with the same key creates nothing new.
    const fetchMock = stubFetch((url, init) =>
      url.pathname === "/api/catalog/manage/events" && init?.method === "POST"
        ? json(managedEvent({ version: 1 }), 201)
        : json(managedEvent({ version: 1 })),
    );
    const user = userEvent.setup();

    await renderApp("/manage/events/new", new FakeAuthClient(OWNER_SESSION));
    await user.type(await screen.findByLabelText("Título"), "Noche de Tango en el Puerto");
    await user.type(screen.getByLabelText("Organiza"), "Orquesta Típica Malvón");
    fireEvent.change(screen.getByLabelText("Fecha y hora de inicio"), { target: { value: "2027-01-09T20:00" } });
    await user.type(screen.getByLabelText("Nombre de la sede"), "Teatro del Lago");
    await user.type(screen.getByLabelText("Ciudad"), "Rosario");
    await user.click(screen.getByRole("button", { name: "Agregar zona" }));
    await user.type(screen.getByLabelText("Código de la zona 1"), "PLATEA");
    await user.type(screen.getByLabelText("Nombre de la zona 1"), "Platea");
    await user.type(screen.getByLabelText("Asientos de la zona 1"), "3");
    await user.click(screen.getByRole("button", { name: "Guardar borrador" }));

    await waitFor(() => {
      expect(callsTo(fetchMock, "/api/catalog/manage/events").some(([, i]) => i?.method === "POST")).toBe(true);
    });
    const [, init] = callsTo(fetchMock, "/api/catalog/manage/events").find(([, i]) => i?.method === "POST") ?? [];
    const headers = new Headers(init?.headers);
    expect(headers.get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    const body = JSON.parse(String(init?.body));
    expect(body).toMatchObject({
      title: "Noche de Tango en el Puerto",
      type: "CONCERT",
      venue: { name: "Teatro del Lago", city: "Rosario" },
      zones: [{ code: "PLATEA", name: "Platea", modality: "NUMBERED", seat_count: 3, capacity: null }],
    });
    expect(body.starts_at).toBe("2027-01-09T20:00:00-03:00");
    expect(await screen.findByRole("heading", { name: "Editar borrador" })).toBeInTheDocument();
  });

  it("shows the 409 message when the draft changed since it was read", async () => {
    // Req catalog/event-management: A replacement with a stale version is rejected (409).
    stubFetch((url, init) =>
      init?.method === "PUT" && url.pathname === `/api/catalog/manage/events/${EVENT_ID}`
        ? json({ detail: "stale" }, 409)
        : json(managedEvent()),
    );
    const user = userEvent.setup();

    await renderApp(`/manage/events/${EVENT_ID}`, new FakeAuthClient(OWNER_SESSION));
    await user.click(await screen.findByRole("button", { name: "Guardar borrador" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/cambió desde que lo abriste/i);
  });

  it("shows why the draft cannot be published", async () => {
    // Req catalog/event-management: Publishing needs a zone and a future start (422).
    stubFetch((url) =>
      url.pathname.endsWith("/publish") ? json({ detail: "no zones" }, 422) : json(managedEvent()),
    );
    const user = userEvent.setup();

    await renderApp(`/manage/events/${EVENT_ID}`, new FakeAuthClient(OWNER_SESSION));
    await user.click(await screen.findByRole("button", { name: "Publicar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/al menos una zona y una fecha futura/i);
  });

  it("publishes a complete draft and shows it as published", async () => {
    // Req catalog/event-management: An owner publishes a complete draft.
    stubFetch((url) =>
      url.pathname.endsWith("/publish") ? json(managedEvent({ status: "PUBLISHED" })) : json(managedEvent()),
    );
    const user = userEvent.setup();

    await renderApp(`/manage/events/${EVENT_ID}`, new FakeAuthClient(OWNER_SESSION));
    await user.click(await screen.findByRole("button", { name: "Publicar" }));

    expect(await screen.findByText("Publicado")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver en el catálogo" })).toHaveAttribute("href", `/events/${EVENT_ID}`);
  });
});
