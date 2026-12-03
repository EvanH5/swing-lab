// Small wrapper for calling the Swing Lab server's JSON API (GET, or POST with a JSON body).
async function api(path, body) {
  const opt = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
  const r = await fetch(path, opt);
  const j = await r.json();
  if (!r.ok && !j.error) j.error = r.statusText;
  return j;
}

export { api };
