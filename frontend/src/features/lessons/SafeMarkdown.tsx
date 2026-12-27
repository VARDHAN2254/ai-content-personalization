import type { ReactNode } from "react";

const SAFE_URL_PROTOCOLS = new Set(["https:", "http:"]);

function isSafeHttpUrl(rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl.trim());
    return SAFE_URL_PROTOCOLS.has(parsed.protocol);
  } catch {
    return false;
  }
}

/**
 * Pure-React safe Markdown subset renderer:
 * - ZERO dangerouslySetInnerHTML
 * - Raw HTML tags render strictly as escaped inert text
 * - Links allow ONLY http:// and https:// schemes (javascript:, data:, etc. render as text)
 */
function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const tokens: ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let idx = 0;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      tokens.push(text.slice(lastIndex, match.index));
    }
    const token = match[0];
    if (token.startsWith("**") && token.endsWith("**")) {
      tokens.push(
        <strong key={`${keyPrefix}-b-${idx}`} className="font-semibold text-ink">
          {token.slice(2, -2)}
        </strong>
      );
    } else if (token.startsWith("`") && token.endsWith("`")) {
      tokens.push(
        <code
          key={`${keyPrefix}-c-${idx}`}
          className="rounded border border-paper-border bg-paper-linen px-1.5 py-0.5 font-mono text-xs text-ink"
        >
          {token.slice(1, -1)}
        </code>
      );
    } else {
      const linkMatch = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(token);
      if (linkMatch) {
        const [, label, href] = linkMatch;
        if (label && href && isSafeHttpUrl(href)) {
          tokens.push(
            <a
              key={`${keyPrefix}-a-${idx}`}
              href={href.trim()}
              target="_blank"
              rel="noopener noreferrer"
              className="font-medium text-pine underline underline-offset-2 hover:text-pine-hover"
            >
              {label}
            </a>
          );
        } else {
          tokens.push(<span key={`${keyPrefix}-blocked-${idx}`}>{label ?? token}</span>);
        }
      } else {
        tokens.push(token);
      }
    }
    lastIndex = pattern.lastIndex;
    idx += 1;
  }

  if (lastIndex < text.length) {
    tokens.push(text.slice(lastIndex));
  }
  return tokens;
}

export function SafeMarkdown({ content }: { content: string }) {
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let listItems: string[] = [];

  const flushList = (key: string) => {
    if (listItems.length === 0) return;
    blocks.push(
      <ul key={key} className="my-3 list-disc space-y-1.5 pl-6 text-ink/90">
        {listItems.map((item, idx) => (
          <li key={`${key}-li-${idx}`} className="leading-relaxed">
            {renderInline(item, `${key}-li-${idx}`)}
          </li>
        ))}
      </ul>
    );
    listItems = [];
  };

  lines.forEach((rawLine, idx) => {
    const line = rawLine.trim();
    if (!line) {
      flushList(`list-${idx}`);
      return;
    }
    if (line.startsWith("- ") || line.startsWith("* ")) {
      listItems.push(line.slice(2));
      return;
    }
    flushList(`list-${idx}`);
    if (line.startsWith("### ")) {
      blocks.push(
        <h3 key={`h3-${idx}`} className="mt-6 text-base font-semibold text-ink">
          {renderInline(line.slice(4), `h3-${idx}`)}
        </h3>
      );
    } else if (line.startsWith("## ")) {
      blocks.push(
        <h2 key={`h2-${idx}`} className="mt-7 text-2xl font-medium text-ink">
          {renderInline(line.slice(3), `h2-${idx}`)}
        </h2>
      );
    } else if (line.startsWith("# ")) {
      blocks.push(
        <h1 key={`h1-${idx}`} className="text-3xl font-medium text-ink">
          {renderInline(line.slice(2), `h1-${idx}`)}
        </h1>
      );
    } else {
      blocks.push(
        <p key={`p-${idx}`} className="mt-3 leading-7 text-ink/90">
          {renderInline(line, `p-${idx}`)}
        </p>
      );
    }
  });
  flushList("list-end");

  return <article className="space-y-1">{blocks}</article>;
}
