import { canonical, encode, type Json, UnsupportedValue } from "./encode.js";
import { runDirectory } from "./environment.js";
import {
  callerOf,
  type Observation,
  type Position,
  pass,
  readStored,
  record,
  type StoredFile,
} from "./record.js";

export { UnsupportedValue };

/** A failed expect(). Test runners read `actual` and `expected` to print a diff. */
export class ExpectationFailed extends Error {
  constructor(
    message: string,
    readonly actual: unknown,
    readonly expected: unknown,
  ) {
    super(message);
    this.name = "ExpectationFailed";
  }
}

const REVIEW = "Run `xpt test` to review it and accept it.";

/**
 * Fail unless `actual` equals `expected`, compared by value like `toStrictEqual`.
 *
 * Leaving out `expected` always fails, so a new expectation never passes unreviewed. Under
 * `xpt test` a failure is recorded, the test runs on, and xpt reports every failed call.
 * `xpt accept` then writes the actual value in as the second argument.
 */
function check(...args: [actual: unknown, expected?: unknown]): void {
  const at = runDirectory() === undefined ? undefined : callerOf(check);
  const [actual, expected] = args;
  const got = encoded(actual, at);
  const want = args.length > 1 ? encoded(expected, at) : undefined;
  if (got === UNRECORDED || want === UNRECORDED) return;
  compare(actual, got, expected, want, at);
}

/**
 * Like `expect`, with the expected value kept in the file at `path`, beside the test file.
 * A `.json` file holds any value xpt can record, and any other file holds text.
 */
function file(actual: unknown, path: string): void {
  const at = callerOf(file);
  const got = encoded(actual, at);
  if (got === UNRECORDED) return;
  const stored = readStored(at, path);
  if (!path.endsWith(".json") && typeof got !== "string") {
    throw new TypeError(`${path} holds text. Name the file .json to keep any other value.`);
  }
  const text = stored.data?.toString("utf8");
  const want = text === undefined ? undefined : path.endsWith(".json") ? parse(text, path) : text;
  compare(actual, got, want, want, at, stored);
}

export const expect: typeof check & { file: typeof file } = Object.assign(check, { file });

const UNRECORDED = Symbol("a value xpt cannot record");

/** The recorded form of `value`. A value with none fails the test, or the run that records. */
function encoded(value: unknown, at: Position | undefined): Json | typeof UNRECORDED {
  try {
    return encode(value);
  } catch (error) {
    if (error instanceof UnsupportedValue) {
      if (record(at, { status: "unsupported", detail: error.message })) return UNRECORDED;
    }
    throw error;
  }
}

function parse(text: string, path: string): Json {
  try {
    return JSON.parse(text);
  } catch (error) {
    throw new Error(`${path} is not JSON. Delete it and accept the value again.`, { cause: error });
  }
}

function compare(
  actual: unknown,
  got: Json,
  expected: unknown,
  want: Json | undefined,
  at: Position | undefined,
  stored?: StoredFile,
): void {
  if (want !== undefined && canonical(got) === canonical(want)) {
    pass(at, want, stored);
    return;
  }
  const seen: Observation =
    want === undefined
      ? { status: "missing", detail: "", actual: got }
      : { status: "mismatch", detail: "", expected: want, actual: got };
  if (record(at, seen, stored)) return;
  const message =
    want === undefined
      ? `expect() has no expected value. Actual: ${JSON.stringify(got)}. ${REVIEW}`
      : `expect() mismatch. ${REVIEW}`;
  throw new ExpectationFailed(message, actual, expected);
}
