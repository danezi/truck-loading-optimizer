/** Every story renders with the app's styles, in the theme chosen in the toolbar. */
import type { Preview } from "@storybook/react-vite";
import { useLayoutEffect } from "react";

import { TooltipProvider } from "../src/components/ui/tooltip";
import "../src/styles/index.css";

const preview: Preview = {
  // A documentation page (description, props, examples) for every stories file.
  tags: ["autodocs"],
  globalTypes: {
    theme: {
      description: "Colour theme",
      toolbar: {
        title: "Theme",
        icon: "contrast",
        items: [
          { value: "light", title: "Light" },
          { value: "dark", title: "Dark" },
        ],
        dynamicTitle: true,
      },
    },
  },
  initialGlobals: { theme: "light" },
  parameters: {
    layout: "padded",
    a11y: { test: "error" },
    options: { storySort: { order: ["Foundations", "Components"] } },
  },
  decorators: [
    function WithTheme(Story, { globals }) {
      const dark = globals.theme === "dark";
      useLayoutEffect(() => {
        document.documentElement.classList.toggle("dark", dark);
      }, [dark]);
      return (
        <TooltipProvider>
          <Story />
        </TooltipProvider>
      );
    },
  ],
};

export default preview;
