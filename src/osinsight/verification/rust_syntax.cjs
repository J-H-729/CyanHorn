// Reads fixed Git blobs from stdin. Uploaded source is parsed as data.
const fs = require("node:fs");
const path = require("node:path");

function loadParserFiles() {
  const root = path.resolve(__dirname, "../../..");
  const paths = [path.join(root, "scripts"), __dirname];
  try {
    return [require.resolve("@vscode/tree-sitter-wasm", {paths}),
            require.resolve("tree-sitter-wasms/out/tree-sitter-rust.wasm", {paths})];
  } catch {
    const dir = path.join(root, "data/cache/rust-index");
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

function importBindings(argument) {
  const bindings = [];
  const pending = [{node: argument, prefix: ""}];
  while (pending.length) {
    const {node, prefix} = pending.pop();
    if (!node) return [null];
    if (node.type === "scoped_use_list" || node.type === "use_list") {
      const list = node.type === "use_list" ? node : node.childForFieldName("list");
      const head = node.childForFieldName("path");
      if (!list || (node.type === "scoped_use_list" && !head)) return [null];
      const base = head ? prefix + head.text.replace(/\s*::\s*/g, "::") + "::" : prefix;
      for (const child of list.namedChildren) {
        if (!["line_comment", "block_comment"].includes(child.type)) pending.push({node: child, prefix: base});
      }
      continue;
    }
    const aliased = node.type === "use_as_clause";
    const path = aliased ? node.childForFieldName("path") : node;
    const alias = aliased ? node.childForFieldName("alias") : null;
    if (!["identifier", "scoped_identifier", "self"].includes(path?.type)) return [null];
    // In a group, "self as masks" binds the prefix module itself.
    const full = path.type === "self" ? prefix.slice(0, -2) : prefix + path.text.replace(/\s*::\s*/g, "::");
    if (!/^[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*$/.test(full)) return [null];
    const name = alias?.text || full.split("::").at(-1);
    if (!/^[A-Za-z_]\w*$/.test(name)) return [null];
    bindings.push({name, path: full, line: (alias || path).startPosition.row + 1});
  }
  return bindings;
}

// Only direct items can bind a child module or a free function in this file.
function moduleFacts(parser, text) {
  const tree = parser.parse(text);
  try {
    const root = tree.rootNode;
    if (root.hasError) return null;
    const offsets = byteOffsets(text);
    const facts = {modules: [], functions: [], imports: []};
    let attributed = false;
    for (const item of root.namedChildren) {
      if (["line_comment", "block_comment"].includes(item.type)) continue;
      if (item.type === "attribute_item") {
        if (!/^#\[inline(?:\((?:always|never)\))?\]$/.test(item.text)) attributed = true;
        continue;
      }
      const name = item.childForFieldName("name")?.text;
      if (item.type === "mod_item") {
        facts.modules.push({name, external: !attributed && !item.childForFieldName("body")});
      } else if (item.type === "function_item") {
        const visibility = item.namedChildren.find(child => child.type === "visibility_modifier")?.text;
        facts.functions.push({name, start: attributed ? null : offsets[item.startIndex],
                              visible: ["pub", "pub(crate)", "pub(super)"].includes(visibility?.replace(/\s+/g, ""))});
      } else if (item.type === "use_declaration") {
        for (const binding of attributed ? [null] : importBindings(item.childForFieldName("argument"))) {
          facts.imports.push(binding);
        }
      } else if (item.type === "inner_attribute_item" && /\b(?:path|cfg|cfg_attr)\b/.test(item.text)) {
        return null;
      }
      attributed = false;
    }
    return facts;
  } finally {
    tree.delete();
  }
}

async function main(parse = definitions) {
  const [runtime, grammar] = loadParserFiles();
  const { Parser, Language } = require(runtime);
  await Parser.init();
  const parser = new Parser().setLanguage(await Language.load(grammar));
  // One parser per import, including multi-crate workspaces.
  const sources = JSON.parse(fs.readFileSync(0, "utf8"));
  try {
    process.stdout.write(JSON.stringify(sources.map(text => parse(parser, text))));
  } finally {
    parser.delete();
  }
}

module.exports = {main};
if (require.main === module) {
  main(moduleFacts).catch(error => { console.error(error.message); process.exitCode = 1; });
}
