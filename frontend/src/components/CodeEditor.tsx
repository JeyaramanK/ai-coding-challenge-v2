import Editor, { loader, type OnMount } from "@monaco-editor/react";
import * as monaco from "monaco-editor";
import EditorWorker from "monaco-editor/editor/editor.worker?worker";
import { useTheme } from "./Shell";

// Bundle Monaco locally (no CDN), so the demo works offline.
(self as unknown as { MonacoEnvironment: unknown }).MonacoEnvironment = { getWorker: () => new EditorWorker() };
loader.config({ monaco });

monaco.editor.defineTheme("pf-dark", {
  base: "vs-dark", inherit: true, rules: [],
  colors: { "editor.background": "#141414", "editor.lineHighlightBackground": "#1c1c1c", "editorLineNumber.foreground": "#555555", "editorGutter.background": "#141414" },
});
monaco.editor.defineTheme("pf-light", {
  base: "vs", inherit: true, rules: [],
  colors: { "editor.background": "#ffffff", "editor.lineHighlightBackground": "#f4f4f0" },
});

interface Props {
  value: string;
  lang: string;
  readOnly?: boolean;
  onChange?: (v: string) => void;
  onPaste?: (text: string) => void;
  height?: string;
}

export function CodeEditor({ value, lang, readOnly, onChange, onPaste, height = "100%" }: Props) {
  const theme = useTheme();
  const mount: OnMount = (editor) => {
    if (onPaste) {
      editor.onDidPaste((e) => {
        const text = editor.getModel()?.getValueInRange(e.range) ?? "";
        onPaste(text);
      });
    }
  };
  return (
    <Editor
      height={height}
      language={lang === "python" ? "python" : "javascript"}
      value={value}
      theme={theme === "dark" ? "pf-dark" : "pf-light"}
      onChange={(v) => onChange?.(v ?? "")}
      onMount={mount}
      options={{
        readOnly, minimap: { enabled: false }, fontSize: 14, fontFamily: "DM Mono, ui-monospace, Menlo, Consolas, monospace",
        lineHeight: 22, scrollBeyondLastLine: false, padding: { top: 14 }, tabSize: lang === "python" ? 4 : 2,
        renderLineHighlight: "line", smoothScrolling: true, automaticLayout: true, wordWrap: "on",
      }}
    />
  );
}
