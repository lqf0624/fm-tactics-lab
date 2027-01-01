'use strict';

const desktopInvoke = window.__TAURI__?.core?.invoke;

// A saved experiment's matches arrive compressed. Unpacking fails if they were damaged on the way.
async function unpackRuns(job) {
 const {data, finish_order: finishOrder} = job.runs_packed;
 const text = atob(data), bytes = new Uint8Array(text.length);
 for (let i = 0; i < bytes.length; i++) bytes[i] = text.charCodeAt(i);
 const unpacked = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate'));
 const runs = JSON.parse(await new Response(unpacked).text());
 if (finishOrder) runs.sort((a, b) => a.seed - b.seed || (a.variant < b.variant ? -1 : a.variant > b.variant ? 1 : 0));
 delete job.runs_packed;
 job.runs = runs;
 return job;
}

async function editorRequest(target, data, asText = false) {
 if (data === undefined && /^\/api\/jobs\/[^/?]+$/.test(target)) {
  const job = await sendRequest(target + '?packed=1');
  return job.runs_packed ? unpackRuns(job) : job;
 }
 return sendRequest(target, data, asText);
}

async function sendRequest(target, data, asText = false) {
 const body = data === undefined ? undefined : JSON.stringify(data);
 if (desktopInvoke) {
  const result = await desktopInvoke('editor_request', {target, body}).catch(error => {
   throw Error(error?.message || String(error));
  });
  if (result.status >= 400) throw Error(result.data?.error || '请求失败');
  return result.data;
 }
 const response = await fetch(target, body === undefined ? {} : {
  method: 'POST',
  headers: {'Content-Type': 'application/json'},
  body
 });
 if (!response.ok) {
  const error = await response.json();
  throw Error(error.error || '请求失败');
 }
 return asText ? response.text() : response.json();
}
