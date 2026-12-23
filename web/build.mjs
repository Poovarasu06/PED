import { build } from 'esbuild';
import { cp, mkdir, writeFile } from 'node:fs/promises';

await mkdir('dist', { recursive: true });
await Promise.all([
  build({ entryPoints: ['src/app.js'], bundle: true, minify: true, legalComments: 'linked',
    target: ['es2022'], outfile: 'dist/app.js' }),
  cp('index.html', 'dist/index.html'),
  cp('src/styles.css', 'dist/styles.css'),
  writeFile('dist/.nojekyll', ''),
]);
