import "./globals.css";
import Link from "next/link";

export const metadata = { title: "Document Intelligence" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <nav>
          <Link href="/">Documents</Link>
          <Link href="/search">Search</Link>
          <Link href="/cross-checks">Cross-verification</Link>
        </nav>
        <main>{children}</main>
      </body>
    </html>
  );
}
