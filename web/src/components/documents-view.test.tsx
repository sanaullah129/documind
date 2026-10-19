import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DocumentsView } from "@/components/documents-view";
import * as endpoints from "@/lib/endpoints";
import { doc, renderWithAuth } from "@/test/utils";

vi.mock("@/lib/endpoints");

const mocked = vi.mocked(endpoints);
const pdf = (name = "a.pdf", size = 10) => {
  const file = new File(["x".repeat(size)], name, { type: "application/pdf" });
  return file;
};

beforeEach(() => {
  mocked.listDocuments.mockReset();
  mocked.uploadDocument.mockReset();
  mocked.deleteDocument.mockReset();
  mocked.retryDocument.mockReset();
});
afterEach(() => vi.useRealTimers());

describe("DocumentsView", () => {
  it("shows a loading state, then the documents", async () => {
    mocked.listDocuments.mockResolvedValue([doc(), doc({ id: "d2", filename: "notes.pdf" })]);
    renderWithAuth(<DocumentsView />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading documents");

    expect(await screen.findByText("report.pdf")).toBeInTheDocument();
    expect(screen.getByText("notes.pdf")).toBeInTheDocument();
    expect(screen.getAllByText(/3 pages · 12 chunks/)).toHaveLength(2);
  });

  it("shows an empty state", async () => {
    mocked.listDocuments.mockResolvedValue([]);
    renderWithAuth(<DocumentsView />);
    expect(await screen.findByText(/No documents yet/)).toBeInTheDocument();
  });

  it("shows a load error", async () => {
    mocked.listDocuments.mockRejectedValue(new Error("API down"));
    renderWithAuth(<DocumentsView />);
    expect(await screen.findByRole("alert")).toHaveTextContent("API down");
  });

  it("uploads a PDF and refreshes the list", async () => {
    mocked.listDocuments.mockResolvedValueOnce([]).mockResolvedValue([doc({ status: "pending" })]);
    mocked.uploadDocument.mockResolvedValue(doc({ status: "pending" }));
    const { auth } = renderWithAuth(<DocumentsView />);
    await screen.findByText(/No documents yet/);

    const file = pdf();
    await userEvent.upload(screen.getByLabelText("Upload PDF"), file);

    expect(mocked.uploadDocument).toHaveBeenCalledWith(auth.client, file);
    expect(await screen.findByText("report.pdf")).toBeInTheDocument();
    expect(screen.getByText("pending")).toBeInTheDocument();
  });

  it("rejects non-PDF files without calling the API", async () => {
    mocked.listDocuments.mockResolvedValue([]);
    renderWithAuth(<DocumentsView />);
    await screen.findByText(/No documents yet/);

    const input = screen.getByLabelText("Upload PDF");
    await userEvent.upload(input, new File(["x"], "a.txt", { type: "text/plain" }), {
      applyAccept: false,
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Only PDF files");
    expect(mocked.uploadDocument).not.toHaveBeenCalled();
  });

  it("rejects files over the size limit", async () => {
    mocked.listDocuments.mockResolvedValue([]);
    renderWithAuth(<DocumentsView />);
    await screen.findByText(/No documents yet/);

    const big = pdf("big.pdf", 1);
    Object.defineProperty(big, "size", { value: 21 * 1024 * 1024 });
    await userEvent.upload(screen.getByLabelText("Upload PDF"), big);
    expect(await screen.findByRole("alert")).toHaveTextContent("larger than 20.0 MB");
    expect(mocked.uploadDocument).not.toHaveBeenCalled();
  });

  it("reports upload failures", async () => {
    mocked.listDocuments.mockResolvedValue([]);
    mocked.uploadDocument.mockRejectedValue(new Error("Only PDF files are supported"));
    renderWithAuth(<DocumentsView />);
    await screen.findByText(/No documents yet/);
    await userEvent.upload(screen.getByLabelText("Upload PDF"), pdf());
    expect(await screen.findByRole("alert")).toHaveTextContent("Only PDF files are supported");
  });

  it("ignores a cancelled file picker", async () => {
    mocked.listDocuments.mockResolvedValue([]);
    renderWithAuth(<DocumentsView />);
    await screen.findByText(/No documents yet/);
    await userEvent.upload(screen.getByLabelText("Upload PDF"), []);
    expect(mocked.uploadDocument).not.toHaveBeenCalled();
  });

  it("opens the file picker from the button", async () => {
    mocked.listDocuments.mockResolvedValue([]);
    renderWithAuth(<DocumentsView />);
    await screen.findByText(/No documents yet/);
    const click = vi.spyOn(screen.getByLabelText("Upload PDF"), "click");
    await userEvent.click(screen.getByRole("button", { name: "Upload PDF" }));
    expect(click).toHaveBeenCalled();
  });

  it("polls while a document is being processed and stops when done", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    mocked.listDocuments
      .mockResolvedValueOnce([doc({ status: "processing" })])
      .mockResolvedValue([doc({ status: "ready" })]);
    renderWithAuth(<DocumentsView />);
    expect(await screen.findByText("processing")).toBeInTheDocument();

    await act(() => vi.advanceTimersByTimeAsync(2100));
    expect(await screen.findByText("ready")).toBeInTheDocument();

    const calls = mocked.listDocuments.mock.calls.length;
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(mocked.listDocuments).toHaveBeenCalledTimes(calls);
  });

  it("shows failures and retries them", async () => {
    mocked.listDocuments
      .mockResolvedValueOnce([doc({ status: "failed", error: "No extractable text found" })])
      .mockResolvedValue([doc({ status: "pending" })]);
    mocked.retryDocument.mockResolvedValue(doc({ status: "pending" }));
    const { auth } = renderWithAuth(<DocumentsView />);

    expect(await screen.findByText("No extractable text found")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(mocked.retryDocument).toHaveBeenCalledWith(auth.client, "d1");
    expect(await screen.findByText("pending")).toBeInTheDocument();
  });

  it("deletes a document after confirmation", async () => {
    mocked.listDocuments.mockResolvedValueOnce([doc()]).mockResolvedValue([]);
    mocked.deleteDocument.mockResolvedValue(undefined);
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const { auth } = renderWithAuth(<DocumentsView />);

    await userEvent.click(await screen.findByRole("button", { name: "Delete report.pdf" }));
    expect(mocked.deleteDocument).toHaveBeenCalledWith(auth.client, "d1");
    expect(await screen.findByText(/No documents yet/)).toBeInTheDocument();
  });

  it("keeps the document when deletion is not confirmed", async () => {
    mocked.listDocuments.mockResolvedValue([doc()]);
    vi.spyOn(window, "confirm").mockReturnValue(false);
    renderWithAuth(<DocumentsView />);
    await userEvent.click(await screen.findByRole("button", { name: "Delete report.pdf" }));
    expect(mocked.deleteDocument).not.toHaveBeenCalled();
  });

  it("surfaces delete errors", async () => {
    mocked.listDocuments.mockResolvedValue([doc()]);
    mocked.deleteDocument.mockRejectedValue(new Error("Document not found"));
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderWithAuth(<DocumentsView />);
    await userEvent.click(await screen.findByRole("button", { name: "Delete report.pdf" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Document not found"));
    expect(within(screen.getByRole("list")).getByText("report.pdf")).toBeInTheDocument();
  });
});
