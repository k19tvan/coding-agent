export interface Token {
  type:
    | "keyword"
    | "string"
    | "comment"
    | "number"
    | "function"
    | "decorator"
    | "boolean"
    | "operator"
    | "punctuation"
    | "key"
    | "plain";
  text: string;
}

const PYTHON_KEYWORDS = new Set([
  "and", "as", "assert", "async", "await", "break", "class", "continue", "def",
  "del", "elif", "else", "except", "finally", "for", "from", "global", "if",
  "import", "in", "is", "lambda", "nonlocal", "not", "or", "pass", "raise",
  "return", "try", "while", "with", "yield", "match", "case", "self", "cls",
]);

const JS_TS_KEYWORDS = new Set([
  "abstract", "any", "as", "async", "await", "boolean", "break", "case", "catch",
  "class", "const", "constructor", "continue", "debugger", "declare", "default",
  "delete", "do", "else", "enum", "export", "extends", "finally", "for", "from",
  "function", "get", "if", "implements", "import", "in", "instanceof", "interface",
  "let", "module", "namespace", "new", "number", "of", "private", "protected",
  "public", "readonly", "return", "set", "static", "string", "super", "switch",
  "symbol", "this", "throw", "try", "type", "typeof", "unknown", "var", "void",
  "while", "with", "yield",
]);

export function tokenizeLine(line: string, language: string): Token[] {
  const lang = (language || "").toLowerCase();
  if (lang === "python") {
    return tokenizePython(line);
  }
  if (lang === "json") {
    return tokenizeJson(line);
  }
  if (lang === "javascript" || lang === "typescript" || lang === "jsx" || lang === "tsx") {
    return tokenizeJsTs(line);
  }
  if (lang === "markdown" || lang === "md") {
    return tokenizeMarkdown(line);
  }
  return [{ type: "plain", text: line }];
}

function tokenizePython(line: string): Token[] {
  const tokens: Token[] = [];
  let i = 0;
  const len = line.length;

  while (i < len) {
    // Comment
    if (line[i] === "#") {
      tokens.push({ type: "comment", text: line.slice(i) });
      break;
    }

    // Decorator
    if (line[i] === "@" && (i === 0 || /^\s+$/.test(line.slice(0, i)))) {
      const match = line.slice(i).match(/^@[A-Za-z0-9_.]+/);
      if (match) {
        tokens.push({ type: "decorator", text: match[0] });
        i += match[0].length;
        continue;
      }
    }

    // Strings (triple quotes first)
    if (line.startsWith('"""', i) || line.startsWith("'''", i)) {
      const q = line.slice(i, i + 3);
      const end = line.indexOf(q, i + 3);
      if (end !== -1) {
        tokens.push({ type: "string", text: line.slice(i, end + 3) });
        i = end + 3;
      } else {
        tokens.push({ type: "string", text: line.slice(i) });
        break;
      }
      continue;
    }

    // Regular strings
    if (line[i] === '"' || line[i] === "'") {
      const q = line[i];
      let j = i + 1;
      let escaped = false;
      while (j < len) {
        if (escaped) {
          escaped = false;
        } else if (line[j] === "\\") {
          escaped = true;
        } else if (line[j] === q) {
          j++;
          break;
        }
        j++;
      }
      tokens.push({ type: "string", text: line.slice(i, j) });
      i = j;
      continue;
    }

    // Numbers
    const numMatch = line.slice(i).match(/^[0-9]+(\.[0-9]+)?\b/);
    if (numMatch && (i === 0 || !/[A-Za-z0-9_]/.test(line[i - 1]))) {
      tokens.push({ type: "number", text: numMatch[0] });
      i += numMatch[0].length;
      continue;
    }

    // Identifiers and keywords
    const idMatch = line.slice(i).match(/^[A-Za-z_][A-Za-z0-9_]*/);
    if (idMatch) {
      const word = idMatch[0];
      if (PYTHON_KEYWORDS.has(word)) {
        tokens.push({ type: "keyword", text: word });
      } else if (word === "True" || word === "False" || word === "None") {
        tokens.push({ type: "boolean", text: word });
      } else if (i + word.length < len && line[i + word.length] === "(") {
        tokens.push({ type: "function", text: word });
      } else {
        tokens.push({ type: "plain", text: word });
      }
      i += word.length;
      continue;
    }

    // Operators & Punctuation
    if (/[=+\-*/%&|^~<>!]/.test(line[i])) {
      tokens.push({ type: "operator", text: line[i] });
      i++;
      continue;
    }

    if (/[:;,(){}[\]]/.test(line[i])) {
      tokens.push({ type: "punctuation", text: line[i] });
      i++;
      continue;
    }

    // Whitespace or plain characters
    tokens.push({ type: "plain", text: line[i] });
    i++;
  }

  return tokens;
}

