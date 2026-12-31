import type { Metadata } from "next";
import { DownloadingPage } from "@/components/downloading-page";

export const metadata: Metadata = { title: "Downloads" };

export default function Page() {
  return <DownloadingPage />;
}
