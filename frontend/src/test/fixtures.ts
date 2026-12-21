/** Sample answers of the gateway for the screen tests; the data is made up. */

export const EVENT_ID = "0b6f3c1e-1111-4a5b-8c9d-000000000001";
export const OTHER_EVENT_ID = "0b6f3c1e-2222-4a5b-8c9d-000000000002";

export function publicEvent(overrides: Record<string, unknown> = {}) {
  return {
    id: EVENT_ID,
    title: "Noche de Tango en el Puerto",
    description: "Tango de orquesta a orillas del río.",
    type: "CONCERT",
    organizer_name: "Orquesta Típica Malvón",
    participants: [{ name: "Lucía Ríos" }],
    starts_at: "2027-01-09T23:00:00Z",
    venue: { name: "Teatro del Lago", city: "Rosario", address: null },
    zones: [
      { code: "PLATEA", name: "Platea", modality: "NUMBERED", seat_count: 3, capacity: null },
      { code: "CAMPO", name: "Campo", modality: "UNNUMBERED", seat_count: null, capacity: 400 },
    ],
    published_at: "2026-12-01T12:00:00Z",
    ...overrides,
  };
}

export function publicEventDetail(overrides: Record<string, unknown> = {}) {
  return publicEvent({
    zones: [
      {
        code: "PLATEA",
        name: "Platea",
        modality: "NUMBERED",
        seat_count: 3,
        capacity: null,
        seat_ids: ["PLATEA-1", "PLATEA-2", "PLATEA-3"],
      },
      { code: "CAMPO", name: "Campo", modality: "UNNUMBERED", seat_count: null, capacity: 400, seat_ids: [] },
    ],
    ...overrides,
  });
}

export function managedEvent(overrides: Record<string, unknown> = {}) {
  return {
    ...publicEventDetail(),
    owner_id: "owner-1",
    status: "DRAFT",
    version: 3,
    created_at: "2026-12-01T10:00:00Z",
    published_at: null,
    ...overrides,
  };
}

export function page<T>(items: T[], total = items.length, offset = 0, limit = 6) {
  return { items, total, offset, limit };
}

export const SEATS = [
  { seat_id: "PLATEA-1", category: "PLATEA", price_centavos: 1500000, status: "AVAILABLE" },
  { seat_id: "PLATEA-2", category: "PLATEA", price_centavos: 1500000, status: "AVAILABLE" },
  { seat_id: "PULLMAN-1", category: "PULLMAN", price_centavos: 900000, status: "AVAILABLE" },
];

/** The order as the sales API answers it (OrderResponse): it carries no creation date. */
export const ORDER = {
  order_id: "order-1",
  event_id: EVENT_ID,
  customer_id: "client-1",
  total_amount_centavos: 3000000,
  currency: "ARS",
  status: "CONFIRMED",
  tickets: [
    { ticket_id: "t-1", seat_id: "PLATEA-1", code: "TKT-AAA111" },
    { ticket_id: "t-2", seat_id: "PLATEA-2", code: "TKT-BBB222" },
  ],
};

export const RECOMMENDATIONS = {
  basis: "HISTORY_AND_PREFERENCES",
  items: [
    {
      event_id: EVENT_ID,
      title: "Noche de Tango en el Puerto",
      type: "CONCERT",
      starts_at: "2027-01-09T23:00:00Z",
      venue: { name: "Teatro del Lago", city: "Rosario" },
      explanation: "Te gustan los conciertos de música en vivo.",
    },
    {
      event_id: OTHER_EVENT_ID,
      title: "Festival Río Abierto",
      type: "FESTIVAL",
      starts_at: "2027-02-01T19:00:00Z",
      venue: { name: "Predio Costanera", city: "Santa Fe" },
      explanation: null,
    },
  ],
};
