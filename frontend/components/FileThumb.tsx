"use client";
import { FileSpreadsheet } from "lucide-react";
import { PageImage } from "./PageImage";

export function FileThumb({ id, type, name, size = "md" }: { id: string; type: string; name: string; size?: "sm" | "md" }) {
  const dims = size === "sm" ? { width: 30, height: 38 } : undefined;
  const sheet = ["xlsx", "xls", "csv"].includes(type);
  return (
    <span className="file-thumb" style={dims}>
      {sheet ? <FileSpreadsheet size={17} aria-label={`${name} spreadsheet`} /> : <PageImage docId={id} page={1} width={200} alt="" />}
    </span>
  );
}
