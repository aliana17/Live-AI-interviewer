import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import ts from 'typescript';

// Exercise the same TypeScript helpers imported by the form, without extra test dependencies.
const source = await readFile(new URL('../app/lib/auth-validation.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext } });
const { validateCredentials, readAuthError, credentialTransportError, credentialRequest } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

test('credentials use POST JSON and cannot follow redirects that could change method', () => {
  const request=credentialRequest(' Candidate@Example.com ', 'A private password');
  assert.equal(request.method,'POST');assert.equal(request.redirect,'error');
  assert.equal(request.headers['Content-Type'],'application/json');
  assert.deepEqual(JSON.parse(request.body),{email:'candidate@example.com',password:'A private password'});
});

test('plaintext app or API URLs block credential submission', () => {
  assert.match(credentialTransportError('http://localhost:8000','https://localhost:3000'),/HTTPS/);
  assert.match(credentialTransportError('https://localhost:8000','http://localhost:3000'),/HTTPS/);
  assert.equal(credentialTransportError('https://localhost:8000','https://localhost:3000'),null);
});

test('short passwords are stopped before an API request; ten characters are accepted', () => {
  assert.match(validateCredentials('candidate@example.com', 'short').password, /at least 10/);
  assert.deepEqual(validateCredentials('candidate@example.com', '0123456789'), {});
});

test('missing and invalid email fields are actionable and surrounding whitespace is accepted', () => {
  assert.equal(validateCredentials('', '').email, 'Email is required.');
  assert.match(validateCredentials('not-an-email', 'valid-password').email, /valid email address/);
  assert.deepEqual(validateCredentials('  Candidate@Example.com  ', 'valid-password'), {});
});

test('password upper limit and Unicode character counting match backend validation', () => {
  assert.match(validateCredentials('candidate@example.com', 'x'.repeat(201)).password, /no more than 200/);
  assert.match(validateCredentials('candidate@example.com', '😀'.repeat(5)).password, /at least 10/);
  assert.deepEqual(validateCredentials('candidate@example.com', '😀'.repeat(10)), {});
});

test('backend field-level 422 responses are displayed instead of replaced by a generic notice', () => {
  const result = readAuthError({ detail: [{ loc: ['body', 'password'], type: 'string_too_short', msg: 'Password must contain at least 10 characters.' }] });
  assert.equal(result.fields.password, 'Password must contain at least 10 characters.');
  assert.equal(result.message, 'Please correct the highlighted fields.');
});

test('duplicate account and malformed responses do not break error rendering', () => {
  assert.equal(readAuthError({ detail: 'Account could not be created with these details.' }).message, 'Account could not be created with these details.');
  assert.deepEqual(readAuthError(null).fields, {});
  assert.deepEqual(readAuthError({ detail: [null, { loc: ['body'], msg: 'Invalid JSON' }] }).fields, {});
});
