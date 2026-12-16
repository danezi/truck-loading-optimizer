import { Linter } from "eslint";
import { describe, expect, it } from "vitest";

import { noRawColour } from "./no-raw-colour.ts";

function problems(code: string): string[] {
  return new Linter()
    .verify(code, {
      languageOptions: { parserOptions: { ecmaFeatures: { jsx: true } } },
      plugins: { tlo: { rules: { "no-raw-colour": noRawColour } } },
      rules: { "tlo/no-raw-colour": "error" },
    })
    .map((message) => message.ruleId ?? message.message);
}

describe("[ER-04] no hard-coded colour lint rule", () => {
  it.each([
    `const a = "#fff";`,
    `const a = "1px solid #1a2b3c";`,
    `const a = "rgb(1 2 3)";`,
    "const a = `0 0 ${x} oklch(0.5 0.1 20)`;",
    `const a = "flex text-red-500";`,
    `const a = "hover:bg-white";`,
    `const a = "dark:border-t-slate-200/50";`,
    `const a = "bg-[red]";`,
    `const a = <i className="bg-[#123456]" />;`,
    `const a = <i fill="tomato" />;`,
    `const a = { color: "red" };`,
    `const a = { backgroundColor: "papayawhip" };`,
    `const a = { "backgroundColor": "red" };`,
    `const a = { color: on ? "red" : "var(--danger)" };`,
    `const a = { color: on && "red" };`,
    "const a = { color: `red` };",
    `const a = { border: "1px solid red" };`,
    `const a = { boxShadow: "0 0 4px darkred" };`,
    `const a = <i fill={"tomato"} />;`,
    `const a = <i color={0xff0000} />;`,
    `const a = new Color("red");`,
    `const a = new Color(0xff0000);`,
    `const a = "[color:red]";`,
    `const a = "color-mix(in srgb, red, blue)";`,
    `const a = "inset-shadow-red-500";`,
    `const a = "bg-mauve-500";`,
  ])("reports %s once", (code) => {
    expect(problems(code)).toEqual(["tlo/no-raw-colour"]);
  });

  it.each([
    `const a = "bg-surface text-danger border-input hover:bg-primary-hover";`,
    `const a = "bg-danger/10 text-sm text-balance border-2 w-[12rem]";`,
    `const a = { color: "var(--danger)", fill: "none", stroke: "currentColor" };`,
    `const a = "#root";`,
    `const a = "item #12";`,
    `const a = "/guide#add-item";`,
    `const a = <a href="#add" />;`,
    `const a = <i fill="url(#gradient)" />;`,
    `const a = { background: "none center" };`,
    `const a = { border: "1px solid var(--red)" };`,
    `const a = { color: token };`,
    `const a = { color: on ? "var(--danger)" : "inherit" };`,
    `const a = { borderWidth: 2, strokeWidth: 3 };`,
    `const a = { theme: "dark", label: "red" };`,
    `const a = <i fill="none" stroke="currentColor" />;`,
  ])("accepts %s", (code) => {
    expect(problems(code)).toEqual([]);
  });
});
