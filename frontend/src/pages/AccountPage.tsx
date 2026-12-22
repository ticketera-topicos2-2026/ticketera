import { useAuth } from "@/auth/AuthProvider";
import { ROLE_LABELS } from "@/auth/roles";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

/** "My account" (mockup identity/03-mi-cuenta): the signed-in user's name and platform roles. */
export function AccountPage() {
  const { session } = useAuth();
  if (!session) {
    return null;
  }
  const initial = session.name.trim().charAt(0).toUpperCase() || "?";
  return (
    <section className="py-8">
      <h1 className="mb-6 font-heading text-3xl font-extrabold tracking-tight">Mi cuenta</h1>
      <Card className="max-w-xl">
        <CardHeader className="flex-row items-center gap-4">
          <span
            aria-hidden="true"
            className="grid size-14 place-items-center rounded-full bg-brand text-xl font-bold text-white"
          >
            {initial}
          </span>
          <CardTitle className="text-xl">{session.name}</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="mb-2 text-sm font-semibold text-muted-foreground">Roles</p>
          <ul className="flex flex-wrap gap-2" aria-label="Roles">
            {session.roles.map((role) => (
              <li key={role}>
                <Badge title={ROLE_LABELS[role]}>{role}</Badge>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>
    </section>
  );
}
