import { beforeEach, expect as check, test, vi } from "vitest";
import { ExpectationFailed, expect } from "../src/index.js";

beforeEach(() => {
  vi.stubEnv("XPT_RUN_DIR", "");
});

test("equal values pass and others throw with both values", () => {
  expect({ a: [1] }, { a: [1] });
  const failed = (run: () => void) => {
    try {
      run();
    } catch (error) {
      return error;
    }
    return undefined;
  };
  const error = failed(() => expect(1, 2));
  check(error).toBeInstanceOf(ExpectationFailed);
  check(error).toMatchObject({ actual: 1, expected: 2 });
});

test("leaving out the expected value fails, and an undefined one does not", () => {
  check(() => expect(1)).toThrow("expect() has no expected value. Actual: 1.");
  expect(undefined, undefined);
});
