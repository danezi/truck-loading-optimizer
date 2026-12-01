// ESLint flat configuration of the web app (CLAUDE.md sections 4, 7 and 8b).
// Type-aware strict rules, React hooks rules, and TSDoc on every exported symbol.
import js from "@eslint/js";
import jsdoc from "eslint-plugin-jsdoc";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "coverage", "playwright-report", "test-results"] },
  js.configs.recommended,
  tseslint.configs.strictTypeChecked,
  tseslint.configs.stylisticTypeChecked,
  {
    languageOptions: {
      globals: globals.browser,
      parserOptions: {
        // Two programs: browser code (tsconfig.json) and Node-side config and e2e files
        // (tsconfig.node.json), so browser code cannot use Node globals by accident.
        project: ["./tsconfig.json", "./tsconfig.node.json"],
        tsconfigRootDir: import.meta.dirname,
      },
    },
  },
  reactHooks.configs.flat.recommended,
  {
    // Public API documentation: every exported function, class, interface, type alias and
    // constant needs a TSDoc comment; documented parameters and returns must be consistent.
    files: ["src/**/*.{ts,tsx}"],
    ...jsdoc.configs["flat/recommended-typescript-error"],
    rules: {
      ...jsdoc.configs["flat/recommended-typescript-error"].rules,
      "jsdoc/require-jsdoc": [
        "error",
        {
          publicOnly: true,
          require: {
            FunctionDeclaration: true,
            ClassDeclaration: true,
            MethodDefinition: true,
            ArrowFunctionExpression: true,
            FunctionExpression: true,
          },
          contexts: ["TSInterfaceDeclaration", "TSTypeAliasDeclaration", "TSEnumDeclaration"],
        },
      ],
      // TSDoc uses `@throws {Type}` and descriptions after a hyphen.
      "jsdoc/require-hyphen-before-param-description": "error",
      "jsdoc/tag-lines": ["error", "any", { startLines: 1 }],
    },
  },
  {
    // Tests document themselves through describe/it names.
    files: ["src/**/*.test.{ts,tsx}", "e2e/**/*.ts"],
    rules: { "jsdoc/require-jsdoc": "off" },
  },
  {
    files: ["eslint.config.js"],
    ...tseslint.configs.disableTypeChecked,
  },
);
