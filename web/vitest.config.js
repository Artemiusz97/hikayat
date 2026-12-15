import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig, mergeConfig } from 'vitest/config';
import viteConfig from './vite.config.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const setupPath = path.resolve(__dirname, 'tests/setup.js');

const threadExecArgv = process.allowedNodeEnvironmentFlags?.has('--no-experimental-webstorage')
  ? ['--no-experimental-webstorage']
  : [];

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      environment: 'jsdom',
      pool: 'threads',
      poolOptions: {
        threads: {
          execArgv: threadExecArgv,
        },
      },
      globals: false,
      passWithNoTests: true,
      include: ['tests/**/*.{test,spec}.{js,jsx}'],
      ...(fs.existsSync(setupPath) ? { setupFiles: [setupPath] } : {}),
    },
  })
);
