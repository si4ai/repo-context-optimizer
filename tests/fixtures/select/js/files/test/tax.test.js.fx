import test from 'node:test';
import assert from 'node:assert/strict';
import { tax } from '../src/tax.js';

test('tax', () => assert.equal(tax(10), 100));
