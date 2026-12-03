<?php

require __DIR__ . '/bootstrap.php';

use Fx\Tax;

exit(Tax::of(10) === 100 ? 0 : 1);
