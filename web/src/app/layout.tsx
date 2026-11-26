import type { Metadata, Viewport } from "next";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import type { ReactNode } from "react";
import { TipProvider } from "@/components/ui";
import "./globals.css";
import "@/intro/intro.css";

export const metadata: Metadata = {
  title: "S.A.V.I.O.R · from satellite maps to safe routes",
  description:
    "How S.A.V.I.O.R turns flood and landslide maps into priority zones and hazard-aware rescue routes: Assam floods and the Wayanad landslide.",
};

export const viewport: Viewport = { themeColor: "#05070a", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable}`}>
      <body>
        <TipProvider>{children}</TipProvider>
      </body>
    </html>
  );
}
