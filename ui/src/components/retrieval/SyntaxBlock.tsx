import type { ComponentProps } from 'react'
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter'
import { oneLight, oneDark } from 'react-syntax-highlighter/dist/cjs/styles/prism'

/** Loaded only when an answer contains a fenced code block. */
export default function SyntaxBlock({ theme, ...props }: ComponentProps<typeof SyntaxHighlighter> & { theme: string }) {
  return <SyntaxHighlighter style={theme === 'dark' ? oneDark : oneLight} {...props} />
}
