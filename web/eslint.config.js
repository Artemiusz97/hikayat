import js from '@eslint/js';
import globals from 'globals';
import react from 'eslint-plugin-react';
import reactHooks from 'eslint-plugin-react-hooks';

const sharedReactRules = {
  ...js.configs.recommended.rules,
  'react/jsx-uses-vars': 'error',
  'react/jsx-uses-react': 'off',
  'no-undef': 'error',
  'no-unused-vars': [
    'error',
    {
      argsIgnorePattern: '^_',
      varsIgnorePattern: '^_',
      caughtErrorsIgnorePattern: '^_',
    },
  ],
  'no-empty': ['warn', { allowEmptyCatch: true }],
  'react-hooks/rules-of-hooks': 'error',
  'react-hooks/exhaustive-deps': 'error',
};

const sharedReactConfig = {
  settings: {
    react: {
      version: '18.2',
    },
  },
  plugins: {
    react,
    'react-hooks': reactHooks,
  },
  rules: sharedReactRules,
};

export default [
  {
    ignores: ['dist/**'],
  },
  {
    files: ['src/**/*.{js,jsx}'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: {
        ...globals.browser,
        ...globals.es2021,
      },
      parserOptions: {
        ecmaFeatures: {
          jsx: true,
        },
      },
    },
    ...sharedReactConfig,
    rules: {
      ...sharedReactRules,
      'no-restricted-syntax': [
        'error',
        {
          selector: 'Literal[value=/\\boverflow-x-(?:auto|scroll)\\b/]',
          message:
            'Avoid horizontal scrollbars in UI components; widen containers or use flex-wrap/responsive grids instead of overflow-x-auto/scroll.',
        },
        {
          selector: 'TemplateElement[value.raw=/\\boverflow-x-(?:auto|scroll)\\b/]',
          message:
            'Avoid horizontal scrollbars in UI components; widen containers or use flex-wrap/responsive grids instead of overflow-x-auto/scroll.',
        },
      ],
    },
  },
  {
    files: ['tests/**/*.{js,jsx}'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: {
        ...globals.browser,
        ...globals.node,
        ...globals.es2021,
      },
      parserOptions: {
        ecmaFeatures: {
          jsx: true,
        },
      },
    },
    ...sharedReactConfig,
  },
];
