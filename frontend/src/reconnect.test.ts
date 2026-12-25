import { afterEach, expect, test, vi } from "vitest";
import { api, waits } from "./api";

const page = (status: number, body: string) => new Response(body, { status });
afterEach(() => vi.unstubAllGlobals());

test("the app waits for a server that is restarting", async () => {
  waits.splice(0, waits.length, 1, 1);
  const replies = [page(502, "<html>Bad gateway</html>"), page(503, ""), page(200, '{"texts":["a"],"headings":[""]}')];
  const fetch = vi.fn(async () => replies.shift()!);
  vi.stubGlobal("fetch", fetch);
  expect((await api.doubtText("d", "x", "ta-IN")).texts).toEqual(["a"]);
  expect(fetch).toHaveBeenCalledTimes(3);
});

test("it gives up in the end, in words a student understands", async () => {
  waits.splice(0, waits.length, 1, 1);
  vi.stubGlobal("fetch", vi.fn(async () => page(502, "")));
  await expect(api.doubtText("d", "x", "ta-IN")).rejects.toThrow("The app is restarting. Wait a minute, then try again.");
});

test("an error from the app itself is not asked twice, because each try costs credits", async () => {
  const fetch = vi.fn(async () => page(502, '{"error":{"code":"no_answer","message":"No."}}'));
  vi.stubGlobal("fetch", fetch);
  await expect(api.doubtText("d", "x", "ta-IN")).rejects.toThrow("No.");
  expect(fetch).toHaveBeenCalledTimes(1);
});

test("only a restart is called a restart", async () => {
  const fetch = vi.fn(async () => page(422, '{"detail":[{"msg":"Field required"}]}'));
  vi.stubGlobal("fetch", fetch);
  await expect(api.doubtText("d", "x", "ta-IN")).rejects.toThrow("Something went wrong on my side.");
  expect(fetch).toHaveBeenCalledTimes(1);
});
