import { expect, test } from "vitest";
import { ANSWER_SECONDS, clock, MAX_SECONDS, micError, pickType } from "./recording";

test("picks a format the browser can record", () => {
  expect(pickType(() => true)).toBe("audio/webm;codecs=opus");
  expect(pickType((t) => t === "audio/mp4")).toBe("audio/mp4");
  expect(pickType(() => false)).toBeUndefined();
});
test("a doubt stays under the 30-second limit, and an answer can take a minute and a half", () => {
  expect(MAX_SECONDS).toBeLessThan(30);
  expect(clock(MAX_SECONDS)).toBe("0:28");
  expect(clock(ANSWER_SECONDS)).toBe("1:30");
});
test("explains a blocked microphone", () => {
  expect(micError(new DOMException("", "NotAllowedError"))).toContain("blocked");
  expect(micError(new Error("x"))).toContain("Try again");
});
