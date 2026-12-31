// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, PARTS_ABOVE, sendParts, uploadFile, type PartsInfo, type UploadLink } from "./api";

/** A File-like object of ``size`` bytes (slice gives Blobs of the right size; no 64 MB array in memory). */
function bigFile(size: number, name = "run.zip"): File {
  return { name, size, type: "application/zip", lastModified: 7,
           slice: (a: number, b: number) => new Blob([new Uint8Array(Math.max(0, Math.min(b, size) - a))]) } as unknown as File;
}

function api(handler: (method: string, path: string, body: any) => any) {
  const calls: { method: string; path: string; body: any }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: any) => {
    const path = String(url).replace("/api", "");
    const body = init?.body ? JSON.parse(init.body) : undefined;
    calls.push({ method: init?.method ?? "GET", path, body });
    const out = handler(init?.method ?? "GET", path, body);
    if (out instanceof Response) return out;
    return new Response(JSON.stringify(out), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("uploads in parts", () => {
  it("sends only the missing parts, retries a failed one, reports progress to 1", async () => {
    const calls = api((_m, path) => ({ method: "PUT", url: `/up${path}`, headers: {} }));
    const sent: string[] = [];
    let failed = false;
    const send = vi.fn(async (link: UploadLink, blob: Blob, onp?: (f: number) => void) => {
      if (link.url.endsWith("/parts/3") && !failed) {
        failed = true;
        throw new ApiError(0, null);                       // the connection broke once
      }
      onp?.(1);
      sent.push(`${link.url.split("/").pop()}:${blob.size}`);
    });
    const info: PartsInfo = { method: "parts", part_size: 100, count: 4, received: { "1": 100, "2": 40 } };
    const progress: number[] = [];
    await sendParts("f1", bigFile(330), info, (f) => progress.push(f), () => 0, send);
    expect(sent.sort()).toEqual(["2:100", "3:100", "4:30"]);  // part 2 had 40 of 100 bytes: sent again
    expect(calls.filter((c) => c.path === "/files/f1/parts/3")).toHaveLength(2);
    expect(progress[0]).toBeCloseTo(100 / 330);
    expect(progress[progress.length - 1]).toBe(1);
  });

  it("gives up after the retries, and at once on a refusal", async () => {
    api((_m, path) => ({ method: "PUT", url: `/up${path}`, headers: {} }));
    const info: PartsInfo = { method: "parts", part_size: 100, count: 1, received: {} };
    const flaky = vi.fn(async () => { throw new ApiError(0, null); });
    await expect(sendParts("f1", bigFile(50), info, undefined, () => 0, flaky)).rejects.toBeInstanceOf(ApiError);
    expect(flaky).toHaveBeenCalledTimes(5);
    const refused = vi.fn(async () => { throw new ApiError(413, null); });
    await expect(sendParts("f1", bigFile(50), info, undefined, () => 0, refused)).rejects.toBeInstanceOf(ApiError);
    expect(refused).toHaveBeenCalledTimes(1);
  });

  it("resumes the same file after a reload: the remembered id, only the missing parts, then complete", async () => {
    const file = bigFile(PARTS_ABOVE + 10);
    const partSize = 64 * 1024 * 1024;
    let started = 0;
    const calls = api((method, path) => {
      if (method === "POST" && path === "/projects/p1/files") {
        started++;
        return { file: { id: "f9" }, upload: { method: "parts", part_size: partSize, count: 2, received: {} } };
      }
      if (method === "GET" && path === "/files/f9/parts")
        return { method: "parts", part_size: partSize, count: 2, received: { "1": partSize } };
      if (path === "/files/f9/complete") return { id: "f9", status: "ready" };
      return { method: "PUT", url: `/up${path}`, headers: {} };
    });
    const sent: string[] = [];
    const send = vi.fn(async (link: UploadLink) => { sent.push(link.url); });
    // first attempt: the reservation, then the connection is lost while sending
    const lost = vi.fn(async () => { throw new ApiError(401, null); });
    await expect(uploadFile("p1", file, undefined, { backoff: () => 0, send: lost })).rejects.toBeInstanceOf(ApiError);
    expect(started).toBe(1);
    // the same file again: no new reservation, only part 2, then complete
    const done = await uploadFile("p1", file, undefined, { backoff: () => 0, send });
    expect(done.id).toBe("f9");
    expect(started).toBe(1);
    expect(sent).toEqual(["/up/files/f9/parts/2"]);
    expect(calls.some((c) => c.path === "/files/f9/complete")).toBe(true);
    expect(localStorage.length).toBe(0);                    // forgotten once complete
    expect(calls.find((c) => c.path === "/projects/p1/files")!.body).toMatchObject({ parts: true, size: PARTS_ABOVE + 10 });
  });
});
