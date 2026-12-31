import type { Metadata } from "next";
import { ForgotPage } from "@/components/entry-pages";

export const metadata: Metadata = { title: "Forgot your password?" };

export default function Page() {
  return <ForgotPage />;
}
