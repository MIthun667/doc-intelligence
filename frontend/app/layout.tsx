import "./globals.css";
import { Fira_Sans, Poppins } from "next/font/google";
import { Sidebar } from "@/components/Sidebar";
import { Topbar } from "@/components/Topbar";

const body = Fira_Sans({ subsets: ["latin"], weight: ["400", "500", "600"], display: "swap", variable: "--font-body" });
const display = Poppins({ subsets: ["latin"], weight: ["500", "600"], display: "swap", variable: "--font-display" });

export const metadata = { title: "Invoice Intelligence", description: "Upload invoices, check them and match them to your ledger." };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${body.variable} ${display.variable}`}>
      <body>
        <div className="shell">
          <Sidebar />
          <div className="main">
            <Topbar />
            <main className="content">{children}</main>
          </div>
        </div>
      </body>
    </html>
  );
}
