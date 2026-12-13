import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "InfraAudit-AI | National Highways Authority of India — DPR Validator",
  description:
    "AI-assisted engineering review assistant for cross-document highway DPR validation, BOQ audit, and traceable evidence.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased bg-[#EBEFF6] text-[#333333]">
        {children}
      </body>
    </html>
  );
}
