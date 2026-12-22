/**
 * Purchase screens (change e1-idempotent-purchase, task 6.2; specs sales/ticket-purchase and sales/idempotency;
 * mockups docs/mockups/sales): seat selection, cart summary in ARS, idempotent purchase, the order and the
 * CLIENT's order history.
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CLIENT_SESSION, FakeAuthClient, OWNER_SESSION } from "@/test/fakeAuthClient";
import { EVENT_ID, ORDER, SEATS, publicEventDetail } from "@/test/fixtures";
import { apiCalls, json, renderApp, stubFetch } from "@/test/renderApp";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function purchases(fetchMock: ReturnType<typeof stubFetch>) {
  return apiCalls(fetchMock).filter(
    ([input, init]) =>
      new URL(String(input)).pathname === `/api/sales/events/${EVENT_ID}/orders` && init?.method === "POST",
  );
}

function gateway(onPurchase: () => Response | Promise<Response>) {
  return stubFetch((url, init) => {
    if (url.pathname === `/api/catalog/events/${EVENT_ID}`) return json(publicEventDetail());
    if (url.pathname === `/api/sales/events/${EVENT_ID}/seats`) return json(SEATS);
    if (url.pathname === `/api/sales/events/${EVENT_ID}/orders` && init?.method === "POST") return onPurchase();
    if (url.pathname === "/api/sales/orders/order-1") return json(ORDER);
    return json({}, 404);
  });
}

describe("seat selection /events/:eventId/buy", () => {
  it("shows the available seats by category and adds the selected ones in ARS", async () => {
    // Req sales/ticket-purchase: A CLIENT sees the available seats and their prices.
    gateway(() => json(ORDER, 201));
    const user = userEvent.setup();

    await renderApp(`/events/${EVENT_ID}/buy`, new FakeAuthClient(CLIENT_SESSION));

    const platea = await screen.findByRole("group", { name: /PLATEA/ });
    await user.click(within(platea).getByRole("button", { name: /PLATEA-1/ }));
    await user.click(within(platea).getByRole("button", { name: /PLATEA-2/ }));

    const summary = screen.getByRole("complementary", { name: "Tu compra" });
    expect(within(summary).getByText("PLATEA-1")).toBeInTheDocument();
    expect(within(summary).getByText(/30\.000,00/)).toBeInTheDocument();
    expect(within(platea).getByRole("button", { name: /PLATEA-1/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("buys with an Idempotency-Key and shows the confirmed order with its tickets", async () => {
    // Req sales/ticket-purchase: A CLIENT buys available seats and gets one ticket per seat.
    const fetchMock = gateway(() => json(ORDER, 201));
    const user = userEvent.setup();

    await renderApp(`/events/${EVENT_ID}/buy`, new FakeAuthClient(CLIENT_SESSION));
    const platea = await screen.findByRole("group", { name: /PLATEA/ });
    await user.click(within(platea).getByRole("button", { name: /PLATEA-1/ }));
    await user.click(within(platea).getByRole("button", { name: /PLATEA-2/ }));
    await user.click(screen.getByRole("button", { name: "Comprar" }));

    expect(await screen.findByRole("heading", { name: "Compra confirmada" })).toBeInTheDocument();
    expect(screen.getByText("TKT-AAA111")).toBeInTheDocument();
    expect(screen.getByText("TKT-BBB222")).toBeInTheDocument();
    // GoPass identity (D-38): each digital ticket carries a QR with its code.
    expect(screen.getByRole("img", { name: "Código QR de la entrada TKT-AAA111" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Código QR de la entrada TKT-BBB222" })).toBeInTheDocument();
    const [, init] = purchases(fetchMock)[0] ?? [];
    expect(new Headers(init?.headers).get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    expect(JSON.parse(String(init?.body))).toEqual({ seat_ids: ["PLATEA-1", "PLATEA-2"] });
  });

  it("retries a failed purchase with the same key, so it is never charged twice", async () => {
    // Req sales/idempotency: A retry with the same key returns the same order.
    let attempt = 0;
    const fetchMock = gateway(() => {
      attempt += 1;
      return attempt === 1 ? Promise.reject(new TypeError("Failed to fetch")) : json(ORDER, 201);
    });
    const user = userEvent.setup();

    await renderApp(`/events/${EVENT_ID}/buy`, new FakeAuthClient(CLIENT_SESSION));
    const platea = await screen.findByRole("group", { name: /PLATEA/ });
    await user.click(within(platea).getByRole("button", { name: /PLATEA-1/ }));
    await user.click(screen.getByRole("button", { name: "Comprar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/no se pudo completar/i);

    await user.click(screen.getByRole("button", { name: "Comprar" }));
    await screen.findByRole("heading", { name: "Compra confirmada" });

    const keys = purchases(fetchMock).map(([, init]) => new Headers(init?.headers).get("Idempotency-Key"));
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
  });

  it("says which seats were taken and reloads the map on a 409", async () => {
    // Req sales/ticket-purchase: A seat already sold cannot be bought (409).
    const fetchMock = gateway(() => json({ detail: "sold" }, 409));
    const user = userEvent.setup();

    await renderApp(`/events/${EVENT_ID}/buy`, new FakeAuthClient(CLIENT_SESSION));
    const platea = await screen.findByRole("group", { name: /PLATEA/ });
    await user.click(within(platea).getByRole("button", { name: /PLATEA-1/ }));
    await user.click(screen.getByRole("button", { name: "Comprar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/ya se vendió/i);
    await waitFor(() => {
      const seatCalls = apiCalls(fetchMock).filter(
        ([input]) => new URL(String(input)).pathname === `/api/sales/events/${EVENT_ID}/seats`,
      );
      expect(seatCalls.length).toBeGreaterThanOrEqual(2);
    });
  });

  it("is only for a CLIENT", async () => {
    // Req sales/ticket-purchase: Only a CLIENT buys (403 otherwise).
    gateway(() => json(ORDER, 201));

    await renderApp(`/events/${EVENT_ID}/buy`, new FakeAuthClient(OWNER_SESSION));

    expect(await screen.findByRole("heading", { name: "Acceso denegado" })).toBeInTheDocument();
  });
});

describe("orders", () => {
  it("lists the CLIENT's orders and opens one", async () => {
    // Req sales/order-history: A CLIENT lists their own orders, newest first.
    stubFetch((url) => {
      if (url.pathname === "/api/sales/orders") {
        return json({
          items: [
            {
              order_id: "order-1",
              event_id: EVENT_ID,
              status: "CONFIRMED",
              total_amount_centavos: 3000000,
              currency: "ARS",
            },
          ],
          limit: 20,
          offset: 0,
          total: 1,
        });
      }
      if (url.pathname === `/api/catalog/events/${EVENT_ID}`) return json(publicEventDetail());
      if (url.pathname === "/api/sales/orders/order-1") return json(ORDER);
      return json({}, 404);
    });
    const user = userEvent.setup();

    await renderApp("/orders", new FakeAuthClient(CLIENT_SESSION));

    const row = (await screen.findByText("Noche de Tango en el Puerto")).closest("li") as HTMLElement;
    expect(within(row).getByText(/30\.000,00/)).toBeInTheDocument();
    expect(within(row).getByText("Confirmada")).toBeInTheDocument();
    await user.click(within(row).getByRole("link", { name: "Ver entradas" }));

    expect(await screen.findByText("TKT-AAA111")).toBeInTheDocument();
  });

  it("says when an order is not found", async () => {
    // Req sales/ticket-purchase: Another customer's order is not found (404).
    stubFetch(() => json({ detail: "not found" }, 404));

    await renderApp("/orders/order-9", new FakeAuthClient(CLIENT_SESSION));

    expect(await screen.findByRole("heading", { name: "Orden no encontrada" })).toBeInTheDocument();
  });
});
