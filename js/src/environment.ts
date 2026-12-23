/** The run directory `xpt test` created, or undefined when the tests run without it. */
export function runDirectory(): string | undefined {
  return process.env.XPT_RUN_DIR || undefined;
}
