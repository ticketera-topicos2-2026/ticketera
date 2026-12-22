import { Ticket } from "lucide-react";
import { Link } from "react-router";

import { useApiFetch, useAuth } from "@/auth/AuthProvider";
import { publicFetch, readJson } from "@/api/http";
import type { OrderSummary, Page, PublicEvent } from "@/api/types";
import { useResource } from "@/api/useResource";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ORDER_STATUS_LABELS, formatArs } from "@/lib/format";

/** The title of an event from the public catalog; the order only carries its id. */
export function EventTitle({ eventId }: { eventId: string }) {
  const { apiBaseUrl } = useAuth();
  const event = useResource(`title:${eventId}`, (signal) =>
    publicFetch(apiBaseUrl, `/api/catalog/events/${encodeURIComponent(eventId)}`, { signal }).then((response) =>
      readJson<PublicEvent>(response),
    ),
  );
  return <>{event.data?.title ?? "Evento"}</>;
}

/** "My purchases" /orders: the CLIENT's own orders, newest first (Req: A CLIENT lists their own orders). */
export function OrdersPage() {
  const apiFetch = useApiFetch();
  const path = "/api/sales/orders?limit=50&offset=0";
  const orders = useResource(path, (signal) =>
    apiFetch(path, { signal }).then((response) => readJson<Page<OrderSummary>>(response)),
  );

  return (
    <section className="py-8">
      <h1 className="font-heading text-3xl font-extrabold tracking-tight">Mis compras</h1>
      <p className="mt-1 text-muted-foreground">Tu historial de entradas.</p>
      {orders.error ? (
        <Alert variant="destructive" className="mt-6">
          No pudimos cargar tus compras. Probá de nuevo en unos minutos.
        </Alert>
      ) : null}
      {!orders.data && orders.loading ? (
        <p role="status" className="py-12 text-center text-muted-foreground">
          Cargando…
        </p>
      ) : null}
      {orders.data && orders.data.items.length === 0 ? (
        <p className="py-12 text-center text-muted-foreground">
          Todavía no compraste entradas.{" "}
          <Link to="/events" className="text-primary underline">
            Ver los eventos
          </Link>
        </p>
      ) : null}
      <ul className="mt-6 flex flex-col gap-3">
        {orders.data?.items.map((order) => (
          <li
            key={order.order_id}
            className="lift flex flex-wrap items-center justify-between gap-3 rounded-card border border-white bg-card p-4 shadow-card"
          >
            <span className="flex items-center gap-3">
              <span className="bg-brand grid size-11 shrink-0 place-items-center rounded-xl text-white">
                <Ticket className="size-5" aria-hidden="true" />
              </span>
              <span className="font-heading font-bold">
                <EventTitle eventId={order.event_id} />
              </span>
            </span>
            <div className="flex items-center gap-3">
              <span className="font-semibold">{formatArs(order.total_amount_centavos)}</span>
              <Badge variant={order.status === "CONFIRMED" ? "success" : "muted"}>
                {ORDER_STATUS_LABELS[order.status] ?? order.status}
              </Badge>
              <Button asChild variant="outline" size="sm">
                <Link to={`/orders/${encodeURIComponent(order.order_id)}`}>Ver entradas</Link>
              </Button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
