import React from "react";

const INLINE_CODE_RE = /`([^`\n]+)`/g;
const INLINE_BOLD_RE = /\*\*([^\n*]+?)\*\*/g;

function renderBoldSegments(text: string, keyPrefix: string): React.ReactNode[] {
  const nodes: React.ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  INLINE_BOLD_RE.lastIndex = 0;

  while ((match = INLINE_BOLD_RE.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }
    nodes.push(<strong key={`${keyPrefix}-b-${match.index}`}>{match[1]}</strong>);
    lastIndex = match.index + match[0].length;
  }
  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }
  return nodes;
}

export function InlineText({ text }: { text: string }) {
  const parts: React.ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  INLINE_CODE_RE.lastIndex = 0;

  while ((match = INLINE_CODE_RE.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(...renderBoldSegments(text.slice(lastIndex, match.index), `t-${lastIndex}`));
    }
    parts.push(<code key={`c-${match.index}`}>{match[1]}</code>);
    lastIndex = match.index + match[0].length;
  }
  if (lastIndex < text.length) {
    parts.push(...renderBoldSegments(text.slice(lastIndex), `t-${lastIndex}`));
  }

  return <>{parts}</>;
}
