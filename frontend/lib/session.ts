"use client";

import { useQuery } from "@tanstack/react-query";
import { read, type Session } from "@/lib/api";

export const useSession = () =>
  useQuery({
    queryKey: ["session"],
    queryFn: () => read<Session>("dataSession"),
    // quick while a scan runs, so that its message goes away soon after it is done
    refetchInterval: (query) => (query.state.data?.scanning ? 10_000 : 60_000),
  });
