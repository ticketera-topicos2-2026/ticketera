import { CircleCheck } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { Link, useParams } from "react-router";

import { useApiFetch } from "@/auth/AuthProvider";
import { readJson, statusOf } from "@/api/http";
import type { Order } from "@/api/types";
import { useResource } from "@/api/useResource";
import { Alert } from "@/components/ui/alert";
import Logo from "@/components/Logo";
import { ORDER_STATUS_LABELS, formatArs, plural } from "@/lib/format";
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
        <h1 className="font-heading text-3xl font-extrabold tracking-tight">
          {confirmed ? "Compra confirmada" : `Orden ${ORDER_STATUS_LABELS[data.status] ?? data.status}`}
        </h1>
      </div>
      <p className="mt-2 text-muted-foreground">
        <EventTitle eventId={data.event_id} /> · {plural(data.tickets.length, "entrada", "entradas")}
      </p>

      <ul className="mt-8 flex flex-col gap-5">
        {data.tickets.map((ticket) => (
          <li
            key={ticket.ticket_id}
            className="animate-rise relative grid overflow-hidden rounded-card bg-card shadow-card sm:grid-cols-[1fr_auto]"
          >
            {/* The side notches of a printed ticket. */}
            <span className="absolute -left-3 top-1/2 z-10 size-6 -translate-y-1/2 rounded-full bg-background" aria-hidden="true" />
            <span className="absolute -right-3 top-1/2 z-10 size-6 -translate-y-1/2 rounded-full bg-background" aria-hidden="true" />
            <div className="bg-brand flex flex-col justify-between gap-6 p-6 text-white">
              <div className="flex items-center gap-2">
                <span className="grid size-8 place-items-center rounded-lg bg-white">
                  <Logo size={22} />
                </span>
                <span className="font-heading font-extrabold">GoPass</span>
                <span className="ml-auto rounded-full bg-white/20 px-2.5 py-0.5 text-xs font-semibold">Entrada</span>
              </div>
              <div>
                <p className="text-xs uppercase tracking-widest opacity-75">Asiento</p>
                <p className="font-heading text-3xl font-extrabold">{ticket.seat_id}</p>
              </div>
            </div>
            <div className="flex items-center gap-4 border-t-2 border-dashed border-border p-6 sm:flex-col sm:border-l-2 sm:border-t-0">
              <QRCodeSVG
                value={ticket.code}
                size={112}
                fgColor="#111827"
                role="img"
                aria-label={`Código QR de la entrada ${ticket.code}`}
              />
              <span className="rounded-full bg-muted px-3 py-1 font-mono text-sm font-semibold">{ticket.code}</span>
            </div>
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
