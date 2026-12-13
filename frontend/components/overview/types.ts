import type { Doc, Invoice, Issue } from "@/lib/api";

export type Inv = Invoice & { filename: string | null; issues: Issue[] };
export type Side = { invoice_id: string; document_id: string; filename: string; source: string; location: string;
  invoice_number: string | null; total: string | null; currency: string | null };
export type Diff = { field: string; a: string | null; b: string | null; kind: string; likely_cause?: string; explanation?: string; delta?: string };
export type Match = { id: string; status: string; diffs: Diff[]; agent_summary: string | null; a: Side | null; b: Side | null };
export type Notify = (text: string) => void;
export type { Doc };
