import type { Metadata } from "next";
import { LandingPage } from "@/components/LandingPage";

export const metadata: Metadata = {
  title: "SRE Copilot — AI incident response, always on demand",
  description: "An evidence-first incident command center for modern on-call teams.",
};

export default function Home() {
  return <LandingPage />;
}
