import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Agentic Document Intelligence",
  description: "Clean-room multi-source RAG and LangGraph document intelligence workspace by Abilash Aruva.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className="dark">
      <body className="antialiased min-h-screen bg-[#060b16] text-slate-100">{children}</body>
    </html>
  );
}
