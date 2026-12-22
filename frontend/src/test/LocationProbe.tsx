import { useLocation } from "react-router";

/** Shows the router's current address, so a test can check where the app navigated. */
export function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname + location.search}</output>;
}
