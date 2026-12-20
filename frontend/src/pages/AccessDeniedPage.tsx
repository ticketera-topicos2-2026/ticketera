import { ShieldAlert } from "lucide-react";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

/** Shown in place of a page whose role the user does not have (mockup identity/04-acceso-denegado). */
export function AccessDeniedPage() {
  return (
    <Card className="mx-auto my-12 max-w-lg text-center">
      <CardContent className="flex flex-col items-center gap-4 pt-8">
        <ShieldAlert className="size-12 text-error" aria-hidden="true" />
        <h1 className="font-heading text-2xl font-bold">Acceso denegado</h1>
        <p className="text-muted-foreground">Tu cuenta no tiene el rol que pide esta página.</p>
        <Button asChild variant="outline">
          <Link to="/">Volver al inicio</Link>
        </Button>
      </CardContent>
    </Card>
  );
}
