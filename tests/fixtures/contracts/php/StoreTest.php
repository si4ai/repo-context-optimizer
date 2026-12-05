<?php
require_once 'Store.php';
class StoreTest { public function testGet(): void { \Shop\open()->get('k'); } }
