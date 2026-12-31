import type { Metadata } from "next";
import { SeriesPage } from "@/components/series-page";

export const metadata: Metadata = { title: "Series" };

export default function Page() {
  return <SeriesPage />;
}
