// format-rules — the checks ast-grep can't run without type/scope knowledge (D1, D9 in
// SPEC.md): a type-checked boolean-property naming rule, plus the short-name and
// abbreviation limits CLAUDE.md's Naming rules 1-2 and 5 need. Needs `projectService`
// (a full type check), so this belongs at the commit/CI gate, not the per-edit authoring
// hook (D5). Only registers the `unicorn` plugin — `@typescript-eslint` is expected to
// already be registered by the base config this is spread into.
import unicorn from "eslint-plugin-unicorn";

/** @type {import("eslint").Linter.Config[]} */
export default [
  {
    files: ["**/*.{ts,tsx}"],
    languageOptions: {
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
    plugins: { unicorn },
    rules: {
      // Suffix forms like `muxerStarted` aren't enforceable here — naming-convention
      // matches a selector against one format/prefix/suffix, not prefix-OR-suffix, so
      // only the accepted-prefix half of the ast-grep rule's coverage is expressible.
      "@typescript-eslint/naming-convention": [
        "warn",
        {
          selector: "variable",
          types: ["boolean"],
          format: null,
          prefix: ["is", "has", "are", "can", "should", "did", "will", "was"],
        },
      ],
      "id-length": [
        "warn",
        { min: 4, exceptions: ["id", "ok", "i", "j", "k", "x", "y", "z"], properties: "never" },
      ],
      "unicorn/prevent-abbreviations": [
        "warn",
        { checkFilenames: false, checkProperties: false },
      ],
      // ast-grep's progress-marker rule owns TODO/FIXME comment-text policy (D2) —
      // disabled here so a marker isn't reported twice.
      "no-warning-comments": "off",
    },
  },
];
