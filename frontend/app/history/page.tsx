import type { Metadata } from "next";
import { HistoryPage } from "@/components/history-page";

export const metadata: Metadata = { title: "Download history" };

export default function Page() {
  return <HistoryPage />;
}
