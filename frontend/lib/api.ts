export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Doc = {
  id: string; filename: string; file_type: string; size_bytes: number; page_count: number | null;
  status: "queued" | "processing" | "completed" | "needs_review" | "failed";
  progress: number; error: string | null; created_at: string;
  jobs?: { id: number; stage: string | null; status: string; error: string | null; duration_ms: number | null }[];
};
export type Issue = { id: number; rule: string; severity: string; field: string | null; message: string };
export type Correction = { id: number; field: string; old_value: string | null; new_value: string | null;
  source: string; evidence: string | null; status: string };
export type Invoice = {
  id: string; document_id: string; source: string; page_start: number | null; page_end: number | null;
  sheet_name: string | null; row_index: number | null; needs_review: boolean;
  invoice_number: string | null; invoice_date: string | null; supplier_name: string | null;
  customer_name: string | null; subtotal: string | null; tax: string | null; total: string | null;
  currency: string | null; field_confidence: Record<string, string>;
  line_items?: { position: number; description: string | null; quantity: string | null;
    unit_price: string | null; amount: string | null }[];
  issues?: Issue[]; corrections?: Correction[];
};
export const FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name",
  "subtotal", "tax", "total", "currency"] as const;

const headers = (): HeadersInit =>
  process.env.NEXT_PUBLIC_API_KEY ? { "X-API-Key": process.env.NEXT_PUBLIC_API_KEY } : {};

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API}${path}`, { ...init, headers: { ...headers(), ...(init.headers ?? {}) } });
  if (!res.ok) throw new Error(`${res.status}: ${await res.text()}`);
  return res.json();
}

/** Fetch a binary resource (page images) with the same auth headers and return an object URL. */
export async function apiBlobUrl(path: string): Promise<string> {
  const res = await fetch(`${API}${path}`, { headers: headers() });
  if (!res.ok) throw new Error(`${res.status}`);
  return URL.createObjectURL(await res.blob());
}

/** Tell open pages that documents changed (after an upload), so lists refresh at once. */
export const DOCS_CHANGED = "docs:changed";
export const notifyDocsChanged = () => window.dispatchEvent(new Event(DOCS_CHANGED));

export const jsonBody = (body: unknown): RequestInit => ({
  method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" },
});
