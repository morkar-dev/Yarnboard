import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import * as api from "../api/client";
import type { Pattern } from "../types/models";
import { useLoadPattern } from "../utils/useLoadPattern";
import PatternLoadStatus from "./PatternLoadStatus";

const sweater = { id: 1, title: "Sweater" } as Pattern;
const hat = { id: 2, title: "Hat" } as Pattern;
const onLoad = vi.fn();

function Page({ id }: { id: string }) {
  const { state, retry } = useLoadPattern(id, onLoad);
  return state === "loaded" ? <p>pattern page</p> : <PatternLoadStatus state={state} onRetry={retry} />;
}

const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const notFoundText = () => screen.queryByText("Pattern not found.");
const tryAgain = () => screen.queryByRole("button", { name: "Try again" });

beforeEach(() => {
  vi.useFakeTimers();
  onLoad.mockClear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("loading a pattern page", () => {
  it("says 'not found' only for a 404, without retrying", async () => {
    const fetch = vi.spyOn(api, "fetchPattern").mockRejectedValue(new api.ApiError(404, "Pattern not found."));
    render(<Page id="1" />);
    await wait(10_000);
    expect(notFoundText()).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["no network", new TypeError("Failed to fetch")],
    ["a server error", new api.ApiError(500, "Internal Server Error")],
    ["a bot check", new api.ApiError(403, "Forbidden")],
  ])("retries by itself after %s", async (_name, error) => {
    vi.spyOn(api, "fetchPattern").mockRejectedValueOnce(error).mockResolvedValue(sweater);
    render(<Page id="1" />);
    await wait(0);
    expect(screen.getByRole("status")).toHaveTextContent("Trying again");
    expect(notFoundText()).not.toBeInTheDocument();
    await wait(1_000);
    expect(screen.getByText("pattern page")).toBeInTheDocument();
    expect(onLoad).toHaveBeenCalledExactlyOnceWith(sweater);
  });

  it("offers a button once the retries are used up, and it starts over", async () => {
    const fetch = vi.spyOn(api, "fetchPattern").mockRejectedValue(new TypeError("Failed to fetch"));
    render(<Page id="1" />);
    await wait(60_000);
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(notFoundText()).not.toBeInTheDocument();

    fetch.mockResolvedValue(sweater);
    fireEvent.click(tryAgain()!);
    await wait(0);
    expect(screen.getByText("pattern page")).toBeInTheDocument();
  });

  it("ignores a late answer for a pattern the user already left", async () => {
    let answerFirst: (p: Pattern) => void = () => {};
    vi.spyOn(api, "fetchPattern").mockImplementation((id) =>
      id === 1 ? new Promise((resolve) => (answerFirst = resolve)) : Promise.resolve(hat),
    );
    const { rerender } = render(<Page id="1" />);
    rerender(<Page id="2" />);
    await wait(0);
    answerFirst(sweater);
    await wait(0);
    expect(onLoad).toHaveBeenCalledExactlyOnceWith(hat);
  });
});
