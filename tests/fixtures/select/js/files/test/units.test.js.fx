import test from 'node:test';
import assert from 'node:assert/strict';
import { km } from '../src/units.js';

test('km', () => assert.equal(km(1500), 1.5));
