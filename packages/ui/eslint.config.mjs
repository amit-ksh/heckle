import { FlatCompat } from "@eslint/eslintrc";
import jsxA11y from "eslint-plugin-jsx-a11y";

const compat = new FlatCompat({ baseDirectory: import.meta.dirname });

const config = [
  { ignores: ["node_modules/**", "dist/**"] },
  ...compat.extends("next/core-web-vitals", "next/typescript"),
  { rules: { ...jsxA11y.flatConfigs.recommended.rules, "@next/next/no-html-link-for-pages": "off" } },
];

export default config;
