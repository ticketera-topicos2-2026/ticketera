import { CircleCheck, Ticket } from "lucide-react";
import { Link, useParams } from "react-router";

import { useApiFetch } from "@/auth/AuthProvider";
import { readJson, statusOf } from "@/api/http";
import type { Order } from "@/api/types";
import { useResource } from "@/api/useResource";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { ORDER_STATUS_LABELS, formatArs, formatDate } from "@/lib/format";
import { EventTitle } from "@/pages/sales/OrdersPage";

/** An order with its tickets /orders/:orderId (mockup sales/purchase_screens, confirmed order). */
export function OrderPage() {
  const { orderId = "" } = useParams();
  const apiFetch = useApiFetch();
  const path = `/api/sales/orders/${encodeURIComponent(orderId)}`;
  const order = useResource(path, (signal) => apiFetch(path, { signal }).then((response) => readJson<Order>(response)));

  if (order.error) {
    return statusOf(order.error) === 404 ? (
      <section className="py-16 text-center">
        <h1 className="font-heading text-3xl font-bold">Orden no encontrada</h1>
        <Link className="mt-4 inline-block text-primary underline" to="/orders">
          Ver mis compras
        </Link>
      </section>
    ) : (
      <Alert variant="destructive" className="my-8">
        No pudimos cargar la orden. Probá de nuevo en unos minutos.
      </Alert>
    );
  }
  const data = order.data;
  if (!data || order.loading) {
    return (
      <p role="status" className="py-16 text-center text-muted-foreground">
        Cargando orden…
      </p>
    );
  }
  const confirmed = data.status === "CONFIRMED";

  return (
    <section className="mx-auto max-w-2xl py-8">
      <div className="flex items-center gap-3">
        {confirmed ? <CircleCheck className="size-8 text-green-600" aria-hidden="true" /> : null}
        <h1 className="font-heading text-3xl font-extrabold">
          {confirmed ? "Compra confirmada" : `Orden ${ORDER_STATUS_LABELS[data.status] ?? data.status}`}
        </h1>
      </div>
      <p className="mt-2 text-muted-foreground">
        <EventTitle eventId={data.event_id} /> · {formatDate(data.created_at)}
      </p>

      <ul className="mt-6 flex flex-col gap-3">
        {data.tickets.map((ticket) => (
          <li key={ticket.ticket_id} className="flex items-center justify-between gap-3 rounded-card bg-card p-4 shadow-card">
            <span className="flex items-center gap-2">
              <Ticket className="size-5 text-primary" aria-hidden="true" />
              <span>
                Asiento <span className="font-mono">{ticket.seat_id}</span>
              </span>
            </span>
            <Badge variant="outline" className="font-mono text-sm">
              {ticket.code}
            </Badge>
          </li>
        ))}
      </ul>

      <p className="mt-6 flex justify-between border-t border-border pt-4 text-lg font-semibold">
        <span>Total pagado</span>
        <span>{formatArs(data.total_amount_centavos)}</span>
      </p>
      <p className="mt-1 text-sm text-muted-foreground">Orden {data.order_id}</p>
      <Link to="/orders" className="mt-6 inline-block text-primary underline">
        Ver mis compras
      </Link>
    </section>
  );
}
