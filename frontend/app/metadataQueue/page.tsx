import type { Metadata } from "next";
import { LookupsPage } from "@/components/lookups-page";

export const metadata: Metadata = { title: "Metadata queue" };

export default function Page() {
  return <LookupsPage />;
}
