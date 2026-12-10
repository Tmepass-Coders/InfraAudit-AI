import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "InfraAudit-AI | NHAI Highway DPR Validator",
  description:
    "AI-assisted engineering review assistant for cross-document highway DPR validation with traceable evidence.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
