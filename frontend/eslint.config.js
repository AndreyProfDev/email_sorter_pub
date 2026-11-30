import eslintComments from '@eslint-community/eslint-plugin-eslint-comments/configs';
import { defineConfig, globalIgnores } from 'eslint/config';
import jsdoc from 'eslint-plugin-jsdoc';
import reactHooks from 'eslint-plugin-react-hooks';
import simpleImportSort from 'eslint-plugin-simple-import-sort';
import sonarjs from 'eslint-plugin-sonarjs';
import tseslint from 'typescript-eslint';

// A later block's `no-restricted-syntax` replaces an earlier one's options
// outright rather than merging them, so every block that sets the rule has to
// re-list the selectors that still apply to its files.
// `export let x` nests the declaration under an ExportNamedDeclaration, so
// matching only `Program >` would miss exported mutable state.
const noMutableModuleState = {
  selector: [
    "Program > VariableDeclaration[kind!='const']",
    "Program > ExportNamedDeclaration > VariableDeclaration[kind!='const']",
  ].join(', '),
  message: 'No mutable module state -- use const, or move the value inside a function.',
};

// One `{regex, message}` module pattern, turned into the `no-restricted-imports` pattern and into the
// two `no-restricted-syntax` selectors that catch `await import(...)` and `require(...)`, which
// `no-restricted-imports` never sees.
const NETWORK_MESSAGE = 'source must not talk to the network directly; the API client takes an injected fetch.';
const networkAll = { regex: '^(node:)?(https?|net|dgram|dns)$', message: NETWORK_MESSAGE };

const dynamicImportSelectors = ({ regex, message }) => [
  { selector: `ImportExpression > Literal[value=/${regex}/]`, message },
  { selector: `CallExpression[callee.name='require'] > Literal[value=/${regex}/]`, message },
];

const networkGlobals = ['fetch', 'XMLHttpRequest'].map((name) => ({ name, message: NETWORK_MESSAGE }));

export default defineConfig([
  globalIgnores(['dist/**', 'coverage/**', 'reports/**', '.stryker-tmp/**', 'node_modules/**']),
  {
    files: ['src/**/*.{ts,tsx}', 'tests/**/*.{ts,tsx}', '*.config.ts'],
    extends: [
      ...tseslint.configs.strictTypeChecked,
      jsdoc.configs['flat/recommended-typescript'],
      sonarjs.configs.recommended,
      eslintComments.recommended,
    ],
    linterOptions: {
      reportUnusedDisableDirectives: 'error',
      reportUnusedInlineConfigs: 'error',
    },
    languageOptions: {
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
    plugins: {
      'simple-import-sort': simpleImportSort,
    },
    rules: {
      'simple-import-sort/imports': 'error',
      'simple-import-sort/exports': 'error',
      complexity: ['error', 10],
      'max-statements': ['error', 40],
      'max-depth': ['error', 4],
      'max-lines': ['error', 250],
      'max-lines-per-function': ['error', 100],
      'jsdoc/require-jsdoc': 'off',
      '@eslint-community/eslint-comments/require-description': ['error', { additionalDirectives: ['Stryker'] }],
      'no-restricted-syntax': ['error', noMutableModuleState],
    },
  },
  {
    files: ['src/**/*.tsx'],
    extends: [reactHooks.configs.flat.recommended],
  },
  {
    // The page reaches the server only through the injected fetch in src/core/api.ts.
    files: ['src/**/*.{ts,tsx}'],
    rules: {
      'no-console': 'error',
      'no-restricted-globals': ['error', ...networkGlobals],
      '@typescript-eslint/no-restricted-imports': ['error', { patterns: [networkAll] }],
      'no-restricted-syntax': ['error', noMutableModuleState, ...dynamicImportSelectors(networkAll)],
    },
  },
  {
    // Tests exercise real code with hand-written fakes, and a committed `.only` would silently narrow the suite.
    files: ['tests/**/*.{ts,tsx}'],
    rules: {
      '@typescript-eslint/no-restricted-imports': [
        'error',
        {
          paths: [
            ...['sinon', 'jest', 'proxyquire', 'testdouble', 'ts-mockito', 'jest-mock'],
            { name: 'vitest', importNames: ['vi'], message: 'use a hand-written fake passed in as a parameter.' },
          ],
        },
      ],
      'no-restricted-syntax': [
        'error',
        noMutableModuleState,
        {
          selector: "MemberExpression[property.name='only'][object.name=/^(describe|it|test|suite|context)$/]",
          message: 'remove `.only` -- it silently skips the rest of the suite and makes the coverage gate meaningless.',
        },
      ],
    },
  },
]);
