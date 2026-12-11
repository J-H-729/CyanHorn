// Reads fixed Git blobs from stdin. Uploaded source is parsed as data.
const fs = require("node:fs");
const path = require("node:path");

function loadParserFiles() {
  try {
    return [require.resolve("@vscode/tree-sitter-wasm"), require.resolve("tree-sitter-wasms/out/tree-sitter-rust.wasm")];
  } catch {
    const dir = path.join(__dirname, "../data/cache/rust-index");
    return [path.join(dir, "tree-sitter.js"), path.join(dir, "tree-sitter-rust.wasm")];
  }
}

function byteOffsets(text) {
  // Web Tree-sitter indexes UTF-16 code units. Evidence hashes use original UTF-8 bytes.
  const offsets = new Uint32Array(text.length + 1);
  let index = 0;
  let bytes = 0;
  for (const char of text) {
    index += char.length;
    bytes += Buffer.byteLength(char);
    offsets[index] = bytes;
  }
  return offsets;
}

function definitions(parser, text) {
  const offsets = byteOffsets(text);
  const tree = parser.parse(text);
  try {
    const functions = [];
    const scopes = [];
    for (const item of tree.rootNode.descendantsOfType(["function_item", "call_expression"])) {
      while (scopes.length && item.startIndex >= scopes.at(-1).end) scopes.pop();
      if (item.type === "function_item") {
        const name = item.childForFieldName("name");
        const body = item.childForFieldName("body");
        if (!name || !body) continue;
        const record = {
          name: name.text, start_byte: offsets[item.startIndex], end_byte: offsets[item.endIndex],
          start_line: item.startPosition.row + 1, end_line: item.endPosition.row + Number(item.endPosition.column > 0),
          parse_status: item.hasError ? "partial" : "ok", calls: [],
        };
        // Only free functions directly in a file or module share this lexical scope.
        const scope = item.parent;
        let preceding = item.previousNamedSibling;
        while (preceding && ["line_comment", "block_comment"].includes(preceding.type)) {
          preceding = preceding.previousNamedSibling;
        }
        if ((scope.type === "source_file" || scope.parent?.type === "mod_item") &&
            preceding?.type !== "attribute_item") {
          record.free_scope = offsets[scope.startIndex];
        }
        functions.push(record);
        scopes.push({start: body.startIndex, end: body.endIndex, record});
      } else {
        const owner = scopes.at(-1);
        const target = item.childForFieldName("function");
        if (!owner || item.startIndex < owner.start || !target) continue;
        // Long chained receivers can repeat a large part of the body at each call site.
        const spelling = target.endIndex - target.startIndex <= 256 ? target.text : null;
        owner.record.calls.push({
          callee: spelling, start_line: item.startPosition.row + 1,
          end_line: item.endPosition.row + Number(item.endPosition.column > 0),
        });
      }
    }
    return functions;
  } finally {
    tree.delete();
  }
}

async function main() {
  const [runtime, grammar] = loadParserFiles();
  const { Parser, Language } = require(runtime);
  await Parser.init();
  const parser = new Parser().setLanguage(await Language.load(grammar));
  // One parser per import, including multi-crate workspaces.
  const sources = JSON.parse(fs.readFileSync(0, "utf8"));
  try {
    process.stdout.write(JSON.stringify(sources.map(text => definitions(parser, text))));
  } finally {
    parser.delete();
  }
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
