import { readdirSync, readFileSync } from 'node:fs';
import { join, relative } from 'node:path';

import ts from 'typescript';

const HAN = /[\u3400-\u9fff]/;

export type CjkKind = 'jsx-text' | 'jsx-attr' | 'call-arg' | 'string' | 'template';

export interface CjkHit {
  file: string;
  line: number;
  kind: CjkKind;
  text: string;
  /** Callee name for call-arg hits (e.g. toast.error, log.warn). */
  callee?: string;
}

/** Developer-only logging: never shown to the player. */
const DEV_LOG_CALLEES = /^(log|logger|loggers|console)(\.|$)|^(warn|addDebugLog)$/;

/** Directories whose Chinese is data, not UI text. */
const SKIP_DIRS = ['i18n', 'data', 'utils'];

export function listSourceFiles(srcRoot: string): string[] {
  const out: string[] = [];
  const walk = (dir: string) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = join(dir, entry.name);
      if (entry.isDirectory()) {
        const rel = relative(srcRoot, full).replace(/\\/g, '/');
        if (SKIP_DIRS.includes(rel)) continue;
        walk(full);
      } else if (/\.(ts|tsx)$/.test(entry.name)) {
        out.push(full);
      }
    }
  };
  walk(srcRoot);
  return out.sort();
}

function calleeText(node: ts.Node): string | undefined {
  let cur: ts.Node | undefined = node.parent;
  while (cur) {
    if (ts.isCallExpression(cur)) {
      return cur.expression.getText().replace(/\s+/g, '');
    }
    if (ts.isBlock(cur) || ts.isSourceFile(cur) || ts.isJsxElement(cur)) return undefined;
    cur = cur.parent;
  }
  return undefined;
}

/** Collect Chinese string/JSX/template literals; comments are ignored by the AST. */
export function scanFile(path: string, srcRoot: string): CjkHit[] {
  const text = readFileSync(path, 'utf8');
  const sf = ts.createSourceFile(
    path,
    text,
    ts.ScriptTarget.ES2020,
    true,
    path.endsWith('.tsx') ? ts.ScriptKind.TSX : ts.ScriptKind.TS,
  );
  const file = relative(srcRoot, path).replace(/\\/g, '/');
  const hits: CjkHit[] = [];
  const add = (node: ts.Node, kind: CjkKind, value: string, callee?: string) => {
    if (!HAN.test(value)) return;
    const line = sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1;
    hits.push({ file, line, kind, text: value.replace(/\s+/g, ' ').trim().slice(0, 80), callee });
  };
  const visit = (node: ts.Node) => {
    if (ts.isJsxText(node)) {
      add(node, 'jsx-text', node.getText(sf));
    } else if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
      if (ts.isJsxAttribute(node.parent)) add(node, 'jsx-attr', node.text);
      else if (ts.isImportDeclaration(node.parent) || ts.isExportDeclaration(node.parent)) return;
      else {
        const callee = calleeText(node);
        add(node, callee ? 'call-arg' : 'string', node.text, callee);
      }
    } else if (ts.isTemplateExpression(node)) {
      const parts = [node.head.text, ...node.templateSpans.map((s) => s.literal.text)].join('${}');
      add(node, 'template', parts, calleeText(node));
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
  return hits;
}

export function isDevLogCallee(callee: string | undefined): boolean {
  return !!callee && DEV_LOG_CALLEES.test(callee);
}

export function scanSource(srcRoot: string): CjkHit[] {
  return listSourceFiles(srcRoot).flatMap((f) => scanFile(f, srcRoot));
}
