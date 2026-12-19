import * as React from "react"
import { Loader2Icon } from "lucide-react"
import { cn } from "../cn"

export function Spinner({ className, ...props }: React.ComponentProps<"svg">) {
  return <Loader2Icon className={cn("size-4 animate-spin", className)} {...props} />
}
