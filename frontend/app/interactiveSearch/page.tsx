import type { Metadata } from "next";
import { ReleasesPage } from "@/components/releases-page";

export const metadata: Metadata = { title: "Choose a release" };

export default function Page() {
  return <ReleasesPage />;
}
