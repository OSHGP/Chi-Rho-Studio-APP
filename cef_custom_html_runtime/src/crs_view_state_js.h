#pragma once

// Fixed host operation. stdin accepts JSON data, never executable source.
inline constexpr const char* kCrsViewStateOperation = R"VIEWJS(
async function(packet, restore) {
  try {
    const api = window.ChiRhoViewState;
    if (!api || api.version !== 1 || api.schema !== packet.schema ||
        typeof api.capture !== 'function' || typeof api.restore !== 'function') return {ok:false};
    function bounded(value) {
      let count = 0;
      const seen = new Set();
      function walk(node, depth) {
        if (++count > 512 || depth > 8) throw Error('complex view');
        if (node === null || typeof node === 'boolean') return;
        if (typeof node === 'number' && Number.isFinite(node)) return;
        if (typeof node === 'string' && node.length <= 4096 && !/[\u0000-\u001f]/.test(node)) return;
        if (!node || typeof node !== 'object' || seen.has(node)) throw Error('invalid view');
        seen.add(node);
        if (Array.isArray(node)) node.forEach(item => walk(item, depth+1));
        else {
          if (Object.getPrototypeOf(node) !== Object.prototype && Object.getPrototypeOf(node) !== null) throw Error('non-JSON view');
          for (const key of Object.keys(node)) {
            if (!key.length || key.length > 128 || /[\u0000-\u001f]/.test(key) ||
                ['__proto__','constructor','prototype'].includes(key)) throw Error('invalid key');
            walk(node[key], depth+1);
          }
        }
        seen.delete(node);
      }
      if (!value || Array.isArray(value) || typeof value !== 'object') throw Error('view object required');
      walk(value, 0);
      const encoded = JSON.stringify(value);
      if (new TextEncoder().encode(encoded).length > 12288) throw Error('large view');
      return JSON.parse(encoded);
    }
    if (restore) {
      await api.restore(bounded(packet.view));
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    }
    return {ok:true, schema:api.schema, view:bounded(await api.capture())};
  } catch (_) { return {ok:false}; }
}
)VIEWJS";
