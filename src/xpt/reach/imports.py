"""What a TypeScript or JavaScript file imports, read from its text, and the file each import
names. An import that can't be followed makes its file unknown rather than being dropped."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from xpt.languages.scan import tokens
from xpt.languages.syntax import TYPESCRIPT
from xpt.languages.table import for_path

_STATIC = re.compile(r"\b(?:from|import)\s*([\"'])([^\"'\n]+)\1")
_CALL = re.compile(
    r"\b(import|require(?:\.resolve)?|import\.meta\.resolve"
    r"|(?:vi|jest)\.(?:do)?[mM]ock|(?:vi|jest)\.(?:importActual|importMock|requireActual)"
    r"|mock\.module)\s*(?:<[^()]*>)?\(\s*(?:([\"'`])([^\"'`\n$]+)\2\s*[,)]|(?=\S))"
)
_URL = re.compile(r"\bnew\s+URL\(\s*([\"'`])([^\"'`\n$]+)\1\s*,\s*import\.meta\.url")
_GLOB = re.compile(r"\bimport\.meta\.glob\b")
_JSX_SOURCE = re.compile(r"@jsxImportSource\s+(\S+)")
_SUFFIXES = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs", ".json")
_COMPILED = {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".mjs": (".mts",), ".cjs": (".cts",)}
_BUILTIN = re.compile(r"(?:node|bun|cloudflare|deno|data|https?):|bun$")
_NODE = frozenset(
    "assert async_hooks buffer child_process cluster console constants crypto dgram diagnostics_channel "
    "dns domain events fs http http2 https inspector module net os path perf_hooks process punycode "
    "querystring readline repl stream string_decoder sys timers tls trace_events tty url util v8 vm "
    "wasi worker_threads zlib".split()
)


@dataclass(frozen=True, slots=True)
class Imports:
    """The files and package directories a file loads, relative to the repository, and why the
    list is incomplete."""

    files: frozenset[str]
    packages: frozenset[str]
    unknown: str | None = None


def specifiers(path: str, text: str) -> tuple[set[str], set[str], str | None]:
    """The module names in `text`, the `new URL` ones, which may be no module, and an import
    whose name is computed."""
    code = _without_comments(path, text)
    found = {m[2] for m in _STATIC.finditer(code)}
    unknown = "import.meta.glob" if _GLOB.search(code) else None
    for call in _CALL.finditer(code):
        if call[3]:
            found.add(call[3])
        else:
            unknown = f"{call[1]}() with a computed name"
    for source in _JSX_SOURCE.findall(text):
        found |= {f"{source}/jsx-runtime", f"{source}/jsx-dev-runtime"}
    return found, {m[2] for m in _URL.finditer(code)}, unknown


def _without_comments(path: str, text: str) -> str:
    language = for_path(path)
    if language is None:
        return text
    parts, at = [], 0
    for token in tokens(text, language.syntax):
        if token.kind == "comment":
            parts += [text[at : token.start], " "]
            at = token.end
    return "".join([*parts, text[at:]])


@dataclass
class Resolver:
    """Finds the file a module name means, as Vite and Bun do, with `paths` from tsconfig.json.
    `aliased` is the text of the configuration that may define other aliases."""

    root: Path
    aliased: str = ""
    _paths: dict[Path, list[tuple[str, Path]]] = field(default_factory=dict)

    def imports(self, path: str, text: str) -> Imports:
        names, urls, unknown = specifiers(path, text)
        files: set[str] = set()
        packages: set[str] = set()
        for name in sorted(names):
            hit = self.resolve(path, name)
            if hit is None:
                unknown = unknown or f"{name}, which xpt can't find"
            elif isinstance(hit, _Package):
                packages.add(hit.directory)
            elif hit:
                files.add(hit)
        for name in urls:
            named = Path(os.path.normpath((self.root / path).parent / name))
            if named.is_file() and named.is_relative_to(self.root):
                files.add(named.relative_to(self.root).as_posix())
        return Imports(frozenset(files), frozenset(packages), unknown)

    def resolve(self, importer: str, name: str) -> str | _Package | None:
        """The file `name` means, "" for code outside the repository's own, or None."""
        name = name.split("?", 1)[0]
        directory = (self.root / importer).parent
        if _BUILTIN.match(name) or name.split("/")[0] in _NODE:
            return ""
        if name.startswith((".", "/")):
            base = self.root / name[1:] if name.startswith("/") else directory / name
            return self._file(base)
        for prefix, target in self._aliases(directory):
            head, star, tail = prefix.partition("*")
            if name == prefix or (star and name.startswith(head) and name.endswith(tail)):
                middle = name[len(head) : len(name) - len(tail)] if star else ""
                if hit := self._file(Path(str(target).replace("*", middle))):
                    return hit
        return self._package(directory, name)

    def _file(self, base: Path) -> str | None:
        base = Path(os.path.normpath(base))
        stem, suffix = base.with_suffix(""), base.suffix
        candidates = [
            base,
            *(Path(f"{stem}{s}") for s in _COMPILED.get(suffix, ())),
            *(Path(f"{base}{s}") for s in _SUFFIXES),
            *(base / f"index{s}" for s in _SUFFIXES),
        ]
        hit = next((c for c in candidates if c.is_file()), None)
        if hit is None:
            return None
        return hit.relative_to(self.root).as_posix() if hit.is_relative_to(self.root) else ""

    def _package(self, directory: Path, name: str) -> str | _Package | None:
        parts = name.split("/")
        package = "/".join(parts[: 2 if name.startswith("@") else 1])
        if re.search(
            rf"[\"'`]{re.escape(package)}(?:/[^\"'`]*)?[\"'`]\s*:|find:\s*[\"'`]{re.escape(package)}",
            self.aliased,
        ):
            return None
        for above in self._up(directory):
            manifest = above / "package.json"
            if manifest.is_file():
                data = _json(manifest)
                own = data.get("imports") if name.startswith("#") else None
                target = own.get(name) if isinstance(own, dict) else None
                if isinstance(target, str) and target.startswith("."):
                    return self._file(above / target)
                if name.startswith("#") or data.get("name") == package:
                    return _Package(self._relative(above))
            if (installed := above / "node_modules" / package).is_dir():
                real = Path(os.path.realpath(installed))
                root = Path(os.path.realpath(self.root))
                if real.is_relative_to(root) and "node_modules" not in real.parts:
                    return _Package(real.relative_to(root).as_posix())
                return ""
            if (above / "node_modules" / f"@types/{package}").is_dir():
                return ""
        return None

    def _relative(self, directory: Path) -> str:
        return directory.relative_to(self.root).as_posix()

    def _up(self, directory: Path) -> Iterator[Path]:
        return (d for d in (directory, *directory.parents) if d.is_relative_to(self.root))

    def _aliases(self, directory: Path) -> list[tuple[str, Path]]:
        config = next(
            (d / "tsconfig.json" for d in self._up(directory) if (d / "tsconfig.json").is_file()),
            None,
        )
        if config is None:
            return []
        if config not in self._paths:
            self._paths[config] = _tsconfig_paths(config, 5)
        return self._paths[config]


