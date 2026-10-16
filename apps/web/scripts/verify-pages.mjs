import assert from 'node:assert/strict';
import { access, readFile } from 'node:fs/promises';

// Fail the existing npm build before Pages can silently publish a static-only
// release after a partial commit/copy. This command never contacts a backend.
const root = new URL('../', import.meta.url);
try {
  for (const name of ['functions/api/[[path]].js', 'public/_routes.json', 'public/_headers']) {
    await access(new URL(name, root));
  }
  const handler = await import(new URL('functions/api/[[path]].js', root));
  assert.equal(typeof handler.onRequest, 'function', 'Missing Pages Function handler');
  const routing = JSON.parse(await readFile(new URL('public/_routes.json', root), 'utf8'));
  assert.equal(routing.version, 1);
  assert.deepEqual(routing.include, ['/api', '/api/*']);
  assert.deepEqual(routing.exclude, []);
  if (process.argv.includes('--built')) {
    await access(new URL('dist/index.html', root));
    for (const name of ['_routes.json', '_headers']) {
      assert.equal(await readFile(new URL('dist/' + name, root), 'utf8'),
        await readFile(new URL('public/' + name, root), 'utf8'), 'Missing or outdated Pages build artifact: ' + name);
    }
  }
  console.log('PASS Pages deployment files' + (process.argv.includes('--built') ? ' and output' : ''));
} catch (error) {
  console.error('Pages deployment incomplete: commit the API Function, routing files and build scripts together.');
  console.error(error.message);
  process.exitCode = 1;
}
