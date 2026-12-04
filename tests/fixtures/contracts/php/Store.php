<?php
namespace Shop;

const LIMIT = 3;

/** A store of items. */
class Store
{
    public string $name = '';
    protected string $tag = '';
    /** Get one item. */
    public function get(string $key): string { return $key; }
}

/** Open a store. */
function open(): Store { return new Store(); }
