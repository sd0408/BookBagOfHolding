import type { Metadata } from "next";
import { AddPage } from "@/components/add-page";

export const metadata: Metadata = { title: "Add authors" };

export default function Page() {
  return <AddPage />;
}