function tokenizeJsTs(line: string): Token[] {
  const tokens: Token[] = [];
  let i = 0;
  const len = line.length;

  while (i < len) {
    // Single line comment
    if (line.startsWith("//", i)) {
      tokens.push({ type: "comment", text: line.slice(i) });
      break;
    }

    // Strings
    if (line[i] === '"' || line[i] === "'" || line[i] === "`") {
      const q = line[i];
      let j = i + 1;
      let escaped = false;
      while (j < len) {
        if (escaped) {
          escaped = false;
        } else if (line[j] === "\\") {
          escaped = true;
        } else if (line[j] === q) {
          j++;
          break;
        }
        j++;
      }
      tokens.push({ type: "string", text: line.slice(i, j) });
      i = j;
      continue;
    }

    // Numbers
    const numMatch = line.slice(i).match(/^[0-9]+(\.[0-9]+)?\b/);
    if (numMatch && (i === 0 || !/[A-Za-z0-9_]/.test(line[i - 1]))) {
      tokens.push({ type: "number", text: numMatch[0] });
      i += numMatch[0].length;
      continue;
    }

    // Identifiers and keywords
    const idMatch = line.slice(i).match(/^[A-Za-z_$][A-Za-z0-9_$]*/);
    if (idMatch) {
      const word = idMatch[0];
      if (JS_TS_KEYWORDS.has(word)) {
        tokens.push({ type: "keyword", text: word });
      } else if (word === "true" || word === "false" || word === "null" || word === "undefined") {
        tokens.push({ type: "boolean", text: word });
      } else if (i + word.length < len && line[i + word.length] === "(") {
        tokens.push({ type: "function", text: word });
      } else {
        tokens.push({ type: "plain", text: word });
      }
      i += word.length;
      continue;
    }

    if (/[=+\-*/%&|^~<>!?:]/.test(line[i])) {
      tokens.push({ type: "operator", text: line[i] });
      i++;
      continue;
    }

    if (/[;,(){}[\]]/.test(line[i])) {
      tokens.push({ type: "punctuation", text: line[i] });
      i++;
      continue;
    }

    tokens.push({ type: "plain", text: line[i] });
    i++;
  }

  return tokens;
}

function tokenizeJson(line: string): Token[] {
  const tokens: Token[] = [];
  let i = 0;
  const len = line.length;

  while (i < len) {
    if (line[i] === '"') {
      let j = i + 1;
      let escaped = false;
      while (j < len) {
        if (escaped) {
          escaped = false;
        } else if (line[j] === "\\") {
          escaped = true;
        } else if (line[j] === '"') {
          j++;
          break;
        }
        j++;
      }
      const text = line.slice(i, j);
      // Check if it's a key (followed by optional spaces then colon)
      const rest = line.slice(j).trimStart();
      if (rest.startsWith(":")) {
        tokens.push({ type: "key", text });
      } else {
        tokens.push({ type: "string", text });
      }
      i = j;
      continue;
    }

    const numMatch = line.slice(i).match(/^-?[0-9]+(\.[0-9]+)?\b/);
    if (numMatch) {
      tokens.push({ type: "number", text: numMatch[0] });
      i += numMatch[0].length;
      continue;
    }

    if (line.startsWith("true", i) || line.startsWith("false", i) || line.startsWith("null", i)) {
      const match = line.slice(i).match(/^(true|false|null)\b/);
      if (match) {
        tokens.push({ type: "boolean", text: match[0] });
        i += match[0].length;
        continue;
      }
    }

    if (/[:{},[\]]/.test(line[i])) {
      tokens.push({ type: "punctuation", text: line[i] });
      i++;
      continue;
    }

    tokens.push({ type: "plain", text: line[i] });
    i++;
  }

  return tokens;
}

function tokenizeMarkdown(line: string): Token[] {
  if (line.startsWith("#")) {
    return [{ type: "keyword", text: line }];
  }
  if (line.startsWith("```") || line.startsWith("`")) {
    return [{ type: "string", text: line }];
  }
  if (line.startsWith(">")) {
    return [{ type: "comment", text: line }];
  }
  if (line.startsWith("- ") || line.startsWith("* ") || /^[0-9]+\.\s/.test(line)) {
    return [{ type: "operator", text: line.slice(0, 3) }, { type: "plain", text: line.slice(3) }];
  }
  return [{ type: "plain", text: line }];
}

