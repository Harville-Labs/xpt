import { expect, test } from "vitest";
import { canonical, encode } from "../src/encode.js";

const same = (a: unknown, b: unknown) => canonical(encode(a)) === canonical(encode(b));

test("key order does not matter in objects, maps and sets", () => {
  expect(same({ a: 1, b: 2 }, { b: 2, a: 1 })).toBe(true);
  expect(same(new Set([1, 2]), new Set([2, 1]))).toBe(true);
  expect(
    same(
      new Map([
        [1, "a"],
        [2, "b"],
      ]),
      new Map([
        [2, "b"],
        [1, "a"],
      ]),
    ),
  ).toBe(true);
});

test("values of different types differ", () => {
  const values = [0, -0, "0", 0n, null, undefined, false, Number.NaN, [], {}, new Map(), new Set()];
  for (const [i, a] of values.entries()) {
    for (const [j, b] of values.entries()) expect(same(a, b), `${i} ${j}`).toBe(i === j);
  }
});

test("an object that looks like a tag is still an object", () => {
  expect(same({ set: [1, 2] }, { set: [2, 1] })).toBe(false);
  expect(same({ dict: [1, 2] }, { dict: [2, 1] })).toBe(false);
  expect(same({ set: [1] }, new Set([1]))).toBe(false);
});

test("an undefined property differs from a missing one", () => {
  expect(same({ a: undefined }, {})).toBe(false);
});

test("values with no literal are refused by path", () => {
  class Cart {}
  const loop: unknown[] = [];
  loop.push(loop);
  expect(() => encode({ a: [new Cart()] })).toThrow('value["a"][0] is a Cart');
  expect(() => encode([() => 1])).toThrow("value[0] is a function");
  class Sub extends Map {}
  class NotFound extends Error {}
  expect(() => encode(new Sub())).toThrow("value is a Sub");
  expect(() => encode(new NotFound("x"))).toThrow("value is a NotFound");
  expect(() => encode(new Error("x", { cause: 1 }))).toThrow("value is an error with a cause");
  expect(() => encode(Buffer.from("x"))).toThrow("value is a Buffer");
  // biome-ignore lint/suspicious/noSparseArray: a hole is the case under test
  expect(() => encode([, 1])).toThrow("value has a hole at [0]");
  expect(() => encode(loop)).toThrow("value[0] contains itself");
  expect(() => encode(new Date(Number.NaN))).toThrow("value is an invalid Date");
  expect(() => encode({ [Symbol("s")]: 1 })).toThrow("value has the key Symbol(s)");
});
