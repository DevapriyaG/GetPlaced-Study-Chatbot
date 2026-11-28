import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "GetPlaced - Placement Study Assistant",
  description: "AI study assistant for CSE placement prep, grounded in your own notes.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
