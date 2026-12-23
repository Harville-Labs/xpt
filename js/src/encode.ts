/** A recorded value: plain JSON, with a one-key object where JSON cannot say the type. */
export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };

const ERRORS = new Set([
  "Error",
  "TypeError",
  "RangeError",
  "SyntaxError",
  "ReferenceError",
  "EvalError",
]);

export class UnsupportedValue extends TypeError {
  constructor(path: string, reason: string) {
    super(`${path} ${reason}; xpt cannot record it. Expect a field or a plain copy of it instead.`);
    this.name = "UnsupportedValue";
  }
}

export function encode(value: unknown): Json {
  return walk(value, "value", new Set());
}

function walk(value: unknown, path: string, active: Set<object>): Json {
  switch (typeof value) {
    case "string":
    case "boolean":
      return value;
    case "number":
      return number(value);
    case "bigint":
      return tag("bigint", String(value));
    case "undefined":
      return { ref: "js:undefined" };
    case "object":
      break;
    default:
      throw new UnsupportedValue(path, `is a ${typeof value}`);
  }
  if (value === null) return null;
  if (active.has(value)) throw new UnsupportedValue(path, "contains itself");
  active.add(value);
  try {
    return object(value, path, active);
  } finally {
    active.delete(value);
  }
}

function number(value: number): Json {
  if (Number.isNaN(value)) return { float: "nan" };
  if (!Number.isFinite(value)) return { float: value > 0 ? "inf" : "-inf" };
  return Object.is(value, -0) ? tag("number", "-0") : value;
}

function tag(name: string, value: Json, more: Record<string, Json> = {}): Json {
  return { [`js:${name}`]: { "": value, ...more } };
}

function object(value: object, path: string, active: Set<object>): Json {
  const inside = (item: unknown, step: string) => walk(item, path + step, active);
  const kind = Object.prototype.toString.call(value).slice(8, -1);
  const prototype = Object.getPrototypeOf(value);
  const type: unknown = prototype?.constructor?.name;
  if (kind !== "Object" && kind !== "Error" && kind !== type) {
    throw new UnsupportedValue(path, `is a ${type || kind}`);
  }
  if (Array.isArray(value)) {
    return Array.from(value, (item, i) => {
      if (!(i in value)) throw new UnsupportedValue(path, `has a hole at [${i}]`);
      return inside(item, `[${i}]`);
    });
  }
  if (value instanceof Date || kind === "Date") return date(value as Date, path);
  if (value instanceof RegExp || kind === "RegExp") {
    const { source, flags } = value as RegExp;
    return tag("RegExp", source, flags ? { flags } : {});
  }
  if (value instanceof Map || kind === "Map") {
    const entries = [...(value as Map<unknown, unknown>)];
    const pairs = entries.map(([k, v]): [Json, Json] => [
      inside(k, ".key"),
      inside(v, `[${String(k)}]`),
    ]);
    const named = pairs.every((pair): pair is [string, Json] => typeof pair[0] === "string");
    return tag("Map", named ? fromEntries(pairs) : { dict: pairs });
  }
  if (value instanceof Set || kind === "Set") {
    return { set: [...(value as Set<unknown>)].map((item) => inside(item, ".item")) };
  }
  if (isTypedArray(value)) {
    return tag(
      kind,
      Array.from(value, (item) => inside(item, "")),
    );
  }
  if (value instanceof Error || kind === "Error") return error(value as Error, path);
  return plain(value, path, inside);
}

function isTypedArray(value: object): value is ArrayBufferView & ArrayLike<number | bigint> {
  return ArrayBuffer.isView(value) && !(value instanceof DataView);
}

function date(value: Date, path: string): Json {
  if (Number.isNaN(value.getTime())) throw new UnsupportedValue(path, "is an invalid Date");
  return tag("Date", value.toISOString());
}

function error(value: Error, path: string): Json {
  const type = Object.getPrototypeOf(value)?.constructor?.name;
  if (!ERRORS.has(value.name) || type !== value.name) {
    throw new UnsupportedValue(path, `is a ${type}, which its message alone may not rebuild`);
  }
  const extra = value.cause === undefined ? Object.keys(value)[0] : "cause";
  if (extra !== undefined) throw new UnsupportedValue(path, `is an error with a ${extra}`);
  return tag(value.name, value.message);
}

function plain(value: object, path: string, inside: (item: unknown, step: string) => Json): Json {
  const prototype = Object.getPrototypeOf(value);
  if (prototype !== null && Object.getPrototypeOf(prototype) !== null) {
    const name = prototype.constructor?.name || "class instance";
    throw new UnsupportedValue(path, `is a ${name}`);
  }
  const symbols = Object.getOwnPropertySymbols(value);
  if (symbols.length > 0) throw new UnsupportedValue(path, `has the key ${String(symbols[0])}`);
  const entries = Object.entries(value).map(([k, v]): [string, Json] => [
    k,
    inside(v, `[${JSON.stringify(k)}]`),
  ]);
  return fromEntries(entries);
}

/** An object, tagged when it has one key and so could be taken for a tag itself. */
function fromEntries(entries: [string, Json][]): Json {
  const fields = Object.fromEntries(entries);
  return entries.length === 1 ? { dict: fields } : fields;
}

function fields(value: { [key: string]: Json }): string {
  const keys = Object.keys(value).sort();
  return `{${keys.map((k) => `${JSON.stringify(k)}:${canonical(value[k] as Json)}`).join()}}`;
}

/** Text that is equal exactly when two recorded values are, whatever their key order. */
export function canonical(value: Json): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join()}]`;
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  const keys = Object.keys(value).sort();
  if (keys.length === 1 && Array.isArray(value.set)) {
    return `{"set":[${value.set.map(canonical).sort().join()}]}`;
  }
  if (keys.length === 1 && value.dict !== undefined) {
    const { dict } = value;
    if (Array.isArray(dict)) return `{"dict":[${dict.map(canonical).sort().join()}]}`;
    if (dict !== null && typeof dict === "object") return `{"dict":${fields(dict)}}`;
  }
  return fields(value);
}
