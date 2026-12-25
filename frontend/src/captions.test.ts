import { expect, test } from "vitest";
import { ApiError } from "./api";
import { addLine, callError, soFar, type Line } from "./captions";

test("pieces by one speaker become one line", () => {
  let all: Line[] = [];
  for (const [who, text] of [["tutor", "Hi!"], ["tutor", " What shall we study? "], ["you", "Dropout"], ["you", "  "], ["tutor", "Good choice."]] as const) all = addLine(all, who, text);
  expect(all.map(({ who, text }) => ({ who, text }))).toEqual([{ who: "tutor", text: "Hi! What shall we study?" }, { who: "you", text: "Dropout" }, { who: "tutor", text: "Good choice." }]);
});

test("a sentence that is sent again while it grows is written once", () => {
  let all: Line[] = [];
  for (const text of ["What is the learning rate?", "What is the learning rate, and what if it is too large?", "Tell me."]) all = addLine(all, "you", text);
  expect(all.map((l) => l.text)).toEqual(["What is the learning rate, and what if it is too large? Tell me."]);
  expect(addLine(addLine([], "you", "अच्छा, और ओवरफिटिंग क्या होता है?"), "you", "अच्छा, और ओवरफिटिंग क्या होता है? हिंदी में बताइए।")[0].text).toBe("अच्छा, और ओवरफिटिंग क्या होता है? हिंदी में बताइए।");
});

test("a second call knows what was said in the first", () => {
  expect(soFar([])).toBe("");
  expect(soFar([{ who: "you", text: "Dropout?" }, { who: "tutor", text: "It switches off units." }])).toContain("Student: Dropout?\nTutor: It switches off units.");
});

test("only our own words reach the student", () => {
  expect(callError(new Error('Rate limit exceeded. {"error":{"code":"daily_limit","message":"Today\'s calls are \\"used up\\"."}}'))).toBe('Today\'s calls are "used up".');
  expect(callError(new ApiError("offline", "Check your connection."))).toBe("Check your connection.");
  expect(callError(new Error("Invalid response from API: null"))).toMatch(/could not start/);
});
