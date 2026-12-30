"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Toasts } from "@/components/toast";
import { ApiError } from "@/lib/api";

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          // a refusal stays a refusal, so only ask again after a problem with the connection or the server
          queries: { retry: (n, error) => n < 2 && !(error instanceof ApiError && error.status in { 401: 1, 403: 1, 404: 1, 409: 1 }) },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <Toasts>{children}</Toasts>
    </QueryClientProvider>
  );
}
