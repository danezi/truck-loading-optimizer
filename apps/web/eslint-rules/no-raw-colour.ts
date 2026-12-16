/**
 * ESLint rule: no hard-coded colour in the web app (plan step P1.35, CLAUDE.md 8c).
 *
 * Colours live in `src/styles/tokens.css` and are used through token classes (`bg-surface`) or
 * `var(--token)`. The rule reports:
 *
 * - colour values in any string: hex, `rgb()`, `oklch()`, `color-mix()`, ...;
 * - Tailwind palette classes (`text-red-500`, `bg-white`) and named colours in brackets;
 * - literals given to a colour property or attribute (`color: "red"`, `fill="tomato"`,
 *   `color={0xff0000}`), also inside a condition, and named colours in shorthands (`border`);
 * - `new Color("red")` (three.js).
 *
 * Known limit: text such as "Order #1234" looks like a hex colour. Interface texts live in the
 * translation files, so this is rare; links (`href`, `to`) are not checked.
 */
import type { Rule } from "eslint";

const HEX = /(?<![\w&/])#(?:[0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{3,4})(?![\w-])/i;
const COLOUR_FUNCTION =
  /(?<![\w-])(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|color-mix|light-dark)\(/i;
const PALETTE =
  "slate|gray|zinc|neutral|stone|mauve|olive|mist|taupe|red|orange|amber|yellow|lime|green|" +
  "emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose";
const UTILITY =
  "(?:bg|text|border(?:-[xytrblse])?|outline|ring(?:-offset)?|inset-ring|" +
  "(?:inset-|drop-|text-)?shadow|fill|stroke|accent|caret|decoration|divide|placeholder|from|via|to)";
const PALETTE_CLASS = new RegExp(
  `(?<![\\w-])${UTILITY}-(?:(?:${PALETTE})-\\d{2,3}|white|black)(?![\\w-])`,
);
// bg-[red] or [color:red]: a bare word in brackets. Sizes, var() and url() look different.
const NAMED_ARBITRARY = new RegExp(
  `(?<![\\w-])(?:${UTILITY}-\\[(?:color:)?|\\[(?:[a-z-]*color|fill|stroke|background):)[a-z]+\\]`,
  "i",
);

const COLOUR_PROPERTY = /^(?:color|fill|stroke|\w+Color)$/;
const ALLOWED_VALUE =
  /^(?:var\(--[\w-]+\)|url\(#[^)]+\)|currentColor|transparent|inherit|initial|unset|none)$/i;
const SHORTHAND = /^(?:background|backgroundImage|border\w*|outline|boxShadow|textShadow|filter)$/;
const NAMED_COLOUR = new RegExp(
  "(?<![\\w-])(?:black|white|silver|gr[ae]y|red|maroon|crimson|tomato|coral|salmon|orange|gold|" +
    "yellow|khaki|olive|lime|green|teal|turquoise|aqua|cyan|blue|navy|indigo|violet|purple|" +
    "fuchsia|magenta|orchid|plum|pink|beige|ivory|tan|brown|chocolate|sienna|" +
    "(?:dark|light|medium|pale|deep|hot|dodger|royal|steel|slate|sky|sea|forest|fire)[a-z]+)(?![\\w-])",
  "i",
);

// The parts of ESTree, JSX and TypeScript nodes the rule looks at.
interface Expression {
  type: string;
  value?: unknown;
  expression?: unknown;
  consequent?: unknown;
  alternate?: unknown;
  left?: unknown;
  right?: unknown;
  expressions?: unknown[];
  quasis?: { value: { raw: string } }[];
}

function isRawColour(text: string): boolean {
  return [HEX, COLOUR_FUNCTION, PALETTE_CLASS, NAMED_ARBITRARY].some((p) => p.test(text));
}

// Every constant an expression can evaluate to: `on ? "red" : x` gives "red".
function constants(expression: unknown): (string | number)[] {
  const node = expression as Expression | null | undefined;
  switch (node?.type) {
    case "Literal":
      return typeof node.value === "string" || typeof node.value === "number" ? [node.value] : [];
    case "TemplateLiteral":
      return node.expressions?.length === 0 ? [node.quasis?.[0]?.value.raw ?? ""] : [];
    case "ConditionalExpression":
      return [...constants(node.consequent), ...constants(node.alternate)];
    case "LogicalExpression":
      return [...constants(node.left), ...constants(node.right)];
    case "JSXExpressionContainer":
    case "TSAsExpression":
    case "TSSatisfiesExpression":
      return constants(node.expression);
    default:
      return [];
  }
}

/** The rule; registered as `tlo/no-raw-colour` in `eslint.config.js`. */
export const noRawColour: Rule.RuleModule = {
  meta: {
    type: "problem",
    docs: { description: "Colours come from the design tokens, never from raw values." },
    messages: {
      raw: "Hard-coded colour: use a token of src/styles/tokens.css (e.g. text-danger).",
    },
    schema: [],
  },
  create(context) {
    const checkProperty = (name: unknown, value: unknown, node: Rule.Node) => {
      if (typeof name !== "string") {
        return;
      }
      const isRaw = (constant: string | number): boolean => {
        if (typeof constant === "string" && isRawColour(constant)) {
          return false; // the string visitors report it
        }
        if (COLOUR_PROPERTY.test(name)) {
          return typeof constant === "number" || !ALLOWED_VALUE.test(constant);
        }
        return SHORTHAND.test(name) && typeof constant === "string" && NAMED_COLOUR.test(constant);
      };
      if (constants(value).some(isRaw)) {
        context.report({ node, messageId: "raw" });
      }
    };
    return {
      Literal(node) {
        const parent = node.parent as unknown as { type: string; name?: { name?: unknown } };
        const isLink =
          parent.type === "JSXAttribute" &&
          (parent.name?.name === "href" || parent.name?.name === "to");
        if (typeof node.value === "string" && !isLink && isRawColour(node.value)) {
          context.report({ node, messageId: "raw" });
        }
      },
      TemplateElement(node) {
        if (isRawColour(node.value.raw)) {
          context.report({ node, messageId: "raw" });
        }
      },
      Property(node) {
        if (!node.computed) {
          const name = node.key.type === "Identifier" ? node.key.name : constants(node.key)[0];
          checkProperty(name, node.value, node);
        }
      },
      NewExpression(node) {
        if (node.callee.type === "Identifier" && node.callee.name === "Color") {
          checkProperty("color", node.arguments[0], node);
        }
      },
      // JSX nodes are not part of ESTree's types.
      JSXAttribute(node: Rule.Node) {
        const { name, value } = node as unknown as { name: { name: unknown }; value: unknown };
        checkProperty(name.name, value, node);
      },
    };
  },
};
