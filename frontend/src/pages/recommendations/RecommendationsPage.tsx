import { CalendarDays, MapPin, Sparkles } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link } from "react-router";

import { useApiFetch } from "@/auth/AuthProvider";
import { readJson, statusOf } from "@/api/http";
import type { RecommendationBasis, Recommendations } from "@/api/types";
import { useResource } from "@/api/useResource";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { eventImage } from "@/lib/eventImages";
import { EVENT_TYPE_LABELS, formatDate } from "@/lib/format";

const MAX_PREFERENCE = 200;

const BASIS_LABELS: Record<RecommendationBasis, string> = {
  HISTORY: "Elegidos según tus compras.",
  PREFERENCES: "Elegidos según lo que te gusta.",
  HISTORY_AND_PREFERENCES: "Elegidos según tus compras y lo que te gusta.",
  UPCOMING: "Los próximos eventos: cuando compres o nos cuentes qué te gusta, te recomendamos mejor.",
};

function recommendationProblem(error: unknown): string {
  switch (statusOf(error)) {
    case 503:
      return "Ahora no podemos recomendarte eventos. Probá de nuevo en unos minutos.";
    case 422:
      return `El texto puede tener hasta ${MAX_PREFERENCE} caracteres.`;
    default:
      return "No pudimos cargar tus recomendaciones. Probá de nuevo en unos minutos.";
  }
}

/** "For you" /recommendations: up to 5 upcoming events with why they fit (spec recommendation). */
export function RecommendationsPage() {
  const apiFetch = useApiFetch();
  const [draft, setDraft] = useState("");
  const [preference, setPreference] = useState("");
  const path = preference
    ? `/api/recommendation/recommendations?${new URLSearchParams({ preference_text: preference }).toString()}`
    : "/api/recommendation/recommendations";
  const recommendations = useResource(path, (signal) =>
    apiFetch(path, { signal }).then((response) => readJson<Recommendations>(response)),
  );

  const ask = (submitted: FormEvent) => {
    submitted.preventDefault();
    setPreference(draft.trim());
  };
  const data = recommendations.error ? undefined : recommendations.data;

  return (
    <section className="py-8">
      <h1 className="flex items-center gap-2 font-heading text-3xl font-extrabold">
        <Sparkles className="size-7 text-secondary" aria-hidden="true" />
        Para vos
      </h1>

      <form onSubmit={ask} className="mt-6 flex flex-wrap items-end gap-3 rounded-card bg-card p-4 shadow-card">
        <div className="flex min-w-64 flex-1 flex-col gap-1.5">
          <Label htmlFor="preference">¿Qué te gusta?</Label>
          <Input
            id="preference"
            maxLength={MAX_PREFERENCE}
            placeholder="Por ejemplo: rock nacional, teatro para chicos, festivales al aire libre"
            value={draft}
            onChange={(changed) => setDraft(changed.target.value)}
          />
        </div>
        <Button type="submit">Recomendar</Button>
      </form>

      {recommendations.error ? (
        <Alert variant="destructive" className="mt-6">
          {recommendationProblem(recommendations.error)}
        </Alert>
      ) : null}
      {!data && recommendations.loading ? (
        <p role="status" className="py-12 text-center text-muted-foreground">
          Buscando eventos para vos…
        </p>
      ) : null}

      {data ? (
        <>
          <p className="mt-6 text-sm text-muted-foreground">{BASIS_LABELS[data.basis]}</p>
          {data.items.length === 0 ? (
            <p className="py-12 text-center text-muted-foreground">No hay eventos próximos para recomendarte.</p>
          ) : (
            <div className="mt-3 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {data.items.map((item) => (
                <article
                  key={item.event_id}
                  className="flex flex-col gap-2 overflow-hidden rounded-card border border-border bg-card p-4 shadow-card"
                >
                  <img
                    src={eventImage(item.type, item.event_id)}
                    alt=""
                    loading="lazy"
                    className="-mx-4 -mt-4 mb-1 aspect-video w-[calc(100%+2rem)] max-w-none object-cover"
                  />
                  <Badge className="self-start">{EVENT_TYPE_LABELS[item.type]}</Badge>
                  <h2 className="font-heading text-lg font-bold leading-tight">{item.title}</h2>
                  <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
                    <CalendarDays className="size-4" aria-hidden="true" />
                    {formatDate(item.starts_at)}
                  </p>
                  <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
                    <MapPin className="size-4" aria-hidden="true" />
                    {item.venue.name} · {item.venue.city}
                  </p>
                  {item.explanation ? (
                    <p className="rounded-md bg-accent p-2 text-sm text-accent-foreground">{item.explanation}</p>
                  ) : null}
                  <Button asChild variant="outline" size="sm" className="mt-auto self-start">
                    <Link to={`/events/${item.event_id}`}>Ver evento</Link>
                  </Button>
                </article>
              ))}
            </div>
          )}
        </>
      ) : null}
    </section>
  );
}
