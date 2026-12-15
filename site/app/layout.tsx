import type { Metadata, Viewport } from "next";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import { MotionProvider } from "@/components/MotionProvider";
import "./globals.css";

const description =
  "RemitWatch is an open source project building a trust layer for AI denial tools in healthcare billing. Every extracted value proves the exact characters it came from, and denials are found by plain code with no LLM.";

export const metadata: Metadata = {
  title: "RemitWatch | A trust layer for AI denial tools",
  description,
  openGraph: {
    title: "RemitWatch",
    description,
    type: "website",
  },
};

export const viewport: Viewport = {
  themeColor: "#07080a",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable}`}>
      <head>
        <noscript
          dangerouslySetInnerHTML={{
            __html: '<style>[style*="opacity:0"]{opacity:1!important;transform:none!important}</style>',
          }}
        />
      </head>
      <body className="font-sans">
        <MotionProvider>{children}</MotionProvider>
      </body>
    </html>
  );
}
