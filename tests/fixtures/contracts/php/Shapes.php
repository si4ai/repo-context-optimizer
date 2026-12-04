<?php
namespace Shop;

/** A shape. */
interface Shape { public function area(): int; }

trait Named { public function name(): string { return ''; } }

enum Color: string { case Red = 'r'; case Green = 'g'; }
