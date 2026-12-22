import { ShoppingCart } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { useApiFetch, useAuth } from "@/auth/AuthProvider";
import { newIdempotencyKey, publicFetch, readJson, statusOf } from "@/api/http";
import type { Order, PublicEvent, Seat } from "@/api/types";
import { useResource } from "@/api/useResource";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { formatArs, formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

function purchaseProblem(error: unknown): string {
  switch (statusOf(error)) {
    case 409:
      return "Alguno de los asientos que elegiste ya se vendió. Actualizamos el mapa: elegí otros.";
    case 422:
      return "Los asientos elegidos no coinciden con los del evento. Actualizá la página y volvé a elegir.";
    case 403:
      return "Solo una cuenta CLIENT puede comprar entradas.";
    case null:
      return "No se pudo completar la compra. Revisá tu conexión y tocá Comprar otra vez: no se te va a cobrar dos veces.";
    default:
      return "No se pudo completar la compra. Probá de nuevo en unos minutos: no se te va a cobrar dos veces.";
  }
}

/** The seats grouped by category, in the order they arrive. */
function byCategory(seats: Seat[]): [string, Seat[]][] {
  const groups = new Map<string, Seat[]>();
  for (const seat of seats) {
    groups.set(seat.category, [...(groups.get(seat.category) ?? []), seat]);
  }
  return [...groups.entries()];
}

/**
 * Seat selection and purchase /events/:eventId/buy (mockup sales/purchase_screens). One Idempotency-Key per purchase
 * attempt: it changes when the selection changes and stays the same on a retry, so a lost answer is never charged
 * twice (Req: A retry with the same key returns the same order).
 */
export function BuyPage() {
  const { eventId = "" } = useParams();
  const { apiBaseUrl } = useAuth();
  const apiFetch = useApiFetch();
  const navigate = useNavigate();
  const [selected, setSelected] = useState<string[]>([]);
  const [attemptKey, setAttemptKey] = useState(newIdempotencyKey);
  const [problem, setProblem] = useState<string | null>(null);
  const [buying, setBuying] = useState(false);

  const id = encodeURIComponent(eventId);
  const event = useResource(`event:${eventId}`, (signal) =>
    publicFetch(apiBaseUrl, `/api/catalog/events/${id}`, { signal }).then((response) =>
      readJson<PublicEvent>(response),
    ),
  );
  const seats = useResource(`seats:${eventId}`, (signal) =>
    apiFetch(`/api/sales/events/${id}/seats`, { signal }).then((response) => readJson<Seat[]>(response)),
  );

  const prices = new Map((seats.data ?? []).map((seat) => [seat.seat_id, seat.price_centavos]));
  const total = selected.reduce((sum, seatId) => sum + (prices.get(seatId) ?? 0), 0);

  const toggle = (seatId: string) => {
    setSelected((current) =>
      current.includes(seatId) ? current.filter((chosen) => chosen !== seatId) : [...current, seatId],
    );
    setAttemptKey(newIdempotencyKey());
    setProblem(null);
  };

  const buy = async () => {
    setBuying(true);
    setProblem(null);
    try {
      const order = await apiFetch(`/api/sales/events/${id}/orders`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": attemptKey },
        body: JSON.stringify({ seat_ids: selected }),
      }).then((response) => readJson<Order>(response));
      navigate(`/orders/${encodeURIComponent(order.order_id)}`);
    } catch (error) {
      setProblem(purchaseProblem(error));
      if (statusOf(error) === 409) {
        setSelected([]);
        setAttemptKey(newIdempotencyKey());
        seats.reload();
      }
    } finally {
      setBuying(false);
    }
  };

  return (
    <section className="py-8">
      <Link to={`/events/${eventId}`} className="text-sm font-medium text-primary hover:underline">
        ← Volver al evento
      </Link>
      <h1 className="mt-2 font-heading text-3xl font-extrabold tracking-tight md:text-4xl">{event.data?.title ?? "Elegí tus asientos"}</h1>
      {event.data ? (
        <p className="mt-1 text-muted-foreground">
          {formatDate(event.data.starts_at)} · {event.data.venue.name} · {event.data.venue.city}
        </p>
      ) : null}

      <div className="mt-6 grid gap-6 lg:grid-cols-[2fr_1fr]">
        <div className="flex flex-col gap-4">
          {seats.error && !seats.data ? (
            <Alert variant="destructive">No pudimos cargar los asientos. Probá de nuevo en unos minutos.</Alert>
          ) : null}
          {!seats.data && seats.loading ? (
            <p role="status" className="py-12 text-center text-muted-foreground">
              Cargando asientos…
            </p>
          ) : null}
          {seats.data && seats.data.length === 0 ? (
            <p className="py-12 text-center text-muted-foreground">Este evento no tiene asientos a la venta.</p>
          ) : null}
          {byCategory(seats.data ?? []).map(([category, group]) => (
            <fieldset key={category} className="rounded-card border border-white bg-card p-5 shadow-card">
              <legend className="float-left rounded-full bg-accent px-3 py-1 font-heading text-sm font-bold text-accent-foreground">
                {category} · {formatArs(group[0]?.price_centavos ?? 0)}
              </legend>
              <div className="clear-both flex flex-wrap gap-2 pt-3">
                {group.map((seat) => {
                  const sold = seat.status === "SOLD";
                  const chosen = selected.includes(seat.seat_id);
                  return (
                    <button
                      key={seat.seat_id}
                      type="button"
                      disabled={sold || buying}
                      aria-pressed={chosen}
                      aria-label={sold ? `${seat.seat_id}, vendido` : seat.seat_id}
                      onClick={() => toggle(seat.seat_id)}
                      className={cn(
                        "min-w-20 rounded-xl border px-2.5 py-2 font-mono text-xs font-semibold transition-all duration-150",
                        sold && "cursor-not-allowed border-border bg-muted text-muted-foreground line-through",
                        !sold && !chosen && "border-primary/30 bg-surface hover:-translate-y-px hover:border-primary hover:text-primary",
                        chosen && "bg-brand border-transparent text-white shadow-[0_6px_16px_-6px_rgb(124_58_237/70%)]",
                      )}
                    >
                      {seat.seat_id}
                    </button>
                  );
                })}
              </div>
            </fieldset>
          ))}
          <div className="flex flex-wrap items-center gap-4 text-sm text-muted-foreground">
            <span className="flex items-center gap-1.5">
              <span className="size-3 rounded border border-primary/40 bg-surface" aria-hidden="true" />
              Disponible
            </span>
            <span className="flex items-center gap-1.5">
              <span className="bg-brand size-3 rounded" aria-hidden="true" />
              Elegido
            </span>
            <span className="flex items-center gap-1.5">
              <span className="size-3 rounded bg-muted" aria-hidden="true" />
              Vendido
            </span>
            <span>Tocá un asiento para sumarlo o quitarlo. Los tachados ya se vendieron.</span>
          </div>
        </div>

        <aside
          aria-label="Tu compra"
          className="flex h-fit flex-col gap-3 overflow-hidden rounded-card border border-white bg-card p-6 shadow-card lg:sticky lg:top-24"
        >
          <div className="bg-brand -mx-6 -mt-6 mb-2 h-1.5" aria-hidden="true" />
          <h2 className="flex items-center gap-2 font-heading text-lg font-bold">
            <ShoppingCart className="size-5 text-primary" aria-hidden="true" />
            Tu compra
          </h2>
          {selected.length === 0 ? (
            <p className="text-sm text-muted-foreground">Todavía no elegiste asientos.</p>
          ) : (
            <ul className="flex flex-col gap-1 text-sm">
              {selected.map((seatId) => (
                <li key={seatId} className="flex justify-between gap-2">
                  <span className="font-mono">{seatId}</span>
                  <span>{formatArs(prices.get(seatId) ?? 0)}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="flex items-baseline justify-between border-t border-dashed border-border pt-3 font-semibold">
            <span>Total</span>
            <strong className="font-heading text-2xl">{formatArs(total)}</strong>
          </p>
          <Button size="lg" disabled={selected.length === 0 || buying} onClick={() => void buy()}>
            {buying ? "Comprando…" : "Comprar"}
          </Button>
          {problem ? <Alert variant="destructive">{problem}</Alert> : null}
        </aside>
      </div>
    </section>
  );
}
