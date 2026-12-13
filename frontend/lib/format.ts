import type { Doc } from "./api";

export function money(value: string | number | null | undefined, currency?: string | null): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = typeof value === "number" ? value : Number(value);
  if (Number.isNaN(n)) return String(value);
  if (currency && /^[A-Z]{3}$/.test(currency)) {
    try {
      return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(n);
    } catch { /* unknown code: fall through */ }
  }
  return new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n);
}

export function quantity(value: string | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 4 }).format(Number(value));
}

export function date(value: string | null | undefined): string {
  if (!value) return "—";
  const d = new Date(value.length === 10 ? `${value}T00:00:00` : value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function timeAgo(value: string): string {
  const s = (Date.now() - new Date(value).getTime()) / 1000;
  if (s < 60) return "Just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return date(value);
}

export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export const STATUS: Record<Doc["status"], { label: string; tone: string }> = {
  queued: { label: "Waiting", tone: "neutral" },
  processing: { label: "Reading", tone: "info" },
  completed: { label: "Done", tone: "success" },
  needs_review: { label: "Needs review", tone: "warning" },
  failed: { label: "Couldn't read", tone: "danger" },
};

export const FILE_TYPE: Record<string, string> = {
  pdf: "PDF", image: "Image", xlsx: "Excel", xls: "Excel", csv: "CSV",
};

export const FIELD_LABEL: Record<string, string> = {
  invoice_number: "Invoice number", invoice_date: "Invoice date", supplier_name: "Supplier",
  customer_name: "Customer", subtotal: "Subtotal", tax: "Tax", total: "Total", currency: "Currency",
};

export const CAUSE: Record<string, string> = {
  extraction_error: "Read incorrectly from the document",
  data_entry_error: "Typing error in the spreadsheet",
  genuine_difference: "The documents differ",
  unknown: "Unclear",
};

export const MATCH_STATUS: Record<string, { label: string; tone: string }> = {
  match: { label: "Matches", tone: "success" },
  mismatch: { label: "Doesn't match", tone: "danger" },
  inconclusive: { label: "Unclear", tone: "warning" },
  queued: { label: "Checking", tone: "info" },
  failed: { label: "Check failed", tone: "danger" },
};

/** Where an invoice sits in its file, in words. */
export function location(inv: { source: string; page_start: number | null; page_end: number | null;
  sheet_name: string | null; row_index: number | null }): string {
  if (inv.source === "spreadsheet") {
    return inv.sheet_name && inv.sheet_name !== "csv" ? `${inv.sheet_name}, row ${inv.row_index}` : `Row ${inv.row_index}`;
  }
  if (inv.page_start == null) return "";
  return inv.page_start === inv.page_end ? `Page ${inv.page_start}` : `Pages ${inv.page_start}–${inv.page_end}`;
}

/** Turn backend error strings into something a person can act on. */
export function friendlyError(err: string): string {
  if (/password/i.test(err)) return "This PDF is password protected. Remove the password and upload it again.";
  if (/Cannot open PDF|Cannot read|corrupt|does not match/i.test(err)) return "The file is damaged or isn't what its name says. Re-export it and upload again.";
  if (/empty/i.test(err)) return "The file is empty.";
  if (/credentials|auth/i.test(err)) return "The AI service isn't connected. Ask an administrator to check the Claude sign-in.";
  if (/Partial extraction/i.test(err)) return "Some pages couldn't be read. Check the invoices below.";
  return "Something went wrong while reading this file. Try again.";
}

/** What to call an invoice in a list: its supplier, or the file it came from when no supplier is printed. */
export function invoiceTitle(inv: { supplier_name: string | null; filename?: string | null }): string {
  return inv.supplier_name ?? inv.filename ?? "Invoice without a supplier";
}
