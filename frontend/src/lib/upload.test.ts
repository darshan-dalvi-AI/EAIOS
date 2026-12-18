/* A busy server must not lose a file.

   Seen on the live site: during a burst of uploads every database connection
   was in use and some uploads failed outright. The server now answers 503 with
   Retry-After when that happens; the upload is sent again after the wait, and
   only a server that is still busy after two retries is reported as a failure. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiUploadDocument } from "./api";
import { useOS } from "../store";

type Reply = { status: number; body: unknown; retryAfter?: string };
let replies: Reply[] = [];
let sent = 0;

class FakeXHR {
  status = 0;
  responseText = "";
  upload = { onprogress: null as null | ((e: unknown) => void) };
  onload: null | (() => void) = null;
  onerror: null | (() => void) = null;
  private retryAfter: string | null = null;
  open() {}
  setRequestHeader() {}
  getResponseHeader(name: string) { return name.toLowerCase() === "retry-after" ? this.retryAfter : null; }
  send() {
    sent++;
    const r = replies.shift()!;
    this.status = r.status;
    this.responseText = JSON.stringify(r.body);
    this.retryAfter = r.retryAfter ?? null;
    setTimeout(() => this.onload?.(), 0);
  }
}

const DOC = { id: "d1", filename: "a.txt", title: "A", doc_type: "txt", status: "queued",
              chunk_count: 0, page_count: 0, size_bytes: 5, tags: "", created_at: "2026-12-18T00:00:00" };
const BUSY: Reply = { status: 503, body: { detail: "The server is busy. Please try again in a moment.", retry: true }, retryAfter: "1" };

beforeEach(() => {
  sent = 0;
  vi.useFakeTimers();
  vi.stubGlobal("XMLHttpRequest", FakeXHR);
  useOS.setState({ live: true, token: "t" });
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

describe("uploading while the server is busy", () => {
  it("sends the file again after Retry-After and succeeds", async () => {
    replies = [BUSY, { status: 201, body: DOC }];
    const p = apiUploadDocument(new File(["hello"], "a.txt"));
    await vi.runAllTimersAsync();
    await expect(p).resolves.toMatchObject({ id: "d1" });
    expect(sent).toBe(2);
  });

  it("gives up after two retries with a readable message", async () => {
    replies = [BUSY, BUSY, BUSY];
    const p = apiUploadDocument(new File(["hello"], "a.txt"));
    const check = expect(p).rejects.toThrow(/busy/i);
    await vi.runAllTimersAsync();
    await check;
    expect(sent).toBe(3);
  });

  it("does not retry a real refusal", async () => {
    replies = [{ status: 413, body: { detail: "File too large" } }];
    const p = apiUploadDocument(new File(["hello"], "a.txt"));
    const check = expect(p).rejects.toThrow(/too large/i);
    await vi.runAllTimersAsync();
    await check;
    expect(sent).toBe(1);
  });
});
