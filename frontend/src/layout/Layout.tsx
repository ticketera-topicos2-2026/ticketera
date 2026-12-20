import { LogIn, LogOut } from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router";

import { useAuth } from "@/auth/AuthProvider";
import type { PlatformRole } from "@/auth/types";
import Logo from "@/components/Logo";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface NavItem {
  to: string;
  label: string;
  /** Shown only to these roles; without it, to everyone. */
  roles?: PlatformRole[];
}

/** The pages of the header, each shown only to the roles that can use it. */
const NAV_ITEMS: NavItem[] = [
  { to: "/events", label: "Eventos" },
  { to: "/recommendations", label: "Para vos", roles: ["CLIENT"] },
  { to: "/orders", label: "Mis compras", roles: ["CLIENT"] },
  { to: "/manage/events", label: "Mis eventos", roles: ["EVENT_OWNER", "ADMIN"] },
  { to: "/", label: "Estado del sistema" },
];

/** The header of every page (mockup identity/01-encabezado): brand, navigation and who is signed in. */
function Header() {
  const { session, signIn, signOut } = useAuth();
  const location = useLocation();
  const items = NAV_ITEMS.filter((item) => !item.roles || item.roles.some((role) => session?.roles.includes(role)));

  return (
    <header className="border-b border-border bg-surface/90 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-4">
        <NavLink to="/events" className="flex items-center gap-2" aria-label="GoPass, inicio">
          <Logo size={32} />
          <span className="font-heading text-2xl font-extrabold tracking-tight">
            Go<span className="text-brand">Pass</span>
          </span>
        </NavLink>
        <nav aria-label="Principal" className="flex flex-1 gap-1 overflow-x-auto">
          {items.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) =>
                cn(
                  "whitespace-nowrap rounded-md px-3 py-2 text-sm font-medium text-muted-foreground hover:text-foreground",
                  isActive && "bg-accent text-accent-foreground",
                )
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        {session ? (
          <div className="flex items-center gap-3">
            <NavLink to="/account" className="flex items-center gap-2" title="Mi cuenta">
              <span
                aria-hidden="true"
                className="grid size-9 place-items-center rounded-full bg-brand font-bold text-white"
              >
                {session.name.trim().charAt(0).toUpperCase() || "?"}
              </span>
              <span className="hidden flex-col leading-tight sm:flex">
                <span className="text-sm font-semibold">{session.name}</span>
                <span>
                  {session.roles.map((role) => (
                    <Badge key={role} className="px-1.5 py-0 text-[10px]">
                      {role}
                    </Badge>
                  ))}
                </span>
              </span>
            </NavLink>
            <Button variant="outline" size="sm" onClick={() => void signOut()}>
              <LogOut aria-hidden="true" />
              Cerrar sesión
            </Button>
          </div>
        ) : (
          <Button size="sm" onClick={() => void signIn(location.pathname + location.search)}>
            <LogIn aria-hidden="true" />
            Iniciar sesión
          </Button>
        )}
      </div>
    </header>
  );
}

export function Layout() {
  return (
    <div className="flex min-h-screen flex-col">
      <Header />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4">
        <Outlet />
      </main>
      <footer className="py-8 text-center text-sm text-muted-foreground">
        Viví tus eventos. Conseguí tus entradas.
      </footer>
    </div>
  );
}
