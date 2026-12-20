/** The shapes the screens read from the gateway (openapi.yaml of catalog, sales and recommendation). */

export const EVENT_TYPES = ["CONCERT", "THEATER", "SPORTS", "CONFERENCE", "FESTIVAL", "OTHER"] as const;
export type EventType = (typeof EVENT_TYPES)[number];
export type ZoneModality = "NUMBERED" | "UNNUMBERED";

export interface Venue {
  name: string;
  city: string;
  address?: string | null;
}

export interface Zone {
  code: string;
  name: string;
  modality: ZoneModality;
  seat_count: number | null;
  capacity: number | null;
  seat_ids?: string[];
}

export interface PublicEvent {
  id: string;
  title: string;
  description: string;
  type: EventType;
  organizer_name: string;
  participants: { name: string }[];
  starts_at: string;
  venue: Venue;
  zones: Zone[];
  published_at: string | null;
}

export interface ManagedEvent extends PublicEvent {
  owner_id: string;
  status: "DRAFT" | "PUBLISHED";
  version: number;
  created_at: string;
}

export interface Page<T> {
  items: T[];
  limit: number;
  offset: number;
  total: number;
}

export interface EventInput {
  title: string;
  description: string;
  type: EventType;
  organizer_name: string;
  participants: { name: string }[];
  starts_at: string;
  venue: Venue;
  zones: Zone[];
}

export interface Seat {
  seat_id: string;
  category: string;
  price_centavos: number;
  status: "AVAILABLE" | "SOLD";
}

export interface Order {
  order_id: string;
  event_id: string;
  customer_id: string;
  total_amount_centavos: number;
  currency: string;
  status: string;
  tickets: { ticket_id: string; seat_id: string; code: string }[];
  created_at: string;
}

export interface OrderSummary {
  order_id: string;
  event_id: string;
  status: string;
  total_amount_centavos: number;
  currency: string;
}

export type RecommendationBasis = "HISTORY" | "PREFERENCES" | "HISTORY_AND_PREFERENCES" | "UPCOMING";

export interface Recommendations {
  basis: RecommendationBasis;
  items: {
    event_id: string;
    title: string;
    type: EventType;
    starts_at: string;
    venue: { name: string; city: string };
    explanation: string | null;
  }[];
}
