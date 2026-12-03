const 基 = "/api";

export async function get(path) {
  const r = await fetch(基 + path);
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function post(path, body = {}) {
  const r = await fetch(基 + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    // 池闸红票为结构化 JSON：{detail, 错码, 日志键,...}，把错码顶到文案前便于点验。
    let msg = await r.text();
    try {
      const j = JSON.parse(msg);
      if (j && typeof j === "object") {
        msg = j.错码 ? `[${j.错码}] ${j.detail ?? ""}` : (j.detail ?? msg);
      }
    } catch {
      /* 非 JSON 错误体，原样抛出 */
    }
    throw new Error(msg);
  }
  return r.json();
}
