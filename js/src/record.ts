import { createHash } from "node:crypto";
import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import type { Json } from "./encode.js";

/** Where a call is: 1-based, with the column in UTF-16 units, as the engine reports it. */
export interface Position {
  path: string;
  line: number;
  column: number;
}

export interface Observation {
  status: "missing" | "mismatch" | "unsupported" | "passed";
  detail: string;
  expected?: Json;
  actual?: Json;
}

export interface StoredFile {
  path: string;
  data: Buffer | null;
}

const FRAME = /^at (?:async )?(?:.*? \((.+)\)|(.+))$/;
const PLACE = /^(.+):(\d+):(\d+)$/;
const WORKER = `js-${process.pid}-${Math.random().toString(36).slice(2, 8)}`;

/** The run directory `xpt test` created, or undefined when the tests run without it. */
export function runDirectory(): string | undefined {
  return process.env.XPT_RUN_DIR || undefined;
}

/** The position of the call to `callee`, from the frame just outside it. */
export function callerOf(callee: (...args: never[]) => unknown): Position | undefined {
  const holder: { stack?: string } = {};
  Error.captureStackTrace(holder, callee);
  for (const line of (holder.stack ?? "").split("\n").slice(1)) {
    const frame = FRAME.exec(line.trim());
    const [, path, row, column] = PLACE.exec(frame?.[1] ?? frame?.[2] ?? "") ?? [];
    if (path) {
      const file = path.startsWith("file://") ? fileURLToPath(path) : path;
      return { path: file.replace(/\?.*$/, ""), line: Number(row), column: Number(column) };
    }
  }
  return undefined;
}

export function readStored(at: Position | undefined, name: string): StoredFile {
  const path = resolve(at ? dirname(at.path) : ".", name);
  return { path, data: existsSync(path) ? readFileSync(path) : null };
}

/** What each call site has done so far, to record a pass where another case failed. */
const sites = new Map<string, { passed?: Json; failed: boolean }>();

/**
 * Note a passing call. A call that passes for one case and fails for another has no value that
 * suits both, and the run shows that only if it holds the pass too.
 */
export function pass(at: Position | undefined, expected: Json, stored?: StoredFile): void {
  if (runDirectory() === undefined || at === undefined) return;
  const seen = siteOf(at, stored);
  const known = seen.passed !== undefined;
  seen.passed = expected;
  if (seen.failed && !known) write(at, passed(expected), stored);
}

function siteOf(at: Position, stored?: StoredFile): { passed?: Json; failed: boolean } {
  const key = `${at.path}:${at.line}:${at.column}:${stored?.path ?? ""}`;
  const seen = sites.get(key) ?? { failed: false };
  sites.set(key, seen);
  return seen;
}

function passed(expected: Json): Observation {
  return { status: "passed", detail: "", expected, actual: expected };
}

/** Append one failed call to the run. Returns whether the run keeps it, so the test runs on. */
export function record(at: Position | undefined, seen: Observation, stored?: StoredFile): boolean {
  if (runDirectory() === undefined || at === undefined) return false;
  const site = siteOf(at, stored);
  if (!site.failed && site.passed !== undefined) write(at, passed(site.passed), stored);
  site.failed = true;
  write(at, seen, stored);
  return true;
}

function write(at: Position, seen: Observation, stored?: StoredFile): void {
  const directory = runDirectory();
  if (directory === undefined) return;
  const site = {
    kind: "position",
    ...at,
    source: saveCopy(directory, readFileSync(at.path)),
    ...(stored && {
      file: stored.path,
      file_copy: stored.data ? saveCopy(directory, stored.data) : "",
    }),
  };
  const run = directory.split(/[\\/]/).at(-1);
  const line = JSON.stringify({ schema_version: 1, run, test: "", site, ...seen });
  appendFileSync(join(directory, `${WORKER}.jsonl`), `${line}\n`);
}

/** Keep a copy of a file as it was during the run, named by its digest. */
function saveCopy(directory: string, data: Buffer): string {
  const digest = createHash("sha256").update(data).digest("hex");
  const copy = join(directory, "sources", digest);
  if (!existsSync(copy)) {
    mkdirSync(dirname(copy), { recursive: true });
    writeFileSync(copy, data);
  }
  return digest;
}
