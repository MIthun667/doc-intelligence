import "./globals.css";
import { Public_Sans } from "next/font/google";
import { Sidebar } from "@/components/Sidebar";

const font = Public_Sans({ subsets: ["latin"], display: "swap", variable: "--font-ui" });

export const metadata = { title: "Invoice Intelligence", description: "Upload invoices, check them and match them to your ledger." };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={font.variable}>
      <body>
        <div className="shell">
          <Sidebar />
          <main className="content">{children}</main>
        </div>
      </body>
    </html>
  );
}
