import type { Metadata } from "next";
import { SearchesPage } from "@/components/searches-page";

export const metadata: Metadata = { title: "Searches" };

export default function Page() {
  return <SearchesPage />;
}
