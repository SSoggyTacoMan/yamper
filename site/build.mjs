// Puts the page together in public/. With --watch it does that again after every change.
import { cp, mkdir, readdir, rm } from 'node:fs/promises';
import { build, context } from 'esbuild';

const here = new URL('.', import.meta.url).pathname, out = here + 'public';
await mkdir(out, { recursive: true });
for (const old of await readdir(out)) await rm(`${out}/${old}`, { recursive: true });
for (const file of ['index.html', 'style.css', 'icon.svg', '_headers']) await cp(`${here}web/${file}`, `${out}/${file}`);
await cp(`${here}web/apps`, `${out}/apps`, { recursive: true }); // the logos, as the apps publish them (logos.composio.dev)
const options = { entryPoints: [here + 'web/app.js'], outdir: out, bundle: true, splitting: true, minify: true, format: 'esm', target: 'safari17', chunkNames: 'part-[hash]', legalComments: 'none', loader: { '.svg': 'text' }, metafile: true };
if (process.argv.includes('--watch')) await (await context(options)).watch();
else for (const [name, { bytes }] of Object.entries((await build(options)).metafile.outputs)) console.log(name.split('/').pop(), Math.round(bytes / 1024), 'KB');
