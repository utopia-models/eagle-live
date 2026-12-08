// shadcn/ui Button (new-york), https://ui.shadcn.com/docs/components/button (MIT): copied into the repo, not a dependency.
import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center whitespace-nowrap rounded-full transition-colors disabled:pointer-events-none disabled:opacity-50",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground hover:bg-primary/90",
        secondary: "bg-muted text-foreground border border-border hover:border-muted-foreground",
        ghost: "hover:bg-muted hover:text-foreground",
      },
      size: { default: "", icon: "size-8" },   // the page's own button rules (legacy.css) set height, padding and type, so the look is the same as app.html
    },
    defaultVariants: { variant: "secondary", size: "default" },
  },
);

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {}
export function Button({ className, variant, size, ...props }: ButtonProps) {
  return <button className={cn(buttonVariants({ variant, size }), className)} {...props} />;
}
export { buttonVariants };
