import { existsSync, readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { parseSync } from "rolldown/utils";

const TOOL_DIRECTIVE = /^\s*@ts-expect-error\s*$|^\/\s*<reference\s[^>]*\/>\s*$/;
const SCRIPT_FILE = /\.(ts|tsx|js|jsx|mjs|cjs)$/;
const MARKUP_COMMENT = /<!--/;

export function scriptComments(path, source) {
  const lang = path.endsWith(".tsx") ? "tsx" : path.endsWith(".ts") ? "ts" : "jsx";
  const { comments, errors } = parseSync(path, source, { lang });
  if (errors.length > 0) {
    throw new Error(`${path}: ${errors[0].message}`);
  }
  return comments
    .filter((comment) => !TOOL_DIRECTIVE.test(comment.value))
    .map((comment) => source.slice(0, comment.start).split("\n").length);
}

export function cssComments(source) {
  const lines = [];
  let line = 1;
  let quote = null;
  for (let i = 0; i < source.length; i++) {
    const char = source[i];
    if (char === "\n") line++;
    if (quote) {
      if (char === "\\") i++;
      else if (char === quote) quote = null;
    } else if (char === '"' || char === "'") {
      quote = char;
    } else if (char === "/" && source[i + 1] === "*") {
      lines.push(line);
    }
  }
  return lines;
}

export function commentsIn(path, source) {
  if (SCRIPT_FILE.test(path)) return scriptComments(path, source);
  if (path.endsWith(".css")) return cssComments(source);
  if (path.endsWith(".html")) {
    return source
      .split("\n")
      .flatMap((text, index) => (MARKUP_COMMENT.test(text) ? [index + 1] : []));
  }
  return [];
}

function trackedWebFiles() {
  return execFileSync("git", ["ls-files", "--cached", "--others", "--exclude-standard", "."], {
    encoding: "utf8",
  })
    .split("\n")
    .filter((path) => path && path !== "package-lock.json" && existsSync(path));
}

function selfTest() {
  const cases = [
    ["a.ts", 'const a = "//x"; // why\n', [1]],
    ["a.ts", "/** doc */\nexport const a = 1;\n", [1]],
    ["a.tsx", "const v = <p>http://x {/* j */}</p>;\n", [1]],
    ["a.ts", "// @ts-expect-error\nconst a: number = 'x';\n", []],
    ["a.ts", "// @ts-expect-error because the types lag\nconst a: number = 'x';\n", [1]],
    ["a.ts", 'const re = /a\\/\\/b/; const s = `/* ${1} */`;\n', []],
    ["a.css", 'a { content: "/* no */"; }\n/* yes */\n', [2]],
    ["a.html", "<!-- note -->\n", [1]],
  ];
  for (const [path, source, expected] of cases) {
    const actual = commentsIn(path, source);
    if (JSON.stringify(actual) !== JSON.stringify(expected)) {
      throw new Error(`self-test ${path} ${JSON.stringify(source)}: got ${actual}, want ${expected}`);
    }
  }
}

selfTest();
const offenders = trackedWebFiles().flatMap((path) => {
  const lines = commentsIn(path, readFileSync(path, "utf8"));
  return lines.length > 0 ? [`${path}: lines ${lines.join(", ")}`] : [];
});
if (offenders.length > 0) {
  console.error(`Comments are not allowed (see AGENTS.md):\n${offenders.join("\n")}`);
  process.exit(1);
}
