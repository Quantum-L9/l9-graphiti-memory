// Regression for L3-MCP MCP-01 (operator decision D7): a bearer token is never
// sent over plain http to a public host, and every private-network address a
// vendored bot reaches the memory server on keeps working.
import assert from 'node:assert/strict';
import test from 'node:test';
import { GraphitiMemoryClient, MemoryRpcError } from '../src/index.js';

function client(baseUrl: string, fetchImpl?: typeof fetch): GraphitiMemoryClient {
  return new GraphitiMemoryClient({ baseUrl, bearerToken: 'token', ...(fetchImpl ? { fetchImpl } : {}) });
}

test('refuses plain http to a public host before any request is sent', () => {
  for (const url of [
    'http://memory.example.com',
    'http://memory.example.com:8080/mcp',
    'http://8.8.8.8/mcp',
    'http://172.32.0.1/mcp',
    'http://[2001:db8::1]/mcp',
  ]) {
    assert.throws(() => client(url), RangeError, url);
  }
});

test('keeps plain http on loopback, service names and private networks', () => {
  for (const url of [
    'http://localhost:8080',
    'http://127.0.0.1:8080/mcp',
    'http://[::1]:8080/mcp',
    'http://memory:8080',
    'http://l9-memory/mcp',
    'http://memory.local/mcp',
    'http://memory.local./mcp',
    'http://memory.svc.internal/mcp',
    'http://memory.lan',
    'http://10.0.0.5/mcp',
    'http://172.16.4.2/mcp',
    'http://172.31.255.1/mcp',
    'http://192.168.1.20/mcp',
    'http://169.254.10.10/mcp',
    'http://[fd12:3456::1]/mcp',
    'http://[fe80::1]/mcp',
  ]) {
    assert.doesNotThrow(() => client(url), url);
  }
});

test('https stays accepted for any host', () => {
  assert.doesNotThrow(() => client('https://memory.example.com'));
});

test('an isError tool failure carries the code and data of the JSON-RPC error it replaced', async () => {
  const failure = (body: object): typeof fetch => async (_url, init) => {
    const req = JSON.parse(String(init?.body));
    if (req.method === 'initialize') {
      return new Response(JSON.stringify({ jsonrpc: '2.0', id: req.id, result: { protocolVersion: '2025-11-25' } }), { headers: { 'content-type': 'application/json' } });
    }
    if (req.method === 'notifications/initialized') return new Response(null, { status: 202 });
    return new Response(JSON.stringify({
      jsonrpc: '2.0', id: req.id,
      result: { isError: true, content: [{ type: 'text', text: JSON.stringify(body) }] },
    }), { headers: { 'content-type': 'application/json' } });
  };
  const store = await client('http://memory.local', failure({ error: 'StoreError', message: 'down', failure: 'tool_failure' }))
    .health().then(() => undefined, (e: unknown) => e);
  assert.ok(store instanceof MemoryRpcError);
  assert.equal(store.code, -32010);
  assert.deepEqual(store.data, { type: 'StoreError' });
  const invalid = await client('http://memory.local', failure({ error: 'ValueError', message: 'bad', failure: 'invalid_request' }))
    .health().then(() => undefined, (e: unknown) => e);
  assert.ok(invalid instanceof MemoryRpcError);
  assert.equal(invalid.code, -32602);
  assert.equal(invalid.data, undefined);
});
