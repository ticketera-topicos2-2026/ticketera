/**
 * Recommendations screen (spec recommendation/event-recommendations, through GET /api/recommendation/recommendations):
 * a CLIENT sees up to 5 events with their explanations, and can add what they like.
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CLIENT_SESSION, FakeAuthClient, OWNER_SESSION } from "@/test/fakeAuthClient";
import { EVENT_ID, RECOMMENDATIONS } from "@/test/fixtures";
import { apiCalls, json, renderApp, stubFetch } from "@/test/renderApp";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function recommendationCalls(fetchMock: ReturnType<typeof stubFetch>) {
  return apiCalls(fetchMock)
    .map(([input]) => new URL(String(input)))
    .filter((url) => url.pathname === "/api/recommendation/recommendations");
}

describe("recommendations /recommendations", () => {
  it("shows the recommended events with their explanation and what they are based on", async () => {
    // Req recommendation/event-recommendations: A CLIENT gets up to 5 upcoming events, each with an explanation.
    stubFetch(() => json(RECOMMENDATIONS));

    await renderApp("/recommendations", new FakeAuthClient(CLIENT_SESSION));

    const first = (await screen.findByRole("heading", { name: "Noche de Tango en el Puerto" })).closest(
      "article",
    ) as HTMLElement;
    expect(within(first).getByText("Te gustan los conciertos de música en vivo.")).toBeInTheDocument();
    expect(within(first).getByRole("link", { name: "Ver evento" })).toHaveAttribute("href", `/events/${EVENT_ID}`);
    expect(screen.getByText(/tus compras y lo que te gusta/i)).toBeInTheDocument();
    expect(first.querySelector("img")?.getAttribute("src")).toMatch(/^\/images\/events\/concert-\d\.jpg$/);
    // An event without explanation still shows.
    expect(screen.getByRole("heading", { name: "Festival Río Abierto" })).toBeInTheDocument();
  });

  it("sends what the CLIENT likes as preference_text", async () => {
    // Req recommendation/event-recommendations: The preference text shapes the recommendations.
    const fetchMock = stubFetch(() => json(RECOMMENDATIONS));
    const user = userEvent.setup();

    await renderApp("/recommendations", new FakeAuthClient(CLIENT_SESSION));
    await screen.findByRole("heading", { name: "Noche de Tango en el Puerto" });

    await user.type(screen.getByLabelText("¿Qué te gusta?"), "rock y festivales");
    await user.click(screen.getByRole("button", { name: "Recomendar" }));

    await waitFor(() => {
      expect(recommendationCalls(fetchMock).at(-1)?.searchParams.get("preference_text")).toBe("rock y festivales");
    });
  });

  it("limits the text to 200 characters", async () => {
    // Req recommendation/event-recommendations: A text longer than 200 characters is rejected (422).
    stubFetch(() => json(RECOMMENDATIONS));

    await renderApp("/recommendations", new FakeAuthClient(CLIENT_SESSION));

    expect(await screen.findByLabelText("¿Qué te gusta?")).toHaveAttribute("maxlength", "200");
  });

  it("explains when the service cannot recommend now", async () => {
    // Req recommendation/event-recommendations: An unreadable index answers 503.
    stubFetch(() => json({ detail: "index" }, 503));

    await renderApp("/recommendations", new FakeAuthClient(CLIENT_SESSION));

    expect(await screen.findByRole("alert")).toHaveTextContent(/no podemos recomendarte eventos/i);
  });

  it("is only for a CLIENT", async () => {
    // Req recommendation/event-recommendations: Only a CLIENT gets recommendations (403).
    const fetchMock = stubFetch(() => json(RECOMMENDATIONS));

    await renderApp("/recommendations", new FakeAuthClient(OWNER_SESSION));

    expect(await screen.findByRole("heading", { name: "Acceso denegado" })).toBeInTheDocument();
    expect(recommendationCalls(fetchMock)).toHaveLength(0);
  });
});
