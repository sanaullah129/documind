"use client";

import { useCallback, useEffect, useRef, useState, type ChangeEvent } from "react";

import { useAuth } from "@/lib/auth-context";
import { deleteDocument, listDocuments, retryDocument, uploadDocument } from "@/lib/endpoints";
import { errorMessage, formatBytes, formatDate } from "@/lib/format";
import type { DocumentItem, DocumentStatus } from "@/lib/schemas";

const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
const POLL_MS = 2000;

const BADGE: Record<DocumentStatus, string> = {
  pending: "bg-zinc-200 text-zinc-800",
  processing: "bg-amber-200 text-amber-900",
  ready: "bg-green-200 text-green-900",
  failed: "bg-red-200 text-red-900",
};

export function StatusBadge({ status }: { status: DocumentStatus }) {
  return <span className={`rounded px-2 py-0.5 text-xs ${BADGE[status]}`}>{status}</span>;
}

export function DocumentsView() {
  const { client } = useAuth();
  const [docs, setDocs] = useState<DocumentItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      setDocs(await listDocuments(client));
    } catch (e) {
      setError(errorMessage(e));
    }
  }, [client]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch on mount
    void load();
  }, [load]);

  const inProgress = docs?.some((d) => d.status === "pending" || d.status === "processing");
  useEffect(() => {
    if (!inProgress) return;
    const timer = setTimeout(() => void load(), POLL_MS);
    return () => clearTimeout(timer);
  }, [inProgress, docs, load]);

  async function onFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setError(null);
    if (file.type !== "application/pdf") {
      setError("Only PDF files are supported");
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      setError(`File is larger than ${formatBytes(MAX_UPLOAD_BYTES)}`);
      return;
    }
    setUploading(true);
    try {
      await uploadDocument(client, file);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setUploading(false);
    }
  }

  async function act(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  function onDelete(doc: DocumentItem) {
    if (window.confirm(`Delete ${doc.filename}? This cannot be undone.`)) {
      void act(() => deleteDocument(client, doc.id));
    }
  }

  return (
    <section className="mx-auto w-full max-w-3xl p-6">
      <div className="mb-6 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Documents</h1>
        <div>
          <input
            ref={fileInput}
            type="file"
            accept="application/pdf"
            aria-label="Upload PDF"
            onChange={onFile}
            disabled={uploading}
            className="hidden"
          />
          <button
            type="button"
            disabled={uploading}
            onClick={() => fileInput.current?.click()}
            className="bg-foreground text-background rounded px-3 py-2 text-sm disabled:opacity-50"
          >
            {uploading ? "Uploading..." : "Upload PDF"}
          </button>
        </div>
      </div>

      {error && (
        <p role="alert" className="mb-4 text-sm text-red-600">
          {error}
        </p>
      )}

      {docs === null ? (
        <p role="status" className="text-sm text-zinc-500">
          Loading documents...
        </p>
      ) : docs.length === 0 ? (
        <p className="text-sm text-zinc-500">No documents yet. Upload a PDF to get started.</p>
      ) : (
        <ul className="divide-y divide-zinc-200 dark:divide-zinc-800">
          {docs.map((doc) => (
            <li key={doc.id} className="flex items-start gap-4 py-3">
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{doc.filename}</p>
                <p className="text-xs text-zinc-500">
                  {formatBytes(doc.size_bytes)} &middot; {formatDate(doc.created_at)}
                  {doc.status === "ready" &&
                    ` · ${doc.page_count ?? 0} pages · ${doc.chunk_count ?? 0} chunks`}
                </p>
                {doc.error && <p className="mt-1 text-xs text-red-600">{doc.error}</p>}
              </div>
              <StatusBadge status={doc.status} />
              {doc.status === "failed" && (
                <button
                  type="button"
                  onClick={() => void act(() => retryDocument(client, doc.id))}
                  className="text-sm underline"
                >
                  Retry
                </button>
              )}
              <button
                type="button"
                aria-label={`Delete ${doc.filename}`}
                onClick={() => onDelete(doc)}
                className="text-sm text-red-600 underline"
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
