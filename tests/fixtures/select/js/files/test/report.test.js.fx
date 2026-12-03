import test from 'node:test';
import assert from 'node:assert/strict';
import { line } from '../src/report.js';

test('line', () => assert.equal(line(10), 'tax=100'));
