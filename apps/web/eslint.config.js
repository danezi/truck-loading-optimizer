// ESLint flat configuration of the web app (CLAUDE.md sections 4, 7 and 8b).
// Type-aware strict rules, React hooks rules, and TSDoc on every exported symbol.
import js from "@eslint/js";
import jsdoc from "eslint-plugin-jsdoc";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

import { noRawColour } from "./eslint-rules/no-raw-colour.ts";

export default tseslint.config(
  // public/theme-init.js is a 15-line classic script served as is (no TypeScript project).
  {
    ignores: [
      "dist",
      "coverage",
      "playwright-report",
      "storybook-static",
      "test-results",
      "src/api/schema.d.ts",
      "public",
      // Mock-ups for the choice of a visual direction: plain scripts with palettes of their own.
      "design",
    ],
  },
  js.configs.recommended,
  tseslint.configs.strictTypeChecked,
  tseslint.configs.stylisticTypeChecked,
  {
    languageOptions: {
      globals: globals.browser,
      parserOptions: {
        // Three programs: browser code (tsconfig.json), Node-side config and e2e files
        // (tsconfig.node.json), and the service worker (tsconfig.sw.json), so that none of them
        // can use the globals of another by accident.
        project: ["./tsconfig.json", "./tsconfig.node.json", "./tsconfig.sw.json"],
        tsconfigRootDir: import.meta.dirname,
      },
    },
  },
  reactHooks.configs.flat.recommended,
  {
    // Threat T29 (XSS): no HTML sinks. Text reaches the page through React, which escapes it.
    files: ["src/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-syntax": [
        "error",
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message: "No raw HTML (threat T29): render text through React.",
        },
        {
          // The same property spread into an element: <div {...{ dangerouslySetInnerHTML }} />.
          selector: "Property[key.name='dangerouslySetInnerHTML']",
          message: "No raw HTML (threat T29): render text through React.",
        },
        {
          selector: "MemberExpression[property.name=/^(innerHTML|outerHTML|insertAdjacentHTML)$/]",
          message: "No HTML sinks (threat T29): render text through React.",
        },
      ],
    },
  },
  {
    // Zod compiles schemas with `new Function` unless told not to; lib/zod.ts does (CSP, T29).
    // German and French are loaded on demand (ADR-0049): a static import from app code would put
    // them back into the start file, so only tests, stories and test helpers may do it.
    files: ["src/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: [{ name: "zod", message: "Import z from src/lib/zod.ts." }],
          patterns: [
            {
              group: ["**/i18n/resources", "**/locales/de.json", "**/locales/fr.json"],
              message: "German and French load on demand (ADR-0049): use loadTranslations.",
            },
          ],
        },
      ],
    },
  },
  {
    files: [
      "src/i18n/resources.ts",
      "src/**/*.test.{ts,tsx}",
      "src/**/*.stories.tsx",
      "src/test/**/*.{ts,tsx}",
    ],
    rules: {
      "no-restricted-imports": [
        "error",
        { paths: [{ name: "zod", message: "Import z from src/lib/zod.ts." }] },
      ],
    },
  },
  {
    // Colours come from the design tokens only (CLAUDE.md 8c: no hard-coded colours).
    files: ["src/**/*.{ts,tsx}", ".storybook/**/*.{ts,tsx}"],
    ignores: ["src/**/*.test.{ts,tsx}"],
    plugins: { tlo: { rules: { "no-raw-colour": noRawColour } } },
    rules: { "tlo/no-raw-colour": "error" },
  },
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
    // React components take one destructured props object, documented on its interface: the
    // TSDoc says `@param props`, not one tag per property.
    files: ["src/**/*.tsx"],
    rules: {
      "jsdoc/require-param": ["error", { checkDestructured: false }],
      "jsdoc/check-param-names": ["error", { checkDestructured: false }],
    },
  },
  {
    // Tests document themselves through describe/it names.
    files: [
      "src/**/*.test.{ts,tsx}",
      "src/**/*.stories.tsx",
      "src/test/**",
      "e2e/**/*.ts",
      "storybook-tests/**/*.ts",
    ],
    rules: { "jsdoc/require-jsdoc": "off" },
  },
  {
    files: ["eslint.config.js"],
    ...tseslint.configs.disableTypeChecked,
  },
);
