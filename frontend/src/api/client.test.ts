import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  deleteStitchFiddleLink,
  fetchProfile,
  importStitchFiddleLink,
  login,
  logout,
  previewPatternFromUpload,
  saveStitchFiddleLink,
  uploadPatternPhoto,
} from "./client";

function stubFetchResolvingTo(response: Partial<Response> & { json: () => Promise<unknown> }) {
  const fetchMock = vi.fn().mockResolvedValue(response);
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("session calls", () => {
  it("holds a logout back until a profile check in flight has answered", async () => {
    // jsdom has no Web Locks; this is the one behavior relied on.
    let last: Promise<unknown> = Promise.resolve();
    vi.stubGlobal("navigator", {
      locks: { request: (_name: string, call: () => Promise<unknown>) => (last = last.then(call, call)) },
    });
    let answerProfile!: (response: unknown) => void;
    const ok = { ok: true, status: 200, json: () => Promise.resolve({}) };
    const fetchMock = vi
      .fn()
      .mockReturnValueOnce(new Promise((resolve) => (answerProfile = resolve)))
      .mockResolvedValue(ok);
    vi.stubGlobal("fetch", fetchMock);

    const profile = fetchProfile();
    const loggedOut = logout();
    await Promise.resolve();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    answerProfile(ok);
    await Promise.all([profile, loggedOut]);
    expect(fetchMock.mock.calls[1][0]).toMatch(/\/api\/logout$/);
  });
});

describe("api client request wrapper", () => {
  it("stringifies JSON bodies and sets a JSON Content-Type header", async () => {
    const fetchMock = stubFetchResolvingTo({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ message: "Login successful", username: "jane" }),
    });

    await login("jane@example.com", "hunter2222", true);

    const [, options] = fetchMock.mock.calls[0];
    expect(options.headers).toMatchObject({ "Content-Type": "application/json" });
    expect(JSON.parse(options.body)).toEqual({
      email: "jane@example.com",
      password: "hunter2222",
      remember: true,
    });
  });

  it("leaves FormData bodies (file uploads) without a manual Content-Type header", async () => {
    stubFetchResolvingTo({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ duplicate: false, existing_pattern_id: null, draft: null }),
    });
    const fetchMock = vi.mocked(fetch);
    const file = new File(["<html></html>"], "pattern.html", { type: "text/html" });

    await previewPatternFromUpload("https://example.com/pattern", file);

    const [, options] = fetchMock.mock.calls[0];
    expect(options.body).toBeInstanceOf(FormData);
    expect(options.headers).toBeUndefined();
  });

  it("posts the photo as multipart form data to the pattern's photo endpoint", async () => {
    stubFetchResolvingTo({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ message: "Photo updated.", pattern: {} }),
    });
    const fetchMock = vi.mocked(fetch);
    const file = new File(["fake-bytes"], "photo.jpg", { type: "image/jpeg" });

    await uploadPatternPhoto(5, file);

    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/api\/patterns\/5\/photo$/);
    expect(options.method).toBe("POST");
    expect(options.body).toBeInstanceOf(FormData);
    expect((options.body as FormData).get("photo")).toBe(file);
  });

  it("saves a Stitch Fiddle link as a JSON POST", async () => {
    stubFetchResolvingTo({
      ok: true,
      status: 201,
      json: () => Promise.resolve({ id: 1, share_url: "https://www.stitchfiddle.com/c/abc", chart_id: "abc", imported_pattern_id: null, created_at: null }),
    });
    const fetchMock = vi.mocked(fetch);

    await saveStitchFiddleLink("https://www.stitchfiddle.com/c/abc");

    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/api\/stitch-fiddle\/links$/);
    expect(options.method).toBe("POST");
    expect(JSON.parse(options.body)).toEqual({ share_url: "https://www.stitchfiddle.com/c/abc" });
  });

  it("deletes a Stitch Fiddle link by id", async () => {
    stubFetchResolvingTo({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ message: "Link removed." }),
    });
    const fetchMock = vi.mocked(fetch);

    await deleteStitchFiddleLink(7);

    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/api\/stitch-fiddle\/links\/7$/);
    expect(options.method).toBe("DELETE");
  });

  it("imports a Stitch Fiddle link with a POST and no body", async () => {
    stubFetchResolvingTo({
      ok: true,
      status: 201,
      json: () => Promise.resolve({ message: "Chart imported.", pattern: {} }),
    });
    const fetchMock = vi.mocked(fetch);

    await importStitchFiddleLink(7);

    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/api\/stitch-fiddle\/links\/7\/import$/);
    expect(options.method).toBe("POST");
    expect(options.body).toBeUndefined();
  });

  it("throws an ApiError carrying the response status and the backend's error message", async () => {
    stubFetchResolvingTo({
      ok: false,
      status: 403,
      statusText: "Forbidden",
      json: () => Promise.resolve({ error: "You don't have permission to edit this pattern." }),
    });

    await expect(fetchProfile()).rejects.toBeInstanceOf(ApiError);
    await expect(fetchProfile()).rejects.toMatchObject({
      status: 403,
      message: "You don't have permission to edit this pattern.",
    });
  });

  it("falls back to the response's statusText when the error body isn't valid JSON", async () => {
    stubFetchResolvingTo({
      ok: false,
      status: 500,
      statusText: "Internal Server Error",
      json: () => Promise.reject(new Error("not json")),
    });

    await expect(fetchProfile()).rejects.toMatchObject({
      status: 500,
      message: "Internal Server Error",
    });
  });
});
