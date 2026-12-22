import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

const fieldClasses =
  "flex w-full rounded-xl border border-input bg-surface px-3.5 py-2 text-sm shadow-xs outline-none transition-shadow placeholder:text-muted-foreground focus-visible:border-primary/50 focus-visible:ring-[3px] focus-visible:ring-ring/20 disabled:opacity-50 aria-invalid:border-error";

/** Input of shadcn/ui. */
function Input({ className, type, ...props }: ComponentProps<"input">) {
  return <input data-slot="input" type={type} className={cn(fieldClasses, "h-10", className)} {...props} />;
}

/** Native select with the same look as the input. */
function Select({ className, ...props }: ComponentProps<"select">) {
  return <select data-slot="select" className={cn(fieldClasses, "h-10", className)} {...props} />;
}

/** Textarea of shadcn/ui. */
function Textarea({ className, ...props }: ComponentProps<"textarea">) {
  return <textarea data-slot="textarea" className={cn(fieldClasses, "min-h-20", className)} {...props} />;
}

/** Label of a form field. */
function Label({ className, ...props }: ComponentProps<"label">) {
  return <label data-slot="label" className={cn("text-sm font-semibold", className)} {...props} />;
}

export { Input, Label, Select, Textarea };
