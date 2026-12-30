import type { Metadata } from "next";
import { WantedPage } from "@/components/wanted-page";

export const metadata: Metadata = { title: "Wanted" };

export default function Page() {
  return <WantedPage />;
}