@dataclass(frozen=True, slots=True)
class _Package:
    directory: str


def _tsconfig_paths(config: Path, depth: int) -> list[tuple[str, Path]]:
    data = _json(config)
    options = data.get("compilerOptions")
    options = options if isinstance(options, dict) else {}
    paths = options.get("paths")
    if isinstance(paths, dict):
        base = config.parent / str(options.get("baseUrl", "."))
        return [
            (str(alias), base / str(target))
            for alias, targets in paths.items()
            if isinstance(targets, list)
            for target in targets
        ]
    extends = data.get("extends")
    for parent in extends if isinstance(extends, list) else [extends]:
        if isinstance(parent, str) and parent.startswith(".") and depth:
            file = config.parent / parent
            file = file if file.suffix == ".json" else Path(f"{file}.json")
            if found := _tsconfig_paths(file, depth - 1):
                return found
    return []


def _json(path: Path) -> Mapping[str, object]:
    """A JSON file that may hold comments and trailing commas, {} when it can't be read."""
    try:
        text = path.read_text(encoding="utf-8")
        parts, at = [], 0
        for token in tokens(text, TYPESCRIPT):
            if token.kind == "comment":
                parts.append(text[at : token.start])
                at = token.end
        data = json.loads(re.sub(r",(\s*[}\]])", r"\1", "".join([*parts, text[at:]])))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
