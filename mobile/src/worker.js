importScripts("./py/pyodide.js", "./runtime.js");
self.onmessage = async (e) => {
  const { id, rows, meta, p, key, packed } = e.data;
  try {
    self.postMessage({ id, value: await self.runOffline(rows, meta, p, key, packed) });
  } catch (err) {
    console.error(err);
    const reason=String(err.message).trim().split("\n").pop();
    self.postMessage({id,error:reason.startsWith("ValueError: ")?reason.slice(12):"The offline lookup could not finish. Try the selected curb again."});
  }
};
