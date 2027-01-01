// Run from the repository root with node --test tests/phone-preview.mjs.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';

const html = readFileSync(new URL('../gltf_viewer.html', import.meta.url), 'utf8');
const start = html.indexOf('function imageDimensions(');
const end = html.indexOf('function createGLTFLoader(', start);
assert.ok(start >= 0 && end > start, 'Cannot locate the phone preview code');
const wasm = readFileSync(new URL('../jpeg-preview.wasm', import.meta.url));

// Flat gray 8192 × 6144 JPEG. A single one-bit Huffman code in each table
// represents zero DC difference or end of block. No image library required.
function jpeg(progressive) {
  const blocks = (8192 / 8) * (6144 / 8);
  const table = [1, ...Array(16).fill(0)];
  const scan = (first, last) => Buffer.from([255, 218, 0, 8, 1, 1, 0, first, last, 0]);
  const header = Buffer.from([
    255, 216, 255, 219, 0, 67, 0, ...Array(64).fill(1),
    255, progressive ? 194 : 192, 0, 11, 8, 24, 0, 32, 0, 1, 1, 17, 0,
    255, 196, 0, 38, 0, ...table, 16, ...table,
  ]);
  const scans = progressive
    ? [scan(0, 0), Buffer.alloc(blocks / 8), scan(1, 63), Buffer.alloc(blocks / 8)]
    : [scan(0, 63), Buffer.alloc(blocks / 4)];
  return Buffer.concat([header, ...scans, Buffer.from([255, 217])]).buffer;
}

// Run the viewer's actual decoder and queue. Adapt only the browser and
// Three.js interfaces needed to observe which path handles the texture.
function preview({ missing = false, fail = false } = {}) {
  class ImageBitmapLoader {
    setOptions(options) { this.options = options; }
    load(url, done, progress, reject) {
      if (fail) return reject(new Error('browser decode failed'));
      done({ via: url, width: this.options.resizeWidth, height: this.options.resizeHeight });
    }
  }
  const plugin = runInNewContext(html.slice(start, end) + '\nphoneTexturePlugin', {
    THREE: { ImageBitmapLoader }, crypto: globalThis.crypto,
    fetch: async () => ({ ok: !missing, arrayBuffer: async () => wasm }),
    ImageData: class { constructor(data, width, height) { Object.assign(this, { width, height }); } },
    createImageBitmap: async ({ width, height }) => ({ via: 'wasm', width, height }),
  });
  return async bytes => {
    const parser = {
      json: { images: [{ bufferView: 0, mimeType: 'image/jpeg' }], textures: [{ source: 0 }] },
      options: {}, getDependency: async () => bytes,
      loadTextureImage: (_, __, loader) => new Promise((resolve, reject) =>
        loader.load('blob:source', image => resolve({ image }), undefined, reject)),
    };
    return (await plugin(parser).loadTexture(0)).image;
  };
}

const native = { via: 'blob:source', width: 2048, height: 1536 };
const scaled = { ...native, via: 'wasm' };

test('baseline JPEG stays on the bounded WASM decoder', async () => {
  assert.deepEqual(await preview()(jpeg(false)), scaled);
});

test('progressive JPEG exceeding the WASM heap retries with browser resizing', async () => {
  assert.deepEqual(await preview()(jpeg(true)), native);
});

test('missing decoder also uses browser resizing', async () => {
  assert.deepEqual(await preview({ missing: true })(jpeg(false)), native);
});

test('a failed browser retry rejects the image and releases the phone queue', async () => {
  const load = preview({ fail: true });
  await assert.rejects(load(jpeg(true)), /browser decode failed/);
  assert.deepEqual(await load(jpeg(false)), scaled);
});
